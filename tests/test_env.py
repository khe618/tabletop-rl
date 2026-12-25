"""Game-agnostic GameEnv interface: the 7 Wonders adapter, the toy game, the
registry and the tabletop_rl.rl import boundary."""

from __future__ import annotations

import ast
import json
import random
import subprocess
import sys
from collections import Counter
from pathlib import Path

import numpy as np
import pytest

from tabletop_rl.games.seven_wonders.engine.game import NAME_INDEX, legal_mask as engine_legal_mask
from tabletop_rl.games.seven_wonders.engine.log import GameLog, replay
from tabletop_rl.games.seven_wonders.engine.state import CARDS
from tabletop_rl.games.seven_wonders import PLUGIN, SevenWondersEnv
from tabletop_rl.games.seven_wonders.env import OBS_DIM, OBS_LAYOUT
from tabletop_rl.games.toy import ToyEnv
from tabletop_rl.rl.env import (
    GameEnv, available_envs, make_env, margin_rewards, placement_rewards, random_rollout,
)

ROOT = Path(__file__).resolve().parent.parent
RL_DIR = ROOT / "tabletop_rl" / "rl"
POWERS_SETUP = dict(wonders=["halikarnassos", "babylon", "olympia"], sides=["night"] * 3)


def _random_play(env, seed, until=None):
    """Random legal play; stops early when ``until(env)`` is true. Returns the
    list of (to_act, actions) taken."""
    rng = np.random.default_rng(seed)
    env.reset(seed)
    hist = []
    while not env.done and not (until and until(env)):
        acts = {}
        for p in env.to_act():
            legal = np.flatnonzero(env.legal_mask(p))
            acts[p] = int(legal[rng.integers(len(legal))])
        hist.append(acts)
        env.step(acts)
    return hist


def _names(cards) -> Counter:
    return Counter(CARDS[c].name for c in cards)


def _obs_names(o, part) -> Counter:
    v = o[OBS_LAYOUT[part]]
    names = sorted(NAME_INDEX, key=NAME_INDEX.get)
    return Counter({names[i]: int(round(v[i])) for i in np.flatnonzero(v)})


def _set_state(env, s):
    env.state = s
    env._obs_cache, env._mask_cache, env._seat_cache = {}, {}, {}


# --------------------------------------------------------------------------- #
# Reward helpers
# --------------------------------------------------------------------------- #
def test_placement_rewards_ties_share_average():
    assert placement_rewards([9, 5, 1]).tolist() == [1.0, 0.0, -1.0]
    assert placement_rewards([5, 5, 1]).tolist() == [0.5, 0.5, -1.0]
    assert placement_rewards([5, 1, 1]).tolist() == [1.0, -0.5, -0.5]
    assert placement_rewards([3, 3, 3]).tolist() == [0.0, 0.0, 0.0]
    assert placement_rewards([(4, 2), (4, 3), (1, 9)]).tolist() == [0.0, 1.0, -1.0]


def test_margin_rewards_clipped():
    np.testing.assert_allclose(margin_rewards([50, 10, 20], 0.01), [0.2, -0.2, -0.2], atol=1e-6)
    np.testing.assert_allclose(margin_rewards([10, 12, 11], 0.1), [-0.2, 0.1, -0.1], atol=1e-6)


# --------------------------------------------------------------------------- #
# 7 Wonders env
# --------------------------------------------------------------------------- #
def test_layout_is_contiguous_and_complete():
    env = SevenWondersEnv()
    assert env.spec.obs_dim == OBS_DIM and env.spec.action_dim == 533 and env.spec.n_players == 3
    top = [sl for k, sl in OBS_LAYOUT.items() if "." not in k]
    top.sort(key=lambda s: s.start)
    assert top[0].start == 0 and top[-1].stop == OBS_DIM
    for a, b in zip(top, top[1:]):
        assert a.stop == b.start


def test_obs_deterministic_and_fixed_length():
    a, b = SevenWondersEnv(), SevenWondersEnv()
    hist = _random_play(a, 3)
    b.reset(3)
    for acts in hist:
        for p in range(3):
            ob = b.observe(p)
            assert ob.shape == (OBS_DIM,) and ob.dtype == np.float32
            assert np.isfinite(ob).all() and ob.min() >= -1.0 and ob.max() <= 3.0
            np.testing.assert_array_equal(ob, b.observe(p))   # cached / stable
        b.step(acts)
    # replaying the same actions gives the same observations
    c = SevenWondersEnv()
    c.reset(3)
    b.reset(3)
    for acts in hist:
        for p in range(3):
            np.testing.assert_array_equal(b.observe(p), c.observe(p))
        b.step(acts)
        c.step(acts)
    assert c.done and b.done


def test_mask_equals_engine_legal_mask():
    env = SevenWondersEnv(**POWERS_SETUP)
    for seed in range(5):
        rng = np.random.default_rng(seed)
        env.reset(seed)
        while not env.done:
            for p in range(3):
                np.testing.assert_array_equal(env.legal_mask(p), engine_legal_mask(env.state, p))
            acts = {p: int(rng.choice(np.flatnonzero(env.legal_mask(p)))) for p in env.to_act()}
            env.step(acts)


def test_random_rollouts_finish_with_rewards_in_range():
    env = SevenWondersEnv(margin_coef=0.01)
    seats = Counter()
    for seed in range(200):
        r = random_rollout(env, seed)
        assert env.done and r.rewards.shape == (3,)
        assert np.all(np.abs(r.rewards) <= 1.2 + 1e-6)
        from tabletop_rl.games.seven_wonders.engine.scoring import score
        sc = score(env.state)
        totals = [sc[p].total for p in range(3)]
        margin = margin_rewards(totals, 0.01)
        placing = r.rewards - margin
        assert abs(placing.sum()) < 1e-5                      # placing part is zero-sum
        keys = [(totals[p], env.state.coins[p]) for p in range(3)]
        np.testing.assert_allclose(placing, placement_rewards(keys), atol=1e-6)
        seats.update(r.per_seat)
    # every seat makes at least the 18 picks
    assert min(seats) >= 18


def test_ties_are_averaged_in_env_rewards():
    from tabletop_rl.games.seven_wonders.engine.state import Pending
    env = SevenWondersEnv(margin_coef=0.0)
    env.reset(0)
    s = env.state.copy()
    s.pending = Pending("done", [])
    s.coins = [3, 3, 0]      # empty cities: totals 1, 1, 0 and equal coins for seats 0/1
    _set_state(env, s)
    assert env.rewards().tolist() == [0.5, 0.5, -1.0]
    s.coins = [6, 6, 6]
    _set_state(env, s)
    assert env.rewards().tolist() == [0.0, 0.0, 0.0]
    env.margin_coef = 0.01
    s.coins = [9, 3, 0]      # totals 3, 1, 0
    _set_state(env, s)
    np.testing.assert_allclose(env.rewards(), [1.02, -0.02, -1.03], atol=1e-6)


def test_pay_and_power_decisions_only_involve_the_right_players():
    env = SevenWondersEnv(**POWERS_SETUP)
    seen = Counter()
    for seed in range(60):
        rng = np.random.default_rng(seed)
        env.reset(seed)
        while not env.done:
            s = env.state
            kind = s.pending.kind
            ta = env.to_act()
            seen[kind] += 1
            if kind == "discard_build":
                assert ta == [0]                    # Halikarnassos seat
            elif kind == "seventh":
                assert ta == [1]                    # Babylon (night) seat
            elif kind == "pay":
                assert 1 <= len(ta) <= 3
            else:
                assert ta == [0, 1, 2]
            for p in range(3):
                o = env.observe(p)
                assert env.legal_mask(p).any() == (p in ta)
                held = o[OBS_LAYOUT["held_card"]].sum() + o[OBS_LAYOUT["pay_options"]].sum()
                assert (held > 0) == (kind == "pay" and p in ta)
                if kind == "pay" and p in ta:
                    np.testing.assert_array_equal(o[OBS_LAYOUT["pay_options"]] > 0,
                                                  env.legal_mask(p)[308:])
                    h = s.held[p]
                    assert o[OBS_LAYOUT["held_card"]][NAME_INDEX[CARDS[h[1]].name]] == 1
                dopt = o[OBS_LAYOUT["discard_options"]].sum()
                assert (dopt > 0) == (kind == "discard_build" and p in ta)
            acts = {p: int(rng.choice(np.flatnonzero(env.legal_mask(p)))) for p in ta}
            env.step(acts)
    assert seen["pay"] > 0 and seen["discard_build"] > 0 and seen["seventh"] > 0, seen


# --------------------------------------------------------------------------- #
# Hidden information
# --------------------------------------------------------------------------- #
def _perturb_hidden(s, p, rng):
    """Shuffle every card p cannot see (other hands + undealt decks) among
    those places, keeping sizes, and change the other players' held picks."""
    s2 = s.copy()
    others = [q for q in range(s.n_players) if q != p]
    pool = [c for q in others for c in s2.hands[q]] + [c for d in s2.decks for c in d]
    rng.shuffle(pool)
    i = 0
    for q in others:
        k = len(s2.hands[q])
        s2.hands[q] = pool[i:i + k]
        i += k
    for a in range(len(s2.decks)):
        k = len(s2.decks[a])
        s2.decks[a] = pool[i:i + k]
        i += k
    if s2.held:
        for q in others:
            if s2.held[q] is not None:
                s2.held[q] = ["discard", rng.choice(pool)]
    return s2


@pytest.mark.parametrize("stop", ["age1turn3", "pay", "age2turn4", "age3turn5"])
def test_observation_ignores_hidden_information(stop):
    conds = {
        "age1turn3": lambda e: e.state.age == 1 and e.state.turn == 3,
        "pay": lambda e: e.state.pending.kind == "pay" and len(e.to_act()) < 3,
        "age2turn4": lambda e: e.state.age == 2 and e.state.turn == 4,
        "age3turn5": lambda e: e.state.age == 3 and e.state.turn == 5,
    }
    env = SevenWondersEnv()
    for seed in range(40):
        _random_play(env, seed, until=conds[stop])
        if not env.done:
            break
    assert not env.done
    s = env.state
    rng = random.Random(1)
    for p in range(3):
        before = env.observe(p).copy()
        for _ in range(3):
            s2 = _perturb_hidden(s, p, rng)
            assert s2.hands != s.hands or s2.decks != s.decks
            _set_state(env, s2)
            np.testing.assert_array_equal(env.observe(p), before)
        _set_state(env, s)
        # but p's own hand does show up
        s3 = s.copy()
        if s3.hands[p] and s3.decks[-1]:
            s3.hands[p][0], s3.decks[-1][0] = s3.decks[-1][0], s3.hands[p][0]
            if CARDS[s3.hands[p][0]].name != CARDS[s.hands[p][0]].name:
                _set_state(env, s3)
                assert not np.array_equal(env.observe(p), before)
                _set_state(env, s)


@pytest.mark.parametrize("n", [3, 4, 5, 6, 7])
def test_card_tracking_matches_what_was_seen(n):
    env = SevenWondersEnv(n_players=n)
    env.reset(11)
    rng = np.random.default_rng(0)
    turn1 = [list(h) for h in env.state.hands]

    def pick_step():
        """One pick (plus its pay decision if any); returns the picks."""
        picks = {p: int(rng.choice(np.flatnonzero(env.legal_mask(p)))) for p in env.to_act()}
        before = env.state
        env.step(picks)
        if env.state.pending.kind == "pay":
            env.step({p: int(np.flatnonzero(env.legal_mask(p))[0]) for p in env.to_act()})
        return before, picks

    before, _ = pick_step()
    s = env.state
    assert s.turn == 2
    for p in range(n):
        o = env.observe(p)
        rest = list(turn1[p])
        rest.remove([e["card"] for e in s.last if e["player"] == p][0])
        # in Age I hands pass left: the left neighbour now holds what p passed
        assert _obs_names(o, "track_left") == _names(rest)
        assert _obs_names(o, "track_right") == Counter()
        assert _names(s.hands[s.left(p)]) == _names(rest)

    raised = Counter()          # built from the discard pile: p may still believe it is in a hand
    # play the rest of the game, checking the tracking invariants throughout
    while not env.done:
        pick_step()
        s = env.state
        raised.update(e["card"] for e in s.last if e.get("from_discard"))
        if s.pending.kind != "pick":
            continue
        pile = Counter(s.discard)
        down = pile + Counter(c for w in s.wonder_cards for c in w)
        for p in range(n):
            missing = Counter(env._own_disc[p]) + env._gone[p]
            for q in range(n):
                know = env._know[p][q]
                # what p tracks is a superset of the real hand, or p never saw that hand
                assert not know or Counter(s.hands[q]) <= know
                missing += know - Counter(s.hands[q])
            assert env._own_disc[p] <= pile
            assert missing <= down + raised          # every copy p can't place lies face down
            o = env.observe(p)
            assert _obs_names(o, "gone") == _names(env._gone[p].elements())
            assert _obs_names(o, "own_discards") == _names(env._own_disc[p].elements())
            assert _obs_names(o, "hand") == _names(s.hands[p])
            if n > 3:
                far = o[env.obs_layout["track_far"]]
                assert far.sum() == sum(sum(env._know[p][(p + i) % n].values()) for i in range(2, n - 1))
                assert o[env.obs_layout["far_built"]].sum() == sum(len(s.cities[(p + i) % n]) for i in range(2, n - 1))
    # by the end something was deduced to have gone face down
    assert any(env._gone[p] for p in range(n))


# --------------------------------------------------------------------------- #
# Scripted opponents and logs
# --------------------------------------------------------------------------- #
def test_scripted_bots_play_full_games():
    env = SevenWondersEnv()
    names = env.scripted_names
    assert set(names) >= {"random", "greedy", "science", "military", "mixed"}
    pols = [env.scripted(n) for n in ("greedy", "military", "random")]
    rngs = [random.Random(i) for i in range(3)]
    env.reset(5)
    while not env.done:
        acts = {p: pols[p](env, p, rngs[p]) for p in env.to_act()}
        for p, a in acts.items():
            assert env.legal_mask(p)[a]
        env.step(acts)
    with pytest.raises(ValueError):
        env.scripted("nope")


def test_export_log_replays_and_opens_in_viewer():
    env = SevenWondersEnv(**POWERS_SETUP)
    hist = _random_play(env, 2)
    p0_decisions = [i for i, a in enumerate(hist) if 0 in a]
    anns = {i: {0: {"probs": {a: 1.0 for a in [hist[i][0]]}, "value": 0.25}} for i in p0_decisions[:5]}
    d = env.export_log(annotations=anns, players=["policy", "random", "greedy"])
    d = json.loads(json.dumps(d))           # JSON round trip
    assert d["version"] == 2 and d["game"] == "seven_wonders" and d["bots"] == ["policy", "random", "greedy"]
    assert PLUGIN.matches(d)
    log = GameLog.from_dict(d)
    states = replay(log)                    # checks scores and placing
    assert states[-1] == env.state
    views = PLUGIN.views(log)
    assert len(views) == len(hist) + 1
    ann = PLUGIN.annotations(log)
    assert set(ann) == set(anns)
    assert all(row["moves"][0]["chosen"] for rows in ann.values() for row in rows)
    assert PLUGIN.meta(log)["annotated"]


# --------------------------------------------------------------------------- #
# Toy game
# --------------------------------------------------------------------------- #
def test_toy_protocol():
    env = ToyEnv()
    assert isinstance(env, GameEnv)
    assert env.spec.obs_dim == sum(sl.stop - sl.start for sl in env.obs_layout.values())
    for seed in range(200):
        r = random_rollout(env, seed)
        assert r.decisions == 5 and r.per_seat == [5, 5, 5]
        assert abs(float((r.rewards - margin_rewards(env.scores, 0.01)).sum())) < 1e-6
        assert np.all(np.abs(r.rewards) <= 1.2 + 1e-6)
        assert sum(env.scores) <= 15 and all(not h for h in env.hands)
        assert env.to_act() == [] and not env.legal_mask(0).any()
    # deterministic observations
    a, b = ToyEnv(), ToyEnv()
    hist = _random_play(a, 9)
    b.reset(9)
    for acts in hist:
        for p in range(3):
            o = b.observe(p)
            assert o.shape == (env.spec.obs_dim,) and o.dtype == np.float32
        b.step(acts)
    np.testing.assert_array_equal(a.observe(1), b.observe(1))
    with pytest.raises(ValueError):
        env.reset(0)
        env.step({0: 0, 1: 0})


def test_toy_hides_unrevealed_bids_and_prize_order():
    env = ToyEnv()
    env.reset(4)
    env.step({0: 4, 1: 2, 2: 0})    # 5 wins: only seat 0's bid is revealed
    env.step({0: 0, 1: 3, 2: 3})    # 4/4 tie for top: both revealed, seat 0's 1 stays hidden
    for p in range(3):
        before = env.observe(p).copy()
        saved = ([set(h) for h in env.hands], list(env.prizes))
        for q in range(3):
            if q != p:   # swap an unrevealed spent card with one still in hand
                hidden_spent = set(range(1, 6)) - env.hands[q] - env.revealed[q]
                if hidden_spent and env.hands[q]:
                    x, y = min(hidden_spent), min(env.hands[q])
                    env.hands[q] = (env.hands[q] - {y}) | {x}
        future = env.prizes[env.round + 1:]
        env.prizes[env.round + 1:] = future[::-1]
        np.testing.assert_array_equal(env.observe(p), before)
        env.hands, env.prizes = saved
    o = env.observe(1)
    assert o[OBS_LAYOUT_TOY("left.spent")].tolist() == [0, 0, 0, 1, 0]       # seat 2 revealed a 4
    assert o[OBS_LAYOUT_TOY("right.spent")].tolist() == [0, 0, 0, 0, 1]      # seat 0 revealed a 5


def OBS_LAYOUT_TOY(k):
    return ToyEnv.obs_layout[k]


def test_toy_heuristic_beats_random():
    env = ToyEnv()
    heur, rnd = env.scripted("heuristic"), env.scripted("random")
    total = 0.0
    n = 600
    for g in range(n):
        seat = g % 3
        pols = [heur if q == seat else rnd for q in range(3)]
        rngs = [random.Random(g * 3 + q) for q in range(3)]
        env.reset(g)
        while not env.done:
            env.step({p: pols[p](env, p, rngs[p]) for p in env.to_act()})
        total += env.rewards()[seat]
    assert total / n > 0.25


def test_toy_export_log_is_json():
    env = ToyEnv()
    random_rollout(env, 1)
    d = json.loads(json.dumps(env.export_log({0: {1: {"probs": {2: 0.5, 3: 0.5}, "value": 0.1}}},
                                             players=["a", "b", "c"])))
    assert d["game"] == "toy" and len(d["actions"]) == 5 and d["annotations"]["0"]["1"]["probs"]["2"] == 0.5


# --------------------------------------------------------------------------- #
# Registry + boundary
# --------------------------------------------------------------------------- #
def test_registry_finds_both_games():
    envs = available_envs()
    assert {"seven_wonders", "toy"} <= set(envs)
    assert isinstance(make_env("toy"), ToyEnv)
    e = make_env("seven_wonders", margin_coef=0.05)
    assert isinstance(e, SevenWondersEnv) and e.margin_coef == 0.05
    assert isinstance(e, GameEnv)
    with pytest.raises(ValueError):
        make_env("no_such_game")


# generic RL code must not reach into any game (or the native 7W core) or the UI
FORBIDDEN = ("tabletop_rl.games", "wonders_core", "tabletop_rl.ui")


def _imports(path: Path) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    out = []
    pkg = "tabletop_rl.rl"
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            out += [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                base = pkg.rsplit(".", node.level - 1)[0] if node.level > 1 else pkg
                out.append(f"{base}.{node.module}" if node.module else base)
            else:
                out.append(node.module or "")
    return out


def test_rl_package_imports_no_game_code():
    files = list(RL_DIR.glob("*.py"))
    assert files
    for f in files:
        for mod in _imports(f):
            assert not mod.startswith(FORBIDDEN), f"{f.name} imports {mod}"
        text = f.read_text(encoding="utf-8")
        assert "seven_wonders" not in text and "7 Wonders" not in text, f.name
    code = ("import sys, tabletop_rl.rl, tabletop_rl.rl.env; "
            f"bad = [m for m in sys.modules if m.startswith({FORBIDDEN!r})]; "
            "assert not bad, bad")
    subprocess.run([sys.executable, "-c", code], check=True, cwd=ROOT)
