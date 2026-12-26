"""Thinking ahead in Wingspan: for any number of players, and without changing the game. That its
copies are dealt fairly is tested with the engine (``hidden_tests.rs``, ``test_wingspan_env.py``)."""

from __future__ import annotations

import random
from pathlib import Path

import numpy as np
import pytest

wc = pytest.importorskip("wingspan_core", reason="wingspan_core is not built (see rust/wingspan_core/README.md)")

from tabletop_rl.games.wingspan.env import DECISIONS, WingspanEnv, obs_layout  # noqa: E402
from tabletop_rl.games.wingspan.lookahead import Lookahead  # noqa: E402
from tabletop_rl.games.wingspan.search import Searcher, players_of  # noqa: E402
from tabletop_rl.rl import search  # noqa: E402
from tabletop_rl.rl.agents import PolicyAgent, load_params  # noqa: E402

MODELS = Path(__file__).resolve().parents[1] / "models"


def net(n):
    return load_params(MODELS / ("wingspan-v1" if n == 2 else f"wingspan-{n}p-v1") / "latest.npz")[0]


@pytest.mark.parametrize("n", (2, 5))
def test_thinks_ahead_through_a_whole_game(n):
    params, rng = net(n), random.Random(3)
    assert players_of(params) == n
    look = Lookahead(params, samples=1, seconds=60)
    look._search.horizon = 0
    bots = [PolicyAgent(params, think=look.think)] + [PolicyAgent(params)] * (n - 1)
    env = WingspanEnv(n_players=n)
    env.reset(11)
    while not env.done:
        before, acts = env.game.state(), {}
        for p in env.to_act():
            acts[p] = bots[p].act(env, p, rng)
            assert env.legal_mask(p)[acts[p]]
        assert env.game.state() == before
        env.step(acts)
    st = look.stats()
    assert st["moves"] > 20 and st["failed"] == st["too_slow"] == 0


def test_the_horizon_counts_turns():
    s, at = Searcher(net(2), sims=1), obs_layout(2)["decision"]
    obs = np.zeros((len(DECISIONS), s.obs_dim), np.float32)
    obs[:, at] = np.eye(len(DECISIONS))
    assert s.main(obs).all() and s.clock(obs).tolist() == [d == "turn" for d in DECISIONS]


def test_match():
    r = search._match(("wingspan", net(3), "greedy", 3, 5, dict(sims=1, horizon=0), None, {"n_players": 3}))
    assert r[0].shape == (3,) and r[1] > 20


def test_the_server_tries_fewer_deals_than_a_page():
    two, five = net(2), net(5)
    assert [Lookahead(two, 8, s)._search.sims for s in (1.5, 3.0)] == [8, 16]
    assert [Lookahead(five, 8, s)._search.sims for s in (1.5, 3.0)] == [8, 8]
