"""Rust ``VecEnv`` against the Python ``SevenWondersEnv``: observations (bit
for bit as float32), legal masks, card tracking, rewards, the hidden
information rule, and the ``VecEnv`` stepping contract.

Each trajectory starts from the same deal in both (a Python deal loaded into
Rust with ``set_state``, or a Rust deal loaded into Python), then both receive
the same actions. At every decision every seat's observation and mask must be
identical. A third of the games are for four to seven players. The default run plays 500 trajectories; ``WONDERS_RUST_FULL=1``
plays 2,000.
"""

from __future__ import annotations

import os
import random

import numpy as np
import pytest

wc = pytest.importorskip(
    "wonders_core",
    reason="wonders_core is not built: run `.venv/Scripts/maturin develop --release "
           "-m rust/wonders_core/Cargo.toml` (see rust/wonders_core/README.md)")

from tabletop_rl.games.seven_wonders.engine.cards import load_wonders  # noqa: E402
from tabletop_rl.games.seven_wonders.engine.game import ACTION_SIZE, index_action, step as engine_step  # noqa: E402
from tabletop_rl.games.seven_wonders.engine.state import State  # noqa: E402
from tabletop_rl.games.seven_wonders.env import OBS_DIM, OBS_LAYOUT, SevenWondersEnv, obs_layout  # noqa: E402
from tabletop_rl.games.seven_wonders.sim import choose_wonders  # noqa: E402

FULL = os.environ.get("WONDERS_RUST_FULL") == "1"
N_TRAJ = 2000 if FULL else 500
WONDER_IDS = [w.id for w in load_wonders()]
POWER_SIDES = [("babylon", "night"), ("halikarnassos", "day"), ("halikarnassos", "night"),
               ("olympia", "day"), ("olympia", "night")]
REWARD_KW = [dict(), dict(margin_coef=0.05, margin_clip=5.0), dict(margin_coef=0.0)]


def setup_for(i: int):
    """(wonders, sides, rust_deal, env kwargs) of trajectory ``i``: half force
    one or two power wonders, a sixth are dealt by Rust, a third seat four to seven."""
    rng = random.Random(f"obs-setup:{i}")
    n = 4 + i // 3 % 4 if i % 3 == 2 else 3
    if i % 2 == 1:
        forced = rng.sample(POWER_SIDES, rng.randint(1, 2))
        if len({w for w, _ in forced}) < len(forced):
            forced = forced[:1]
        others = [w for w in WONDER_IDS if w not in {f[0] for f in forced}]
        rest = rng.sample(others, n - len(forced))
        seats = forced + [(w, rng.choice(("day", "night"))) for w in rest]
        rng.shuffle(seats)
        w, s = [w for w, _ in seats], [s for _, s in seats]
    else:
        w, s = choose_wonders(i, n)
    return w, s, i % 12 in (5, 6), {"n_players": n, **REWARD_KW[i // 3 % len(REWARD_KW)]}


def choose(rng: random.Random, env: SevenWondersEnv, p: int, build_heavy: bool) -> int:
    """Random legal action index; build-heavy favours wonder stages and builds."""
    legal = [int(i) for i in np.flatnonzero(env.legal_mask(p))]
    kind = env.state.pending.kind
    if build_heavy and kind in ("pick", "seventh"):
        n = len(wc.CARD_NAMES)
        r = rng.random()
        wonder = [i for i in legal if 2 * n <= i < 3 * n]
        builds = [i for i in legal if i < 2 * n]
        if wonder and r < 0.3:
            return rng.choice(wonder)
        if builds and r < 0.9:
            return rng.choice(builds)
    return rng.choice(legal)


def start_pair(i: int):
    w, s, rust_deal, kw = setup_for(i)
    env = SevenWondersEnv(wonders=w, sides=s, **kw)
    venv = wc.VecEnv(1, seed=i, wonders=w, sides=s, **kw)
    env.reset(i)
    if rust_deal:
        env.state = State.from_dict(venv.game(0).to_state_dict())
    else:
        venv.set_state(0, env.state.to_dict())
    return env, venv


def compare_all(env, venv, where: str, stats: dict) -> None:
    s = env.state
    e, seats = venv.to_act()
    assert list(seats) == env.to_act() and all(e == 0), where
    for p in range(s.n_players):
        po = env.observe(p)
        ro = venv.observe(0, p)
        if not np.array_equal(po, ro):
            bad = [k for k, sl in env.obs_layout.items() if "." in k or "far" in k or k in (
                "hand", "track_left", "track_right", "gone", "own_discards", "discard_options",
                "held_kind", "held_card", "pay_options", "age", "turn", "decision", "progress",
                "discard_count") if not np.array_equal(po[sl], ro[sl])]
            raise AssertionError(f"{where} seat {p}: observation differs in {bad}")
        assert po.dtype == ro.dtype == np.float32
        assert np.array_equal(env.legal_mask(p), venv.legal_mask(0, p)), f"{where} seat {p}: mask"
        stats["obs"] += 1
    stats[s.pending.kind] = stats.get(s.pending.kind, 0) + 1


def test_observations_rewards_and_masks_match_python():
    stats = {"obs": 0}
    mbuf = np.zeros((7, ACTION_SIZE), bool)
    for i in range(N_TRAJ):
        env, venv = start_pair(i)
        buf = np.zeros((7, env.spec.obs_dim), np.float32)
        rng = random.Random(i * 31 + 7)
        build_heavy = i % 4 != 3
        k = 0
        while not env.done:
            compare_all(env, venv, f"traj {i} decision {k}", stats)
            seats = env.to_act()
            if k % 5 == 0:   # the batched path writes the same rows
                ids = np.zeros(len(seats), np.int64)
                venv.observe_into(buf, ids, np.asarray(seats, np.int64))
                venv.masks_into(mbuf, ids, np.asarray(seats, np.int64))
                for j, p in enumerate(seats):
                    assert np.array_equal(buf[j], env.observe(p))
                    assert np.array_equal(mbuf[j], env.legal_mask(p))
            acts = {p: choose(rng, env, p, build_heavy) for p in seats}
            env.step(acts)
            finished = venv.step(np.zeros(len(seats), np.int64), np.asarray(seats, np.int64),
                                 np.asarray([acts[p] for p in seats], np.int64))
            assert list(finished) == ([0] if env.done else [])
            k += 1
        compare_all(env, venv, f"traj {i} end", stats)
        assert venv.done()[0]
        pr, rr = env.rewards(), venv.rewards(0)
        assert rr.dtype == np.float32 and np.array_equal(pr, rr), (i, pr, rr)
        assert venv.scores(0) == env.score_breakdown()
        assert wc.obs_layout(env.n_players) == [(k, sl.start, sl.stop) for k, sl in obs_layout(env.n_players).items()]
        stats["games"] = stats.get("games", 0) + 1
    print(f"\nobs parity: {stats}")
    for kind in ("pick", "pay", "discard_build", "seventh"):
        assert stats.get(kind, 0) > 0


def test_tracking_parts_are_exercised():
    """Sanity: the parity run above covers non-empty tracking features."""
    env, venv = start_pair(1)
    rng = random.Random(0)
    seen = {k: False for k in ("track_left", "track_right", "gone", "own_discards")}
    while not env.done:
        for p in env.to_act():
            o = venv.observe(0, p)
            for k in seen:
                seen[k] |= bool(o[OBS_LAYOUT[k]].any())
        seats = env.to_act()
        acts = {p: choose(rng, env, p, False) for p in seats}
        env.step(acts)
        venv.step([0] * len(seats), seats, [acts[p] for p in seats])
    assert all(seen.values()), seen


# --------------------------------------------------------------------------- #
# Hidden information
# --------------------------------------------------------------------------- #
def _perturb_hidden(s: State, p: int, rng: random.Random) -> State:
    """As tests/test_env.py: shuffle every card p cannot see among those places
    and change the other players' held picks."""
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
def test_rust_observation_ignores_hidden_information(stop):
    conds = {
        "age1turn3": lambda g: g.age == 1 and g.turn == 3,
        "pay": lambda g: g.pending()[0] == "pay" and len(g.pending()[1]) < 3,
        "age2turn4": lambda g: g.age == 2 and g.turn == 4,
        "age3turn5": lambda g: g.age == 3 and g.turn == 5,
    }
    for seed in range(60):
        venv = wc.VecEnv(1, seed=seed)
        rng = np.random.default_rng(seed)
        while not venv.done()[0] and not conds[stop](venv.game(0)):
            e, seats = venv.to_act()
            acts = [int(rng.choice(np.flatnonzero(venv.legal_mask(0, p)))) for p in seats]
            venv.step(e, seats, acts)
        if not venv.done()[0]:
            break
    assert not venv.done()[0]
    s = State.from_dict(venv.game(0).to_state_dict())
    prng = random.Random(1)
    for p in range(3):
        before = venv.observe(0, p)
        for _ in range(3):
            s2 = _perturb_hidden(s, p, prng)
            assert s2.hands != s.hands or s2.decks != s.decks
            venv.set_state(0, s2.to_dict(), keep_tracking=True)
            np.testing.assert_array_equal(venv.observe(0, p), before)
        venv.set_state(0, s.to_dict(), keep_tracking=True)
        np.testing.assert_array_equal(venv.observe(0, p), before)


# --------------------------------------------------------------------------- #
# VecEnv contract
# --------------------------------------------------------------------------- #
def test_vecenv_staging_reset_and_history_replay():
    n = 5
    venv = wc.VecEnv(n, seed=100)
    assert (venv.n_envs, venv.obs_dim, venv.action_dim) == (n, OBS_DIM, ACTION_SIZE)
    starts = [venv.game(e).to_state_dict() for e in range(n)]
    assert [venv.seed(e) for e in range(n)] == list(range(100, 100 + n))
    rng = np.random.default_rng(0)
    finished: list[int] = []
    while not venv.done().all():
        e, s = venv.to_act()
        acts = np.array([rng.choice(np.flatnonzero(venv.legal_mask(a, b))) for a, b in zip(e, s)])
        # stage one seat first: its env must not step, and it leaves to_act
        before = venv.game(int(e[0])).decisions
        finished += venv.step(e[:1], s[:1], acts[:1]).tolist()
        if (e == e[0]).sum() > 1:
            e2, s2 = venv.to_act()
            assert (int(e[0]), int(s[0])) not in set(zip(e2.tolist(), s2.tolist()))
            assert venv.game(int(e[0])).decisions == before
        finished += venv.step(e[1:], s[1:], acts[1:]).tolist()
    assert sorted(finished) == list(range(n))
    e, s = venv.to_act()
    assert len(e) == 0
    for env_id in range(n):
        # the history replays through the Python engine to the same final state
        st = State.from_dict(starts[env_id])
        for joint in venv.action_history(env_id):
            st = engine_step(st, {p: index_action(a, st, p) for p, a in joint.items()})
        assert st.to_dict() == venv.game(env_id).to_state_dict()
        deal = venv.initial_deal(env_id)
        assert deal["hands"][0] == starts[env_id]["hands"]
        r = venv.rewards(env_id)
        assert r.shape == (3,) and r.dtype == np.float32
    venv.reset(2, 7)
    assert not venv.done()[2] and venv.seed(2) == 7 and venv.action_history(2) == []
    assert venv.game(2).to_state_dict() == wc.VecEnv(1, seed=7).game(0).to_state_dict()


def test_vecenv_rejects_bad_input():
    venv = wc.VecEnv(2, seed=0)
    ok = [int(np.flatnonzero(venv.legal_mask(0, p))[0]) for p in range(3)]
    with pytest.raises(ValueError):
        venv.step([0, 0, 0], [0, 1, 2], [ACTION_SIZE - 1] + ok[1:])   # a pay action in a pick
    assert len(venv.to_act()[0]) == 6                    # nothing stayed staged
    with pytest.raises(IndexError):
        venv.observe(5, 0)
    with pytest.raises(ValueError):
        venv.observe_into(np.zeros((1, OBS_DIM), np.float32), [0, 1], [0, 0])
    with pytest.raises(ValueError):
        wc.VecEnv(1, n_players=8)
    with pytest.raises(ValueError):
        venv.fork(wc.VecEnv(1, n_players=4), 0, 0, [0], [0])
    assert venv.game(0).decisions == 0
