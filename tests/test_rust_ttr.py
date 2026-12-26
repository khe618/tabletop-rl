"""The Rust Ticket to Ride (``ttr_core``) against the Python one: the same seed and
actions must give the same games, observations, masks, rewards and logs, and the scripted
bots must choose the same moves.

``TTR_RUST_FULL=1`` plays 20 times as many games.
"""

from __future__ import annotations

import os
import random

import numpy as np
import pytest

pytest.importorskip("ttr_core", reason="ttr_core is not built (see rust/ttr_core/README.md)")

from tabletop_rl.games.ticket_to_ride import engine as g  # noqa: E402
from tabletop_rl.games.ticket_to_ride.bots import BOTS  # noqa: E402
from tabletop_rl.games.ticket_to_ride.env import TicketToRideEnv, obs_dim  # noqa: E402
from tabletop_rl.rl.env import make_env  # noqa: E402
from tabletop_rl.rl.vecenv import VecGameEnv, make_vec_env, resolve_vec  # noqa: E402

GAME = "ticket_to_ride"
SCALE = 20 if os.environ.get("TTR_RUST_FULL") == "1" else 1


class Coin:
    """Breaks the bots' ties by always (or never) preferring a later card."""

    def __init__(self, up: bool):
        self.x, self.up = 0.0, up

    def random(self):
        self.x += 1.0 if self.up else -1.0
        return self.x

    def choice(self, xs):
        return xs[0]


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
    """Play one game in both, comparing everything before every step."""
    env.reset(seed)
    v.reset(0, seed)
    while not env.done:
        who = env.to_act()
        assert [x.tolist() for x in v.to_act()] == [[0] * len(who), who]
        obs, mask = views(v, 0)
        for q in range(env.n_players):
            np.testing.assert_array_equal(obs[q], env.observe(q))
            np.testing.assert_array_equal(mask[q], env.legal_mask(q))
        forced = env.state.phase == g.SECOND and not mask[who[0]][:g.DRAW_TICKETS].any()
        for name in () if forced else ("builder", "sprinter"):
            for p in who:
                ok = {BOTS[name](env.state, p, Coin(up)) for up in (True, False)}
                a = v.scripted_act(name, ids(0), ids(p), seed + len(env.history))[0]
                # between three equally wanted cards the middle one is fine too
                assert a in ok or (len(ok) == 2 and min(ok) < a < max(ok)), (seed, name)
        acts = {p: choose(env.state, p) for p in who}
        env.step(acts)
        for p in who:       # one at a time: the last one moves the game
            over = v.step(ids(0), ids(p), ids(acts[p])).tolist()
        assert over == [0] * env.done
    np.testing.assert_array_equal(views(v, 0)[0], [env.observe(q) for q in range(env.n_players)])
    assert v.done().tolist() == [True] and v.to_act()[0].size == 0
    np.testing.assert_array_equal(v.rewards(0), env.rewards())
    assert v.score_breakdown(0) == env.score_breakdown()
    names = list("abcde"[:env.n_players])
    assert v.export_log(0, players=names) == env.export_log(players=names)


@pytest.mark.parametrize("bots, noise, games", [
    (("random",) * 3, 0, 6), (("builder", "sprinter", "builder"), 0, 10),
    (("builder",) * 3, .3, 10), (("sprinter", "builder", "sprinter"), .1, 6),
    (("builder", "sprinter"), .2, 8), (("builder",) * 4, .2, 6), (("builder", "sprinter") * 2, 0, 4),
    (("builder",) * 5, .2, 6), (("sprinter", "random", "builder", "builder", "builder"), 0, 4)])
def test_same_games(bots, noise, games):
    kw = {"n_players": len(bots), **({"margin_coef": .05, "margin_clip": 4.0} if noise else {})}
    env, v, rng = make_env(GAME, **kw), make_vec_env(GAME, 1, **kw), random.Random(str(bots))
    for i in range(games * SCALE):
        seed = i if i % 2 else rng.getrandbits(rng.choice((31, 32, 33, 63)))
        compare(env, v, seed, lambda s, p: BOTS["random" if rng.random() < noise else bots[p]](s, p, rng))


def test_a_batch_is_its_games():
    v = make_vec_env(GAME, 5, seed=40)
    assert isinstance(v, VecGameEnv) and v.spec == make_env(GAME).spec and resolve_vec(GAME, "auto")
    left = 5
    while left:
        e, p = v.to_act()
        left -= len(v.step(e, p, v.scripted_act("builder", e, p, 0)))
    env = make_env(GAME)
    for i in range(5):
        log = v.export_log(i)
        env.reset(40 + i)
        for step in log["actions"]:
            env.step(dict(step))
        assert env.done and env.export_log() == log


def test_random_bot_plays_every_legal_move():
    v = make_vec_env(GAME, 1, seed=3)
    acts = v.scripted_act("random", np.zeros(2000, np.int64), np.zeros(2000, np.int64), 7)
    assert set(acts.tolist()) == set(np.flatnonzero(views(v, 0)[1][0]).tolist())


def test_bad_calls_change_nothing():
    v = make_vec_env(GAME, 2, seed=1)
    before = views(v, 0)[0]
    for a in (g.PASS, -1, 99999, g.KEEP):
        with pytest.raises(ValueError):
            v.step(ids(0), ids(0), ids(a))
    v.step(ids(0), ids(1), ids(g.KEEP + 6))
    with pytest.raises(ValueError):                 # it has chosen already
        v.step(ids(0), ids(1), ids(g.KEEP + 6))
    assert v.to_act()[1].tolist() == [0, 2, 0, 1, 2]
    for call in (lambda: v.step(ids(2), ids(0), ids(0)), lambda: v.step(ids(0), ids(3), ids(0)), lambda: v.reset(-1, 0)):
        with pytest.raises(IndexError):
            call()
    with pytest.raises(ValueError):
        v.scripted_act("greedy", ids(0), ids(0), 0)
    np.testing.assert_array_equal(views(v, 0)[0], before)
    assert v.export_log(0)["actions"] == []


@pytest.mark.parametrize("n", [2, 3, 5])
def test_copies_hide_nothing_the_seat_knows_and_nothing_it_does_not(n):
    """``fork``: every copy looks the same to the seat, and what it can't see is dealt again."""
    v, copies, rng = make_vec_env(GAME, 1, seed=11, n_players=n), make_vec_env(GAME, 40, n_players=n), random.Random(5)
    env, tried = make_env(GAME, n_players=n), 0
    env.reset(11)
    while not env.done:
        for p in env.to_act() if rng.random() < .1 else ():
            obs, mask = views(v, 0)
            copies._v.fork(v._v, 0, p, np.arange(40), np.arange(40) + 1000 * tried)
            others = []
            for e in range(40):
                o, m = views(copies, e)
                np.testing.assert_array_equal(o[p], obs[p])
                np.testing.assert_array_equal(m[p], mask[p])
                others.append(o[(p + 1) % n])
            hidden = sum(env.state.hands[(p + 1) % n]) - sum(env.state.seen[(p + 1) % n])
            assert len({x.tobytes() for x in others}) > (20 if hidden > 3 or env.state.tickets[(p + 1) % n] else 0)
            tried += 1
        acts = {p: BOTS["builder"](env.state, p, rng) for p in env.to_act()}
        env.step(acts)
        v.step(np.zeros(len(acts), np.int64), ids(*acts), ids(*acts.values()))
    assert tried > 5


@pytest.mark.parametrize("n", [2, 3, 5])
def test_a_live_game_is_copied_exactly_and_thought_about(n):
    from tabletop_rl.games.ticket_to_ride.lookahead import Lookahead
    from tabletop_rl.rl.agents import PolicyAgent
    pytest.importorskip("torch")
    from tabletop_rl.rl.policy import PolicyNet
    net = PolicyNet(obs_dim(n), g.N_ACTIONS, (16,)).numpy_params()
    ahead = Lookahead(net, samples=2, seconds=60)
    ahead._search.min_prob = 0.0                  # an untrained network finds every move likely enough
    agent, env, rng = PolicyAgent(net, think=ahead.think), TicketToRideEnv(n_players=n), random.Random(2)
    for seed in (4, 2 ** 40 + 1):
        env.reset(seed)
        for _ in range(60):
            if env.done:
                break
            p = env.to_act()[0]
            v = ahead.mirror(env)
            o, m = np.empty((n, obs_dim(n)), np.float32), np.empty((n, g.N_ACTIONS), bool)
            v.observe_into(o, np.zeros(n, int), np.arange(n))
            v.masks_into(m, np.zeros(n, int), np.arange(n))
            assert all((o[q] == env.observe(q)).all() for q in range(n)) and (m[p] == env.legal_mask(p)).all()
            env.step({q: agent.act(env, q, rng) for q in env.to_act()})
    assert ahead.stats()["moves"] > 40 and ahead.stats()["failed"] == ahead.stats()["too_slow"] == 0
