"""Online rooms: the lobby and game API, seat / host tokens, hidden
information (seat views and the spectator view), the public-server limits,
replacing an away player with a bot, and the WebSocket hub with presence."""

from __future__ import annotations

import json
import random
from collections import Counter

import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402
from starlette.websockets import WebSocketDisconnect  # noqa: E402

from tabletop_rl.games.seven_wonders.engine.state import CARDS  # noqa: E402
from tabletop_rl.ui import rooms as rooms_mod  # noqa: E402
from tabletop_rl.ui.app import create_app  # noqa: E402
from test_play import AGENT, GAME, POWER_SETUP, _check_view, choices, runs_dir  # noqa: E402,F401


class Clock:
    def __init__(self, t: float = 1_000_000.0):
        self.t = t

    def __call__(self) -> float:
        return self.t


@pytest.fixture()
def app(tmp_path, runs_dir):  # noqa: F811
    a = create_app(tmp_path / "logs", runs_dir=runs_dir)
    a.state.rooms.clock = Clock()
    return a


@pytest.fixture()
def client(app):
    return TestClient(app)


@pytest.fixture()
def clock(app):
    return app.state.rooms.clock


def seat_h(token):
    return {"X-Seat-Token": token}


def host_h(token):
    return {"X-Host-Token": token}


def create(client, name="Ann", ip=None, **body):
    headers = {"X-Forwarded-For": ip} if ip else {}
    r = client.post("/api/rooms", json={"game": GAME, "name": name, **body}, headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


def join(client, rid, seat, name):
    r = client.post(f"/api/rooms/{rid}/join", json={"seat": seat, "name": name})
    assert r.status_code == 200, r.text
    return r.json()["seat_token"]


def three_humans(client, **body):
    """A started room: Ann (host, seat 0), Bob, Cy. Returns (rid, host, [seat tokens])."""
    d = create(client, **body)
    rid = d["room"]["id"]
    toks = [d["seat_token"], join(client, rid, 1, "Bob"), join(client, rid, 2, "Cy")]
    r = client.post(f"/api/rooms/{rid}/start", headers=host_h(d["host_token"]))
    assert r.status_code == 200, r.text
    return rid, d["host_token"], toks


# --------------------------------------------------------------------------- #
# Hidden information: the spectator
# --------------------------------------------------------------------------- #
def _check_spectator(resp: dict, env, seen: Counter) -> None:
    s = env.state
    view = resp["view"]
    n = s.n_players
    assert resp["you"] is None and view["you"] is None
    kind = s.pending.kind
    seen["spectator_" + kind] += 1
    for q, pl in enumerate(view["players"]):
        assert pl["hand"] == [] and pl["hand_count"] == len(s.hands[q])
        for k in ("held", "held_card", "pay_options", "discard_options", "legal", "blocked"):
            assert k not in pl, (k, q)
        assert pl["next"] is None
        assert all(c is None for c in pl["wonder_cards"])
        if kind == "pay":
            assert pl["pending"] != "pay"
    assert view["decision"]["kind"] != "pay"
    assert view["discard"] == []
    hidden = set(s.discard)
    for q in range(n):
        hidden |= set(s.hands[q]) | set(s.wonder_cards[q])
    text = json.dumps(resp)
    for k in ('"legal"', '"pay_options"', '"blocked"'):
        assert k not in text, k
    if not resp["status"]["done"]:
        assert '"seed"' not in text   # the seed determines every hand
    for cid in hidden:
        assert f'"{cid}"' not in text, (cid, kind)
    public_names = {CARDS[c].name for q in range(n) for c in s.cities[q]}
    words = "\n".join(resp["history"] + view["events"] + [e for pl in view["players"] for e in pl["events"]])
    for name in sorted(public_names, key=len, reverse=True):
        words = words.replace(name, "#")
    for cid in hidden:
        name = CARDS[cid].name
        if name not in public_names:
            assert name not in words, (name, kind)


# --------------------------------------------------------------------------- #
# A full game through the API
# --------------------------------------------------------------------------- #
def test_three_humans_play_a_room_game_to_the_end(client, app):
    seen: Counter = Counter()
    for g, seed in enumerate((21, 22, 23, 24)):
        sides = ["night", "day" if g % 2 else "night", "day"]
        d = create(client, seed=seed, options={**POWER_SETUP, "sides": sides})
        rid, host = d["room"]["id"], d["host_token"]
        assert d["seat"] == 0 and d["room"]["you"] == 0 and d["room"]["host"]
        assert d["room"]["state"] == "lobby" and [s["kind"] for s in d["room"]["seats"]] == ["human", "open", "open"]
        toks = [d["seat_token"], join(client, rid, 1, "Bob"), join(client, rid, 2, "Cy")]
        assert len(set(toks + [host])) == 4
        assert client.get(f"/api/rooms/{rid}/view").status_code == 409     # not started
        r = client.post(f"/api/rooms/{rid}/start", headers=host_h(host))
        assert r.status_code == 200 and r.json()["state"] == "playing"
        # the room's session is not a hot-seat game
        assert app.state.play.sessions == {}
        sess = app.state.rooms.rooms[rid].session
        assert client.get(f"/api/play/{sess.id}").status_code == 404
        rng = random.Random(seed)
        version = r.json()["version"]
        while True:
            room = client.get(f"/api/rooms/{rid}").json()
            assert room["version"] >= version
            version = room["version"]
            views = {p: client.get(f"/api/rooms/{rid}/view", headers=seat_h(toks[p])).json() for p in range(3)}
            for p, resp in views.items():
                assert resp["you"] == p and resp["version"] == version
                _check_view(resp, sess.env, p, seen)
            _check_spectator(client.get(f"/api/rooms/{rid}/view").json(), sess.env, seen)
            if room["state"] == "over":
                break
            assert room["status"] and "seed" not in room["status"] and room["seed"] is None
            p = room["status"]["waiting"][0]
            r = client.post(f"/api/rooms/{rid}/act", headers=seat_h(toks[p]),
                            json={"action_index": rng.choice(choices(views[p]["view"], p))})
            assert r.status_code == 200, r.text
            assert r.json()["version"] > version
        st = room["status"]
        assert st["done"] and room["log_path"] == st["log_path"] and st["final"]["rows"]
        assert room["seed"] == seed      # public once the game is over
        rep = client.get(f"/api/logs/{room['log_path']}")
        assert rep.status_code == 200 and "Bob" in rep.json()["meta"]["players"][1]
        assert client.post(f"/api/rooms/{rid}/act", headers=seat_h(toks[0]),
                           json={"action_index": 0}).status_code == 409
    assert {"pick", "pay", "pay_as_payer", "pay_as_other", "discard_build", "seventh"} <= set(seen), seen
    assert {"spectator_pick", "spectator_pay", "spectator_discard_build", "spectator_seventh"} <= set(seen), seen


def test_lobby_with_bots_and_options(client, app):
    d = create(client)
    rid, host = d["room"]["id"], d["host_token"]
    H = host_h(host)
    r = client.post(f"/api/rooms/{rid}/seats/1", json={"kind": "bot", "bot": AGENT}, headers=H)
    assert r.status_code == 200 and r.json()["seats"][1]["kind"] == "bot"
    assert r.json()["seats"][1]["bot"] == AGENT and "tiny" in r.json()["seats"][1]["name"]
    assert client.post(f"/api/rooms/{rid}/seats/2", json={"kind": "bot", "bot": "nobody"}, headers=H).status_code == 400
    assert client.post(f"/api/rooms/{rid}/seats/2", json={"kind": "human"}, headers=H).status_code == 400
    assert client.post(f"/api/rooms/{rid}/seats/7", json={"kind": "open"}, headers=H).status_code == 400
    assert client.post(f"/api/rooms/{rid}/start", headers=H).status_code == 409   # seat 2 open
    assert client.post(f"/api/rooms/{rid}/options", json={"options": {"wonders": ["atlantis"] * 3}},
                       headers=H).status_code == 400
    assert client.post(f"/api/rooms/{rid}/options", json={"seed": "x"}, headers=H).status_code == 400
    r = client.post(f"/api/rooms/{rid}/options", json={"options": POWER_SETUP, "seed": 9}, headers=H)
    assert r.status_code == 200 and r.json()["options"] == POWER_SETUP and r.json()["seed"] == 9
    # only the host sees a chosen seed before the game ends
    assert client.get(f"/api/rooms/{rid}").json()["seed"] is None
    assert client.get(f"/api/rooms/{rid}", headers=H).json()["seed"] == 9
    assert client.post(f"/api/rooms/{rid}/seats/2", json={"kind": "bot", "bot": "greedy"}, headers=H).status_code == 200
    v0 = client.get(f"/api/rooms/{rid}").json()["version"]
    r = client.post(f"/api/rooms/{rid}/start", headers=H)
    assert r.status_code == 200 and r.json()["version"] > v0
    room = r.json()
    assert room["state"] == "playing" and room["status"]["waiting"] == [0]
    assert room["context"]["seats"][0]["bot"] == "Ann"
    assert client.post(f"/api/rooms/{rid}/start", headers=H).status_code == 409
    assert client.post(f"/api/rooms/{rid}/options", json={"seed": 1}, headers=H).status_code == 409
    assert client.post(f"/api/rooms/{rid}/seats/1", json={"kind": "bot", "bot": "greedy"}, headers=H).status_code == 409
    assert client.post(f"/api/rooms/{rid}/join", json={"seat": 1, "name": "Zed"}).status_code == 409
    # a game with bots plays to the end with one human
    rng = random.Random(1)
    while room["state"] == "playing":
        v = client.get(f"/api/rooms/{rid}/view", headers=seat_h(d["seat_token"])).json()
        r = client.post(f"/api/rooms/{rid}/act", headers=seat_h(d["seat_token"]),
                        json={"action_index": rng.choice(choices(v["view"], 0))})
        assert r.status_code == 200, r.text
        room = r.json()
    assert room["state"] == "over" and room["log_path"]


def test_join_rules_and_names(client):
    d = create(client, name="  An\x00n\u200b \n ")
    rid = d["room"]["id"]
    assert d["room"]["seats"][0]["name"] == "Ann"
    for name in ("", "   ", "\x01\x02", None):
        assert client.post(f"/api/rooms/{rid}/join", json={"seat": 1, "name": name}).status_code == 400
    assert client.post("/api/rooms", json={"game": GAME, "name": ""}).status_code == 400
    assert client.post(f"/api/rooms/{rid}/join", json={"seat": 0, "name": "Bob"}).status_code == 409   # taken
    assert client.post(f"/api/rooms/{rid}/join", json={"seat": 3, "name": "Bob"}).status_code == 400
    assert client.post(f"/api/rooms/{rid}/join", json={"seat": "1", "name": "Bob"}).status_code == 400
    r = client.post(f"/api/rooms/{rid}/join", json={"seat": 1, "name": "B" * 60})
    assert r.status_code == 200 and r.json()["seat"] == 1 and r.json()["room"]["you"] == 1
    assert r.json()["room"]["seats"][1]["name"] == "B" * 24
    assert client.post(f"/api/rooms/{rid}/join", json={"seat": 1, "name": "Cy"}).status_code == 409
    assert client.get("/api/rooms/nope").status_code == 404
    assert client.post("/api/rooms/nope/join", json={"seat": 1, "name": "x"}).status_code == 404
    for bad in ({"game": "chess", "name": "x"}, {"game": GAME, "name": "x", "seed": "1"},
                {"game": GAME, "name": "x", "options": []}, {"game": GAME, "name": "x", "options": {"bogus": 1}}):
        assert client.post("/api/rooms", json=bad).status_code == 400, bad


# --------------------------------------------------------------------------- #
# Tokens
# --------------------------------------------------------------------------- #
def test_tokens_guard_every_private_endpoint(client, app):
    rid, host, toks = three_humans(client, seed=4)
    other = create(client, name="Eve")
    bad_seat = [{}, seat_h(""), seat_h("nope"), seat_h(toks[0][:-1]), seat_h(other["seat_token"]),
                seat_h(host), seat_h(other["host_token"])]
    for h in bad_seat[2:]:   # a wrong token is refused, not taken as a spectator (none / empty is one)
        assert client.get(f"/api/rooms/{rid}/view", headers=h).status_code == 403, h
    for h in bad_seat:
        r = client.post(f"/api/rooms/{rid}/act", json={"action_index": 0}, headers=h)
        assert r.status_code == 403, h
    # a seat's token shows that seat only: seat 1's token never shows seat 0's hand
    sess = app.state.rooms.rooms[rid].session
    v1 = client.get(f"/api/rooms/{rid}/view", headers=seat_h(toks[1])).json()
    assert v1["you"] == 1
    _check_view(v1, sess.env, 1, Counter())
    # acting with seat 1's token acts for seat 1
    r = client.post(f"/api/rooms/{rid}/act", headers=seat_h(toks[1]),
                    json={"action_index": choices(v1["view"], 1)[0]})
    assert r.status_code == 200 and r.json()["status"]["chosen"] == [1]
    assert client.post(f"/api/rooms/{rid}/act", headers=seat_h(toks[1]),
                       json={"action_index": choices(v1["view"], 1)[0]}).status_code == 400   # already chose
    # host-only endpoints refuse everyone but the host
    host_only = [("post", f"/api/rooms/{rid}/seats/1", {"kind": "open"}),
                 ("post", f"/api/rooms/{rid}/options", {"seed": 1}),
                 ("post", f"/api/rooms/{rid}/start", None),
                 ("post", f"/api/rooms/{rid}/replace/1", {"bot": "greedy"})]
    for _, url, body in host_only:
        for h in ({}, host_h(""), host_h("nope"), host_h(toks[0]), host_h(other["host_token"]),
                  seat_h(host)):
            r = client.post(url, json=body or {}, headers=h)
            assert r.status_code == 403, (url, h)
    # GET reports who you are, never a token
    g = client.get(f"/api/rooms/{rid}", headers={**seat_h(toks[2]), **host_h(host)})
    assert g.json()["you"] == 2 and g.json()["host"] is True
    g = client.get(f"/api/rooms/{rid}", headers={**seat_h("nope"), **host_h(toks[0])})
    assert g.json()["you"] is None and g.json()["host"] is False
    texts = [client.get(f"/api/rooms/{rid}", headers={**seat_h(t), **host_h(host)}).text for t in toks]
    texts += [client.get(f"/api/rooms/{rid}/view", headers=seat_h(t)).text for t in toks]
    texts += [client.get(f"/api/rooms/{rid}/view").text]
    for text in texts:
        for t in toks + [host]:
            assert t not in text
        assert "token" not in text
    # tokens are stored hashed
    room = app.state.rooms.rooms[rid]
    stored = repr(room)
    for t in toks + [host]:
        assert t not in stored


# --------------------------------------------------------------------------- #
# Limits
# --------------------------------------------------------------------------- #
def test_room_limit_rate_limit_and_idle_cleanup(client, app, clock, monkeypatch):
    monkeypatch.setattr(rooms_mod, "MAX_ROOMS", 12)
    # per-IP creation: 10 per 10 minutes (first X-Forwarded-For hop)
    for i in range(10):
        create(client, ip=f"1.2.3.4, 10.0.0.{i}")
    r = client.post("/api/rooms", json={"game": GAME, "name": "x"}, headers={"X-Forwarded-For": "1.2.3.4"})
    assert r.status_code == 429
    create(client, ip="5.6.7.8")
    clock.t += 9 * 60
    assert client.post("/api/rooms", json={"game": GAME, "name": "x"},
                       headers={"X-Forwarded-For": "1.2.3.4"}).status_code == 429
    create(client, ip="9.9.9.9")                       # the 12th room
    r = client.post("/api/rooms", json={"game": GAME, "name": "x"}, headers={"X-Forwarded-For": "7.7.7.7"})
    assert r.status_code == 409 and "full" in r.text   # MAX_ROOMS
    clock.t += 60                                      # t0 + 10 min: the window has passed
    assert len(app.state.rooms.rooms) == 12
    # idle rooms go after 2 hours untouched; a room that changes or is viewed stays
    first, *_, last = list(app.state.rooms.rooms)
    clock.t += rooms_mod.IDLE_SECONDS - 700            # t0 + 1 h 58 min 20 s
    client.post(f"/api/rooms/{first}/join", json={"seat": 1, "name": "Bob"})
    clock.t += 200                                     # rooms made at t0 are now idle
    assert client.get(f"/api/rooms/{first}").status_code == 200
    assert set(app.state.rooms.rooms) == {first, last}
    assert app.state.rooms.cleanup() == 0
    clock.t += rooms_mod.IDLE_SECONDS
    assert app.state.rooms.cleanup() == 2 and app.state.rooms.rooms == {}
    assert client.get(f"/api/rooms/{first}").status_code == 404
    create(client, ip="1.2.3.4")                       # the window has passed


# --------------------------------------------------------------------------- #
# Replacing an away player
# --------------------------------------------------------------------------- #
def test_replace_away_player_with_bot_finishes_game(client, app, clock):
    rid, host, toks = three_humans(client, seed=8)
    H = host_h(host)
    assert client.post(f"/api/rooms/{rid}/replace/1", json={"bot": "greedy"}, headers=H).status_code == 409
    clock.t += 119
    assert client.post(f"/api/rooms/{rid}/replace/1", json={"bot": "greedy"}, headers=H).status_code == 409
    clock.t += 2
    assert client.post(f"/api/rooms/{rid}/replace/1", json={"bot": "nobody"}, headers=H).status_code == 400
    r = client.post(f"/api/rooms/{rid}/replace/1", json={"bot": "greedy"}, headers=H)
    assert r.status_code == 200, r.text
    s1 = r.json()["seats"][1]
    assert s1 == {**s1, "kind": "bot", "bot": "greedy", "name": "Bob", "replaced_by_bot": True}
    assert client.post(f"/api/rooms/{rid}/replace/1", json={"bot": "greedy"}, headers=H).status_code == 409
    # Bob's token no longer works
    assert client.get(f"/api/rooms/{rid}/view", headers=seat_h(toks[1])).status_code == 403
    # the host frees the seat; Bob takes it back mid-game with a new token
    rng = random.Random(2)

    def play_turns(seats, k):
        for _ in range(k):
            room = client.get(f"/api/rooms/{rid}").json()
            if room["state"] != "playing":
                return room
            for p in room["status"]["waiting"]:
                assert p in seats, (p, room["status"])
                v = client.get(f"/api/rooms/{rid}/view", headers=seat_h(toks[p])).json()
                r = client.post(f"/api/rooms/{rid}/act", headers=seat_h(toks[p]),
                                json={"action_index": rng.choice(choices(v["view"], p))})
                assert r.status_code == 200, r.text
        return client.get(f"/api/rooms/{rid}").json()

    play_turns({0, 2}, 3)
    assert client.post(f"/api/rooms/{rid}/seats/1", json={"kind": "open"}, headers=H).status_code == 200
    play_turns({0, 2}, 2)                                    # the bot keeps the seat going meanwhile
    toks[1] = join(client, rid, 1, "Bob")
    room = play_turns({0, 1, 2}, 4)
    assert room["seats"][1]["kind"] == "human" and room["status"]["seats"][1]["kind"] == "human"
    # Cy goes away; after 2 minutes the host replaces Cy too, and the game ends
    clock.t += 121
    assert client.post(f"/api/rooms/{rid}/replace/2", json={"bot": AGENT}, headers=H).status_code == 200
    room = play_turns({0, 1}, 200)
    assert room["state"] == "over" and room["log_path"] and room["status"]["final"]
    raw = json.loads((app.state.store.root / room["log_path"]).read_text(encoding="utf-8"))
    assert [s["kind"] for s in raw["seats"]] == ["human", "human", "bot"]
    assert client.post(f"/api/rooms/{rid}/replace/0", json={"bot": "greedy"}, headers=H).status_code == 409


# --------------------------------------------------------------------------- #
# WebSocket hub
# --------------------------------------------------------------------------- #
def _until(ws, pred, limit=20):
    for _ in range(limit):
        msg = ws.receive_json()
        if pred(msg):
            return msg
    raise AssertionError("no matching message")


def test_websocket_pushes_versions_and_presence(app, clock):
    with TestClient(app) as client:
        rid, host, toks = three_humans(client, seed=12)
        with client.websocket_connect(f"/ws/rooms/{rid}?token={toks[0]}") as ws0:
            m = ws0.receive_json()
            assert m["type"] == "state" and m["state"] == "playing" and m["seats"][0]["connected"]
            assert not m["seats"][1]["connected"] and m["seats"][1]["away_since"] is not None
            ws0.send_json({"type": "ping"})
            assert _until(ws0, lambda x: x["type"] == "pong")
            with client.websocket_connect(f"/ws/rooms/{rid}?token={toks[1]}") as ws1:
                m1 = ws1.receive_json()
                assert m1["seats"][1]["connected"] and m1["seats"][1]["away_since"] is None
                _until(ws0, lambda x: x["type"] == "state" and x["seats"][1]["connected"])
                # a connected player cannot be replaced, even after a while
                clock.t += 500
                assert client.post(f"/api/rooms/{rid}/replace/1", json={"bot": "greedy"},
                                   headers=host_h(host)).status_code == 409
                # a move by seat 0 reaches seat 1 as a new version
                v = client.get(f"/api/rooms/{rid}/view", headers=seat_h(toks[0])).json()
                r = client.post(f"/api/rooms/{rid}/act", headers=seat_h(toks[0]),
                                json={"action_index": choices(v["view"], 0)[0]})
                assert r.status_code == 200
                pushed = _until(ws1, lambda x: x["type"] == "state" and x["version"] > m1["version"])
                assert pushed["version"] == r.json()["version"]
                assert "token" not in json.dumps(pushed)
                # a spectator socket gets pushes too and changes no presence
                with client.websocket_connect(f"/ws/rooms/{rid}") as spec:
                    assert spec.receive_json()["version"] == r.json()["version"]
            # seat 1 closed its socket: seat 0 sees it go away
            gone = _until(ws0, lambda x: x["type"] == "state" and not x["seats"][1]["connected"])
            assert gone["seats"][1]["away_since"] == clock.t and gone["seats"][1]["away_seconds"] == 0
            clock.t += 121
            # now seat 1 can be replaced; seat 0 hears about it
            before = gone["version"]
            assert client.post(f"/api/rooms/{rid}/replace/1", json={"bot": "greedy"},
                               headers=host_h(host)).status_code == 200
            _until(ws0, lambda x: x["type"] == "state" and x["version"] > before)


def test_websocket_refusals_and_cleanup(app, clock):
    with TestClient(app) as client:
        with pytest.raises(WebSocketDisconnect) as e:
            with client.websocket_connect("/ws/rooms/nope") as ws:
                ws.receive_json()
        assert e.value.code == 4404
        d = create(client)
        rid = d["room"]["id"]
        with pytest.raises(WebSocketDisconnect) as e:
            with client.websocket_connect(f"/ws/rooms/{rid}?token=wrong") as ws:
                ws.receive_json()
        assert e.value.code == 4403
        # the host frees a seat: its socket is closed
        tok1 = join(client, rid, 1, "Bob")
        with client.websocket_connect(f"/ws/rooms/{rid}?token={tok1}") as ws:
            assert ws.receive_json()["seats"][1]["connected"]
            client.post(f"/api/rooms/{rid}/seats/1", json={"kind": "open"}, headers=host_h(d["host_token"]))
            with pytest.raises(WebSocketDisconnect) as e:
                while True:
                    ws.receive_json()
            assert e.value.code == 4403
        # an idle room is dropped and its sockets closed
        with client.websocket_connect(f"/ws/rooms/{rid}?token={d['seat_token']}") as ws:
            ws.receive_json()
            clock.t += rooms_mod.IDLE_SECONDS
            assert app.state.rooms.cleanup() == 1
            with pytest.raises(WebSocketDisconnect) as e:
                while True:
                    ws.receive_json()
            assert e.value.code == 4410
        assert client.get(f"/api/rooms/{rid}").status_code == 404
