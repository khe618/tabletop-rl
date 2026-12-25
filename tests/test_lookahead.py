"""Thinking ahead in the site's games (``seven_wonders/lookahead.py``)."""

import random

import numpy as np
import pytest

w = pytest.importorskip("wonders_core")
if not hasattr(w.VecEnv, "fork"):
    pytest.skip("wonders_core is older than VecEnv.fork; rebuild it", allow_module_level=True)

from pathlib import Path  # noqa: E402

from tabletop_rl.games.seven_wonders.env import SevenWondersEnv  # noqa: E402
from tabletop_rl.games.seven_wonders.lookahead import REST, Lookahead, mirror  # noqa: E402
from tabletop_rl.rl.agents import PolicyAgent, load_npz, load_params  # noqa: E402

MODEL = Path(__file__).resolve().parents[1] / "models/v2/latest.npz"


@pytest.fixture(scope="module")
def params():
    return load_npz(MODEL)[0]


def test_the_copy_shows_every_seat_the_same_all_game():
    rng = random.Random(4)
    kinds = set()
    for seed in range(12):
        env = SevenWondersEnv()
        env.reset(seed * 7919 + 2 ** 50)
        while not env.done:
            v = mirror(env)
            kinds.add(env.state.pending.kind)
            for p in env.to_act():
                np.testing.assert_array_equal(v.observe(0, p), env.observe(p))
                np.testing.assert_array_equal(v.legal_mask(0, p), env.legal_mask(p))
            env.step({p: int(rng.choice(np.flatnonzero(env.legal_mask(p)))) for p in env.to_act()})
    assert {"pick", "pay"} <= kinds


def _game(agents, seed):
    env, rng = SevenWondersEnv(n_players=len(agents)), random.Random(seed)
    env.reset(seed)
    while not env.done:
        acts = {}
        for p in env.to_act():
            before = env.observe(p).copy()
            acts[p], ann = agents[p].act_annotated(env, p, rng)
            assert env.legal_mask(p)[acts[p]] and abs(sum(ann["probs"].values()) - 1) < 1e-6
            np.testing.assert_array_equal(before, env.observe(p))
        env.step(acts)
    return env


def test_thinks_ahead_through_a_whole_game(params):
    look = Lookahead(params, samples=2, seconds=60)
    _game([PolicyAgent(params, think=look.think)] * 3, 5)
    st = look.stats()
    assert st["moves"] > 5 and st["failed"] == st["too_slow"] == 0


@pytest.mark.parametrize("n", [4, 7])
def test_larger_tables_think_ahead_too(n):
    bot = load_params(MODEL.parents[1] / f"v2-{n}p" / "latest.npz")[0]
    look = Lookahead(bot, samples=1, seconds=60)
    assert look.seconds == pytest.approx(60 * 2 / (n - 1))       # the wait for the whole table stays the same
    _game([PolicyAgent(bot, think=look.think)] + [PolicyAgent(bot)] * (n - 1), 5)
    st = look.stats()
    assert st["moves"] > 5 and st["failed"] == st["too_slow"] == 0


def test_too_slow_or_broken_plays_the_network_move(params, monkeypatch):
    look, plain = Lookahead(params, samples=2, seconds=1e-6), PolicyAgent(params)
    look._search.min_prob = 0        # always something to compare
    env = SevenWondersEnv()
    env.reset(3)
    think = PolicyAgent(params, think=look.think)
    for _ in range(REST + 2):
        assert think.act(env, 0, random.Random(1)) == plain.act(env, 0, random.Random(1))
    assert look.stats()["too_slow"] == 2 and look.stats()["moves"] == 0      # once, a rest, once more
    look = Lookahead(params, samples=2, seconds=60)
    monkeypatch.setattr("tabletop_rl.games.seven_wonders.lookahead.mirror", lambda env: 1 / 0)
    assert PolicyAgent(params, think=look.think).act(env, 0, random.Random(1)) == plain.act(env, 0, random.Random(1))
    assert look.stats()["failed"] == 1


def test_the_site_uses_it_for_bots_but_not_for_reviews(tmp_path, monkeypatch):
    from tabletop_rl.ui.play import PlayManager
    from tabletop_rl.ui.plugins import Registry, discover
    monkeypatch.setenv("LOOKAHEAD_SAMPLES", "2")
    monkeypatch.setenv("LOOKAHEAD_SECONDS", "60")
    m = PlayManager(Registry(discover()), tmp_path, MODEL.parents[1])
    bot = {"kind": "bot", "bot": f"agent:{MODEL.parent.name}/latest.npz"}
    s = m.new("seven_wonders", [{"kind": "human"}, bot, bot], seed=8)
    assert s.seats[1].policy.think and s.reviewer.policy.think is None
    assert m.thinking()[f"{MODEL.parent.name}/latest.npz"]["failed"] == 0
    monkeypatch.setenv("LOOKAHEAD_SAMPLES", "0")
    m = PlayManager(Registry(discover()), tmp_path, MODEL.parents[1])
    assert m.new("seven_wonders", [{"kind": "human"}, bot, bot], seed=8).seats[1].policy.think is None
