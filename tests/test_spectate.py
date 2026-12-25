"""Watching games while they are played (live.py): what is listed, and that a
watcher is told public information only."""

from __future__ import annotations

import json
import random
from collections import Counter

import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

from tabletop_rl.ui import live as live_mod  # noqa: E402
from tabletop_rl.ui.app import create_app  # noqa: E402
from test_play import AGENT, GAME, choices, new_game, runs_dir, tok  # noqa: E402,F401
from test_rooms import _check_spectator, create, host_h, join, seat_h  # noqa: E402


@pytest.fixture()
def app(tmp_path, runs_dir):  # noqa: F811
    return create_app(tmp_path / "logs", runs_dir=runs_dir)


@pytest.fixture()
def client(app):
    return TestClient(app)


def solo(client, name="You"):
    return new_game(client, [{"kind": "human", "name": name}, {"kind": "bot", "bot": AGENT, "name": "Bot"},
                             {"kind": "bot", "bot": "greedy"}])


def move(client, d, rng):
    v = client.get(f"/api/play/{d['id']}/view", params={"seat": 0}, headers=tok(d)).json()
    r = client.post(f"/api/play/{d['id']}/act", headers=tok(d),
                    json={"seat": 0, "action_index": rng.choice(choices(v["view"], 0))})
    assert r.status_code == 200, r.text
    return r.json()


def watch(client, sid, **params):
    r = client.get(f"/api/live/{sid}", params=params)
    assert r.status_code == 200, r.text
    return r.json()


def test_a_game_against_bots_is_watched_to_its_end(client, app):
    d, rng, seen = solo(client), random.Random(1), Counter()
    assert client.get("/api/live").json() == []         # dealt, but nobody has played yet
    st = move(client, d, rng)
    (entry,) = client.get("/api/live").json()
    assert (entry["id"], entry["game"], entry["seconds"]) == (d["id"], GAME, 0)
    assert entry["seats"] == [{"kind": "human", "name": "Guest"}, {"kind": "bot", "name": "Bot"},
                              {"kind": "bot", "name": "greedy"}]
    env = app.state.play.sessions[d["id"]].env
    version = None
    while not st["done"]:
        t = watch(client, d["id"])
        assert t["version"] != version
        version = t["version"]
        assert watch(client, d["id"], since=version) == {"version": version}
        assert d["token"] not in str(t) and "You" not in str(t["status"]) + str(t["context"])
        # the context is the same for everyone and names every card
        _check_spectator({**{k: x for k, x in t.items() if k != "context"}, "you": None}, env, seen)
        st = move(client, d, rng)
    assert seen["spectator_pay"] and t["history"]
    assert client.get("/api/live").json() == []
    end = watch(client, d["id"], since=version)         # who was watching sees how it ended
    assert end["status"]["log_path"] == st["log_path"] and "You" not in str(end["status"]["final"])


def test_a_room_is_listed_without_its_link(client, app):
    d = create(client, name="Ann")
    rid, host = d["room"]["id"], d["host_token"]
    bob = join(client, rid, 1, "Bob")
    client.post(f"/api/rooms/{rid}/seats/2", json={"kind": "bot", "bot": "greedy"}, headers=host_h(host))
    client.post(f"/api/rooms/{rid}/start", headers=host_h(host))
    assert client.get("/api/live").json() == []
    v = client.get(f"/api/rooms/{rid}/view", headers=seat_h(bob)).json()
    client.post(f"/api/rooms/{rid}/act", json={"action_index": choices(v["view"], 1)[0]}, headers=seat_h(bob))
    r = client.get("/api/live")
    (entry,) = r.json()
    assert [s["name"] for s in entry["seats"]] == ["Ann", "Bob", "greedy (scripted)"]
    t = watch(client, entry["id"])
    assert t["status"]["waiting"] == [0]
    # whoever has the room's link could take a seat its host frees
    assert rid not in r.text and rid not in str(t)
    assert client.get(f"/api/play/{entry['id']}").status_code == 404
    app.state.rooms.rooms.clear()
    assert client.get("/api/live").json() == [] and client.get(f"/api/live/{entry['id']}").status_code == 404


def test_a_game_left_alone_is_not_listed(client, app, monkeypatch):
    d = solo(client, "Kim")
    move(client, d, random.Random(2))
    assert len(client.get("/api/live").json()) == 1
    monkeypatch.setattr(live_mod, "LIVE_SECONDS", 0)
    assert client.get("/api/live").json() == []
    assert watch(client, d["id"])["status"]["seats"][0]["name"] == "Kim"


def test_a_deleted_account_is_a_guest_in_the_final_scores(client, app):
    d, rng = solo(client, "Kim Lee"), random.Random(3)
    app.state.play.sessions[d["id"]].seats[0].user = 7
    while not move(client, d, rng)["done"]:
        pass
    assert "Kim Lee" in str(watch(client, d["id"])["status"]["final"])
    app.state.play.gone(7)
    end = watch(client, d["id"])
    assert "Kim" not in str(end) and "Guest" in end["status"]["final"]["players"][0]


def test_watchers_do_not_wait_for_a_thinking_bot(client, app, monkeypatch):
    monkeypatch.setattr(live_mod, "FIRST_WAIT", 0.01)
    d = solo(client)
    s = app.state.play.sessions[d["id"]]
    with s.lock:                # held while bots choose
        assert client.get(f"/api/live/{d['id']}").status_code == 503
    t = watch(client, d["id"])
    with s.lock:
        s.step += 1
        assert watch(client, d["id"]) == t
        s.step -= 1


@pytest.mark.parametrize("game", ["azul", "carcassonne", "catan", "patchwork", "seven_wonders", "splendor", "wingspan"])
def test_every_game_can_be_watched(client, app, game):
    play, rng = app.state.play, random.Random(4)
    bots = client.get("/api/play/bots", params={"game": game}).json()
    n = next(g["n_players"] for g in client.get("/api/play/games").json() if g["name"] == game)
    r = client.post("/api/play/new", json={"game": game, "seats": [{"kind": "human", "name": "Kim"}]
                                           + [{"kind": "bot", "bot": bots[-1]["id"]}] * (n - 1)})
    s, seen = play.get(r.json()["id"]), None
    for _ in range(12):
        t = watch(client, s.id)
        assert t["version"] != seen and "legal" not in t["view"] and t["view"]["title"]
        assert t["view"] == json.loads(json.dumps(play.view(s, None)["view"]))
        assert all(v["step"] < s.step for v in t["steps"])
        seen = t["version"]
        play.act(s, 0, rng.choice([a for a, ok in enumerate(s.env.legal_mask(0)) if ok]))


def test_a_move_taken_back_shows(client, app):
    """The step is the same again after another move, but the table isn't."""
    play, tried = app.state.play, 0
    d = client.post("/api/play/new", json={"game": "wingspan", "seats": [
        {"kind": "human", "name": "Kim"}, {"kind": "human", "name": "Lee"}]}).json()
    s, rng = play.get(d["id"]), random.Random(5)
    for _ in range(40):
        seat = play.status(s)["waiting"][0]
        legal = [a for a, ok in enumerate(s.env.legal_mask(seat)) if ok]
        play.act(s, seat, legal[0])
        one, at = watch(client, s.id)["version"], s.step
        if s.undos and len(legal) > 1:
            play.undo(s, seat)
            assert watch(client, s.id)["version"] != one
            play.act(s, seat, legal[1])
            assert s.step != at or watch(client, s.id)["version"] != one
            tried += 1
        if not s.env.done and rng.random() < .5:
            seat = play.status(s)["waiting"][0]
            play.act(s, seat, rng.choice([a for a, ok in enumerate(s.env.legal_mask(seat)) if ok]))
    assert tried
