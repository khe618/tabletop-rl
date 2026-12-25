"""Fairweather: the environment, the network's view, thinking ahead, reviews and what the site shows.
The rules themselves are tested in Rust (``rust/fairweather_core/src/tests.rs``)."""

from __future__ import annotations

import json
import random

import numpy as np
import pytest

fc = pytest.importorskip("fairweather_core", reason="fairweather_core is not built (see rust/fairweather_core/README.md)")
pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

from tabletop_rl.games.fairweather import PLUGIN, analysis  # noqa: E402
from tabletop_rl.games.fairweather.env import (BANK, CHART, END, FERRY, FILL, GOOD, ITEMS, LIGHT, N_ACTIONS, NO, OBS_DIM,  # noqa: E402
                                               OFFER, PAIRS, PICK, YES, FairweatherEnv, chance, pair)
from tabletop_rl.games.fairweather.lookahead import Lookahead  # noqa: E402
from tabletop_rl.games.fairweather.vec_env import FairweatherVecEnv  # noqa: E402
from tabletop_rl.rl.agents import PolicyAgent, save_npz  # noqa: E402
from tabletop_rl.rl.env import GameEnv, make_env, margin_rewards, random_rollout  # noqa: E402
from tabletop_rl.rl.search import match  # noqa: E402
from tabletop_rl.ui.app import create_app  # noqa: E402

GAME = "fairweather"


def small_params(seed=0, width=16):
    rng = np.random.default_rng(seed)
    f = lambda i, o: (rng.normal(0, i ** -0.5, (i, o)).astype(np.float32), rng.normal(0, 0.1, o).astype(np.float32))  # noqa: E731
    return {"trunk": [f(OBS_DIM, width)], "pi": f(width, N_ACTIONS), "v": f(width, 1)}


def played(seed=1, steps=None, bot="merchant"):
    env = FairweatherEnv()
    env.reset(seed)
    rng, act = random.Random(seed), env.scripted(bot)
    while not env.done and (steps is None or len(env.history) < steps):
        p, = env.to_act()
        env.step({p: act(env, p, rng)})
    return env


# ------------------------------------------------------------------ environment
def test_env():
    env = make_env(GAME)
    assert isinstance(env, GameEnv)
    assert max(s.stop for s in env.obs_layout.values()) == env.spec.obs_dim
    for seed in range(5):
        random_rollout(env, seed)
        x = env.score_breakdown()
        best = PLUGIN._placing(x)[0]
        want = np.array([1.0 if p == best else -0.5 for p in range(3)])
        assert chance(want).tolist() == [float(p == best) for p in range(3)]
        want += margin_rewards([q["total"] for q in x], env.margin_coef, env.margin_clip)
        assert np.allclose(env.rewards(), want)
        assert PLUGIN._placing(x) == env.game.view(0)["placing"]
    env.reset(3)
    with pytest.raises(ValueError):
        env.step({1: 0})
    with pytest.raises(ValueError):
        env.step({0: END})
    assert not env.legal_mask(1).any() and env.legal_mask(0).sum() == 15


def test_items_cover_the_observation_and_the_actions():
    at = fc.OBS_REST
    for start, things, width, _ in ITEMS:
        assert start == at
        at += things * width
    assert at == OBS_DIM
    assert sorted(a + k for _, things, _, acts in ITEMS for a in acts for k in range(things)) == list(range(YES))
    assert len({pair(k) for k in range(PAIRS)}) == PAIRS


def test_the_training_settings_fit_the_game():
    from pathlib import Path
    config = json.loads((Path(analysis.__file__).parent / "training.json").read_text())
    assert config["items"] == json.loads(json.dumps(ITEMS))


def test_a_game_can_be_played_again_from_its_log():
    a = played(6)
    b = FairweatherEnv()
    b.reset(6)
    for p, x in json.loads(json.dumps(a.export_log()))["actions"]:
        b.step({p: x})
    assert b.export_log() == a.export_log() and np.array_equal(a.observe(1), b.observe(1))


def test_batched_games_are_the_same_games():
    v, a = FairweatherVecEnv(4, seed=6), played(6)
    for p, x in a.history:
        v.step([0], [p], [x])
    assert v.export_log(0) == a.export_log()
    assert v.scripted_act("random", *v.to_act(), seed=2 ** 63).shape == (3,)


# ------------------------------------------------------------------ the network, thinking ahead, reviews
def test_thinking_ahead_reads_the_live_game():
    look, env = Lookahead(small_params(), samples=2, seconds=30), played(3, 20)
    before = env.game.view(0)
    agent = PolicyAgent(look._search.params, think=look.think)
    p, = env.to_act()
    a, note = agent.act_annotated(env, p, random.Random(0))
    assert env.legal_mask(p)[a] and abs(sum(note["probs"].values()) - 1) < 1e-6
    assert look.moves == 1 and not look.failed
    assert env.game.view(0) == before


def test_the_future_isnt_known():
    env, v = played(3, 20), fc.VecEnv(8, 0, 0.0, 0.0)
    v.fork(env.game, 0, 0, np.arange(8), np.arange(8))
    p, = env.to_act()
    seen = np.empty((8, OBS_DIM), np.float32)
    v.observe_into(seen, np.arange(8), np.full(8, p))
    assert (seen == env.observe(p)).all()
    while v.view(0)["day"] < 5:
        e, s = v.to_act()
        v.step(e, s, v.bot_act(e, s, "settler", 1))
    assert len({tuple(v.view(i)["weather"]) for i in range(8)}) > 2


def test_match():
    r = match(GAME, small_params(), "merchant", 60, workers=1, batch=60)
    assert r["first"] < 30


def test_review(monkeypatch):
    monkeypatch.setattr(analysis, "CHANCES", 6)
    env = played(4)
    log = env.export_log({i: {p: {"probs": {a: 0.6, END: 0.1}}} for i, (p, a) in enumerate(env.history) if 6 <= i < 14})
    log["review"] = {"steps": {str(q): [i for i, (p, _) in enumerate(env.history) if p == q and 6 <= i < 14] for q in range(3)}}
    log["annotations"] = {i: per for i, per in log["annotations"].items() if env.history[int(i)][1] not in (YES, NO)}
    *_, (done, block) = analysis.Analyst(small_params()).run(log)
    assert done == 1.0 and len(block["wins"]) == len(env.history) + 1
    assert all(abs(sum(x) - 1) < 1e-3 for x in block["wins"].values())
    assert block["wins"][str(len(env.history))][PLUGIN._placing(env.score_breakdown())[0]] == 1.0
    assert block["moves"]
    for per in block["moves"].values():
        for moves in per.values():
            for win, loss, se in moves.values():
                assert 0 <= win <= 1 and loss >= 0 and se >= 0


# ------------------------------------------------------------------ the site
def test_replay(tmp_path):
    env = played(5)
    path = tmp_path / "g.json"
    path.write_text(json.dumps(env.export_log({0: {0: {"probs": {0: 0.25, 1: 0.75}, "value": 0.1}}}, players=["Ann", "Bot", "Cy"])))
    log = PLUGIN.load_log(path)
    views = PLUGIN.views(log)
    json.dumps(views)
    assert len(views) == len(env.history) + 1 and views[0]["marker"] == "Start" and views[-1]["over"]
    final = PLUGIN.final(log)
    total = next(r for r in final["rows"] if r.get("total"))
    parts = final["rows"][:final["rows"].index(total)]
    assert [sum(r["values"][p] for r in parts) for p in range(3)] == total["values"]
    assert PLUGIN.meta(log)["winner"].startswith(PLUGIN._names(log)[final["placing"][0]])
    rows = PLUGIN.annotations(log)[0]
    assert [m["label"] for m in rows[0]["moves"]] == ["House on Outer Mop", "House on Teasel"]


def test_events_and_labels_tell_what_happens():
    """Every kind of event and move turns up in random games, and is told in words."""
    told, labels = set(), set()
    for seed in range(12):
        env = FairweatherEnv()
        env.reset(seed)
        act, rng = env.scripted("random"), random.Random(seed)
        while not env.done:
            p, = env.to_act()
            g = env.game.view(0)
            labels |= {PLUGIN.action_label(g, a).split()[0] for a in env.game.legal(0)}
            goods, move = [q["goods"] for q in g["seats"]], act(env, p, rng)
            env.step({p: move})
            told |= {e[0] for e in env.events[-1]}
            text = " | ".join(PLUGIN.play_events(None, env, 0))
            for what, q, a, b, n in env.events[-1]:
                if what == "deal":          # the words name what changed hands
                    now = env.game.view(0)["seats"][q]["goods"]
                    gave = next(k for k in range(5) if now[k] < goods[q][k])
                    assert f"P{q + 1} swapped {goods[q][gave] - now[gave]} " in text and f"with P{a + 1}" in text
    assert told == {"dawn", "shuffle", "yield", "house", "light", "ferry", "fill", "range", "bank", "offer", "yes", "no", "deal", "toll", "discard"}
    assert labels == {"House", "Lighthouse", "Ferry", "Fill", "Mainland:", "Offer", "Pay", "Throw", "Accept", "Refuse", "Swap", "End"}


def test_moves_in_the_renderers_terms():
    kinds = [PLUGIN._move(a, 1)["kind"] for a in (0, LIGHT, FERRY, FILL, BANK, OFFER, GOOD, YES, NO, PICK, END)]
    assert kinds == ["house", "light", "ferry", "fill", "bank", "offer", "good", "yes", "no", "pick", "end"]
    assert PLUGIN._move(OFFER + PAIRS, 1) == {"index": OFFER + PAIRS, "kind": "offer", "give": 0, "get": 1, "gives": 2, "gets": 1}
    assert [PLUGIN._move(PICK + k, 1)["seat"] for k in (0, 1)] == [2, 0]


def test_a_game_on_the_site(tmp_path):
    save_npz(tmp_path / "runs/tiny/latest.npz", small_params(), {"game": GAME, "net": {}, "total_games": 1})
    client = TestClient(create_app(tmp_path / "logs", runs_dir=tmp_path / "runs"))
    bots = [b["id"] for b in client.get("/api/play/bots", params={"game": GAME}).json()]
    assert bots == ["agent:tiny/latest.npz", *fc.BOT_NAMES]
    r = client.post("/api/play/new", json={"game": GAME, "seats": [
        {"kind": "human", "name": "Ann"}, {"kind": "bot", "bot": "settler"}, {"kind": "bot", "bot": "merchant"}]}).json()
    sid, auth, rng = r["id"], {"X-Play-Token": r["token"]}, random.Random(1)
    while True:
        d = client.get(f"/api/play/{sid}/view", params={"seat": 0}, headers=auth).json()
        if d["status"]["done"]:
            break
        r = client.post(f"/api/play/{sid}/act", json={"seat": 0, "action_index": rng.choice(d["view"]["legal"])["index"]}, headers=auth)
        assert r.status_code == 200, r.text
    log = client.get(f"/api/logs/{d['status']['log_path']}").json()
    assert log["renderer"].endswith("fairweather.js") and log["review"]["players"][0]["name"].endswith("Ann")
    assert client.get(f"/rules/{GAME}").status_code == 200
    assert client.get(f"/api/games/{GAME}/reference").json()["orders"] == json.loads(json.dumps(CHART["orders"]))
