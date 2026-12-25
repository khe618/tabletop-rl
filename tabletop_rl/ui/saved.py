"""Games kept in Postgres, so they outlive the server's disk and memory.

``play.py`` writes a finished game to ``<logs>/play/`` as always; with a
``SavedGames`` it is also queued for the database. The disk is then a cache:
when a game's file is gone (a redeploy starts with an empty disk), ``LogStore``
fetches it back under the same path, so links and replay lists keep working.

A database that is down never holds up a game: writes happen on a background
thread that retries, and reads fail with ``Unavailable``.

Finished games are public: the newest are listed on the Watch page (``latest``).
The log says so (``"public": true``); games saved before that was the rule lack
it and still open only from their link. To take a game off the list, set its
``shared`` to false in the database, then restart the server.

Games being played and open rooms are kept too (``live_games``), one small row
each, so that they survive a restart: ``keep`` replaces a row after each move,
``forget`` removes it when the game is over, and a row nobody has touched for a
while runs out. What is in one is up to ``play.py`` and ``rooms.py``.

During a deploy the old server still runs for a minute beside the new one. A row
belongs to the server that last asked for it (``take``): the other one can no
longer write it, and hears of it through ``on_lost``.
"""

from __future__ import annotations

import gzip
import json
import logging
import re
import secrets
import threading
import time
from collections import OrderedDict
from typing import Any, Callable, Iterable

log = logging.getLogger(__name__)

# What play.py names its files; nothing else is ever looked up in the database.
PATH = re.compile(r"play/\d{8}-\d{6}_[A-Za-z0-9-]{1,60}_seed\d{1,20}_[0-9a-f]{8}\.json")
CONNECT_TIMEOUT = 8            # seconds
RETRY = (2.0, 300.0)           # first and longest wait between attempts
DOWN_FOR = 15.0                # after a failed read, fail at once for this long
MAX_WAITING = 2000             # games queued while the database is down (they stay on disk)
LIVE_PAUSE = 1.0               # seconds between writes of games being played
MAX_LIVE = 1000                # of them kept, the latest; each is at most some 20 KB
TIDY_EVERY = 3600.0            # seconds between removals of rows that ran out
SETTLE = 5.0                   # longest wait for a write to go through

SCHEMA = """
CREATE TABLE IF NOT EXISTS saved_games (
    path      text PRIMARY KEY,                    -- as in the game's link; starts with the time it ended
    game      text NOT NULL,
    saved_at  timestamptz NOT NULL DEFAULT now(),
    shared    boolean NOT NULL DEFAULT false,      -- listed on the Watch page
    log       bytea NOT NULL                       -- the log's JSON, gzipped
);
-- what each move was worth (analysis.py); no names in it
CREATE TABLE IF NOT EXISTS game_analysis (
    path     text PRIMARY KEY,
    analysis bytea NOT NULL                        -- JSON, gzipped
);
-- accounts (accounts.py)
CREATE TABLE IF NOT EXISTS users (
    id         bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    google_sub text NOT NULL UNIQUE,
    name       text NOT NULL DEFAULT '',           -- '' until they choose one
    created_at timestamptz NOT NULL DEFAULT now()
);
-- the address of their public profile: not ``id``, which would count the accounts
ALTER TABLE users ADD COLUMN IF NOT EXISTS public_id text NOT NULL DEFAULT substr(replace(gen_random_uuid()::text, '-', ''), 1, 12);
CREATE UNIQUE INDEX IF NOT EXISTS users_public_id ON users (public_id);
CREATE TABLE IF NOT EXISTS sessions (
    token_hash bytea PRIMARY KEY,
    user_id    bigint NOT NULL REFERENCES users ON DELETE CASCADE,
    expires_at timestamptz NOT NULL
);
CREATE INDEX IF NOT EXISTS sessions_user ON sessions (user_id);
CREATE TABLE IF NOT EXISTS user_games (
    user_id   bigint NOT NULL REFERENCES users ON DELETE CASCADE,
    path      text NOT NULL,
    seat      int,
    place     int,                                 -- NULL: not counted in the numbers
    agreed    int,                                 -- moves that matched the bot's, of ``decisions``
    decisions int,
    played    boolean NOT NULL,                    -- false: added from a browser's list (no longer possible)
    PRIMARY KEY (user_id, path)
);
ALTER TABLE user_games ADD COLUMN IF NOT EXISTS facts jsonb;    -- for the profile page (profile.py); NULL: not worked out yet
CREATE INDEX IF NOT EXISTS user_games_path ON user_games (path);
-- every seat that shows an account's name, so that deleting it finds them all:
-- also a second seat, and one a bot took over
CREATE TABLE IF NOT EXISTS named_seats (
    user_id bigint NOT NULL REFERENCES users ON DELETE CASCADE,
    path    text NOT NULL,
    seat    int NOT NULL,
    PRIMARY KEY (user_id, path, seat)
);
-- games being played and open rooms; a row goes when the game is over
CREATE TABLE IF NOT EXISTS live_games (
    key        text PRIMARY KEY,                   -- "game:<id>" or "room:<id>"
    game       text NOT NULL,
    owner      text NOT NULL,                      -- the server process that has it
    saved_at   timestamptz NOT NULL DEFAULT now(),
    expires_at timestamptz NOT NULL,
    users      bigint[] NOT NULL,                  -- accounts whose names are in it
    state      bytea NOT NULL                      -- JSON, gzipped
)
"""
# (nothing for an account deleted since)
LINK = """
INSERT INTO user_games (user_id, path, seat, place, agreed, decisions, played)
SELECT id, %s, %s, %s, %s, %s, true FROM users WHERE id = %s
ON CONFLICT (user_id, path) DO UPDATE SET seat = EXCLUDED.seat, place = EXCLUDED.place,
    agreed = EXCLUDED.agreed, decisions = EXCLUDED.decisions, played = true
"""
NAMED = """
INSERT INTO named_seats (user_id, path, seat) SELECT id, %s, %s FROM users WHERE id = %s
ON CONFLICT DO NOTHING
"""
UPSERT = """
INSERT INTO saved_games (path, game, shared, log) VALUES (%s, %s, %s, %s)
ON CONFLICT (path) DO UPDATE SET shared = EXCLUDED.shared, log = EXCLUDED.log
"""
# (a new game's; no row comes back if another server has it by now)
KEEP = """
INSERT INTO live_games (key, game, owner, expires_at, users, state)
VALUES (%s, %s, %s, now() + make_interval(secs => %s), %s::bigint[], %s)
ON CONFLICT (key) DO UPDATE SET saved_at = now(), expires_at = EXCLUDED.expires_at,
    users = EXCLUDED.users, state = EXCLUDED.state WHERE live_games.owner = EXCLUDED.owner
RETURNING key
"""
# Later on a missing row stays missing: another server finished the game, or it ran out.
KEEP_ON = """
UPDATE live_games SET saved_at = now(), expires_at = now() + make_interval(secs => %s), users = %s::bigint[], state = %s
WHERE key = %s AND owner = %s
"""


def rename_live(state: dict, user: int, name: str) -> None:
    """Take account ``user`` out of a kept game: its seats are called ``name``."""
    for part in ("session", "room"):
        for seat in (state.get(part) or {}).get("seats", ()):
            if seat.get("user") == user:
                seat["name"], seat["user"] = name, None


class Unavailable(Exception):
    """The database cannot be reached right now."""


class SavedGames:
    def __init__(self, url: str):
        self._url = url
        self._waiting: OrderedDict[str, tuple[str, bool, bytes, list[dict]]] = OrderedDict()
        # by key: (game, users, seconds to keep it, JSON), or None to remove the row
        self._live: OrderedDict[str, tuple[str, list[int], float, bytes] | None] = OrderedDict()
        self._written: set[str] = set()     # keys that this server has had a row for
        self._tidied: float | None = None
        self.owner = secrets.token_hex(8)
        self.on_lost: Callable[[str], None] | None = None      # called with the key of a game another server took over
        self._cv = threading.Condition()
        self._closing = False
        self._down_until = 0.0
        self.ready = False             # the table exists and the last write attempt worked
        self._thread = threading.Thread(target=self._work, name="saved-games", daemon=True)
        self._thread.start()

    def _connect(self):
        import psycopg
        # one short connection per use: the database can sleep in between, and a
        # pooled URL (pgbouncer) does not allow prepared statements
        return psycopg.connect(self._url, connect_timeout=CONNECT_TIMEOUT, prepare_threshold=None)

    # ------------------------------------------------------------- writing
    def put(self, path: str, game: str, raw: dict, text: str, links: Iterable[dict] = ()) -> None:
        """Save (or replace) a game soon; returns at once. ``links``: the accounts
        in it, ``{user, seat, place, agreed, decisions, named}`` each (``named``: the
        seats with its name; ``seat`` None: none that it played to the end)."""
        with self._cv:
            self._waiting.pop(path, None)
            self._waiting[path] = (game, raw.get("public") is True, gzip.compress(text.encode("utf-8")), list(links))
            while len(self._waiting) > MAX_WAITING:
                self._waiting.popitem(last=False)
            self._cv.notify_all()

    @property
    def waiting(self) -> int:
        """Finished games still to be written (``live_waiting``: ones being played)."""
        with self._cv:
            return len(self._waiting)

    @property
    def live_waiting(self) -> int:
        with self._cv:
            return len(self._live)

    def keep(self, key: str, game: str, state: dict, users: Iterable[int], seconds: float) -> None:
        """Save (or replace) a game being played soon; returns at once. It runs out
        ``seconds`` from then."""
        text = json.dumps(state, separators=(",", ":"), default=float).encode("utf-8")
        with self._cv:
            self._live.pop(key, None)
            self._live[key] = (game, sorted(set(users)), seconds, text)
            while len(self._live) > MAX_WAITING:
                self._live.popitem(last=False)
            self._cv.notify_all()

    def forget(self, key: str) -> None:
        """The game is over or abandoned: remove its row soon."""
        with self._cv:
            self._live.pop(key, None)
            self._live[key] = None
            self._cv.notify_all()

    def _work(self) -> None:
        wait, made = RETRY[0], False
        while True:
            with self._cv:
                while made and not self._waiting and not self._live and not self._closing:
                    self._cv.wait()
                if self._closing and not self._waiting and not self._live:
                    return
                batch = dict(list(self._waiting.items())[:50])
                # a finished game is saved before (or together with) the removal of its live row
                live = dict(self._live) if len(batch) == len(self._waiting) else {}
            try:
                with self._connect() as con:
                    if not made:
                        con.execute(SCHEMA)
                    for path, (game, ok, blob, links) in batch.items():
                        con.execute(UPSERT, (path, game, ok, blob))
                        for k in links:
                            if k["seat"] is not None:
                                con.execute(LINK, (path, k["seat"], k["place"], k["agreed"], k["decisions"], k["user"]))
                            for seat in k["named"]:
                                con.execute(NAMED, (path, seat, k["user"]))
                    lost = self._write_live(con, live)
            except Exception as e:  # noqa: BLE001 - keep the games and try again
                # the type only: a bad URL's error text can contain the password
                log.warning("saved games: database unavailable (%s), %d waiting", type(e).__name__, len(batch) + len(live))
                self.ready = False
                with self._cv:
                    if self._closing:
                        return
                    self._cv.wait_for(lambda: self._closing, wait)
                wait = min(wait * 2, RETRY[1])
                continue
            made, wait, self.ready = True, RETRY[0], True
            with self._cv:
                for path, item in batch.items():
                    if self._waiting.get(path) is item:     # not replaced meanwhile
                        del self._waiting[path]
                for key, item in live.items():
                    (self._written.discard if item is None else self._written.add)(key)
                    if key in self._live and self._live[key] is item:
                        del self._live[key]
                self._cv.notify_all()                       # ``settle`` may be waiting
            for key in lost:
                try:
                    if self.on_lost is not None:
                        self.on_lost(key)
                except Exception:  # noqa: BLE001 - this thread must go on
                    log.exception("could not let go of a game")
            if live:            # a quick succession of moves becomes one write
                with self._cv:
                    self._cv.wait_for(lambda: self._closing, LIVE_PAUSE)

    def _write_live(self, con, live: dict) -> list[str]:
        """Returns the keys that another server has taken."""
        lost = []
        for key, item in live.items():
            if item is None:
                con.execute("DELETE FROM live_games WHERE key = %s AND owner = %s", (key, self.owner))
                continue
            game, users, seconds, text = item
            if key in self._written:
                if con.execute(KEEP_ON, (seconds, users, gzip.compress(text), key, self.owner)).rowcount == 0 and \
                        con.execute("SELECT 1 FROM live_games WHERE key = %s", (key,)).fetchone():
                    lost.append(key)
            elif con.execute(KEEP, (key, game, self.owner, seconds, users, gzip.compress(text))).fetchone() is None:
                lost.append(key)
        now = time.monotonic()
        if live and (self._tidied is None or now - self._tidied >= TIDY_EVERY):
            con.execute("DELETE FROM live_games WHERE expires_at < now() OR key IN "
                        "(SELECT key FROM live_games WHERE expires_at >= now() ORDER BY saved_at DESC OFFSET %s)", (MAX_LIVE,))
            self._tidied = now
        return lost

    def settle(self, user: int) -> None:
        """Refuse (``Unavailable``) while a game of ``user`` waits to be saved."""
        with self._cv:
            if not self._cv.wait_for(lambda: not any(x and user in x[1] for x in self._live.values()), SETTLE):
                raise Unavailable
            if any(k["user"] == user for *_, links in self._waiting.values() for k in links):
                raise Unavailable

    def run(self, work: Callable[[Any], Any]) -> Any:
        """``work(connection)`` in one transaction; ``Unavailable`` if the
        database can't be reached."""
        if time.monotonic() < self._down_until:
            raise Unavailable
        try:
            with self._connect() as con:
                return work(con)
        except Exception as e:  # noqa: BLE001
            import psycopg
            if not isinstance(e, (psycopg.Error, OSError)):
                raise
            log.warning("accounts: database failed (%s)", type(e).__name__)
            if isinstance(e, (psycopg.OperationalError, OSError)):
                self._down_until = time.monotonic() + DOWN_FOR
            raise Unavailable from None

    def close(self, timeout: float = 10.0) -> None:
        """Write what is waiting (one last try), then stop."""
        with self._cv:
            self._closing = True
            self._cv.notify_all()
        self._thread.join(timeout)

    def put_analysis(self, path: str, text: str) -> None:
        if PATH.fullmatch(path):
            blob = gzip.compress(text.encode("utf-8"))
            self.run(lambda con: con.execute(
                "INSERT INTO game_analysis (path, analysis) VALUES (%s, %s) "
                "ON CONFLICT (path) DO UPDATE SET analysis = EXCLUDED.analysis", (path, blob)))

    # ------------------------------------------------------------- games being played
    def take(self, key: str) -> dict | None:
        """The game kept under ``key``, which from now on belongs to this server."""
        with self._cv:
            if key in self._live:              # not written yet
                item = self._live[key]
                return json.loads(item[3]) if item else None
        rows = self._read("UPDATE live_games SET owner = %s WHERE key = %s AND expires_at > now() RETURNING state",
                          (self.owner, key))
        if not rows:
            return None
        with self._cv:
            self._written.add(key)
        return json.loads(gzip.decompress(bytes(rows[0][0])))

    def taken(self, keys: list[str]) -> list[str]:
        """Those of ``keys`` that belong to another server by now."""
        return [k for (k,) in self._read("SELECT key FROM live_games WHERE key = ANY(%s) AND owner <> %s",
                                         (keys, self.owner))]

    # ------------------------------------------------------------- reading
    def analysis(self, path: str) -> str | None:
        if not PATH.fullmatch(path):
            return None
        rows = self._read("SELECT analysis FROM game_analysis WHERE path = %s", (path,))
        return gzip.decompress(bytes(rows[0][0])).decode("utf-8") if rows else None

    def _read(self, sql: str, args: tuple) -> list[tuple]:
        import psycopg
        if time.monotonic() < self._down_until:
            raise Unavailable
        try:
            with self._connect() as con:
                return con.execute(sql, args).fetchall()
        except psycopg.errors.UndefinedTable:      # a new database: nothing saved yet
            return []
        except Exception as e:  # noqa: BLE001
            log.warning("saved games: read failed (%s)", type(e).__name__)
            self._down_until = time.monotonic() + DOWN_FOR
            raise Unavailable from None

    def latest(self, n: int) -> list[str]:
        """Paths of the ``n`` newest listed games, newest first."""
        return [p for (p,) in self._read(
            "SELECT path FROM saved_games WHERE shared ORDER BY path DESC LIMIT %s", (n,))]

    def fetch(self, paths: Iterable[str]) -> dict[str, str]:
        """``{path: log JSON}`` for those of ``paths`` that are saved."""
        paths = [p for p in paths if PATH.fullmatch(p)]
        if not paths:
            return {}
        rows = self._read("SELECT path, shared, log FROM saved_games WHERE path = ANY(%s)", (paths,))
        out = {}
        for path, listed, blob in rows:
            text = gzip.decompress(bytes(blob)).decode("utf-8")
            if not listed:                      # perhaps taken off the list since it was saved
                raw = json.loads(text)
                if raw.pop("public", None) is not None:
                    text = json.dumps(raw, separators=(",", ":"))
            out[path] = text
        return out
