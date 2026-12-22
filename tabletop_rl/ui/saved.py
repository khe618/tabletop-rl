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
from typing import Iterable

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
)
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
        self._waiting: OrderedDict[str, tuple[str, bool, bytes]] = OrderedDict()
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
    def put(self, path: str, game: str, raw: dict, text: str) -> None:
        """Save (or replace) a game soon; returns at once."""
        with self._cv:
            self._waiting.pop(path, None)
            self._waiting[path] = (game, raw.get("public") is True, gzip.compress(text.encode("utf-8")))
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
                    for path, (game, ok, blob) in batch.items():
                        con.execute(UPSERT, (path, game, ok, blob))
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

    def close(self, timeout: float = 10.0) -> None:
        """Write what is waiting (one last try), then stop."""
        with self._cv:
            self._closing = True
            self._cv.notify_all()
        self._thread.join(timeout)

    # ------------------------------------------------------------- reading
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
