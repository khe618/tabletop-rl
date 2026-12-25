"""The Rust Splendor (``splendor_core``) against the Python one: the same seed and
actions must give the same games, observations, masks, rewards and logs, and the
scripted bots must choose the same moves.

``SPLENDOR_RUST_FULL=1`` plays 20 times as many games.
"""

from __future__ import annotations

import os
import random

import numpy as np
import pytest

pytest.importorskip("splendor_core", reason="splendor_core is not built (see rust/splendor_core/README.md)")

from tabletop_rl.games.splendor import engine as g  # noqa: E402
from tabletop_rl.games.splendor.bots import BOTS  # noqa: E402
from tabletop_rl.rl.env import make_env  # noqa: E402
from tabletop_rl.rl.vecenv import VecGameEnv, make_vec_env, resolve_vec  # noqa: E402

GAME = "splendor"
SCALE = 20 if os.environ.get("SPLENDOR_RUST_FULL") == "1" else 1


def ids(*xs):
    return np.array(xs, dtype=np.int64)


def views(v, e):
    """Observation and mask of every seat."""
    n = v.spec.n_players
    obs, mask = np.full((n, v.spec.obs_dim), np.nan, np.float32), np.ones((n, v.spec.action_dim), bool)
    v.observe_into(obs, np.full(n, e), np.arange(n))
    v.masks_into(mask, np.full(n, e), np.arange(n))
    return obs, mask


def compare(env, v, seed, choose):
    """Play one game in both, comparing everything before every step. Returns its phases."""
    env.reset(seed)
    v.reset(0, seed)
    seen, n = set(), env.spec.n_players
    names = list("abcd"[:n])
    while not env.done:
        p, = env.to_act()
        assert [x.tolist() for x in v.to_act()] == [[0], [p]]
        obs, mask = views(v, 0)
        for q in range(n):
            np.testing.assert_array_equal(obs[q], env.observe(q))
            np.testing.assert_array_equal(mask[q], env.legal_mask(q))
        for name in ("planner", "shopper"):
            assert v.scripted_act(name, ids(0), ids(p), 1).tolist() == [BOTS[name](env.state, p, random)], (seed, name)
        a = choose(env.state, p)
        seen.add(env.state.phase)
        env.step({p: a})
        assert v.step(ids(0), ids(p), ids(a)).tolist() == [0] * env.done
    np.testing.assert_array_equal(views(v, 0)[0], [env.observe(q) for q in range(n)])
    assert v.done().tolist() == [True] and v.to_act()[0].size == 0
    np.testing.assert_array_equal(v.rewards(0), env.rewards())
    assert v.score_breakdown(0) == env.score_breakdown()
    assert v.export_log(0, players=names) == env.export_log(players=names)
    return seen


# who plays: at random; the bots; the bots with random moves among theirs, which
# brings up reserving, paying with gold by choice and giving gems back
@pytest.mark.parametrize("n", (2, 3, 4))
@pytest.mark.parametrize("bots, noise, games", [
    (("random",) * 4, 0, 8), (("planner", "shopper") * 2, 0, 12), (("planner",) * 4, .3, 12), (("shopper", "planner") * 2, .1, 12)])
def test_same_games(bots, noise, games, n):
    kw = {"n_players": n} | ({"margin_coef": .05, "margin_clip": 4.0} if noise else {})
    env, v, rng = make_env(GAME, **kw), make_vec_env(GAME, 1, **kw), random.Random(str(bots))
    seen = set()
    for i in range(games * SCALE):
        seed = i if i % 2 else rng.getrandbits(rng.choice((31, 32, 33, 63, 64)))
        seen |= compare(env, v, seed, lambda s, p: BOTS["random" if rng.random() < noise else bots[p]](s, p, rng))
    assert noise < .3 or {g.TURN, g.RETURN, g.PAY} <= seen


def test_rare_cases():
    env, v = make_env(GAME), make_vec_env(GAME, 1)
    planner = lambda s, p: BOTS["planner"](s, p, random)      # noqa: E731
    assert g.NOBLE in compare(env, v, 331, planner)
    rng = random.Random(212)        # everybody passes
    compare(env, v, 212, lambda s, p: BOTS["random"](s, p, rng))
    assert env.state.passes == 3 and max(env.state.points) < g.GOAL


def test_a_batch_is_its_games():
    v = make_vec_env(GAME, 5, seed=40)
    assert isinstance(v, VecGameEnv) and v.spec == make_env(GAME).spec and resolve_vec(GAME, "auto")
    left = 5
    while left:
        e, p = v.to_act()
        left -= len(v.step(e, p, v.scripted_act("planner", e, p, 0)))
    env = make_env(GAME)
    for i in range(5):
        env.reset(40 + i)
        while not env.done:
            p, = env.to_act()
            env.step({p: BOTS["planner"](env.state, p, random)})
        assert v.export_log(i) == env.export_log()


def test_random_bot_plays_every_legal_move():
    v = make_vec_env(GAME, 1, seed=3)
    acts = v.scripted_act("random", np.zeros(2000, np.int64), np.zeros(2000, np.int64), 7)
    assert set(acts.tolist()) == set(np.flatnonzero(views(v, 0)[1][0]).tolist())
    assert np.bincount(acts).max() < 150


def test_bad_calls_change_nothing():
    v = make_vec_env(GAME, 2, seed=1)
    before = views(v, 0)[0]
    for e, p, a in ((0, 0, g.PASS), (0, 0, -1), (0, 0, 999), (0, 1, 0), (0, 0, g.BUY)):
        with pytest.raises(ValueError):
            v.step(ids(e), ids(p), ids(a))
    for call in (lambda: v.step(ids(2), ids(0), ids(0)), lambda: v.step(ids(0), ids(3), ids(0)), lambda: v.reset(-1, 0)):
        with pytest.raises(IndexError):
            call()
    with pytest.raises(ValueError):
        v.step(ids(0, 1), ids(0), ids(0))
    with pytest.raises(ValueError):
        v.observe_into(np.zeros((1, 5), np.float32), ids(0), ids(0))
    with pytest.raises(ValueError):
        v.scripted_act("greedy", ids(0), ids(0), 0)
    with pytest.raises(ValueError):
        make_vec_env(GAME, 1, n_players=5)
    np.testing.assert_array_equal(views(v, 0)[0], before)
    assert v.export_log(0)["actions"] == []
