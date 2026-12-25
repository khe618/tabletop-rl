"""Play mode: the session API, bots acting server-side, saved logs, and --
most important -- that a seat's view never shows what that seat may not know."""

from __future__ import annotations

import json
import random
import re
from collections import Counter
from pathlib import Path
from unittest import mock

import numpy as np
import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

from tabletop_rl.games.seven_wonders.engine.state import CARDS  # noqa: E402
from tabletop_rl.games.seven_wonders.env import OBS_DIM  # noqa: E402
from tabletop_rl.games.seven_wonders.engine.game import ACTION_SIZE  # noqa: E402
from tabletop_rl.rl.agents import save_npz  # noqa: E402
from tabletop_rl.ui.app import create_app  # noqa: E402

GAME = "seven_wonders"
POWER_SETUP = {"wonders": ["babylon", "halikarnassos", "olympia"], "sides": ["night", "day", "day"]}


@pytest.fixture(scope="module")
def runs_dir(tmp_path_factory):
    """A runs directory with one tiny random agent (no dependency on real runs)."""
    root = tmp_path_factory.mktemp("runs")
    rng = np.random.default_rng(0)
    h = 16
    params = {"trunk": [(rng.normal(0, 0.05, (OBS_DIM, h)).astype(np.float32), np.zeros(h, np.float32))],
              "pi": (rng.normal(0, 0.05, (h, ACTION_SIZE)).astype(np.float32), np.zeros(ACTION_SIZE, np.float32)),
              "v": (rng.normal(0, 0.05, (h, 1)).astype(np.float32), np.zeros(1, np.float32))}
    meta = {"net": {"obs_dim": OBS_DIM, "action_dim": ACTION_SIZE, "hidden": [h]}, "game": GAME,
            "env_kwargs": {}, "iteration": 7, "total_games": 1}
    save_npz(root / "tiny" / "latest.npz", params, meta)
    save_npz(root / "tiny" / "ckpt_0005.npz", params, {**meta, "iteration": 5})
    return root


@pytest.fixture()
def app(tmp_path, runs_dir):
    return create_app(tmp_path / "logs", runs_dir=runs_dir)


@pytest.fixture()
def client(app):
    return TestClient(app)


AGENT = "agent:tiny/latest.npz"


def new_game(client, seats, seed=3, options=None):
    """A hot-seat game. The API never takes a seed; ``seed`` fixes the deal
    through the server's own random draw."""
    body = {"game": GAME, "seats": seats}
    if options:
        body["options"] = options
    with mock.patch("tabletop_rl.ui.play.random_seed", lambda: seed):
        r = client.post("/api/play/new", json=body)
    assert r.status_code == 200, r.text
    return r.json()


def tok(d):
    """Headers carrying the game's secret (from the POST /api/play/new reply)."""
    return {"X-Play-Token": d["token"]}


def choices(view, seat):
    """Every action index the view offers ``seat`` now."""
    me = view["players"][seat]
    if view["decision"]["kind"] == "pay":
        return [o["index"] for o in me.get("pay_options", [])]
    return [e["index"] for e in me.get("legal", [])]


# --------------------------------------------------------------------------- #
# Catalog
# --------------------------------------------------------------------------- #
def test_games_and_bots(client):
    games = client.get("/api/play/games").json()
    assert games[0] == {"name": GAME, "title": "7 Wonders (2nd ed.)", "n_players": 3}   # the featured game first
    assert {"name": "ticket_to_ride", "title": "Ticket to Ride", "n_players": 3} in games
    bots = client.get("/api/play/bots", params={"game": GAME}).json()
    ids = [b["id"] for b in bots]
    assert ids[:2] == ["agent:tiny/latest.npz", "agent:tiny/ckpt_0005.npz"]
    assert {"greedy", "military", "random"} <= set(ids)
    assert bots[0]["iteration"] == 7 and "latest" in bots[0]["label"]
    assert client.get("/api/play/bots", params={"game": "chess"}).status_code == 400


# --------------------------------------------------------------------------- #
# Flow
# --------------------------------------------------------------------------- #
def test_all_bot_game_finishes_and_is_logged(client, app):
    d = new_game(client, [{"kind": "bot", "bot": AGENT}, {"kind": "bot", "bot": "greedy"},
                          {"kind": "bot", "bot": "military", "name": "Ares"}])
    assert d["done"] and d["log_path"].startswith("play/") and d["final"]
    # <stamp>_<names>_seed<seed>_<8 random hex>.json: the path cannot be guessed
    assert re.fullmatch(r"play/\d{8}-\d{6}_[A-Za-z0-9-]+_seed3_[0-9a-f]{8}\.json", d["log_path"]), d["log_path"]
    assert d["renderer"].endswith("seven_wonders.js") and d["context"]["seats"][2]["bot"] == "Ares"
    raw = json.loads((app.state.store.root / d["log_path"]).read_text(encoding="utf-8"))
    assert raw["version"] == 2 and raw["seed"] == 3 and raw["game"] == GAME and raw["mode"] == "play"
    assert [s["kind"] for s in raw["seats"]] == ["bot"] * 3 and raw["bots"][2] == "Ares"
    # the agent seat annotated every decision it took; scripted seats none
    assert raw["annotations"] and all(set(per) == {"0"} for per in raw["annotations"].values())
    # it opens in replay mode
    listed = {e["path"]: e for e in client.get("/api/logs").json()}
    assert d["log_path"] in listed and listed[d["log_path"]]["annotated"]
    rep = client.get(f"/api/logs/{d['log_path']}").json()
    assert rep["final"]["placing"] == d["final"]["placing"]
    assert rep["annotations"]


def test_human_flow_and_rejections(client):
    d = new_game(client, [{"kind": "human", "name": "Me"}, {"kind": "bot", "bot": AGENT},
                          {"kind": "bot", "bot": "greedy"}], seed=11)
    sid = d["id"]
    h = tok(d)
    assert d["waiting"] == [0] and not d["done"] and d["step"] == 0
    assert client.get("/api/play/nope/view", params={"seat": 0}, headers=h).status_code == 404
    v = client.get(f"/api/play/{sid}/view", params={"seat": 0}, headers=h).json()
    legal = choices(v["view"], 0)
    assert legal
    illegal = next(i for i in range(ACTION_SIZE) if i not in legal)
    act = lambda seat, i: client.post(f"/api/play/{sid}/act", json={"seat": seat, "action_index": i}, headers=h)  # noqa: E731
    assert act(0, illegal).status_code == 400
    assert act(1, legal[0]).status_code == 400          # a bot seat
    assert act(0, -1).status_code == 400
    assert act(5, legal[0]).status_code == 400
    assert client.post(f"/api/play/{sid}/act", json={"seat": 0}, headers=h).status_code == 400
    rng = random.Random(0)
    steps = 0
    while True:
        st = client.get(f"/api/play/{sid}").json()
        if st["done"]:
            break
        assert st["waiting"] == [0]   # the bots never keep the human waiting
        v = client.get(f"/api/play/{sid}/view", params={"seat": 0}, headers=h).json()
        r = act(0, rng.choice(choices(v["view"], 0)))
        assert r.status_code == 200, r.text
        steps += 1
    assert steps >= 18
    assert st["log_path"] and st["final"]["rows"]
    assert act(0, legal[0]).status_code == 409
    rep = client.get(f"/api/logs/{st['log_path']}").json()
    ann_seats = {row["seat"] for rows in rep["annotations"].values() for row in rows}
    assert ann_seats == {0, 1}   # the agent, and its review of the person; not the scripted bot
    assert "Me" in rep["meta"]["players"][0]


def test_bad_new_game_requests(client):
    bad = [
        {"game": GAME, "seats": [{"kind": "human"}] * 2},
        {"game": GAME, "seats": [{"kind": "human"}, {"kind": "bot", "bot": "nobody"}, {"kind": "human"}]},
        {"game": GAME, "seats": [{"kind": "alien"}] * 3},
        {"game": GAME, "seats": [{"kind": "bot", "bot": "agent:../../pyproject.toml"}] + [{"kind": "human"}] * 2},
        {"game": GAME, "seats": [{"kind": "human"}] * 3, "seed": "x"},
        {"game": GAME, "seats": [{"kind": "human"}] * 3, "seed": 3},     # nobody picks the deal
        {"game": GAME, "seats": [{"kind": "human"}] * 3, "seed": None},
        {"game": "chess", "seats": [{"kind": "human"}] * 3},
        {"game": GAME, "seats": "me"},
    ]
    for body in bad:
        assert client.post("/api/play/new", json=body).status_code == 400, body


# --------------------------------------------------------------------------- #
# Hidden information
# --------------------------------------------------------------------------- #
def _check_view(resp: dict, env, seat: int, seen: Counter) -> None:
    s = env.state
    view = resp["view"]
    n = s.n_players
    kind = s.pending.kind
    seen[kind] += 1
    if kind == "pay":
        seen["pay_as_payer" if seat in s.pending.players else "pay_as_other"] += 1
    searching = kind == "discard_build" and seat in s.pending.players
    for q, pl in enumerate(view["players"]):
        if q == seat:
            assert pl["hand"] == list(s.hands[seat])
            continue
        assert pl["hand"] == [] and pl["hand_count"] == len(s.hands[q])
        for k in ("held", "held_card", "pay_options", "discard_options", "legal", "blocked"):
            assert k not in pl, (k, q)
        assert pl["next"] is None
        assert all(c is None for c in pl["wonder_cards"])
        if kind == "pay":   # nobody else can tell who is paying
            assert pl["pending"] != "pay"
    if kind == "pay" and seat not in s.pending.players:
        assert view["decision"]["kind"] != "pay"
    if not searching:
        assert view["discard"] == []
    # the seat's own discards are known to it; everything else below is not
    own_disc = set(env._own_disc[seat])
    hidden = set()
    for q in range(n):
        if q != seat:
            hidden |= set(s.hands[q]) | set(s.wonder_cards[q])
    if not searching:
        hidden |= set(s.discard) - own_disc
    text = json.dumps(resp)
    for cid in hidden:
        assert f'"{cid}"' not in text, (cid, kind, seat)
    public_names = {CARDS[c].name for q in range(n) for c in s.cities[q]}
    public_names |= {CARDS[c].name for c in list(s.hands[seat]) + list(s.wonder_cards[seat]) + list(own_disc)}
    if searching:
        public_names |= {CARDS[c].name for c in s.discard}
    words = "\n".join(resp["history"] + view["events"] + [e for pl in view["players"] for e in pl["events"]])
    for name in sorted(public_names, key=len, reverse=True):   # "Siege Workshop" is not "Workshop"
        words = words.replace(name, "#")
    for cid in hidden:
        name = CARDS[cid].name
        if name not in public_names:
            assert name not in words, (name, kind, seat)
    # what the seat is offered is exactly what the engine allows
    if seat in s.pending.players and not resp["status"]["done"]:
        mask = env.legal_mask(seat)
        assert sorted(choices(view, seat)) == sorted(np.flatnonzero(mask).tolist())


def test_views_hide_other_seats_information(client, app):
    seen: Counter = Counter()
    for g, seed in enumerate((21, 22, 23, 24)):
        sides = ["night", "day" if g % 2 else "night", "day"]
        d = new_game(client, [{"kind": "human", "name": "Ann"}, {"kind": "human", "name": "Bob"},
                              {"kind": "bot", "bot": AGENT}], seed=seed,
                     options={**POWER_SETUP, "sides": sides})
        sid = d["id"]
        h = tok(d)
        sess = app.state.play.sessions[sid]
        rng = random.Random(seed)
        while True:
            st = client.get(f"/api/play/{sid}").json()
            views = {p: client.get(f"/api/play/{sid}/view", params={"seat": p}, headers=h).json()
                     for p in range(3)}
            for p, resp in views.items():
                _check_view(resp, sess.env, p, seen)
            if st["done"]:
                break
            p = st["waiting"][0]
            r = client.post(f"/api/play/{sid}/act",
                            json={"seat": p, "action_index": rng.choice(choices(views[p]["view"], p))},
                            headers=h)
            assert r.status_code == 200, r.text
            # after one human chose, the other's view still shows no trace of it
            st2 = r.json()
            if not st2["done"] and st2["chosen"]:
                assert p in st2["chosen"]
                other = client.get(f"/api/play/{sid}/view", params={"seat": 1 - p}, headers=h).json()
                _check_view(other, sess.env, 1 - p, seen)
                assert json.dumps(other["view"]) == json.dumps(views[1 - p]["view"])
    assert {"pick", "pay", "pay_as_payer", "pay_as_other", "discard_build", "seventh", "done"} <= set(seen), seen


# --------------------------------------------------------------------------- #
# The session token
# --------------------------------------------------------------------------- #
def test_view_and_act_need_the_token(client, app):
    d = new_game(client, [{"kind": "human", "name": "Me"}, {"kind": "bot", "bot": "greedy"},
                          {"kind": "bot", "bot": "random"}], seed=5)
    sid, token = d["id"], d["token"]
    assert isinstance(token, str) and len(token) >= 20
    assert app.state.play.sessions[sid].token == token
    other = new_game(client, [{"kind": "human"}, {"kind": "bot", "bot": "greedy"},
                              {"kind": "bot", "bot": "random"}], seed=5)
    assert other["token"] != token
    view = f"/api/play/{sid}/view"
    for headers in ({}, {"X-Play-Token": ""}, {"X-Play-Token": "nope"},
                    {"X-Play-Token": token[:-1]}, tok(other)):
        assert client.get(view, params={"seat": 0}, headers=headers).status_code == 403, headers
        r = client.post(f"/api/play/{sid}/act", json={"seat": 0, "action_index": 0}, headers=headers)
        assert r.status_code == 403, headers
    v = client.get(view, params={"seat": 0}, headers=tok(d))
    assert v.status_code == 200 and "token" not in json.dumps(v.json()["status"])
    r = client.post(f"/api/play/{sid}/act", json={"seat": 0, "action_index": choices(v.json()["view"], 0)[0]},
                    headers=tok(d))
    assert r.status_code == 200 and token not in r.text
    # the public status never carries the token
    g = client.get(f"/api/play/{sid}")
    assert g.status_code == 200 and "token" not in g.json() and token not in g.text


def test_seed_is_random_large_and_hidden_until_the_game_is_over(client, app):
    d = client.post("/api/play/new", json={"game": GAME, "seats": [
        {"kind": "human", "name": "Me"}, {"kind": "bot", "bot": "greedy"}, {"kind": "bot", "bot": "random"}]}).json()
    sid, h = d["id"], tok(d)
    seed = app.state.play.sessions[sid].seed
    assert seed.bit_length() > 31   # 53 random bits: no searching for the deal that fits a hand
    assert "seed" not in d and "seed" not in client.get(f"/api/play/{sid}").json()
    rng = random.Random(0)
    while True:
        v = client.get(f"/api/play/{sid}/view", params={"seat": 0}, headers=h).json()
        if v["status"]["done"]:
            break
        assert "seed" not in v["status"]
        r = client.post(f"/api/play/{sid}/act", headers=h,
                        json={"seat": 0, "action_index": rng.choice(choices(v["view"], 0))})
        assert r.status_code == 200 and ("seed" in r.json()) == r.json()["done"]
    st = client.get(f"/api/play/{sid}").json()
    assert st["done"] and st["seed"] == seed
    rep = client.get(f"/api/logs/{st['log_path']}")
    assert rep.status_code == 200 and rep.json()["meta"]["seed"] == seed


def test_a_finished_game_is_reviewed(client, app):
    """The default agent goes over the person's decisions; nothing shows before the end."""
    d = new_game(client, [{"kind": "human", "name": "Ana"}, {"kind": "bot", "bot": "greedy"},
                          {"kind": "bot", "bot": AGENT}])
    made = 0
    while True:
        v = client.get(f"/api/play/{d['id']}/view?seat=0", headers=tok(d)).json()
        if v["status"]["done"]:
            break
        assert v["status"]["reviewed"] == [] and "review" not in v["view"]
        r = client.post(f"/api/play/{d['id']}/act", headers=tok(d),
                        json={"seat": 0, "action_index": choices(v["view"], 0)[0]})
        assert r.status_code == 200, r.text
        made += 1
    assert v["status"]["reviewed"] == [0]
    log = client.get(f"/api/logs/{v['status']['log_path']}").json()
    assert log["review"]["by"] == AGENT
    (p,) = log["review"]["players"]
    assert p["seat"] == 0 and "Ana" in p["name"]
    assert 0 <= p["agreed"] <= p["decisions"] <= made
    rows = [(int(i), r) for i, per in log["annotations"].items() for r in per if r.get("review")]
    assert len(rows) == made and all(r["seat"] == 0 for _, r in rows)
    assert all(sum(m["chosen"] for m in r["moves"]) == 1 for _, r in rows)
    gaps = [x["best"]["p"] - x["played"]["p"] for x in p["apart"]]
    assert gaps == sorted(gaps, reverse=True) and all(g >= 0.1 for g in gaps)
    listed = next(e for e in client.get("/api/logs").json() if e["path"] == log["path"])
    assert listed["review"][0]["decisions"] == p["decisions"] and listed["closest"]["seat"] == 2


def test_a_game_goes_on_without_a_reviewer(tmp_path, runs_dir):
    """No trained agent, or one that fails: the game still plays and saves."""
    from tabletop_rl.rl.agents import PolicyAgent
    for runs, broken in ((tmp_path / "none", False), (runs_dir, True)):
        app = create_app(tmp_path / f"logs{broken}", runs_dir=runs)
        c = TestClient(app)
        d = new_game(c, [{"kind": "human"}, {"kind": "bot", "bot": "greedy"}, {"kind": "bot", "bot": "greedy"}])
        with mock.patch.object(PolicyAgent, "act_annotated", side_effect=RuntimeError) if broken else mock.MagicMock():
            while not (v := c.get(f"/api/play/{d['id']}/view?seat=0", headers=tok(d)).json())["status"]["done"]:
                assert c.post(f"/api/play/{d['id']}/act", headers=tok(d),
                              json={"seat": 0, "action_index": choices(v["view"], 0)[0]}).status_code == 200
        assert v["status"]["reviewed"] == []
        assert c.get(f"/api/logs/{v['status']['log_path']}").json()["review"] is None


def test_review_summary():
    from tabletop_rl.ui.review import review_of
    row = lambda seat, *ps: {"seat": seat, "moves": [{"label": f"m{i}", "p": p, "chosen": i == 0}  # noqa: E731
                                                     for i, p in enumerate(ps)]}
    rows = {0: [row(0, .2, .8), row(1, .9, .1)], 1: [row(0, .5, .5)], 2: [row(0, 1.0)], 3: [row(0, .05, .95)]}
    r = review_of({"review": {"by": "x", "steps": {"0": [0, 1, 2, 3, 9]}}}, rows, ["Ana", "Bo"])
    (p,) = r["players"]
    assert (p["name"], p["decisions"], p["agreed"]) == ("Ana", 3, 1)      # forced moves don't count; a tie agrees
    assert [d["step"] for d in p["apart"]] == [3, 0] and p["costly"] == [] and p["judged"] == 0
    assert "review" not in rows[0][1]
    assert review_of({}, rows, []) is None


def test_review_marks_what_a_move_cost_not_how_likely_it_was():
    from tabletop_rl.ui.review import add_worth, review_of
    row = lambda *ps: [{"seat": 0, "moves": [{"label": f"m{i}", "action": i, "p": p, "chosen": i == 0}  # noqa: E731
                                             for i, p in enumerate(ps)]}]
    rows = {0: row(.05, .95), 1: row(.5, .5), 2: row(.05, .95), 3: row(.1, .9), 4: row(.1, .9)}
    moves = {"0": {"0": {"0": [.50, 0, 0], "1": [.49, .01, .02]}},       # unlikely, but as good
             "1": {"0": {"0": [.30, .20, .04], "1": [.50, 0, 0]}},       # a toss-up for the bot, but costly
             "2": {"0": {"0": [.40, .08, .05], "1": [.48, 0, 0]}},       # can't be told from luck
             "3": {"0": {"0": [.47, .03, .01], "1": [.50, 0, 0]}}}       # clear, but tiny
    add_worth(rows, {"moves": moves})
    (p,) = review_of({"review": {"by": "x", "steps": {"0": [0, 1, 2, 3, 4]}}}, rows, ["Ana"])["players"]
    assert [d["step"] for d in p["costly"]] == [1] and p["costly"][0]["loss"] == .20
    assert p["costly"][0]["better"]["label"] == "m1" and p["judged"] == 4
