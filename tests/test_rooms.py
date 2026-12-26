"""Online rooms: the lobby and game API, seat / host tokens, hidden
information (seat views and the spectator view), the public-server limits,
replacing an away player with a bot, and the WebSocket hub with presence."""

from __future__ import annotations

import asyncio
import itertools
import json
import random
import time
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


_ips = itertools.count(1)


def create(client, name="Ann", ip=None, seed=None, **body):
    """A new room (from a fresh address unless ``ip``). ``seed``: preset the
    room's seed server-side (the API never takes one) so the deal is fixed."""
    if ip is None:
        n = next(_ips)
        ip = f"203.0.113.7, 10.{n // 250 % 250}.{n % 250}.1"   # the last entry is the address
    r = client.post("/api/rooms", json={"game": GAME, "name": name, **body},
                    headers={"X-Forwarded-For": ip})
    assert r.status_code == 200, r.text
    d = r.json()
    if seed is not None:
        client.app.state.rooms.rooms[d["room"]["id"]].seed = seed
    return d


def ws_connect(client, rid, token=None, ip=None):
    """A room socket that has sent its auth message (``token`` None: a spectator)."""
    headers = {"X-Forwarded-For": ip} if ip else {}
    ws = client.websocket_connect(f"/ws/rooms/{rid}", headers=headers)
    sock = ws.__enter__()
    sock.send_json({"type": "auth", "token": token})
    return _Ctx(ws, sock)


class _Ctx:
    def __init__(self, cm, sock):
        self.cm, self.sock = cm, sock

    def __enter__(self):
        return self.sock

    def __exit__(self, *exc):
        return self.cm.__exit__(*exc)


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


def test_a_new_room_seats_its_bots(client):
    d = create(client, seats=[{"kind": "bot", "bot": "greedy"}, {"kind": "open"}, {"kind": "you"}])
    rid = d["room"]["id"]
    assert d["seat"] == d["room"]["you"] == 2
    assert [s["kind"] for s in d["room"]["seats"]] == ["bot", "open", "human"]
    bob = join(client, rid, 1, "Bob")
    assert client.post(f"/api/rooms/{rid}/start", headers=host_h(d["host_token"])).status_code == 200
    for seat, token in ((1, bob), (2, d["seat_token"])):
        v = client.get(f"/api/rooms/{rid}/view", headers={"X-Seat-Token": token}).json()
        assert v["you"] == seat and v["view"]["players"][seat]["hand"]


@pytest.mark.parametrize("seats", [
    "you", [], ["you", "open", "open"],
    [{"kind": "you"}, {"kind": "open"}],                                                # too few
    [{"kind": "open"}] * 3, [{"kind": "you"}, {"kind": "you"}, {"kind": "open"}],       # no host, two hosts
    [{"kind": "you"}, {"kind": "human"}, {"kind": "open"}],
    [{"kind": "you"}, {"kind": "bot"}, {"kind": "open"}],
    [{"kind": "you"}, {"kind": "bot", "bot": ["greedy"]}, {"kind": "open"}],
    [{"kind": "you"}, {"kind": "bot", "bot": "nobody"}, {"kind": "open"}],
])
def test_a_new_room_refuses_bad_seats(client, seats):
    r = client.post("/api/rooms", json={"game": GAME, "name": "Ann", "seats": seats}, headers={"X-Forwarded-For": "198.51.100.77"})
    assert r.status_code == 400, r.text
    assert not client.app.state.rooms.rooms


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
    # nobody chooses a room's seed (the deal is a pure function of it)
    for seed in ("x", 9, 0):
        assert client.post(f"/api/rooms/{rid}/options", json={"seed": seed}, headers=H).status_code == 400
    r = client.post(f"/api/rooms/{rid}/options", json={"options": POWER_SETUP}, headers=H)
    assert r.status_code == 200 and r.json()["options"] == {**POWER_SETUP, "n_players": 3} and r.json()["seed"] is None
    assert client.get(f"/api/rooms/{rid}", headers=H).json()["seed"] is None
    assert client.post(f"/api/rooms/{rid}/seats/2", json={"kind": "bot", "bot": "greedy"}, headers=H).status_code == 200
    v0 = client.get(f"/api/rooms/{rid}").json()["version"]
    r = client.post(f"/api/rooms/{rid}/start", headers=H)
    assert r.status_code == 200 and r.json()["version"] > v0
    room = r.json()
    assert room["state"] == "playing" and room["status"]["waiting"] == [0]
    assert room["context"]["seats"][0]["bot"] == "Ann"
    assert client.post(f"/api/rooms/{rid}/start", headers=H).status_code == 409
    assert client.post(f"/api/rooms/{rid}/options", json={"options": {}}, headers=H).status_code == 409
    seed = app.state.rooms.rooms[rid].seed
    assert seed.bit_length() > 31   # drawn server-side from 53 bits: not searchable
    assert client.get(f"/api/rooms/{rid}", headers=H).json()["seed"] is None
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
    assert room["seed"] == seed
    # the saved log of a big-seed game replays (the deal is re-derived from the seed)
    rep = client.get(f"/api/logs/{room['log_path']}")
    assert rep.status_code == 200, rep.text
    assert rep.json()["meta"]["seed"] == seed and rep.json()["final"] == room["status"]["final"]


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
                {"game": GAME, "name": "x", "seed": 4242},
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
def _post_room(client, ip):
    return client.post("/api/rooms", json={"game": GAME, "name": "x"}, headers={"X-Forwarded-For": ip})


def test_room_limits_use_the_proxy_appended_address(client, app, clock, monkeypatch):
    monkeypatch.setattr(rooms_mod, "MAX_ROOMS", 12)
    rm = app.state.rooms
    # the address is the LAST X-Forwarded-For entry (appended by the proxy):
    # the client-supplied entries before it change nothing
    for i in range(3):
        create(client, ip=f"10.0.0.{i}, 1.2.3.4")
    r = _post_room(client, "10.0.0.99, 1.2.3.4")
    assert r.status_code == 429 and "open rooms" in r.text   # MAX_ROOMS_PER_IP live rooms
    assert {room.ip for room in rm.rooms.values()} == {"1.2.3.4"}
    # without the header it is the socket peer
    assert TestClient(app).post("/api/rooms", json={"game": GAME, "name": "x"}).status_code == 200
    assert rm.rooms[list(rm.rooms)[-1]].ip == "testclient"
    # creation rate: 10 per 10 minutes, even when the rooms are gone again
    for i in range(8):
        rid = create(client, ip="5.6.7.8")["room"]["id"]
        rm.rooms.pop(rid)
    assert _post_room(client, "5.6.7.8").status_code == 200
    assert _post_room(client, "5.6.7.8").status_code == 200
    assert len([r for r in rm.rooms.values() if r.ip == "5.6.7.8"]) == 2
    rm.rooms.pop(list(rm.rooms)[-1])
    assert _post_room(client, "5.6.7.8").status_code == 429 and "too many rooms" in _post_room(client, "5.6.7.8").text
    while len(rm.rooms) < 12:
        create(client)
    r = _post_room(client, "7.7.7.7")
    assert r.status_code == 409 and "full" in r.text   # MAX_ROOMS


def test_rooms_expire_and_only_seat_activity_keeps_them(client, app, clock):
    rm = app.state.rooms
    # a lobby goes LOBBY_SECONDS after its last change, whatever reads it meanwhile
    d = create(client)
    lobby, host = d["room"]["id"], d["host_token"]
    clock.t += rooms_mod.LOBBY_SECONDS - 60
    assert client.get(f"/api/rooms/{lobby}").status_code == 200
    assert client.get(f"/api/rooms/{lobby}/view").status_code == 409
    assert client.get(f"/api/rooms/{lobby}", headers=seat_h(d["seat_token"])).status_code == 200
    clock.t += 60
    assert rm.cleanup() == 1 and client.get(f"/api/rooms/{lobby}").status_code == 404
    # a running game: unauthenticated views (and refused ones) never touch it
    rid, host, toks = three_humans(client)
    room = rm.rooms[rid]
    t0 = room.touched
    clock.t += 600
    assert client.get(f"/api/rooms/{rid}/view").status_code == 200
    assert client.get(f"/api/rooms/{rid}/view", headers=seat_h("nope")).status_code == 403
    assert client.get(f"/api/rooms/{rid}").status_code == 200
    assert client.post(f"/api/rooms/{rid}/act", json={"action_index": 0},
                       headers=seat_h("nope")).status_code == 403
    assert room.touched == t0
    # a seat's view is activity
    assert client.get(f"/api/rooms/{rid}/view", headers=seat_h(toks[1])).status_code == 200
    assert room.touched == clock.t
    clock.t += rooms_mod.IDLE_SECONDS - 1
    for _ in range(3):
        client.get(f"/api/rooms/{rid}/view")
    assert rm.cleanup() == 0
    clock.t += 1
    assert rm.cleanup() == 1 and rid not in rm.rooms
    # a finished game goes OVER_SECONDS after it ended, even if its players keep reading it
    d = create(client)
    rid, host = d["room"]["id"], d["host_token"]
    for s in (1, 2):
        client.post(f"/api/rooms/{rid}/seats/{s}", json={"kind": "bot", "bot": "greedy"}, headers=host_h(host))
    client.post(f"/api/rooms/{rid}/start", headers=host_h(host))
    rng = random.Random(3)
    while rm.rooms[rid].state == "playing":
        v = client.get(f"/api/rooms/{rid}/view", headers=seat_h(d["seat_token"])).json()
        client.post(f"/api/rooms/{rid}/act", headers=seat_h(d["seat_token"]),
                    json={"action_index": rng.choice(choices(v["view"], 0))})
    for _ in range(3):
        clock.t += rooms_mod.OVER_SECONDS / 4
        assert client.get(f"/api/rooms/{rid}", headers=seat_h(d["seat_token"])).status_code == 200
    clock.t += rooms_mod.OVER_SECONDS / 4
    assert rm.cleanup() == 1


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
        with ws_connect(client, rid, toks[0]) as ws0:
            m = ws0.receive_json()
            assert m["type"] == "state" and m["state"] == "playing" and m["seats"][0]["connected"]
            assert not m["seats"][1]["connected"] and m["seats"][1]["away_since"] is not None
            ws0.send_json({"type": "ping"})
            assert _until(ws0, lambda x: x["type"] == "pong")
            with ws_connect(client, rid, toks[1]) as ws1:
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
                with ws_connect(client, rid) as spec:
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
            with ws_connect(client, rid, "wrong") as ws:
                ws.receive_json()
        assert e.value.code == 4403
        # the host frees a seat: its socket is closed
        tok1 = join(client, rid, 1, "Bob")
        with ws_connect(client, rid, tok1) as ws:
            assert ws.receive_json()["seats"][1]["connected"]
            client.post(f"/api/rooms/{rid}/seats/1", json={"kind": "open"}, headers=host_h(d["host_token"]))
            with pytest.raises(WebSocketDisconnect) as e:
                while True:
                    ws.receive_json()
            assert e.value.code == 4403
        # an idle room is dropped and its sockets closed
        with ws_connect(client, rid, d['seat_token']) as ws:
            ws.receive_json()
            clock.t += rooms_mod.IDLE_SECONDS
            assert app.state.rooms.cleanup() == 1
            with pytest.raises(WebSocketDisconnect) as e:
                while True:
                    ws.receive_json()
            assert e.value.code == 4410
        assert client.get(f"/api/rooms/{rid}").status_code == 404


def test_websocket_auth_comes_in_the_first_message(app, monkeypatch):
    import tabletop_rl.ui.app as app_mod
    monkeypatch.setattr(app_mod, "AUTH_TIMEOUT", 0.3)
    with TestClient(app) as client:
        rid, host, toks = three_humans(client)
        # a token in the URL is not read: no auth message -> closed
        with pytest.raises(WebSocketDisconnect) as e:
            with client.websocket_connect(f"/ws/rooms/{rid}?token={toks[0]}") as ws:
                ws.receive_json()
        assert e.value.code == rooms_mod.CLOSE_AUTH
        with pytest.raises(WebSocketDisconnect) as e:
            with client.websocket_connect(f"/ws/rooms/{rid}") as ws:
                ws.send_json({"type": "ping"})
                ws.receive_json()
        assert e.value.code == rooms_mod.CLOSE_AUTH
        with ws_connect(client, rid, toks[2]) as ws:
            assert ws.receive_json()["seats"][2]["connected"]
        with ws_connect(client, rid, None) as ws:   # null token: a spectator
            m = ws.receive_json()
            assert m["type"] == "state" and not m["seats"][0]["connected"]


def test_websocket_caps_per_room_and_per_address(app, monkeypatch):
    monkeypatch.setattr(rooms_mod, "MAX_SOCKETS_PER_ROOM", 3)
    monkeypatch.setattr(rooms_mod, "MAX_SOCKETS_PER_IP", 2)
    rm = app.state.rooms
    with TestClient(app) as client:
        rid, host, toks = three_humans(client)
        other = create(client)["room"]["id"]
        with ws_connect(client, rid, toks[0], ip="1.1.1.1") as a, ws_connect(client, rid, None, ip="1.1.1.1") as b:
            a.receive_json(), b.receive_json()
            with pytest.raises(WebSocketDisconnect) as e:   # the address's third socket, another room
                with ws_connect(client, other, None, ip="9.9.9.9, 1.1.1.1") as c:
                    c.receive_json()
            assert e.value.code == rooms_mod.CLOSE_LIMIT
            with ws_connect(client, rid, None, ip="2.2.2.2") as c:   # the room's third
                c.receive_json()
                with pytest.raises(WebSocketDisconnect) as e:        # the room's fourth
                    with ws_connect(client, rid, toks[1], ip="3.3.3.3") as d:
                        d.receive_json()
                assert e.value.code == rooms_mod.CLOSE_LIMIT
        # closed sockets give their slots back (the server notices the close a moment later)
        for _ in range(200):
            if not rm._ip_sockets and not rm.rooms[rid].conns:
                break
            time.sleep(0.01)
        assert rm._ip_sockets == {} and rm.rooms[rid].conns == {}
        with ws_connect(client, other, None, ip="1.1.1.1") as c:
            c.receive_json()


def test_outbox_keeps_the_newest_messages_and_a_close_wins():
    async def run():
        box = rooms_mod.Outbox(maxsize=3)
        for v in range(10):
            box.put({"v": v})
        got = [await box.get() for _ in range(3)]
        assert [m["v"] for m in got] == [7, 8, 9]
        box.put({"v": 10})
        box.put(("close", 4410))
        box.put({"v": 11})
        assert await box.get() == ("close", 4410)
        assert await box.get() == ("close", 4410)
        waiter = asyncio.create_task(rooms_mod.Outbox().get())
        await asyncio.sleep(0)
        assert not waiter.done()
        waiter.cancel()
    asyncio.run(run())


def test_polling_player_counts_as_present(client, app, clock):
    rid, host, toks = three_humans(client)
    H = host_h(host)
    clock.t += 300
    # seat 1 polls the room (no socket): connected, and cannot be replaced
    room = client.get(f"/api/rooms/{rid}", headers=seat_h(toks[1])).json()
    assert room["seats"][1]["connected"] and room["seats"][1]["away_since"] is None
    assert not room["seats"][2]["connected"]
    clock.t += rooms_mod.PRESENT_SECONDS - 1
    assert client.post(f"/api/rooms/{rid}/replace/1", json={"bot": "greedy"}, headers=H).status_code == 409
    clock.t += 1
    room = client.get(f"/api/rooms/{rid}").json()
    assert not room["seats"][1]["connected"] and room["seats"][1]["away_seconds"] == rooms_mod.PRESENT_SECONDS
    # away counts from the last time it was seen, not from when it sat down
    r = client.post(f"/api/rooms/{rid}/replace/1", json={"bot": "greedy"}, headers=H)
    assert r.status_code == 409 and "away for 10 s" in r.text
    assert client.post(f"/api/rooms/{rid}/replace/2", json={"bot": "greedy"}, headers=H).status_code == 200


def test_failed_replace_keeps_the_player_and_their_socket(app, clock, monkeypatch):
    from tabletop_rl.ui.play import PlayError
    with TestClient(app) as client:
        rid, host, toks = three_humans(client)
        with ws_connect(client, rid, toks[0]) as ws0:
            ws0.receive_json()
            with ws_connect(client, rid, toks[1]) as ws1:
                ws1.receive_json()
            clock.t += 121

            def refuse(*a, **k):
                raise PlayError("that bot cannot play now", 409)

            monkeypatch.setattr(app.state.play, "set_seat_bot", refuse)
            r = client.post(f"/api/rooms/{rid}/replace/1", json={"bot": "greedy"}, headers=host_h(host))
            assert r.status_code == 409
            assert client.get(f"/api/rooms/{rid}/view", headers=seat_h(toks[1])).status_code == 200
            assert client.get(f"/api/rooms/{rid}").json()["seats"][1]["kind"] == "human"
            # a seat-1 socket opened meanwhile was not dropped either
            with ws_connect(client, rid, toks[1]) as ws1:
                ws1.receive_json()
                ws1.send_json({"type": "ping"})
                assert _until(ws1, lambda x: x["type"] == "pong")


def test_connect_refuses_a_dropped_room(client, app):
    rm = app.state.rooms
    d = create(client)
    room = rm.rooms.pop(d["room"]["id"])      # the cleanup sweep got there first
    with pytest.raises(rooms_mod.PlayError) as e:
        rm.connect(room, d["seat_token"], None, rooms_mod.Outbox.__new__(rooms_mod.Outbox), "1.1.1.1")
    assert rooms_mod.close_code(e.value) == rooms_mod.CLOSE_GONE
    assert rm._ip_sockets == {}


def test_spectator_pings_keep_nothing_alive(app, clock):
    with TestClient(app) as client:
        rid, host, toks = three_humans(client)
        room = app.state.rooms.rooms[rid]
        t0 = room.touched
        clock.t += 100
        with ws_connect(client, rid) as spec:
            spec.receive_json()
            spec.send_json({"type": "ping"})
            _until(spec, lambda x: x["type"] == "pong")
        assert room.touched == t0
        with ws_connect(client, rid, toks[0]) as ws:
            ws.receive_json()
            clock.t += 5
            ws.send_json({"type": "ping"})
            _until(ws, lambda x: x["type"] == "pong")
        assert room.touched == clock.t


def test_request_bodies_are_capped(client):
    big = b'{"game": "x", "name": "' + b"a" * (70 * 1024) + b'"}'
    r = client.post("/api/rooms", content=big, headers={"Content-Type": "application/json"})
    assert r.status_code == 413

    def chunks():   # no Content-Length: counted as it arrives
        for _ in range(80):
            yield b"a" * 1024

    r = client.post("/api/rooms", content=chunks(), headers={"Content-Type": "application/json"})
    assert r.status_code == 413
    assert client.post("/api/rooms", json={"game": GAME, "name": "ok"}).status_code == 200


def test_lapsed_http_presence_is_broadcast(app, clock):
    """A polling-only player who leaves stops counting as connected after
    PRESENT_SECONDS; the sweep must tell the sockets, or the host never sees it."""
    with TestClient(app) as client:
        rid, host, toks = three_humans(client)
        rooms = app.state.rooms
        with ws_connect(client, rid, toks[0]) as ws0:
            ws0.receive_json()
            client.get(f"/api/rooms/{rid}", headers=seat_h(toks[1]))   # seat 1 polls once
            rooms.refresh_presence()
            msg = _until(ws0, lambda m: m.get("seats", [{}] * 3)[1]["connected"])
            assert msg["seats"][1]["connected"]
            assert rooms.refresh_presence() == 0   # nothing new: no broadcast
            clock.t += rooms_mod.PRESENT_SECONDS
            assert rooms.refresh_presence() == 1
            msg = _until(ws0, lambda m: not m.get("seats", [{}] * 3)[1].get("connected", True))
            assert msg["seats"][1]["away_seconds"] == rooms_mod.PRESENT_SECONDS


def test_sweep_never_blocks_the_event_loop(app):
    """A room lock held by a slow bot turn must not stall other requests
    while the periodic sweep waits for it."""
    import threading
    import time
    with TestClient(app) as client:
        rid, host, toks = three_humans(client)
        room = app.state.rooms.rooms[rid]
        with ws_connect(client, rid, toks[0]) as ws:   # the sweep only visits rooms with sockets
            ws.receive_json()
            release = threading.Event()
            held = threading.Event()

            def hold():
                with room.lock:
                    held.set()
                    release.wait(10)

            t = threading.Thread(target=hold)
            t.start()
            held.wait(5)
            try:
                time.sleep(rooms_mod.PRESENCE_EVERY + 0.5)   # a sweep is now waiting on the lock
                t0 = time.perf_counter()
                assert client.get("/robots.txt").status_code == 200
                assert time.perf_counter() - t0 < 1.0
            finally:
                release.set()
                t.join()


def test_socket_room_calls_never_block_the_event_loop(app):
    """A ping (and a new socket) waiting for a busy room's lock must not
    stall requests for everything else."""
    import threading
    import time
    with TestClient(app) as client:
        rid, host, toks = three_humans(client)
        room = app.state.rooms.rooms[rid]
        with ws_connect(client, rid, toks[0]) as ws:
            ws.receive_json()
            release, held = threading.Event(), threading.Event()

            def hold():
                with room.lock:
                    held.set()
                    release.wait(10)

            t = threading.Thread(target=hold)
            t.start()
            held.wait(5)
            try:
                ws.send_json({"type": "ping"})   # its heartbeat now waits on the lock
                time.sleep(0.3)
                t0 = time.perf_counter()
                assert client.get("/robots.txt").status_code == 200
                assert time.perf_counter() - t0 < 1.0
            finally:
                release.set()
                t.join()
            assert _until(ws, lambda m: m.get("type") == "pong")


def test_edge_client_ip_header_wins(client, app, monkeypatch):
    """Behind Cloudflare every request's X-Forwarded-For may end in a proxy
    address; CF-Connecting-IP is the visitor and cannot be forged through it.
    Trusted only when the deploy opts in (CLIENT_IP_HEADER)."""
    monkeypatch.setattr(rooms_mod, "MAX_ROOMS", 12)
    w = client.get("/api/whoami", headers={"CF-Connecting-IP": "6.6.6.6", "X-Forwarded-For": "a, b"}).json()
    assert w["ip"] == "b" and w["source"] == "x-forwarded-for"   # not opted in: ignored
    monkeypatch.setenv("CLIENT_IP_HEADER", "cf-connecting-ip")
    rm = app.state.rooms
    for i in range(3):   # same proxy at the end, different visitors: no shared cap
        r = client.post("/api/rooms", json={"game": GAME, "name": "x"},
                        headers={"X-Forwarded-For": f"9.9.9.{i}, 172.16.0.1", "CF-Connecting-IP": f"9.9.9.{i}"})
        assert r.status_code == 200
    for _ in range(3):
        client.post("/api/rooms", json={"game": GAME, "name": "x"},
                    headers={"X-Forwarded-For": "8.8.8.8, 172.16.0.1", "CF-Connecting-IP": "8.8.8.8"})
    r = client.post("/api/rooms", json={"game": GAME, "name": "x"},
                    headers={"X-Forwarded-For": "1.1.1.1, 172.16.0.1", "CF-Connecting-IP": "8.8.8.8"})
    assert r.status_code == 429   # the edge header, not the forwarded chain
    assert "172.16.0.1" not in {room.ip for room in rm.rooms.values()}
    w = client.get("/api/whoami", headers={"CF-Connecting-IP": "8.8.8.8", "X-Forwarded-For": "a, b"}).json()
    assert w == {"ip": "8.8.8.8", "source": "cf-connecting-ip", "forwarded_hops": 2}
    monkeypatch.setenv("CLIENT_IP_HEADER", "")
    w = client.get("/api/whoami", headers={"CF-Connecting-IP": "8.8.8.8", "X-Forwarded-For": "a, b"}).json()
    assert w["ip"] == "b" and w["source"] == "x-forwarded-for"
