"""Wingspan as an environment: observations, the batched path, copies for search,
logs, the scripted bots, and the trainer on top.

``rust/wingspan_core/src/hidden_tests.rs`` checks on thousands of positions, of
every kind of question, that nothing hidden is observed and that copies are fair."""

from __future__ import annotations

import json
import random
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

wc = pytest.importorskip(
    "wingspan_core", reason="wingspan_core is not built (see rust/wingspan_core/README.md)")
if not hasattr(wc, "PLAYER_COUNTS"):
    pytest.skip("wingspan_core is older than its environment; rebuild it", allow_module_level=True)

from tabletop_rl.games.wingspan.env import (  # noqa: E402
    ACTIONS, CATEGORIES, OBS_DIM, OBS_FACTS, OBS_LAYOUT, WingspanEnv, env_spec, obs_layout, replay,
)
from tabletop_rl.rl.env import (  # noqa: E402
    GameEnv, available_envs, make_env, margin_rewards, placement_rewards, random_rollout,
)
from tabletop_rl.rl.vecenv import VecGameEnv, make_vec_env  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
GAME = "wingspan"
BIRD = ACTIONS.index("bird:" + json.loads(
    (ROOT / "tabletop_rl/games/wingspan/data/birds.json").read_text(encoding="utf-8"))[0]["id"])


def pick(mask, rng) -> int:
    return int(rng.choice(np.flatnonzero(mask)))


def positions(games, seed=0, **kw):
    """(env, rng) before every step of some random games."""
    rng = np.random.default_rng(seed)
    env = WingspanEnv(**kw)
    for g in range(games):
        env.reset(1000 * seed + g)
        while not env.done:
            yield env, rng
            env.step({p: pick(env.legal_mask(p), rng) for p in env.to_act()})


# --------------------------------------------------------------------------- #
# The single environment
# --------------------------------------------------------------------------- #
def test_registry_and_shapes():
    assert GAME in available_envs()
    env = make_env(GAME)
    assert isinstance(env, GameEnv) and isinstance(make_vec_env(GAME, 2), VecGameEnv)
    assert env.spec == make_vec_env(GAME, 2).spec
    assert (env.spec.obs_dim, env.spec.action_dim, env.spec.n_players) == (OBS_DIM, 249, 2)
    at = 0
    for s in OBS_LAYOUT.values():          # the parts follow one another without gaps
        assert s.start == at < s.stop
        at = s.stop
    assert at == OBS_DIM
    assert env.player_counts == (2, 3, 4, 5)
    for n in (3, 4, 5):
        env = make_env(GAME, n_players=n)
        assert env.spec == make_vec_env(GAME, 2, n_players=n).spec
        assert (env.spec.action_dim, env.spec.n_players) == (247 + n, n)
        # two players' numbers come first, unchanged
        parts = list(env.obs_layout.items())
        assert parts[:len(OBS_LAYOUT)] == list(OBS_LAYOUT.items()) and parts[-1][1].stop == env.spec.obs_dim
        r = random_rollout(env, 3)
        assert env.done and r.decisions > 30 * n
    env = make_env(GAME)
    for bad in ("yes", None, 2):
        with pytest.raises(ValueError):
            make_env(GAME, strong_birds=bad)
    for bad in (1, 6):
        with pytest.raises(ValueError):
            make_env(GAME, n_players=bad)
        with pytest.raises(ValueError):
            make_vec_env(GAME, 2, n_players=bad)
    r = random_rollout(env, 3)
    assert env.done and env.to_act() == [] and r.decisions > 60


def test_observation_says_what_the_state_says():
    ids = [a[5:] for a in ACTIONS[BIRD:]]
    names = lambda o, part, x=1.0: {ids[i] for i in np.flatnonzero(o[OBS_LAYOUT[part]] == x)}   # noqa: E731
    part = lambda o, k: o[OBS_LAYOUT[k]]                                                         # noqa: E731
    turns = 0
    for env, _ in positions(12, seed=1):
        s = json.loads(env.game.state())
        for p in (0, 1):
            o, me, opp = env.observe(p), s["players"][p], s["players"][1 - p]
            assert o.dtype == np.float32 and o.shape == (OBS_DIM,)
            np.testing.assert_allclose(part(o, "my_food") * 5, [me["food"][f] for f in wc.FOODS], atol=1e-5)
            assert names(o, "hand") == set(me["hand"])
            tray = {b for b in s["tray"] if b}
            assert names(o, "open", 0.5) == tray
            for k, who in (("my", me), ("opp", opp)):
                birds = [b for row in who["board"].values() for b in row]
                assert names(o, f"{k}_birds") == {b["bird"] for b in birds}
                mat = part(o, f"{k}_mat").reshape(3, 5, -1)
                eggs = np.zeros((3, 5))
                for h, row in enumerate(who["board"].values()):
                    eggs[h, :len(row)] = [b["eggs"] for b in row]
                np.testing.assert_allclose(mat[:, :, OBS_FACTS["place"].index("eggs")] * 6, eggs, atol=1e-5)
            assert names(o, "opp_known") == set(opp["shown"])
            assert names(o, "gone") == {
                *s["discard"], *me["tucked_seen"], *opp["tucked_seen"], *me["tucked_hand"]}
            score = env.score_breakdown()[p]
            np.testing.assert_allclose(part(o, "my_score")[:6] * 30, [score[c] for c in CATEGORIES], atol=1e-4)
            assert part(o, "opp_score")[1] == 0      # their bonus cards are secret
            assert bool(part(o, "strong_birds")[0]) == s["strong_birds"]
            d = env.game.current(p)
            asked = part(o, "decision")
            assert asked.sum() == (d is not None)
            if d:
                assert wc.DECISIONS[int(asked.argmax())] == d["kind"]
                if d["kind"] == "turn":
                    turns += 1
                    legal = {ids[i] for i in np.flatnonzero(env.legal_mask(p)[BIRD:])}
                    assert legal == names(o, "playable") & set(me["hand"])
            elif not env.done:
                assert not env.legal_mask(p).any()
    assert turns == 12 * 52


def test_more_players_are_seen_clockwise():
    n = 5
    layout = obs_layout(n)
    ids = [a[5:] for a in ACTIONS[BIRD:249]]
    for env, _ in positions(3, seed=2, n_players=n):
        s = json.loads(env.game.state())
        if any(p["setup"] != 3 for p in s["players"]):
            continue
        scores = env.score_breakdown()
        for p in range(n):
            o = env.observe(p)
            part = lambda k: o[layout[k]]                                                         # noqa: E731
            left = [(p + k) % n for k in range(1, n)]
            for prefix, q in zip(("opp", "opp2", "opp3", "opp4"), left):
                np.testing.assert_allclose(part(f"{prefix}_food") * 5, [s["players"][q]["food"][f] for f in wc.FOODS], atol=1e-5)
                want = [scores[q][c] if c != "bonus_cards" else 0 for c in CATEGORIES]
                np.testing.assert_allclose(part(f"{prefix}_score")[:6] * 30, want, atol=1e-4)
            birds = {b["bird"] for q in left[1:] for row in s["players"][q]["board"].values() for b in row}
            assert {ids[i] for i in np.flatnonzero(part("further_birds"))} == birds
            if not env.done:
                assert part("turn_of").tolist() == [float((p + k) % n == s["active"]) for k in range(n)]


@pytest.mark.parametrize("players", [2, 3, 4, 5])
def test_rewards_are_the_shared_helpers(players):
    env = make_env(GAME, n_players=players)
    for seed in range(40 if players == 2 else 15):
        random_rollout(env, seed)
        food = [sum(p["food"].values()) for p in json.loads(env.game.state())["players"]]
        total = [d["total"] for d in env.score_breakdown()]
        want = placement_rewards(list(zip(total, food))) + margin_rewards(total, 0.005, 40)
        np.testing.assert_allclose(env.rewards(), want, atol=1e-6)


def test_the_seed_picks_the_deck():
    mix = [wc.Game(s, "mix").strong_birds for s in range(2000)]
    assert 0.45 < np.mean(mix) < 0.55
    for s in range(50):
        for option in (True, False):
            env = WingspanEnv(strong_birds=option)
            env.reset(s)
            assert env.game.strong_birds is option
        assert wc.Game(s, "mix").state() == wc.Game(s, mix[s]).state()
    v = wc.VecEnv(50, seed=0)
    assert [v.strong_birds(i) for i in range(50)] == mix[:50]


def test_a_missing_module_leaves_only_wingspan_out():
    code = ("import sys; sys.modules['wingspan_core'] = None\n"
            "from tabletop_rl.rl.env import available_envs, make_env\n"
            "from tabletop_rl.rl.vecenv import resolve_vec\n"
            "import tabletop_rl.games.wingspan\n"
            "e = available_envs()\n"
            "assert 'wingspan' not in e and {'toy', 'seven_wonders'} <= set(e)\n"
            "assert resolve_vec('wingspan', 'auto') is False\n"
            "try:\n    make_env('wingspan')\nexcept ValueError:\n    print('left out')\n")
    r = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, timeout=60)
    assert r.returncode == 0 and r.stdout.strip() == "left out", r.stderr
    assert not r.stderr
    old = code.replace("= None", "= type(sys)('wingspan_core')")
    r = subprocess.run([sys.executable, "-c", old], cwd=ROOT, capture_output=True, text=True, timeout=60)
    assert r.returncode == 0 and r.stderr.startswith("warning: Wingspan is left out"), r.stderr


# --------------------------------------------------------------------------- #
# The batched environment
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("option, players", [("mix", 2), (True, 2), (False, 2), ("mix", 3), ("mix", 4), ("mix", 5)])
def test_vec_env_equals_single(option, players):
    n, rng = 12, np.random.default_rng(4)
    v = make_vec_env(GAME, n, seed=70, strong_birds=option, n_players=players)
    envs = [WingspanEnv(strong_birds=option, n_players=players) for _ in range(n)]
    for i, e in enumerate(envs):
        e.reset(70 + i)
    obs, mask = np.empty((players * n, v.spec.obs_dim), np.float32), np.empty((players * n, v.spec.action_dim), bool)
    over = set()
    while len(over) < n:
        ids, seats = v.to_act()
        assert [(i, p) for i, e in enumerate(envs) for p in e.to_act()] == list(zip(ids.tolist(), seats.tolist()))
        obs.fill(9)
        v.observe_into(obs[:len(ids)], ids, seats)
        v.masks_into(mask[:len(ids)], ids, seats)
        acts = {}
        for k, (i, p) in enumerate(zip(ids.tolist(), seats.tolist())):
            np.testing.assert_array_equal(obs[k], envs[i].observe(p))
            np.testing.assert_array_equal(mask[k], envs[i].legal_mask(p))
            acts.setdefault(i, {})[p] = pick(mask[k], rng)
        for i, a in acts.items():
            envs[i].step(a)
        fin = v.step(ids, seats, np.array([acts[i][p] for i, p in zip(ids.tolist(), seats.tolist())]))
        assert fin.tolist() == [i for i in acts if envs[i].done]
        over.update(fin.tolist())
    assert v.done().all() and len(v.to_act()[0]) == 0
    for i, e in enumerate(envs):
        np.testing.assert_array_equal(v.rewards(i), e.rewards())
        assert v.score_breakdown(i) == e.score_breakdown()
        assert v.export_log(i) == e.export_log() and len(e.export_log()["players"]) == players
    v.reset(3, 73)
    assert v._v.game(3).state() == wc.Game(73, option, players).state()


def test_setup_steps_once_both_seats_have_answered():
    v = wc.VecEnv(2, seed=5)
    assert v.to_act()[1].tolist() == [0, 1, 0, 1]
    a = v.bot_act([0, 0], [0, 1], "random", 1).tolist()
    before = v.game(0).state()
    v.step([0], [1], [a[1]])
    assert v.game(0).state() == before and v.to_act()[1].tolist() == [0, 0, 1]
    v.step([0], [0], [a[0]])
    assert v.game(0).state() != before and v.action_history(0) == [{0: a[0], 1: a[1]}]


def test_bad_calls_change_nothing():
    v = wc.VecEnv(2, seed=5)
    before = [v.game(i).state() for i in (0, 1)]
    a = v.bot_act([0, 0], [0, 1], "random", 1).tolist()
    for ids, seats, acts, error in [
        ([0, 0], [0, 1], [a[0], 0], ValueError),        # "gain food" during setup, by one of the two
        ([0], [0], [249], ValueError), ([0], [0], [-1], ValueError), ([0], [0], [], ValueError),
        ([2], [0], [a[0]], IndexError), ([0], [2], [a[0]], IndexError),
    ]:
        with pytest.raises(error):
            v.step(ids, seats, acts)
        assert [v.game(i).state() for i in (0, 1)] == before
        assert v.to_act()[1].tolist() == [0, 1, 0, 1]
    with pytest.raises(ValueError):
        v.bot_act([0], [0], "clever", 1)
    with pytest.raises(ValueError):
        v.observe_into(np.zeros((1, 7), np.float32), [0], [0])


def test_privileged_shows_the_other_hand():
    v = make_vec_env(GAME, 6, seed=8)
    ids, seats = v.to_act()
    p = v.privileged(ids, seats)
    assert p.shape == (12, v.priv_dim) and p[:, :180].sum(1).tolist() == [5] * 12
    assert p[:, 180:].sum(1).tolist() == [2] * 12
    offered = np.empty((12, OBS_DIM), np.float32)
    v.observe_into(offered, ids, 1 - seats)
    np.testing.assert_array_equal(p[:, :180], offered[:, OBS_LAYOUT["open"]] == 1)
    assert v.outcome(0).shape == (2, 7) and v.outcome_dim == 14
    # with more players all the others' cards together
    v = make_vec_env(GAME, 2, seed=8, n_players=4)
    p = v.privileged(*v.to_act())
    assert p[:, :180].sum(1).tolist() == [15] * 8 and p[:, 180:].sum(1).tolist() == [6] * 8 and v.outcome_dim == 28


# --------------------------------------------------------------------------- #
# Copies for thinking ahead
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("players", [2, 4])
def test_forks_look_the_same_and_play_to_the_end(players):
    v, f = wc.VecEnv(6, seed=30, n_players=players), wc.VecEnv(8, seed=0, n_players=players)
    with pytest.raises(ValueError):
        wc.VecEnv(8, n_players=3).fork(v, 0, 0, [0], [0])
    ids, checked, differ = np.arange(8), 0, 0
    for t in range(400):
        e, s = v.to_act()
        if not len(e):
            break
        if t % 7 == 0 or t < 8:
            for env, seat in zip(e.tolist(), s.tolist()):
                before = v.game(env).state()
                f.fork(v, env, seat, ids, 100 * t + ids // 2)
                here, legal = v.observe(env, seat), v.legal_mask(env, seat)
                for i in range(8):
                    np.testing.assert_array_equal(f.observe(i, seat), here)
                    np.testing.assert_array_equal(f.legal_mask(i, seat), legal)
                    checked += 1
                assert f.game(0).state() == f.game(1).state()          # equal seeds, equal deals
                differ += f.game(0).state() != f.game(2).state()
                # like the search: a move for the seat, then everyone plays on
                first = np.resize(np.flatnonzero(legal), 8)
                k = 0
                while True:
                    fe, fs = f.to_act()
                    if not len(fe):
                        break
                    a = f.bot_act(fe, fs, "random", k)
                    if k == 0:
                        a[fs == seat] = first[fe[fs == seat]]
                    f.step(fe, fs, a)
                    k += 1
                assert f.done().all()
                assert all(abs(f.rewards(i)).max() <= 1.2 for i in range(8))
                assert v.game(env).state() == before
        v.step(e, s, v.bot_act(e, s, "random", t))
    assert checked > 1000 and differ > checked // 16


def test_a_fork_keeps_the_public_state():
    keep = ("board", "food", "tucked_seen", "shown", "goal_points", "turns_left")
    for env, rng in positions(4, seed=6):
        s = json.loads(env.game.state())
        for p in env.to_act():
            t = json.loads(env.game.redeal(p, int(rng.integers(2 ** 60))).state())
            # nobody has seen the cards tucked from the deck, their owner included
            own = [{k: v for k, v in x["players"][p].items() if k != "tucked_deck"} for x in (s, t)]
            assert own[0] == own[1]
            assert all(t[k] == s[k] for k in ("tray", "discard", "dice", "goals", "round", "active", "out"))
            cards = lambda x: sorted(x["deck"] + sum((q["hand"] + q["dealt"] + q["tucked_hand"]       # noqa: E731
                                                      + q["tucked_deck"] for q in x["players"]), []) + x["draft"])
            assert cards(s) == cards(t)
            mine, theirs = s["players"][1 - p], t["players"][1 - p]
            if all(q["setup"] == 3 for q in s["players"]):
                assert all(mine[k] == theirs[k] for k in keep) and len(mine["hand"]) == len(theirs["hand"])


# --------------------------------------------------------------------------- #
# Logs and bots
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("players", [2, 3, 5])
def test_logs_replay(players):
    for seed in range(6 if players == 2 else 2):
        env = make_env(GAME, n_players=players)
        env.reset(seed)
        bots, rng, states = [env.scripted(b) for b in ("greedy", "eggs", "random", "random", "eggs")], random.Random(seed), []
        while not env.done:
            states.append(env.game.state())
            env.step({p: bots[p](env, p, rng) for p in env.to_act()})
        log = json.loads(json.dumps(env.export_log({2: {0: {"probs": {5: 1.0}, "value": 0.1}}}, players=list("gerre")[:players])))
        again = replay(log)
        assert again.game.state() == env.game.state() and again.done
        assert log["final"]["scores"] == again.score_breakdown() and log["annotations"]["2"]["0"]["probs"] == {"5": 1.0}
        k = len(states) // 2
        assert replay(log, k).game.state() == states[k]
    with pytest.raises(ValueError):
        replay({**log, "version": 99})


def test_greedy_is_a_yardstick():
    seeds = list(range(150))
    for bot in ("greedy", "eggs"):
        for seat in (0, 1):
            pair = [bot, "random"] if seat == 0 else ["random", bot]
            points, wins, asked = wc.play_bot_games(pair, seeds)
            assert wins[:, seat].mean() > 0.95, bot
            assert points[:, seat, 6].mean() > 65 and (points[:, :, :6].sum(2) == points[:, :, 6]).all()
            assert (asked > 60).all()


# --------------------------------------------------------------------------- #
# The trainer
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("extra", [{}, {"critic": True, "critic_width": 16, "critic_blocks": 1}, {"vec_env": "off"}])
def test_the_trainer_runs(tmp_path, extra):
    pytest.importorskip("torch")
    from tabletop_rl.rl.train import TrainConfig, Trainer
    games = 4 if extra.get("vec_env") == "off" else 12
    cfg = TrainConfig(game=GAME, workers=0, envs_per_worker=6, games_per_iter=games, hidden=[16], epochs=1,
                      minibatch=512, device="cpu", p_self=0.5, p_frozen=0.25, p_scripted=0.25, pool_every=1,
                      eval_every=2, eval_games=4, **extra)
    t = Trainer(cfg, tmp_path / "run")
    assert t.vec is (extra.get("vec_env") != "off")
    m = t.run(iters=3, log=None)
    assert len(m) == 3 and "eval_vs_greedy_first" in m[1] and "eval_vs_eggs_first" in m[1]
    assert all(np.isfinite(x["loss"] if "loss" in x else 0) for x in m)


@pytest.mark.parametrize("n", [3, 4, 5])
def test_a_two_player_network_plays_the_same_at_a_bigger_table(n):
    """Converted, it ignores what a bigger table adds until it is trained."""
    from tabletop_rl.games.wingspan.convert import convert, state_dict
    from tabletop_rl.rl.agents import params_to_arrays, state_dict_to_params
    rng = np.random.default_rng(1)
    two, spec = env_spec(2), env_spec(n)
    w = lambda *s: rng.normal(size=s).astype(np.float32)              # noqa: E731
    net = {"trunk": [(w(two.obs_dim, 8), w(8))], "blocks": [((w(8), w(8)), (w(8, 8), w(8)), (w(8, 8), w(8)))],
           "norm": (w(8), w(8)), "pi": (w(8, two.action_dim), w(two.action_dim)), "v": (w(8, 1), w(1))}
    new = convert(net, n)
    x = w(spec.obs_dim)
    assert np.allclose(x @ new["trunk"][0][0], x[:two.obs_dim] @ net["trunk"][0][0], atol=1e-4)
    assert new["pi"][0].shape == (8, spec.action_dim) and (new["pi"][0][:, :two.action_dim] == net["pi"][0]).all()
    first = ACTIONS.index("opponent_first")
    assert all((new["pi"][0][:, a] == net["pi"][0][:, first]).all() for a in range(two.action_dim, spec.action_dim))
    if n > 3:       # from three players: a part keeps its weights wherever it moves to
        three = {**net, "trunk": [(w(env_spec(3).obs_dim, 8), w(8))]}
        moved, at, was = convert(three, n)["trunk"][0][0], obs_layout(n), obs_layout(3)
        for part in ("turn_of", "lead", "opp2_stats", "further_known"):
            size = was[part].stop - was[part].start
            assert np.array_equal(moved[at[part].start:at[part].start + size], three["trunk"][0][0][was[part]]), part
    a, b = params_to_arrays(state_dict_to_params(state_dict(new))), params_to_arrays(new)
    assert a.keys() == b.keys() and all(np.array_equal(a[k], b[k]) for k in a)
