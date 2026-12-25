"""Accounts (tabletop_rl/ui/accounts.py) against a fake Google token endpoint
and a throwaway Postgres server."""

import base64
import json
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

pytest.importorskip("psycopg")
pytest.importorskip("fastapi")
import psycopg  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from test_saved import GAME, first_move, pg, until  # noqa: E402, F401

from tabletop_rl.ui.accounts import SESSION_COOKIE, SIGNIN_COOKIE, Accounts, safe_next  # noqa: E402
from tabletop_rl.ui import app as app_module  # noqa: E402
from tabletop_rl.ui.analysis import VERSION as ANALYSIS, fingerprint  # noqa: E402
from tabletop_rl.ui.app import create_app  # noqa: E402
from tabletop_rl.ui.saved import SavedGames  # noqa: E402

SITE = "https://games.test"
ORIGIN = {"Origin": SITE}


class Google:
    """Answers the token request with an ID token for ``claims``."""

    def __init__(self):
        self.claims, self.asked, google = {}, [], self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                body = self.rfile.read(int(self.headers["Content-Length"])).decode()
                google.asked.append(dict(urllib.parse.parse_qsl(body)))
                part = base64.urlsafe_b64encode(json.dumps(google.claims).encode()).rstrip(b"=").decode()
                self.send_response(200)
                self.end_headers()
                self.wfile.write(json.dumps({"id_token": f"h.{part}.s"}).encode())

            def log_message(self, *a):
                pass
        self.server = HTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}/token"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()


@pytest.fixture(scope="module")
def google():
    g = Google()
    yield g
    g.server.shutdown()


@pytest.fixture()
def app(tmp_path, pg, google):  # noqa: F811
    db = SavedGames(pg)
    assert until(lambda: db.ready)
    with psycopg.connect(pg) as con:
        con.execute("TRUNCATE users, sessions, user_games, named_seats, saved_games")
    a = create_app(tmp_path, runs_dir=tmp_path / "none", public=True, saved=db,
                   accounts=Accounts(db, "client-1", "secret-1", SITE, token_url=google.url))
    a.state.db = db
    yield a
    db.close()


def browser(app):
    return TestClient(app, base_url=SITE, follow_redirects=False)


def go_to_google(c, next="/me"):
    r = c.get("/auth/google", params={"next": next})
    assert r.status_code == 303 and r.headers["location"].startswith("https://accounts.google.com/")
    return dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(r.headers["location"]).query))


def come_back(c, google, q, sub="g-1", **claims):
    google.claims = {"iss": "https://accounts.google.com", "aud": "client-1", "exp": time.time() + 60,
                     "nonce": q["nonce"], "sub": sub, **claims}
    return c.get("/auth/google/callback", params={"code": "c-1", "state": q["state"]})


def sign_in(app, google, sub="g-1", name=None):
    c = browser(app)
    assert come_back(c, google, go_to_google(c), sub).headers["location"] == "/me"
    if name:
        assert c.post("/api/me/name", json={"name": name}, headers=ORIGIN).json() == {"name": name}
    return c


def play_solo(c, name="Zed"):
    d = c.post("/api/play/new", json={"game": GAME, "seats": [
        {"kind": "human", "name": name}, {"kind": "bot", "bot": "greedy"}, {"kind": "bot", "bot": "greedy"}]}).json()
    h = {"X-Play-Token": d["token"]}
    while not (v := c.get(f"/api/play/{d['id']}/view?seat=0", headers=h).json())["status"]["done"]:
        c.post(f"/api/play/{d['id']}/act", headers=h, json={"seat": 0, "action_index": first_move(v["view"], 0)})
    return v["status"]["log_path"]


def games(c, **params):
    r = c.get("/api/me/games", params=params)
    assert r.status_code == 200, r.text
    return r.json()


def test_signing_in_and_out(app, google, pg):  # noqa: F811
    c = browser(app)
    assert c.get("/api/me").json() == {"available": True, "user": None}
    q = go_to_google(c, "/watch")
    assert q["scope"] == "openid profile" and q["redirect_uri"] == f"{SITE}/auth/google/callback"
    r = come_back(c, google, q)
    assert r.headers["location"] == "/me?next=%2Fwatch"          # a new account picks a name first
    cookie = next(v for v in r.headers.get_list("set-cookie") if v.startswith(SESSION_COOKIE + "="))
    assert all(x in cookie.lower() for x in ("httponly", "secure", "samesite=lax", "path=/")) and "domain" not in cookie.lower()
    sent = google.asked[-1]
    assert sent["code_verifier"] and sent["client_secret"] == "secret-1" and sent["redirect_uri"] == q["redirect_uri"]
    me = c.get("/api/me")
    assert me.json() == {"available": True, "user": {"name": ""}} and me.headers["cache-control"] == "no-store"
    c.post("/api/me/name", json={"name": " Zed\u200b  Q "}, headers=ORIGIN)
    assert c.get("/api/me").json()["user"] == {"name": "Zed Q"}
    token = c.cookies[SESSION_COOKIE]
    with psycopg.connect(pg) as con:                             # nothing in the database opens a session
        assert token not in str(con.execute("SELECT * FROM sessions").fetchall())
    assert come_back(c, google, go_to_google(c, "/watch#x")).headers["location"] == "/watch#x"   # same account, back to the page
    assert c.post("/api/me/signout", headers=ORIGIN).status_code == 200
    assert c.get("/api/me").json()["user"] is None
    c.cookies.set(SESSION_COOKIE, c.cookies.get(SESSION_COOKIE) or token)
    with psycopg.connect(pg) as con:
        assert con.execute("SELECT count(*) FROM users").fetchone() == (1,)
        assert con.execute("SELECT count(*) FROM sessions").fetchone() == (1,)    # the first sign-in's


def test_the_google_name_is_only_a_suggestion(app, google, pg):  # noqa: F811
    c = browser(app)
    come_back(c, google, go_to_google(c), given_name=" Ada\u200b ", name="Ada Lovelace", picture="https://x.test/p.jpg")
    assert c.get("/api/me").json()["user"] == {"name": "", "suggested": "Ada"}
    with psycopg.connect(pg) as con:                             # not saved until they do
        assert con.execute("SELECT name FROM users").fetchall() == [("",)]
    c.post("/api/me/name", json={"name": "Countess"}, headers=ORIGIN)
    assert c.get("/api/me").json()["user"] == {"name": "Countess"}
    come_back(c, google, go_to_google(c), given_name="Ada")      # signing in again keeps their own
    assert c.get("/api/me").json()["user"] == {"name": "Countess"}
    for i, odd in enumerate((None, 5, "", "\u200b", ["Ada"])):
        c = browser(app)
        assert come_back(c, google, go_to_google(c), sub=f"odd-{i}", given_name=odd).headers["location"] == "/me"
        assert c.get("/api/me").json()["user"] == {"name": ""}
    c = browser(app)
    come_back(c, google, go_to_google(c), sub="long", given_name="x" * 100)
    assert c.get("/api/me").json()["user"]["suggested"] == "x" * 24


def test_a_forged_or_stale_reply_is_refused(app, google):
    def refused(r, why="failed"):
        return r.headers["location"] == f"/me?signin={why}" and SESSION_COOKIE + "=" not in str(r.headers.get_list("set-cookie"))
    c = browser(app)
    q = go_to_google(c)
    assert refused(c.get("/auth/google/callback", params={"code": "c", "state": "other"}))
    q = go_to_google(c)
    assert refused(come_back(browser(app), google, q))            # another browser: no cookie
    for bad in ({"nonce": "x"}, {"aud": "someone-else"}, {"aud": ["client-1"]}, {"iss": "https://evil.test"},
                {"exp": time.time() - 1}, {"sub": ""}, {"sub": None}, {"sub": 5}):
        assert refused(come_back(c, google, go_to_google(c), **{"sub": "g-1", **bad})), bad
    assert refused(c.get("/auth/google/callback", params={"error": "access_denied"}), "cancelled")
    q = go_to_google(c)
    assert come_back(c, google, q).headers["location"] == "/me"
    assert SIGNIN_COOKIE not in c.cookies
    assert refused(come_back(c, google, q))                       # the same reply again


def test_only_this_sites_pages_are_returned_to():
    for ok in ("/me", "/", "/play#room=ab_C-1", "/watch?x=1"):
        assert safe_next(ok) == ok
    for bad in ("https://evil.test", "//evil.test", "/\\evil.test", "/a\\b", "evil", "", None, "/a\nb", "/a b", "/" + "x" * 500):
        assert safe_next(bad) == "/me", bad


def test_attempts_are_limited(app, google):
    c = browser(app)
    codes = [c.get("/auth/google/callback", params={"code": "c", "state": "s"}).headers["location"] for _ in range(25)]
    assert set(codes) == {"/me?signin=failed"}
    assert come_back(c, google, go_to_google(c)).headers["location"] == "/me?signin=failed"


def test_changes_must_come_from_the_site(app, google):
    c = sign_in(app, google, name="Zed")
    for path, body in (("name", {"name": "x"}), ("signout", {}), ("delete", {"confirm": True})):
        for headers in ({}, {"Origin": "https://evil.test"}, {"Origin": "null"}):
            assert c.post(f"/api/me/{path}", json=body, headers=headers).status_code == 403
        assert browser(app).post(f"/api/me/{path}", json=body, headers=ORIGIN).status_code == 401
    assert c.get("/api/me").json()["user"] == {"name": "Zed"}
    assert browser(app).get("/api/me/games").status_code == 401


def test_games_follow_the_account(app, google, pg):  # noqa: F811
    zed, guest = sign_in(app, google, name="Zed"), browser(app)
    mine, theirs = play_solo(zed), play_solo(guest, "Ann")
    assert "Zed" not in mine and "seven-wonders" in mine
    assert until(lambda: app.state.db.waiting == 0)
    other_device = sign_in(app, google)
    d = games(other_device)
    assert [(g["path"], g["seat"]) for g in d["games"]] == [(mine, 0)] and not d["more"]
    assert d["numbers"]["played"] == 1
    # one once added from a browser's list, which anyone could claim, is listed but not counted
    with psycopg.connect(pg) as con:
        con.execute("INSERT INTO user_games (user_id, path, played) SELECT user_id, %s, false FROM user_games WHERE path = %s", (theirs, mine))
    d = games(zed)
    assert {g["path"] for g in d["games"]} == {mine, theirs} and d["numbers"]["played"] == 1
    ann = sign_in(app, google, "g-2")
    assert games(ann) == {"games": [], "more": False, "last": None,
                          "numbers": {"played": 0, "won": 0, "agreed": 0, "decisions": 0}}


def profile(c):
    r = c.get("/api/me/profile")
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    return r.json()


def test_a_profile_is_the_accounts_own(app, google, pg, tmp_path, monkeypatch):  # noqa: F811
    assert browser(app).get("/api/me/profile").status_code == 401
    zed, ann = sign_in(app, google, name="Zed"), sign_in(app, google, "g-2", "Ann")
    link = profile(zed)["link"]
    assert profile(zed) == {"name": "Zed", "since": time.strftime("%Y-%m-%d", time.gmtime()), "link": link, "pending": 0, "games": []}
    paths = [play_solo(zed), play_solo(zed)]
    play_solo(browser(app), "Zed")                                # a guest's
    assert until(lambda: app.state.db.waiting == 0)
    assert profile(ann)["games"] == []
    for p in paths:                                               # only the database has them now
        (tmp_path / p).unlink()
    monkeypatch.setattr(app_module, "FACTS_SECONDS", 0)           # one game a visit
    assert [profile(zed)["pending"], profile(zed)["pending"]] == [1, 0]
    monkeypatch.setattr(app_module, "facts_of", lambda *a: pytest.fail("worked out again"))
    (g,) = profile(zed)["games"]
    assert (g["name"], g["played"], sum(g["places"]), g["even"]) == (GAME, 2, 2, .667)
    assert g["against"] == [{"who": "scripted", "played": 2, "won": g["won"], "even": .667}]
    assert g["score"]["path"] in paths and sum(p["mine"] for p in g["parts"]) == pytest.approx(g["score"]["average"], abs=.5)
    assert zed.post("/api/me/delete", json={"confirm": True}, headers=ORIGIN).status_code == 200
    assert zed.get("/api/me/profile").status_code == 401


def test_anyone_can_see_a_public_profile(app, google, pg):  # noqa: F811
    zed, visitor = sign_in(app, google, name="Zed"), browser(app)
    listed, unlisted, claimed = play_solo(zed), play_solo(zed), play_solo(visitor, "Ann")
    assert until(lambda: app.state.db.waiting == 0)
    with psycopg.connect(pg) as con:
        con.execute("UPDATE saved_games SET shared = false WHERE path = %s", (unlisted,))
        con.execute("INSERT INTO user_games (user_id, path, played) SELECT user_id, %s, false FROM user_games WHERE path = %s", (claimed, listed))
    link = profile(zed)["link"]
    assert visitor.get(link).status_code == 200
    d = visitor.get(f"/api{link}").json()
    assert set(d) == {"name", "since", "link", "pending", "games"} and d["name"] == "Zed"
    assert d["games"][0]["played"] == 1 and profile(zed)["games"][0]["played"] == 2
    mine = visitor.get(f"/api{link}/games").json()
    assert [g["path"] for g in mine["games"]] == [listed] and "numbers" not in mine
    assert unlisted not in json.dumps([d, mine]) and "g-1" not in json.dumps([d, mine])
    who = [visitor.get("/api/players", params={"log": p}).json()["players"] for p in (listed, unlisted, claimed, "nope")]
    assert who == [[{"seat": 0, "id": link.rsplit("/", 1)[1]}], [], [], []]
    nameless = sign_in(app, google, "g-3")                        # nothing to show until they choose a name
    for gone in (profile(nameless)["link"], "/players/" + "0" * 12, "/players/1"):
        assert visitor.get(f"/api{gone}").status_code == visitor.get(f"/api{gone}/games").status_code == 404
    assert zed.post("/api/me/delete", json={"confirm": True}, headers=ORIGIN).status_code == 200
    assert visitor.get(f"/api{link}").status_code == 404
    assert visitor.get("/api/players", params={"log": listed}).json() == {"players": []}


def test_a_database_from_before_profiles_gets_them(app, google, pg):  # noqa: F811
    sign_in(app, google, name="Zed"), sign_in(app, google, "g-2", "Ann")
    with psycopg.connect(pg) as con:
        con.execute("ALTER TABLE users DROP COLUMN public_id")
        con.execute("ALTER TABLE user_games DROP COLUMN facts")
    db = SavedGames(pg)
    assert until(lambda: db.ready)
    db.close()
    with psycopg.connect(pg) as con:
        assert con.execute("SELECT count(DISTINCT public_id) FROM users").fetchone() == (2,)
        con.execute("SELECT facts FROM user_games")


def test_a_profile_catches_up(app, google, pg, tmp_path):  # noqa: F811
    """With an analysis finished later, facts of an older version and a game that can't be read."""
    zed = sign_in(app, google, name="Zed")
    a, b = play_solo(zed), play_solo(zed)
    assert until(lambda: app.state.db.waiting == 0)
    assert profile(zed)["pending"] == 0
    with psycopg.connect(pg) as con:
        assert [f["analysed"] for f, in con.execute("SELECT facts FROM user_games")] == [False, False]
        con.execute("UPDATE user_games SET facts = '{\"v\": 0}' WHERE path = %s", (b,))
    raw = json.loads((tmp_path / a).read_text())
    app.state.db.put_analysis(a, json.dumps({"v": ANALYSIS, "of": fingerprint(raw), "wins": {}, "moves": {}}))
    assert profile(zed)["games"][0]["played"] == 2
    with psycopg.connect(pg) as con:
        assert dict(con.execute("SELECT path, facts->>'analysed' FROM user_games").fetchall()) == {a: "true", b: "false"}
        assert "Zed" not in str(con.execute("SELECT facts FROM user_games").fetchall())
        con.execute("UPDATE user_games SET facts = NULL WHERE path = %s", (b,))
    (tmp_path / b).write_text(json.dumps({"game": GAME}))
    d = profile(zed)
    assert d["pending"] == 1 and d["games"][0]["played"] == 1


def test_rooms_link_each_seat_to_its_account(app, google, pg):  # noqa: F811
    zed, ann, late = sign_in(app, google, "z", "Zed"), sign_in(app, google, "a", "Ann"), sign_in(app, google, "l", "Lee")
    d = zed.post("/api/rooms", json={"game": GAME, "name": "Zed"}).json()
    rid, host = d["room"]["id"], {"X-Host-Token": d["host_token"]}
    toks = {0: d["seat_token"], 1: ann.post(f"/api/rooms/{rid}/join", json={"seat": 1, "name": "Ann"}).json()["seat_token"]}
    zed.post(f"/api/rooms/{rid}/seats/2", json={"kind": "bot", "bot": "greedy"}, headers=host)
    room = zed.post(f"/api/rooms/{rid}/start", headers=host)
    assert "user" not in room.text.replace("user_", "")
    zed.post(f"/api/rooms/{rid}/seats/1", json={"kind": "open"}, headers=host)      # Ann is replaced by Lee
    toks[1] = late.post(f"/api/rooms/{rid}/join", json={"seat": 1, "name": "Lee"}).json()["seat_token"]
    while True:
        for seat, t in toks.items():
            v = zed.get(f"/api/rooms/{rid}/view", headers={"X-Seat-Token": t}).json()
            if v["status"]["done"]:
                break
            if seat in v["status"]["waiting"]:
                zed.post(f"/api/rooms/{rid}/act", json={"action_index": first_move(v["view"], seat)}, headers={"X-Seat-Token": t})
        if v["status"]["done"]:
            break
    assert until(lambda: app.state.db.waiting == 0)
    assert games(zed)["numbers"]["played"] == 1 and games(zed)["games"][0]["seat"] == 0
    assert games(ann)["games"] == []
    assert games(late)["games"][0]["seat"] == 1 and games(late)["numbers"]["played"] == 0     # took over part-way


def test_deleting_an_account_takes_its_name_out(app, google, pg, tmp_path):  # noqa: F811
    zed = sign_in(app, google, name="Zanzibar")
    mine, theirs = play_solo(zed, "Zanzibar"), play_solo(browser(app), "Ann")
    assert until(lambda: app.state.db.waiting == 0)
    assert "Zanzibar" in zed.get(f"/api/logs/{mine}").text
    assert zed.post("/api/me/delete", json={}, headers=ORIGIN).status_code == 400
    session = zed.cookies[SESSION_COOKIE]
    assert zed.post("/api/me/delete", json={"confirm": True}, headers=ORIGIN).status_code == 200
    again = browser(app)
    again.cookies.set(SESSION_COOKIE, session)
    assert again.get("/api/me").json()["user"] is None
    log = again.get(f"/api/logs/{mine}")
    assert "Zanzibar" not in log.text and "Guest" in log.text
    assert "Ann" in again.get(f"/api/logs/{theirs}").text         # not theirs to change
    listed = again.get("/api/logs").json()
    assert "Zanzibar" not in str(listed) and mine in [e["path"] for e in listed if e.get("latest")]
    (tmp_path / mine).unlink()                                     # and in the database's copy
    assert "Zanzibar" not in again.get(f"/api/logs/{mine}").text
    with psycopg.connect(pg) as con:
        assert [con.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in ("users", "sessions", "user_games", "named_seats")] == [0, 0, 0, 0]


def test_a_game_not_over_yet_loses_the_name_too(app, google):
    zed = sign_in(app, google, name="Zanzibar")
    d = zed.post("/api/play/new", json={"game": GAME, "seats": [
        {"kind": "human", "name": "Zanzibar"}, {"kind": "bot", "bot": "greedy"}, {"kind": "bot", "bot": "greedy"}]}).json()
    assert zed.post("/api/me/delete", json={"confirm": True}, headers=ORIGIN).status_code == 200
    h = {"X-Play-Token": d["token"]}
    while not (v := zed.get(f"/api/play/{d['id']}/view?seat=0", headers=h).json())["status"]["done"]:
        zed.post(f"/api/play/{d['id']}/act", headers=h, json={"seat": 0, "action_index": first_move(v["view"], 0)})
    log = zed.get(f"/api/logs/{v['status']['log_path']}").text
    assert "Zanzibar" not in log and "Guest" in log


def test_the_kept_copy_of_a_game_loses_the_name_too(app, google, pg):  # noqa: F811
    """A copy that this server wrote, one it hasn't yet, and one of a game only the database has."""
    zed = sign_in(app, google, name="Zanzibar")
    bot = {"kind": "bot", "bot": "greedy"}
    ids = []

    def solo():
        d = zed.post("/api/play/new", json={"game": GAME, "seats": [{"kind": "human", "name": "Zanzibar"}, bot, bot]}).json()
        ids.append(f"game:{d['id']}")

    def room():
        ids.append("room:" + zed.post("/api/rooms", json={"game": GAME, "name": "Zanzibar"}).json()["room"]["id"])
    solo()
    room()
    assert until(lambda: app.state.db.live_waiting == 0)
    app.state.play.sessions.clear()
    solo()
    room()
    assert zed.post("/api/me/delete", json={"confirm": True}, headers=ORIGIN).status_code == 200
    assert until(lambda: app.state.db.live_waiting == 0)
    with psycopg.connect(pg) as con:
        assert con.execute("SELECT count(*) FROM live_games WHERE key = ANY(%s) AND users <> '{}'", (ids,)).fetchone() == (0,)
    for key in ids:
        text = str(app.state.db.take(key))
        assert "Zanzibar" not in text and "Guest" in text


def test_every_seat_with_the_name_loses_it(app, google):
    """Two seats of one account, and one a bot took over."""
    zed, ann = sign_in(app, google, "z", "Zanzibar"), sign_in(app, google, "a", "Annabel")
    d = zed.post("/api/rooms", json={"game": GAME, "name": "Zanzibar"}).json()
    rid, host = d["room"]["id"], {"X-Host-Token": d["host_token"]}
    toks = {0: d["seat_token"], 1: zed.post(f"/api/rooms/{rid}/join", json={"seat": 1, "name": "Zanzibar"}).json()["seat_token"]}
    ann.post(f"/api/rooms/{rid}/join", json={"seat": 2, "name": "Annabel"})
    zed.post(f"/api/rooms/{rid}/start", headers=host)
    session = app.state.rooms.rooms[rid].session
    app.state.play.set_seat_bot(session, 2, "greedy")
    while not session.env.done:
        for seat, t in toks.items():
            v = zed.get(f"/api/rooms/{rid}/view", headers={"X-Seat-Token": t}).json()
            if seat in v["status"]["waiting"]:
                zed.post(f"/api/rooms/{rid}/act", json={"action_index": first_move(v["view"], seat)}, headers={"X-Seat-Token": t})
    assert until(lambda: app.state.db.waiting == 0)
    path = session.log_path
    assert games(ann)["games"] == [] and games(zed)["numbers"]["played"] == 1
    assert "Annabel" in zed.get(f"/api/logs/{path}").text
    for c, name in ((ann, "Annabel"), (zed, "Zanzibar")):
        assert c.post("/api/me/delete", json={"confirm": True}, headers=ORIGIN).status_code == 200
        assert name not in c.get(f"/api/logs/{path}").text


def test_a_copy_fetched_before_a_deletion_does_not_come_back(app, google, tmp_path, monkeypatch):
    zed = sign_in(app, google, name="Zanzibar")
    path = play_solo(zed, "Zanzibar")
    assert until(lambda: app.state.db.waiting == 0)
    (tmp_path / path).unlink()
    fetch = app.state.db.fetch

    def slow(paths):
        got = fetch(paths)
        monkeypatch.setattr(app.state.db, "fetch", fetch)
        assert zed.post("/api/me/delete", json={"confirm": True}, headers=ORIGIN).status_code == 200
        return got
    monkeypatch.setattr(app.state.db, "fetch", slow)
    assert "Zanzibar" not in browser(app).get(f"/api/logs/{path}").text


def test_signing_out_beats_a_lookup_in_progress(app, google, monkeypatch):
    accounts, c = app.state.accounts, sign_in(app, google, name="Zed")
    token = c.cookies[SESSION_COOKIE]
    accounts._cache.clear()
    run = app.state.db.run

    def slow(work):
        got = run(work)
        monkeypatch.setattr(app.state.db, "run", run)
        accounts.sign_out(token)
        return got
    monkeypatch.setattr(app.state.db, "run", slow)
    accounts.user(token)
    assert accounts.user(token) is None


def test_made_up_cookies_never_reach_the_database(app, monkeypatch):
    monkeypatch.setattr(app.state.db, "run", lambda work: pytest.fail("asked the database"))
    for bad in ("x" * 43, "x" * 43 + "." + "y" * 43, "", "é"):
        assert app.state.accounts.user(bad) is None


def test_people_can_go_back_to_where_they_signed_in(app, google):
    c = browser(app)
    q = go_to_google(c, "/play#room=abc")
    assert come_back(c, google, q).headers["location"] == "/me?next=%2Fplay%23room%3Dabc"      # after choosing a name
    go_to_google(c, "/play#room=abc")
    r = c.get("/auth/google/callback", params={"error": "access_denied"})
    assert r.headers["location"] == "/me?signin=cancelled&next=%2Fplay%23room%3Dabc"


def test_an_expired_session_is_over(app, google, pg):  # noqa: F811
    c = sign_in(app, google, name="Zed")
    with psycopg.connect(pg) as con:
        con.execute("UPDATE sessions SET expires_at = now() - interval '1 second'")
    app.state.accounts._cache.clear()
    assert c.get("/api/me").json()["user"] is None


def test_with_the_database_down_people_play_as_guests(app, google, monkeypatch):
    c = sign_in(app, google, name="Zed")
    app.state.accounts._cache.clear()
    monkeypatch.setattr(SavedGames, "_connect", lambda self: (_ for _ in ()).throw(OSError()))
    assert c.get("/api/me").json() == {"available": True, "user": None, "down": True}
    assert c.get("/api/me/games").status_code == 503
    assert c.post("/api/play/new", json={"game": GAME, "seats": [{"kind": "human", "name": "Zed"}] + [{"kind": "bot", "bot": "greedy"}] * 2}).status_code == 200
    assert come_back(c, google, go_to_google(c)).headers["location"] == "/me?signin=down"


def test_no_accounts_unless_configured(tmp_path):
    c = TestClient(create_app(tmp_path, runs_dir=tmp_path / "none", public=True))
    assert c.get("/api/me").json() == {"available": False, "user": None}
    for path in ("/auth/google", "/auth/google/callback", "/api/me/games", "/api/me/profile", "/api/players/" + "0" * 12):
        assert c.get(path).status_code == 404
    assert c.get("/api/players", params={"log": "x"}).json() == {"players": []}
