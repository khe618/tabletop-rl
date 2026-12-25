"""Finished games kept in Postgres, so they outlive the server's disk.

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
"""

from __future__ import annotations

import gzip
import json
import logging
import re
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


class Unavailable(Exception):
    """The database cannot be reached right now."""


class SavedGames:
    def __init__(self, url: str):
        self._url = url
        self._waiting: OrderedDict[str, tuple[str, bool, bytes, list[dict]]] = OrderedDict()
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
        with self._cv:
            return len(self._waiting)

    def _work(self) -> None:
        wait, made = RETRY[0], False
        while True:
            with self._cv:
                while made and not self._waiting and not self._closing:
                    self._cv.wait()
                if self._closing and not self._waiting:
                    return
                batch = dict(list(self._waiting.items())[:50])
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
            except Exception as e:  # noqa: BLE001 - keep the games and try again
                # the type only: a bad URL's error text can contain the password
                log.warning("saved games: database unavailable (%s), %d waiting", type(e).__name__, len(batch))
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

    def settle(self, user: int) -> None:
        """Refuse (``Unavailable``) while a game of ``user`` waits to be saved."""
        with self._cv:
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
