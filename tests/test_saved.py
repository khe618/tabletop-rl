"""Finished games in Postgres (tabletop_rl/ui/saved.py): they survive losing the
disk, a dead database never costs a game, and sharing needs everyone's yes."""

import json
import os
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest

pytest.importorskip("psycopg")
pytest.importorskip("fastapi")
import psycopg  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from tabletop_rl.ui.app import create_app  # noqa: E402
from tabletop_rl.ui.plugins import Registry, discover  # noqa: E402
from tabletop_rl.ui.saved import PATH, SavedGames, Unavailable, anonymous, key_of, shared  # noqa: E402

GAME = "seven_wonders"


def _pg(tool: str) -> str | None:
    found = shutil.which(tool)
    if found:
        return found
    roots = [Path("C:/Program Files/PostgreSQL"), Path("/usr/lib/postgresql")]
    hits = [p for r in roots if r.is_dir() for p in r.glob(f"*/bin/{tool}*") if p.stem == tool]
    return str(max(hits, key=lambda p: int(p.parts[-3]) if p.parts[-3].isdigit() else 0)) if hits else None


@pytest.fixture(scope="module")
def pg(tmp_path_factory):
    """A private, throwaway Postgres server (never one that is already running)."""
    initdb, postgres = _pg("initdb"), _pg("postgres")
    if not initdb or not postgres:
        pytest.skip("no Postgres programs here")
    data = tmp_path_factory.mktemp("pg") / "data"
    made = subprocess.run([initdb, "-D", str(data), "-U", "t", "-A", "trust", "-E", "UTF8", "--no-sync"], capture_output=True)
    if made.returncode:
        pytest.skip("initdb failed here")
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    args = [postgres, "-D", str(data), "-p", str(port), "-h", "127.0.0.1", "-F"]
    if sys.platform != "win32":
        args += ["-k", str(data)]
    proc = subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    url = f"postgresql://t@127.0.0.1:{port}/postgres"
    try:
        for _ in range(100):
            try:
                psycopg.connect(url, connect_timeout=2).close()
                break
            except psycopg.OperationalError:
                time.sleep(0.2)
        else:
            pytest.fail("the test Postgres did not start")
        yield url
    finally:
        proc.terminate()
        proc.wait(20)


def until(check, seconds=15):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if check():
            return True
        time.sleep(0.05)
    return False


def site(tmp_path, name, db):
    return TestClient(create_app(tmp_path / name, runs_dir=tmp_path / "none", public=True, saved=db))


def first_move(view, seat):
    me = view["players"][seat]
    return (me.get("legal") or me["pay_options"])[0]["index"]


def play_solo(c, name="Zed Example"):
    """A finished game against scripted bots: (log path, its token)."""
    d = c.post("/api/play/new", json={"game": GAME, "seats": [
        {"kind": "human", "name": name}, {"kind": "bot", "bot": "greedy"}, {"kind": "bot", "bot": "greedy"}]}).json()
    h = {"X-Play-Token": d["token"]}
    while not (v := c.get(f"/api/play/{d['id']}/view?seat=0", headers=h).json())["status"]["done"]:
        assert c.post(f"/api/play/{d['id']}/act", headers=h,
                      json={"seat": 0, "action_index": first_move(v["view"], 0)}).status_code == 200
    return v["status"]["log_path"], d["token"]


def play_room(c):
    """A finished room game of two people: (log path, their tokens)."""
    d = c.post("/api/rooms", json={"game": GAME, "name": "Ana"}).json()
    rid, host = d["room"]["id"], {"X-Host-Token": d["host_token"]}
    toks = [d["seat_token"], c.post(f"/api/rooms/{rid}/join", json={"seat": 1, "name": "Ben"}).json()["seat_token"]]
    c.post(f"/api/rooms/{rid}/seats/2", json={"kind": "bot", "bot": "greedy"}, headers=host)
    assert c.post(f"/api/rooms/{rid}/start", headers=host).status_code == 200
    while True:
        for seat, t in enumerate(toks):
            v = c.get(f"/api/rooms/{rid}/view", headers={"X-Seat-Token": t}).json()
            if v["status"]["done"]:
                return v["status"]["log_path"], toks
            if seat in v["status"]["waiting"]:
                c.post(f"/api/rooms/{rid}/act", json={"action_index": first_move(v["view"], seat)}, headers={"X-Seat-Token": t})


def say(c, path, seat, token, yes=True):
    return c.post("/api/logs/share", json={"path": path, "seat": seat, "yes": yes}, headers={"X-Seat-Token": token})


def test_a_game_survives_losing_the_disk(tmp_path, pg):
    db = SavedGames(pg)
    with site(tmp_path, "before", db) as c:
        path, token = play_solo(c)
        assert PATH.fullmatch(path)
        before = c.get(f"/api/logs/{path}").json()
        assert until(lambda: db.waiting == 0 and db.ready)
        assert c.get("/api/storage").json() == {"kept_in": "database", "working": True, "waiting": 0}
    db = SavedGames(pg)
    with site(tmp_path, "after", db) as c:                     # a redeploy: an empty disk, a new process
        other = path[:-13] + "00000000.json"
        listed = c.get("/api/logs", params={"mine": f"{path},{other}"}).json()
        assert [e["path"] for e in listed] == [path]
        assert c.get(f"/api/logs/{path}").json() == before
        assert c.get(f"/api/logs/{other}").status_code == 404
        assert say(c, path, 0, token).json() == {"share": [{"seat": 0, "yes": True}]}     # still theirs to share
        assert until(lambda: db.waiting == 0)
    with psycopg.connect(pg) as con:
        assert con.execute("SELECT shared FROM saved_games WHERE path = %s", (path,)).fetchone() == (True,)


def test_everyone_who_played_must_agree(tmp_path, pg):
    db = SavedGames(pg)
    with site(tmp_path, "room", db) as c:
        path, (ana, ben) = play_room(c)
        f = tmp_path / "room" / path
        state = lambda: shared(json.loads(f.read_text(encoding="utf-8")))  # noqa: E731
        assert not state()
        assert say(c, path, 0, ben).status_code == 403          # not Ben's seat
        assert say(c, path, 2, ana).status_code == 403          # a bot's
        assert say(c, path, 0, "x").status_code == 403
        assert say(c, path, 0, ana).json()["share"] == [{"seat": 0, "yes": True}, {"seat": 1, "yes": False}]
        assert not state()
        assert say(c, path, 1, ben).status_code == 200 and state()
        assert c.get(f"/api/logs/{path}").json()["share"][1] == {"seat": 1, "yes": True}
        assert key_of(ana) not in c.get(f"/api/logs/{path}").text
        raw = json.loads(f.read_text(encoding="utf-8"))
        shown = anonymous(raw, Registry(discover()).for_raw(raw))
        text = json.dumps(shown)
        assert "Ana" not in text and "Ben" not in text and key_of(ana) not in text and "Player 2" in text
        assert say(c, path, 1, ben, yes=False).status_code == 200 and not state()      # and take it back


def test_bad_share_requests(tmp_path):
    with site(tmp_path, "x", None) as c:
        assert c.get("/api/storage").json() == {"kept_in": "files"}
        path, token = play_solo(c)
        assert say(c, path, 0, token).status_code == 200         # works on files alone
        for body, code in (({}, 400), ({"path": path, "seat": True, "yes": True}, 400), ({"path": path, "seat": 0, "yes": 1}, 400),
                           ({"path": "../secret.json", "seat": 0, "yes": True}, 404), ({"path": "@samples/a.json", "seat": 0, "yes": True}, 404)):
            assert c.post("/api/logs/share", json=body, headers={"X-Seat-Token": token}).status_code == code
        assert c.post("/api/logs/share", json={"path": path, "seat": 0, "yes": True}).status_code == 403


def test_a_dead_database_costs_nobody_a_game(tmp_path, monkeypatch, caplog):
    monkeypatch.setattr("tabletop_rl.ui.saved.CONNECT_TIMEOUT", 1)
    db = SavedGames("postgresql://u:hunter2@127.0.0.1:1/none")
    with site(tmp_path, "down", db) as c:
        path, _ = play_solo(c)
        assert c.get(f"/api/logs/{path}").status_code == 200                       # it is on the disk
        assert c.get("/api/storage").json() == {"kept_in": "database", "working": False, "waiting": 1}
        gone = path[:-13] + "00000000.json"
        assert c.get(f"/api/logs/{gone}").status_code == 503                       # not "no such game"
        assert [e["path"] for e in c.get("/api/logs", params={"mine": f"{gone},{path}"}).json()] == [path]
    assert "hunter2" not in caplog.text


def test_it_catches_up_when_the_database_returns(pg, monkeypatch):
    monkeypatch.setattr("tabletop_rl.ui.saved.RETRY", (0.05, 0.1))
    real, up = SavedGames._connect, []
    monkeypatch.setattr(SavedGames, "_connect", lambda self: real(self) if up else (_ for _ in ()).throw(OSError()))
    db = SavedGames(pg)
    path = "play/20260101-000000_A-B-C_seed5_0123abcd.json"
    db.put(path, GAME, {}, '{"v": 1}')
    db.put(path, GAME, {}, '{"v": 2}')
    with pytest.raises(Unavailable):
        db.fetch([path])
    assert db.waiting == 1
    up.append(True)
    assert until(lambda: db.waiting == 0)
    db._down_until = 0.0
    assert db.fetch([path, "play/../x.json"]) == {path: '{"v": 2}'}                # the newest version
    db.close()


def test_a_new_database_has_no_games_rather_than_an_error(pg, monkeypatch):
    with psycopg.connect(pg, autocommit=True) as con:
        con.execute("CREATE DATABASE fresh")
    monkeypatch.setattr(SavedGames, "_work", lambda self: None)      # the table is not made yet
    db = SavedGames(pg.replace("/postgres", "/fresh"))
    assert db.fetch(["play/20260101-000000_A_seed5_0123abcd.json"]) == {}
