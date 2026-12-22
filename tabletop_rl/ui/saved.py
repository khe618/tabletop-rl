"""Finished games kept in Postgres, so they outlive the server's disk.

``play.py`` writes a finished game to ``<logs>/play/`` as always; with a
``SavedGames`` it is also queued for the database. The disk is then a cache:
when a game's file is gone (a redeploy starts with an empty disk), ``LogStore``
fetches it back under the same path, so links and replay lists keep working.

A database that is down never holds up a game: writes happen on a background
thread that retries, and reads fail with ``Unavailable``.

Sharing. A log carries a ``share`` block naming everyone who made a move, by
seat and the SHA-256 of the secret their browser holds for it (the seat's
token). A person says yes or no with that secret; the game may be shown as an
example only once all of them said yes (``shared``)::

    "share": {"people": [{"seat": 0, "key": "<sha256 hex>", "yes": false}]}
"""

from __future__ import annotations

import gzip
import hashlib
import hmac
import json
import logging
import re
import threading
import time
from collections import OrderedDict
from typing import Any, Iterable

log = logging.getLogger(__name__)

# What play.py names its files; nothing else is ever looked up in the database.
PATH = re.compile(r"play/\d{8}-\d{6}_[A-Za-z0-9-]{1,60}_seed\d{1,20}_[0-9a-f]{8}\.json")
CONNECT_TIMEOUT = 8            # seconds
RETRY = (2.0, 300.0)           # first and longest wait between attempts
DOWN_FOR = 15.0                # after a failed read, fail at once for this long
MAX_WAITING = 2000             # games queued while the database is down (they stay on disk)

SCHEMA = """
CREATE TABLE IF NOT EXISTS saved_games (
    path      text PRIMARY KEY,                    -- the unguessable part of the game's link
    game      text NOT NULL,
    saved_at  timestamptz NOT NULL DEFAULT now(),
    shared    boolean NOT NULL DEFAULT false,      -- everyone who played agreed to show it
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
            self._waiting[path] = (game, shared(raw), gzip.compress(text.encode("utf-8")))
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
    def fetch(self, paths: Iterable[str]) -> dict[str, str]:
        """``{path: log JSON}`` for those of ``paths`` that are saved."""
        paths = [p for p in paths if PATH.fullmatch(p)]
        if not paths:
            return {}
        if time.monotonic() < self._down_until:
            raise Unavailable
        import psycopg
        try:
            with self._connect() as con:
                rows = con.execute("SELECT path, log FROM saved_games WHERE path = ANY(%s)", (paths,)).fetchall()
        except psycopg.errors.UndefinedTable:      # a new database: nothing saved yet
            return {}
        except Exception as e:  # noqa: BLE001
            log.warning("saved games: read failed (%s)", type(e).__name__)
            self._down_until = time.monotonic() + DOWN_FOR
            raise Unavailable from None
        return {p: gzip.decompress(bytes(b)).decode("utf-8") for p, b in rows}


# --------------------------------------------------------------------------- #
# Sharing
# --------------------------------------------------------------------------- #
def key_of(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _people(raw: Any) -> list[dict]:
    block = raw.get("share") if isinstance(raw, dict) else None
    return block["people"] if isinstance(block, dict) and isinstance(block.get("people"), list) else []


def shared(raw: Any) -> bool:
    people = _people(raw)
    return bool(people) and all(p.get("yes") is True for p in people)


def share_state(raw: Any) -> list[dict]:
    """``[{seat, yes}]`` for everyone who played; empty: this game can't be shared."""
    return [{"seat": p["seat"], "yes": p.get("yes") is True} for p in _people(raw)]


def answer(raw: dict, seat: int, token: str, yes: bool) -> bool:
    """Record the answer of the person who holds ``token`` for ``seat``; False
    if nobody who played does."""
    key, found = key_of(token), False
    for p in _people(raw):
        if p["seat"] == seat and hmac.compare_digest(str(p.get("key")), key):
            p["yes"], found = yes, True
    return found


def anonymous(raw: dict, plugin: Any) -> dict:
    """A copy without names or keys, to publish as an example. ``plugin.rename``
    replaces the players' names wherever the game's log keeps them."""
    d = json.loads(json.dumps(raw))
    played = {p["seat"] for p in _people(d)}
    d.pop("share", None)
    names, people, bots = [], 0, 0
    for i, s in enumerate(d["seats"]):
        if i in played or s["kind"] == "human":     # a seat a bot took over keeps the person's name
            people += 1
            names.append("Player" if len(played) < 2 else f"Player {people}")
        else:
            names.append(f"Bot {chr(65 + bots)}")
            bots += 1
        s["name"] = names[-1]
    plugin.rename(d, names)
    return d
