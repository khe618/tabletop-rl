"""Dominion: the environment, what a seat may know, the network's view, thinking ahead, reviews
and what the site shows. The rules themselves are tested in Rust
(``rust/dominion_core/src/tests.rs``)."""

from __future__ import annotations

import json
import pickle
import random
from pathlib import Path

import numpy as np
import pytest

sc = pytest.importorskip("dominion_core", reason="dominion_core is not built (see rust/dominion_core/README.md)")
pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

from tabletop_rl.games.dominion import PLUGIN  # noqa: E402
from tabletop_rl.games.dominion import __file__ as PLUGIN_FILE  # noqa: E402
from tabletop_rl.games.dominion.analysis import Analyst  # noqa: E402
from tabletop_rl.games.dominion.env import BUY, CARDS, CHOOSE, DONE, K, KIND, N_ACTIONS, PLAYER_COUNTS, DominionEnv, items, shape  # noqa: E402
from tabletop_rl.games.dominion.lookahead import Lookahead  # noqa: E402
from tabletop_rl.games.dominion.search import match  # noqa: E402
from tabletop_rl.games.dominion.vec_env import DominionVecEnv  # noqa: E402
from tabletop_rl.rl.agents import PolicyAgent, save_npz  # noqa: E402
from tabletop_rl.rl.env import GameEnv, make_env, margin_rewards, random_rollout  # noqa: E402
from tabletop_rl.ui.app import create_app  # noqa: E402

GAME = "dominion"
ROOT = Path(PLUGIN_FILE).parent


def small_params(seed=0, width=16, n=2):
    rng = np.random.default_rng(seed)
    f = lambda i, o: (rng.normal(0, i ** -0.5, (i, o)).astype(np.float32), rng.normal(0, 0.1, o).astype(np.float32))  # noqa: E731
    return {"trunk": [f(shape(n)[2], width)], "pi": f(width, N_ACTIONS), "v": f(width, 1)}


def played(seed=1, steps=None, bot="steward", n=2):
    env = DominionEnv(n_players=n)
    env.reset(seed)
    rng, act = random.Random(seed), env.scripted(bot)
    while not env.done and (steps is None or len(env.history) < steps):
        p, = env.to_act()
        env.step({p: act(env, p, rng)})
    return env


# ------------------------------------------------------------------ environment
@pytest.mark.parametrize("n", PLAYER_COUNTS)
def test_env(n):
    env = make_env(GAME, n_players=n)
    assert isinstance(env, GameEnv) and env.spec.n_players == n
    assert max(s.stop for s in env.obs_layout.values()) == env.spec.obs_dim
    for seed in range(5):
        random_rollout(env, seed)
        x = env.score_breakdown()
        best, won = PLUGIN._placing(x), env.game.view(0)["winners"]
        assert best[:1] == (won if len(won) == 1 else [])
        want = np.array([((p in won) / len(won) * n - 1) / (n - 1) for p in range(n)])
        want += margin_rewards([q["total"] for q in x], env.margin_coef, env.margin_clip)
        assert np.allclose(env.rewards(), want)
    env.reset(3)
    with pytest.raises(ValueError):
        env.step({1: DONE})
    with pytest.raises(ValueError):
        env.step({0: BUY + KIND["Province"]})
    assert not env.legal_mask(1).any() and env.legal_mask(0)[DONE]


@pytest.mark.parametrize("n", PLAYER_COUNTS)
def test_items_cover_the_observation_and_the_actions(n):
    (start, things, width, acts), = items(n)
    assert start + things * width == shape(n)[2] and things == K == len(CARDS)
    assert sorted(a + k for a in acts for k in range(things)) == list(range(DONE))
    config = json.loads((ROOT / f"training{'' if n == 2 else f'_{n}p'}.json").read_text())
    assert config["items"] == items(n) and config["env_kwargs"].get("n_players", 2) == n


def test_a_game_can_be_played_again_from_its_log():
    a = played(6)
    b = DominionEnv()
    b.reset(6)
    for p, x in json.loads(json.dumps(a.export_log()))["actions"]:
        b.step({p: x})
    assert b.export_log() == a.export_log() and np.array_equal(a.observe(1), b.observe(1))


def test_batched_games_are_the_same_games():
    v, rng = DominionVecEnv(4, seed=6), random.Random(6)
    a = played(6)
    for p, x in a.history:
        v.step([0], [p], [x])
    log = v.export_log(0)
    assert log.pop("turn_limit") == sc.TURNS and log == a.export_log()
    assert v.scripted_act("random", *v.to_act(), seed=rng.getrandbits(60)).shape == (3,)


def test_practice_games_can_be_played_again():
    v, seen = DominionVecEnv(12, seed=40, varied=0.5), set()
    for t in range(12_000):
        e, s = v.to_act()
        if not len(e):
            break
        # two games in which nobody ever buys, so that they reach the limit
        a = np.where(e < 2, DONE, v.scripted_act("steward", e, s, t))
        v.step(e, s, a)
    for i in range(12):
        log = json.loads(json.dumps(v.export_log(i)))
        seen.add("varied" in log)
        last = PLUGIN.views(log)[-1]
        assert last["over"] and [q["points"] for q in last["seats"]] == [s["total"] for s in log["final"]]
    assert seen == {True, False}


def test_varied_games_start_with_more_cards():
    v = sc.VecEnv(200, 0, 0.0, 0.0, varied=0.5)
    more = sum(sum(v.view(i)["seats"][0]["all"].values()) != 10 for i in range(200))
    assert 60 < more < 140


# ------------------------------------------------------------------ secrets
def test_a_seat_never_sees_what_it_may_not_know():
    rng, seen = random.Random(2), 0
    for seed in range(9):
        n = 2 + seed % 3
        env = DominionEnv(n_players=n)
        env.reset(seed)
        act = env.scripted("random")
        while not env.done:
            p, = env.to_act()
            for q in (*range(n), None):
                v = PLUGIN.play_view(env, q, None, 0)
                json.dumps(v)
                past = PLUGIN.play_past_view(pickle.loads(pickle.dumps(PLUGIN.play_snapshot(env))), q, None, 0)
                assert past == {k: x for k, x in v.items() if k != "legal"}
                if env.events:
                    assert [k for *_, k, _ in v["happened"]] == [None if secret and who != q else k for _, who, k, _, secret in env.events[-1]]
                for o in range(n):
                    known = v["seats"][o]["hand"] is not None
                    assert known == (o == q)
                    x = env.game.view(0)["seats"][o]
                    assert known or v["seats"][o]["top"] == [k if both else None for k, both in x["top"][::-1]]
                    assert known or len(v["seats"][o]["discard"]) + v["seats"][o]["unseen"] == sum(x["discard"].values())
                assert ("legal" in v) == (q == p)
                if v["turn"] != q:
                    assert not v["treasure"] and (not v["look"] or v["phase"] in ("bandit", "vassal"))
                if q != p:
                    if env.events:
                        # what another seat drew, looked at or put back is told without names
                        for what, who, card, _, secret in env.events[-1]:
                            if secret and who != q:
                                seen += 1
                                verb = {"draw": "drew", "look": "looked at", "topdeck": "put"}[what]
                                told = [x for x in v["events"] if x.startswith(f"P{who + 1} {verb}")]
                                assert told and (not any(CARDS[card]["name"] in x for x in told) or what == "topdeck")
            env.step({p: act(env, p, rng)})
    assert seen > 100


# ------------------------------------------------------------------ the network, thinking ahead, reviews
@pytest.mark.parametrize("n", PLAYER_COUNTS)
def test_thinking_ahead_reads_the_live_game(n):
    look, env = Lookahead(small_params(n=n), samples=2, seconds=30), played(3, 20, n=n)
    before = env.game.view(0)
    agent = PolicyAgent(look._search.params, think=look.think)
    p, = env.to_act()
    a, note = agent.act_annotated(env, p, random.Random(0))
    assert env.legal_mask(p)[a] and abs(sum(note["probs"].values()) - 1) < 1e-6
    assert look.moves == 1 and not look.failed
    assert env.game.view(0) == before


def test_match():
    for n in PLAYER_COUNTS:
        r = match(small_params(n=n), "steward", 20, workers=1)
        assert r["games"] == 125 * n and r["win"] < 30


@pytest.mark.parametrize("n", PLAYER_COUNTS)
def test_review(n):
    env = played(4, n=n)
    log = env.export_log({i: {p: {"probs": {a: 0.6, **{int(x): 0.1 for x in [DONE]}}}} for i, (p, a) in enumerate(env.history) if i < 12})
    log["review"] = {"steps": {str(p): [i for i, (q, _) in enumerate(env.history[:12]) if q == p] for p in range(n)}}
    *_, (done, block) = Analyst(small_params(n=n)).run(log)
    assert done == 1.0 and len(block["wins"]) == len(env.history) + 1
    assert all(abs(sum(x) - 1) < 1e-3 for x in block["wins"].values())
    assert block["wins"][str(len(env.history))][PLUGIN._placing(env.score_breakdown())[0]] == 1.0
    assert block["moves"]
    for per in block["moves"].values():
        for win, loss, se in (x for seat in per.values() for x in seat.values()):
            assert 0 <= win <= 1 and loss >= 0 and se >= 0


# ------------------------------------------------------------------ the site
@pytest.mark.parametrize("n", PLAYER_COUNTS)
def test_replay(tmp_path, n):
    env = played(5, n=n)
    notes = {0: {0: {"probs": {DONE: 0.25, BUY + KIND["Copper"]: 0.75}, "value": 0.1}}}
    path = tmp_path / "g.json"
    path.write_text(json.dumps(env.export_log(notes, players=["Ann", "Bot", "Cy", "Dee"][:n])))
    log = PLUGIN.load_log(path)
    views = PLUGIN.views(log)
    assert len(views) == len(env.history) + 1 and views[0]["marker"] == "Start" and views[-1]["over"]
    assert all(v["seats"][p]["hand"] is not None for v in views for p in range(n))
    final = PLUGIN.final(log)
    total = next(r for r in final["rows"] if r.get("total"))
    parts = final["rows"][:final["rows"].index(total)]
    assert [sum(r["values"][p] for r in parts) for p in range(n)] == total["values"]
    assert PLUGIN.meta(log)["winner"].startswith(PLUGIN._names(log)[final["placing"][0]])
    rows = PLUGIN.annotations(log)[0]
    assert {m["label"] for m in rows[0]["moves"]} == {"Buy Copper", "End the turn"}


def test_labels():
    env = DominionEnv()
    env.reset(1)
    rng = random.Random(0)
    act = env.scripted("random")
    labels = set()
    while not env.done:
        p, = env.to_act()
        labels |= {PLUGIN.action_label(env.game.view(0), a) for a in env.game.legal(0)}
        env.step({p: act(env, p, rng)})
    assert {"End the action phase", "End the turn", "Buy Silver"} <= labels
    assert PLUGIN.action_label({"phase": "throne"}, CHOOSE + KIND["Smithy"]) == "Play Smithy twice"


def test_a_game_on_the_site(tmp_path):
    save_npz(tmp_path / "runs/tiny/latest.npz", small_params(), {"game": GAME, "net": {}, "total_games": 1})
    client = TestClient(create_app(tmp_path / "logs", runs_dir=tmp_path / "runs"))
    bots = [b["id"] for b in client.get("/api/play/bots", params={"game": GAME}).json()]
    assert bots == ["agent:tiny/latest.npz", *sc.BOT_NAMES]
    r = client.post("/api/play/new", json={"game": GAME, "seats": [
        {"kind": "human", "name": "Ann"}, {"kind": "bot", "bot": "bigmoney"}]}).json()
    sid, auth = r["id"], {"X-Play-Token": r["token"]}
    while True:
        d = client.get(f"/api/play/{sid}/view", params={"seat": 0}, headers=auth).json()
        if d["status"]["done"]:
            break
        r = client.post(f"/api/play/{sid}/act", json={"seat": 0, "action_index": d["view"]["legal"][-1]["index"]}, headers=auth)
        assert r.status_code == 200, r.text
    log = client.get(f"/api/logs/{d['status']['log_path']}").json()
    assert log["renderer"].endswith("dominion.js") and log["review"]["players"][0]["name"].endswith("Ann")
    assert client.get(f"/rules/{GAME}").status_code == 200
    assert len(client.get(f"/api/games/{GAME}/reference").json()["cards"]) == K
