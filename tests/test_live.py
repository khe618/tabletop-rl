"""Games being played and open rooms outlive the server (``live_games`` in saved.py,
``dump`` / ``restore`` in play.py, ``_restore`` in rooms.py)."""

import json
import random
from pathlib import Path

import pytest

pytest.importorskip("psycopg")
pytest.importorskip("fastapi")
import psycopg  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from starlette.websockets import WebSocketDisconnect  # noqa: E402

from tabletop_rl.ui import play as play_module  # noqa: E402
from tabletop_rl.rl.env import player_counts  # noqa: E402
from tabletop_rl.ui.app import create_app  # noqa: E402
from tabletop_rl.ui.play import PlayError, PlayManager  # noqa: E402
from tabletop_rl.ui.plugins import Registry, discover  # noqa: E402
from tabletop_rl.ui.rooms import CLOSE_RETRY  # noqa: E402
from tabletop_rl.ui.saved import SavedGames  # noqa: E402
from test_saved import first_move, pg, play_room, play_solo, until  # noqa: E402, F401

GAME = "seven_wonders"
MODELS = Path(__file__).parent.parent / "models"
BOT = {"kind": "bot", "bot": "greedy"}


@pytest.fixture
def servers(tmp_path, pg):  # noqa: F811
    """``servers()``: a new server process, as far as games can tell (an empty disk and memory)."""
    with psycopg.connect(pg) as con:
        con.execute("DROP TABLE IF EXISTS live_games")
    made = []

    def start(runs=tmp_path / "none"):
        db = SavedGames(pg)
        app = create_app(tmp_path / str(len(made)), runs_dir=runs, public=True, saved=db)
        c = TestClient(app)
        c.db, c.app_state = db, app.state
        c.__enter__()
        made.append(c)
        assert until(lambda: db.ready)
        return c
    yield start
    for c in made:
        c.__exit__(None, None, None)


def rows(url, sql="SELECT key FROM live_games ORDER BY key"):
    with psycopg.connect(url) as con:
        return con.execute(sql).fetchall()


def written(c):
    assert until(lambda: c.db.waiting + c.db.live_waiting == 0)


def new_solo(c, moves=0):
    d = c.post("/api/play/new", json={"game": GAME, "seats": [{"kind": "human", "name": "Zed"}, BOT, BOT]}).json()
    url, h = f"/api/play/{d['id']}", {"X-Play-Token": d["token"]}
    for _ in range(moves):
        v = c.get(f"{url}/view?seat=0", headers=h).json()
        assert c.post(f"{url}/act", headers=h, json={"seat": 0, "action_index": first_move(v["view"], 0)}).status_code == 200
    return d["id"], url, h


def test_a_game_goes_on_after_a_restart(servers, pg):  # noqa: F811
    a = servers()
    sid, url, h = new_solo(a, moves=3)
    before = a.get(f"{url}/view?seat=0", headers=h).json()
    watched = a.get(f"/api/live/{sid}").json()
    written(a)
    assert rows(pg) == [(f"game:{sid}",)]
    assert h["X-Play-Token"] not in str(a.db.take(f"game:{sid}"))
    b = servers()
    assert b.get(f"/api/live/{sid}").status_code == 404      # watching doesn't fetch it, its player does
    assert b.get(f"{url}/view?seat=0", headers=h).json() == before
    assert watched["history"] and b.get(f"/api/live/{sid}").json() == watched
    assert b.get(f"{url}/view?seat=0", headers={"X-Play-Token": "x"}).status_code == 403
    assert b.get("/api/play/0123456789ab").status_code == 404
    # a move meant for another moment of the game is refused
    act = {"seat": 0, "action_index": first_move(before["view"], 0)}
    assert b.post(f"{url}/act", headers=h, json={**act, "step": before["status"]["step"] + 1}).status_code == 409
    while not (v := b.get(f"{url}/view?seat=0", headers=h).json())["status"]["done"]:
        assert b.post(f"{url}/act", headers=h, json={"seat": 0, "action_index": first_move(v["view"], 0),
                                                     "step": v["status"]["step"]}).status_code == 200
    written(b)
    assert rows(pg) == []                                   # over: only the finished game stays
    assert b.get(f"/api/logs/{v['status']['log_path']}").status_code == 200
    assert len(rows(pg, f"SELECT path FROM saved_games WHERE path = '{v['status']['log_path']}'")) == 1


def test_rooms_go_on_after_a_restart(servers, pg):  # noqa: F811
    a = servers()
    d = a.post("/api/rooms", json={"game": GAME, "name": "Ana"}).json()
    rid, host, ana = d["room"]["id"], {"X-Host-Token": d["host_token"]}, {"X-Seat-Token": d["seat_token"]}
    written(a)
    b = servers()                                           # while it is a lobby
    assert [s["name"] for s in b.get(f"/api/rooms/{rid}").json()["seats"]] == ["Ana", "", ""]
    ben = {"X-Seat-Token": b.post(f"/api/rooms/{rid}/join", json={"seat": 1, "name": "Ben"}).json()["seat_token"]}
    b.post(f"/api/rooms/{rid}/seats/2", json=BOT, headers=host)
    assert b.post(f"/api/rooms/{rid}/start", headers=host).status_code == 200
    v = b.get(f"/api/rooms/{rid}/view", headers=ana).json()
    assert b.post(f"/api/rooms/{rid}/act", json={"action_index": first_move(v["view"], 0)}, headers=ana).status_code == 200
    # Ana has chosen, Ben hasn't
    seen = [b.get(f"/api/rooms/{rid}/view", headers=x).json() for x in (ana, ben, {})]
    written(b)
    c = servers()
    now = [c.get(f"/api/rooms/{rid}/view", headers=x).json() for x in (ana, ben, {})]
    for x in seen + now:
        x.pop("version")
    assert now == seen and now[0]["status"]["waiting"] == [1]
    assert c.get(f"/api/rooms/{rid}", headers=host).json()["host"] is True
    assert c.post(f"/api/rooms/{rid}/act", json={"action_index": first_move(now[1]["view"], 1)}, headers=ben).status_code == 200
    assert c.get(f"/api/rooms/{rid}").json()["status"]["step"] == 1
    path = play_room(c)                                     # a room played to its end leaves nothing
    written(c)
    assert path and rows(pg) == [(f"room:{rid}",)]


def test_two_servers_during_a_deploy(servers, pg):  # noqa: F811
    """The new one gets the requests; sockets still on the old one are sent over."""
    a = servers()
    d = a.post("/api/rooms", json={"game": GAME, "name": "Ana"}).json()
    rid, host = d["room"]["id"], {"X-Host-Token": d["host_token"]}
    written(a)
    with a.websocket_connect(f"/ws/rooms/{rid}") as ws:
        ws.send_json({"type": "auth", "token": d["seat_token"]})
        ws.receive_json()
        a.app_state.rooms.leave_taken()
        assert rid in a.app_state.rooms.rooms               # nobody else has it
        b = servers()
        assert b.post(f"/api/rooms/{rid}/seats/1", json=BOT, headers=host).status_code == 200
        written(b)
        a.app_state.rooms.leave_taken()
        with pytest.raises(WebSocketDisconnect) as e:
            while True:
                ws.receive_json()
        assert e.value.code == CLOSE_RETRY
    assert rid not in a.app_state.rooms.rooms
    # a late write of the old one changes nothing, and it lets go of the game
    sid, url, h = new_solo(a, moves=1)
    written(a)
    assert b.get(url).status_code == 200
    v = a.get(f"{url}/view?seat=0", headers=h).json()
    a.post(f"{url}/act", headers=h, json={"seat": 0, "action_index": first_move(v["view"], 0)})
    written(a)
    assert until(lambda: sid not in a.app_state.play.sessions)
    written(b)
    assert b.db.take(f"game:{sid}")["session"]["moves"] and len(b.db.take(f"game:{sid}")["session"]["moves"]) == 1


def test_a_late_write_does_not_bring_back_a_finished_game(servers, pg):  # noqa: F811
    old, new = servers().db, servers().db
    old.keep("game:x", GAME, {"n": 1}, [], 900)
    assert until(lambda: old.live_waiting == 0)
    assert new.take("game:x") == {"n": 1}
    new.forget("game:x")
    assert until(lambda: new.live_waiting == 0)
    old.keep("game:x", GAME, {"n": 2}, [], 900)
    assert until(lambda: old.live_waiting == 0)
    assert rows(pg) == []


def test_a_game_that_an_update_changed(servers, monkeypatch):
    a = servers()
    sid, url, h = new_solo(a, moves=2)
    written(a)
    real = play_module.make_env

    def other(game, **kw):                                  # the same seed deals something else
        env = real(game, **kw)
        deal = env.reset
        env.reset = lambda seed: deal(seed + 1)
        return env
    monkeypatch.setattr(play_module, "make_env", other)
    b = servers()
    r = b.get(url)
    assert r.status_code == 410 and "update" in r.json()["detail"]
    monkeypatch.undo()
    assert b.get(url).status_code == 200                    # the update was taken back


def test_rows_run_out_and_are_limited(servers, pg, monkeypatch):  # noqa: F811
    from tabletop_rl.ui import saved
    monkeypatch.setattr(saved, "LIVE_PAUSE", 0)
    monkeypatch.setattr(saved, "TIDY_EVERY", 0)
    monkeypatch.setattr(saved, "MAX_LIVE", 2)
    db = servers().db
    for key, seconds in (("game:a", 900), ("game:b", 900), ("game:c", 900), ("game:d", -1)):
        db.keep(key, GAME, {"n": 1}, [], seconds)
        assert until(lambda: db.live_waiting == 0)
    assert db.take("game:d") is None and db.take("game:c") == {"n": 1}
    assert rows(pg) == [("game:b",), ("game:c",)]


def test_a_dead_database_costs_nobody_a_move(tmp_path):
    db = SavedGames("postgresql://t@127.0.0.1:1/none")
    with TestClient(create_app(tmp_path / "a", runs_dir=tmp_path / "none", public=True, saved=db)) as c:
        assert play_solo(c)[0]
        assert c.get("/api/play/0123456789ab").status_code == 503       # not "gone": it may be there


@pytest.mark.parametrize("game, players", [("seven_wonders", None), ("seven_wonders", 5), ("azul", None), ("azul", 4), ("carcassonne", None),
                                           ("patchwork", None),
                                           ("dominion", None), ("dominion", 3), ("dominion", 4), ("chalkwater", None), ("chalkwater", 1), ("chalkwater", 5)])
def test_every_game_comes_back_the_same(tmp_path, monkeypatch, game, players):
    """With its trained bots, through JSON, at several moments. ``players``: not the usual number."""
    if game != GAME:
        pytest.importorskip(f"{game}_core")
    usual = play_module.make_env(game)
    if players and players not in player_counts(usual):
        monkeypatch.setattr(type(usual), "player_counts", (usual.spec.n_players, players), raising=False)
    play = PlayManager(Registry(discover()), tmp_path, MODELS)
    play.samples = 0
    n = players or usual.spec.n_players
    bot = play.bots(game, n)[0]["id"]
    s = play.new(game, [{"kind": "human", "name": "A"}] + [{"kind": "bot", "bot": bot}] * (n - 1), register=False)
    rng = random.Random(4)
    for turn in range(12):
        play.act(s, 0, rng.choice([a for a, ok in enumerate(s.env.legal_mask(0)) if ok]))
        if turn % 4 == 3:
            d = json.loads(json.dumps(play.dump(s), default=float))
            back = play.restore(d)
            for seat in (*range(n), None):
                assert play.view(back, seat) == play.view(s, seat)
            assert json.loads(json.dumps(play._so_far(back))) == json.loads(json.dumps(play._so_far(s)))
            s = back
    # an update replaced the bot: the usual one plays on and goes over the moves so far
    old = {**d, "reviewer": "agent:gone/latest.npz", "seats": [{**x, "bot": x["bot"] and "agent:gone/latest.npz"} for x in d["seats"]]}
    back = play.restore(old)
    assert [x.bot for x in back.seats] == [None] + [bot] * (n - 1)
    assert back.reviewed == s.reviewed and back.annotations.keys() == s.annotations.keys()
    with pytest.raises(PlayError) as e:
        play.restore({**d, "moves": d["moves"][:-1]})
    assert e.value.status == 410


def test_games_dropped_from_memory_come_back(servers, monkeypatch):
    monkeypatch.setattr(play_module, "MAX_SESSIONS", 1)
    c = servers()
    first, second = new_solo(c, moves=1), new_solo(c)
    assert list(c.app_state.play.sessions) == [second[0]]
    assert c.get(f"{first[1]}/view?seat=0", headers=first[2]).json()["status"]["step"] == 1
