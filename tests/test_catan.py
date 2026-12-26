"""Catan: the environment, the network's view, thinking ahead, reviews and what the site shows.
The rules themselves are tested in Rust (``rust/catan_core/src/tests.rs``)."""

from __future__ import annotations

import json
import pickle
import random
from pathlib import Path

import numpy as np
import pytest

cc = pytest.importorskip("catan_core", reason="catan_core is not built (see rust/catan_core/README.md)")
pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

from tabletop_rl.games.catan import PLUGIN, analysis  # noqa: E402
from tabletop_rl.games.catan.env import (BANK, BUY, CANCEL, CITY, END, GET, GIVE, HOUSE, ISLAND, ITEMS, N_ACTIONS,  # noqa: E402
                                         N_PLAYERS, NO, OBS_DIM, PICK, PLAY, PROPOSE, QUICK, RES, ROAD, ROBBER, ROLL, STEAL,
                                         YES, CatanEnv, pair)
from tabletop_rl.games.catan.lookahead import Lookahead  # noqa: E402
from tabletop_rl.games.catan.search import match, won  # noqa: E402
from tabletop_rl.games.catan.vec_env import CatanVecEnv  # noqa: E402
from tabletop_rl.rl.agents import PolicyAgent, save_npz  # noqa: E402
from tabletop_rl.rl.env import GameEnv, make_env, random_rollout  # noqa: E402
from tabletop_rl.ui.app import create_app  # noqa: E402

GAME = "catan"


def small_params(seed=0, width=16):
    rng = np.random.default_rng(seed)
    f = lambda i, o: (rng.normal(0, i ** -0.5, (i, o)).astype(np.float32), rng.normal(0, 0.1, o).astype(np.float32))  # noqa: E731
    return {"trunk": [f(OBS_DIM, width)], "pi": f(width, N_ACTIONS), "v": f(width, 1)}


def played(seed=1, steps=None, bot="trader"):
    env = CatanEnv()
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
    for seed in range(3):
        random_rollout(env, seed)
        x, r = env.score_breakdown(), env.rewards()
        best = PLUGIN._placing(r)[0]
        assert x[best]["total"] == max(q["total"] for q in x) and r[best] > 0.5 > np.delete(r, best).max()
        assert all(q["total"] == sum(v for k, v in q.items() if k != "total") for q in x)
    env.reset(3)
    with pytest.raises(ValueError):
        env.step({1: 0})
    with pytest.raises(ValueError):
        env.step({0: END})
    assert (env.legal_mask(0) == env.bot_mask(0)).all()
    assert not env.legal_mask(1).any() and env.legal_mask(0).sum() == 54


def test_items_cover_the_observation_and_the_actions():
    at = cc.OBS_REST
    for start, things, width, _ in ITEMS:
        assert start == at
        at += things * width
    assert at == OBS_DIM
    on = sorted(a + k for _, things, _, acts in ITEMS for a in acts for k in range(things))
    cards = [ROLL, BUY, *range(PLAY, BANK), PROPOSE, CANCEL, YES, NO, END]
    assert sorted(on + cards) == list(range(N_ACTIONS))
    assert len({pair(k) for k in range(GIVE - BANK)}) == 20


def test_the_training_settings_fit_the_game():
    from pathlib import Path
    config = json.loads((Path(analysis.__file__).parent / "training.json").read_text())
    assert config["items"] == json.loads(json.dumps(ITEMS))


def test_a_game_can_be_played_again_from_its_log():
    a = played(6)
    b = CatanEnv()
    b.reset(6)
    for p, x in json.loads(json.dumps(a.export_log()))["actions"]:
        b.step({p: x})
    assert b.export_log() == a.export_log() and np.array_equal(a.observe(1), b.observe(1))


def test_batched_games_are_the_same_games():
    """Though they make forced moves by themselves."""
    v, a = CatanVecEnv(4, seed=6), played(6)
    while not v.done([0])[0]:
        p, x = a.history[len(v._v.history(0))]
        v.step([0], [p], [x])
    assert v.export_log(0) == a.export_log()
    assert v.scripted_act("random", *v.to_act(), seed=2 ** 63).shape == (3,)


def test_three_players(tmp_path):
    env = make_env(GAME, n_players=3)
    assert env.spec.n_players == 3 and env.spec.obs_dim == OBS_DIM and env.player_counts == (3, 4)
    env.reset(5)
    rng, act = random.Random(5), env.scripted("trader")
    while not env.done:
        p, = env.to_act()
        env.step({p: act(env, p, rng)})
    assert len(env.rewards()) == 3 and abs(sum(env.rewards())) < 0.2 and {p for p, _ in env.history} == {0, 1, 2}
    path = tmp_path / "three.json"
    path.write_text(json.dumps(env.export_log()))
    log = PLUGIN.load_log(path)
    views, final = PLUGIN.views(log), PLUGIN.final(log)
    assert len(views[0]["seats"]) == len(final["placing"]) == 3 and views[-1]["over"]
    v = CatanVecEnv(2, seed=5, n_players=3)
    assert v.spec.n_players == 3 and len(v.rewards(0)) == 3
    look, live = Lookahead(small_params(), samples=2, seconds=30), CatanEnv(n_players=3)
    live.reset(5)
    p, = live.to_act()
    PolicyAgent(look._search.params, think=look.think).act(live, p, random.Random(0))
    assert look.moves == 1 and not look.failed


def test_leaders_share_a_win():
    assert won([1.2, -0.3, -0.2, 0.1], 4).tolist() == [1, 0, 0, 0]
    assert won([0.43333, 0.43333, -0.433, -0.433], 4).tolist() == [0.5, 0.5, 0, 0]
    assert won([0.325, 0.325, -0.65], 3).tolist() == [0.5, 0.5, 0]
    assert won([0, 0, 0], 3).tolist() == [1 / 3] * 3


def test_each_table_gets_its_own_bot(tmp_path, monkeypatch):
    monkeypatch.setenv("LOOKAHEAD_SAMPLES", "0")
    client = TestClient(create_app(tmp_path, runs_dir=Path(__file__).parent.parent / "models"))
    for n, bot in ((3, "agent:catan-3p-v1/latest.npz"), (4, "agent:catan-v1/latest.npz")):
        bots = client.get("/api/play/bots", params={"game": GAME, "players": n}).json()
        assert [b["id"] for b in bots if b["kind"] == "agent"] == [bot]
        seats = [{"kind": "human", "name": "Ann"}] + [{"kind": "bot", "bot": bot}] * (n - 1)
        d = client.post("/api/play/new", json={"game": GAME, "seats": seats})
        assert d.status_code == 200, d.text
        view = client.get(f"/api/play/{d.json()['id']}/view", params={"seat": 0},
                          headers={"X-Play-Token": d.json()["token"]}).json()["view"]
        assert len(view["seats"]) == n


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


def test_guesses_keep_to_what_a_player_knows():
    env, v = played(3, 150), cc.VecEnv(8, 0, 0.0, 0.0)
    p, = env.to_act()
    real = env.game.view(0)["seats"]
    v.fork(env.game, 0, p, np.arange(8), np.arange(8))
    seen = np.empty((8, OBS_DIM), np.float32)
    v.observe_into(seen, np.arange(8), np.full(8, p))
    assert (seen == env.observe(p)).all()
    forks = [v.view(i)["seats"] for i in range(8)]
    assert all(f[p]["hand"] == real[p]["hand"] for f in forks)
    assert all(sum(f[q]["hand"]) == sum(real[q]["hand"]) for f in forks for q in range(N_PLAYERS))
    # and with no seat, nothing changes but the luck to come
    v.fork(env.game, 0, None, np.arange(8), np.arange(8))
    assert all(v.view(i) == env.game.view(0) for i in range(8))


def test_match():
    r = match(small_params(), "trader", 40, workers=1)
    assert r["win"] < 30


def test_review(monkeypatch):
    for k, n in (("CHANCES", 4), ("BLOCK", 4), ("FEW", 4), ("MANY", 8)):
        monkeypatch.setattr(analysis, k, n)
    env, at = CatanEnv(), range(30, 34)
    env.reset(4)
    rng, act, notes = random.Random(4), env.scripted("trader"), {}
    while not env.done:
        p, = env.to_act()
        a, i = act(env, p, rng), len(env.history)
        if i in at:
            notes[i] = {p: {"probs": {int(x): 0.3 for x in np.flatnonzero(env.legal_mask(p))[:3]}}}
        env.step({p: a})
    log = env.export_log(notes)
    log["review"] = {"steps": {str(q): [i for i in at if env.history[i][0] == q] for q in range(N_PLAYERS)}}
    real = analysis.Analyst._chances
    # playing every step out takes a minute: the first ones will do
    monkeypatch.setattr(analysis.Analyst, "_chances", lambda self, e: real(self, e) if len(e.history) < 3 else [0.25] * 4)
    *_, (done, block) = analysis.Analyst(small_params()).run(log)
    assert done == 1.0 and len(block["wins"]) == len(env.history) + 1
    assert all(abs(sum(x) - 1) < 1e-3 for x in block["wins"].values())
    assert block["wins"][str(len(env.history))][PLUGIN._placing(env.rewards())[0]] == 1.0
    assert block["moves"]
    for per in block["moves"].values():
        for moves in per.values():
            for win, loss, se in moves.values():
                assert 0 <= win <= 1 and loss >= 0 and se >= 0


# ------------------------------------------------------------------ the site
def test_replay(tmp_path):
    env = played(5)
    path = tmp_path / "g.json"
    path.write_text(json.dumps(env.export_log({0: {0: {"probs": {0: 0.25, 1: 0.75}, "value": 0.1}}}, players=["Ann", "Bot", "Cy", "Di"])))
    log = PLUGIN.load_log(path)
    views = PLUGIN.views(log)
    json.dumps(views)
    assert len(views) == len(env.history) + 1 and views[0]["marker"] == "Start" and views[-1]["over"]
    final = PLUGIN.final(log)
    total = next(r for r in final["rows"] if r.get("total"))
    parts = final["rows"][:final["rows"].index(total)]
    assert [sum(r["values"][p] for r in parts) for p in range(4)] == total["values"]
    assert PLUGIN.meta(log)["winner"].startswith(PLUGIN._names(log)[final["placing"][0]])
    rows = PLUGIN.annotations(log)[0]
    assert [m["node"] for m in rows[0]["moves"]] == [1, 0] and rows[0]["moves"][0]["label"].startswith("Settlement at ")


def test_only_people_put_offers_together_card_by_card():
    env = played(2, 40)
    rng, act = random.Random(1), env.scripted("trader")
    while True:
        p, = env.to_act()
        long = env.legal_mask(p) & ~env.bot_mask(p)
        if env.game.view(0)["phase"] == "main" and long.any():
            break
        env.step({p: act(env, p, rng)})
    assert set(np.flatnonzero(long)) <= set(range(GIVE, GET)) and env.wordy(GIVE) and not env.wordy(YES)


def test_events_and_labels_tell_what_happens():
    """Every kind of event and move turns up in a few games, and is told in words."""
    told, labels = set(), set()
    for seed in range(8):
        env = CatanEnv()
        env.reset(seed)
        rng = random.Random(seed)
        bots = [env.scripted(b) for b in ("random", "trader", "random", "trader")]
        while not env.done:
            p, = env.to_act()
            g = env.game.view(0)
            labels |= {PLUGIN.action_label(g, a).split()[0] for a in env.game.legal(0)}
            env.step({p: bots[p](env, p, rng)})
            told |= {e[0] for e in env.events[-1]}
            assert PLUGIN.play_events(None, env, 0) is not None
    assert told >= {"roll", "gain", "house", "city", "road", "discard", "robber", "steal", "buy", "play", "monopoly", "bank", "offer",
                    "yes", "no", "deal", "longestroad", "largestarmy", "win"}
    assert labels == {"Settlement", "City", "Road", "Robber", "Steal", "Discard", "Take", "All", "Roll", "Buy", "Play", "Bank:", "Offer",
                      "Ask", "Propose", "Drop", "Accept", "Refuse", "Swap", "End"}


def test_a_player_sees_only_their_own_cards():
    """Whatever is secret for a seat may change without changing what the seat is shown."""
    env = CatanEnv()
    env.reset(8)
    rng, act = random.Random(8), env.scripted("trader")
    stolen = bought = 0
    while not env.done:
        p, = env.to_act()
        env.step({p: act(env, p, rng)})
        for i, (what, q, a, b, _) in enumerate(env.events[-1]):
            for seat in (0, 1, 2, 3, None):
                shown = PLUGIN.play_view(env, seat, None, 0)["happened"][i][2]
                assert shown == (None if (what == "steal" and seat not in (q, b)) or (what == "buy" and seat != q) else a)
                text = " ".join(PLUGIN.play_events(None, env, seat))
                if what == "steal":
                    stolen += 1
                    assert ("stole a card" in text) == (seat not in (q, b))
                if what == "buy":
                    bought += 1
                    assert ("development card: " in text) == (seat == q)
        if env.done:
            break
        for seat in (0, None):
            v = PLUGIN.play_view(env, seat, None, 0)
            for q, x in enumerate(v["seats"]):
                own = q == seat
                assert (x["hand"] is not None) == own and (x["dev"] is not None) == own and (x["fresh"] is not None) == own
                assert own or x["points"] == x["open_points"]
                assert own or not any(w in " ".join(x["news"]) for w in ("Bought Knight", "Bought Victory", "Bought Mono"))
            assert isinstance(v["deck"], int) and "sure" not in v
    assert stolen and bought


def test_the_table_shows_corners_and_only_the_log_names_them():
    env = CatanEnv()
    env.reset(5)
    act, seen = env.scripted("trader"), set()
    rng = random.Random(5)
    while not env.done:
        v, log = PLUGIN.play_view(env, None, None, 0), PLUGIN.play_events(None, env, None)
        assert not any("settlement at" in e or "city at" in e for e in v["events"])
        seen |= {w for w in ("settlement at", "city at") for e in log if w in e}
        for q in v["seats"]:
            assert not q["news"] or q["news"][0].startswith("Rolled")
            assert v["turns"] or not q["news"]                 # the setup is on the board
            seen |= {"built" for x in q["news"] if x.startswith("Built ")}
        env.step({p: act(env, p, rng) for p in env.to_act()})
    assert seen == {"settlement at", "city at", "built"}


def test_a_past_view_is_the_view_it_was():
    env = CatanEnv()
    env.reset(5)
    rng, act, seen = random.Random(5), env.scripted("trader"), []
    while not env.done:
        for seat in (1, None):
            v = PLUGIN.play_view(env, seat, None, len(seen))
            v.pop("legal", None)
            seen.append((seat, pickle.dumps(PLUGIN.play_snapshot(env)), v))
        p, = env.to_act()
        env.step({p: act(env, p, rng)})
    for i, (seat, snap, v) in enumerate(seen):
        assert PLUGIN.play_past_view(pickle.loads(snap), seat, None, i) == v


def test_moves_in_the_renderers_terms():
    starts = (HOUSE, CITY, ROAD, ROBBER, STEAL, RES, ROLL, BUY, PLAY, BANK, GIVE, GET, PROPOSE, CANCEL, YES, NO, PICK, END, QUICK)
    kinds = [PLUGIN._move(a, 1, 4)["kind"] for a in starts]
    assert kinds == ["house", "city", "road", "robber", "steal", "res", "roll", "buy", "play", "bank", "give", "get", "propose", "cancel",
                     "yes", "no", "pick", "end", "quick"]
    assert PLUGIN._move(BANK + 4, 1, 4) == {"index": BANK + 4, "kind": "bank", "give": 1, "get": 0}
    assert [PLUGIN._move(PICK + k, 2, 4)["seat"] for k in range(3)] == [3, 0, 1]
    assert [PLUGIN._move(PICK + k, 2, 3)["seat"] for k in range(2)] == [0, 1]


def test_a_game_on_the_site(tmp_path):
    save_npz(tmp_path / "runs/tiny/latest.npz", small_params(), {"game": GAME, "net": {}, "total_games": 1})
    client = TestClient(create_app(tmp_path / "logs", runs_dir=tmp_path / "runs"))
    bots = [b["id"] for b in client.get("/api/play/bots", params={"game": GAME}).json()]
    assert bots == ["agent:tiny/latest.npz", *cc.BOT_NAMES]
    r = client.post("/api/play/new", json={"game": GAME, "seats": [
        {"kind": "human", "name": "Ann"}, {"kind": "bot", "bot": "builder"}, {"kind": "bot", "bot": "trader"}, {"kind": "bot", "bot": "builder"}]}).json()
    sid, auth, rng = r["id"], {"X-Play-Token": r["token"]}, random.Random(1)
    while True:
        d = client.get(f"/api/play/{sid}/view", params={"seat": 0}, headers=auth).json()
        if d["status"]["done"]:
            break
        r = client.post(f"/api/play/{sid}/act", json={"seat": 0, "action_index": rng.choice(d["view"]["legal"])["index"]}, headers=auth)
        assert r.status_code == 200, r.text
    log = client.get(f"/api/logs/{d['status']['log_path']}").json()
    assert log["renderer"].endswith("catan.js") and log["review"]["players"][0]["name"].endswith("Ann")
    assert client.get(f"/rules/{GAME}").status_code == 200
    assert client.get(f"/api/games/{GAME}/reference").json()["edges"] == json.loads(json.dumps(ISLAND["edges"]))
