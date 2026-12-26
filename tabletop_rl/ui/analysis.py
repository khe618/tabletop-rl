"""What each move of a finished game cost, worked out in the background.

A game offers this by naming ``ANALYSIS_FACTORY`` in its package:
``factory(params, pause)`` with ``run(raw log, known)``, which yields ``(share
done, block)``; ``known`` is the block of an earlier part of the same game. The block is ``{"wins": {step: [share per seat]}, "moves": {step:
{seat: {action: [win, loss, se]}}}}``: everyone's win chances by step, and for
reviewed decisions how often the seat wins after a move, how much less often
than after the best move tried, and that difference's standard error.

It takes seconds on a PC and minutes on a small server, so it keeps up with
games while people play them (``follow``, ``finish``) and the review is there, or
nearly, when the game ends. What it knows of an unfinished game never leaves
this module: it would tell a player how good their options are. Other games are
gone over when somebody opens them.

A page that can does this itself instead (``browser.py``): it says so when it asks (``get``) and
gets a ``job``, or with its moves while the game is played (``Session.reviews`` in ``play.py``), and then nothing is
done here. ``offer`` takes the result from a player of the game.

It does one thing at a time, and stands
aside while a bot in a live game is thinking. The result is kept beside the logs and, if there is one,
in the database. A log may also carry it (``raw["analysis"]``: the samples do).
"""

from __future__ import annotations

import hashlib
import json
import logging
import math
import os
import threading
import time
from collections import OrderedDict
from pathlib import Path
from typing import Any

from tabletop_rl.rl.env import game_attr, make_env

from . import browser
from .play import AGENT_PREFIX, table_size
from .saved import SavedGames, Unavailable

log = logging.getLogger(__name__)

VERSION = 1             # of the stored block; older ones are worked out again
FOLDER = "analysis"     # under the logs directory; not *.json, so never listed as games
MAX_QUEUE = 20
KEEP = 64
MAX_LIVE = 200          # games being played


def fingerprint(raw: dict) -> str:
    """Of the game itself, so that a result is never shown for another game
    saved under the same name. Not of the names in it: those can change."""
    game = {k: raw.get(k) for k in ("seed", "initial", "actions", "annotations", "review")}
    game = json.loads(json.dumps(game))         # the same whether or not it has been through a file
    return hashlib.sha256(json.dumps(game, sort_keys=True).encode()).hexdigest()[:16]


def still_true(known: dict, raw: dict) -> dict:
    """What a live game's block says about positions that ``raw`` still goes through: some
    games let people take moves back. ``known["actions"]``: the moves it was made from."""
    old, new = (json.loads(json.dumps(x)) for x in (known.get("actions") or [], raw["actions"]))
    same = next((i for i, (a, b) in enumerate(zip(old, new)) if a != b), min(len(old), len(new)))
    return {**known, "wins": {i: w for i, w in (known.get("wins") or {}).items() if int(i) <= same},
            "moves": {i: m for i, m in (known.get("moves") or {}).items() if int(i) < same}}


def checked(block: Any, raw: dict, by: str) -> dict:
    """The block of a finished game as a player's page sent it, with nothing in it that an
    analyst couldn't have written; ValueError if something is off."""
    seats, last = table_size(raw, 0), len(raw["actions"])
    steps = {(int(i), int(p)) for p, at in ((raw.get("review") or {}).get("steps") or {}).items() for i in at}
    number = lambda x: isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)  # noqa: E731
    wins, moves = {}, {}
    if not isinstance(block, dict) or not isinstance(block.get("wins"), dict) or not isinstance(block.get("moves"), dict):
        raise ValueError("a block has wins and moves")
    for i, x in block["wins"].items():
        if not 0 <= int(i) <= last or not isinstance(x, list) or not all(number(w) and 0 <= w <= 1 for w in x) \
                or (seats and len(x) != seats) or abs(sum(x) - 1) > 0.01:
            raise ValueError(f"no win chances: {i}")
        wins[str(int(i))] = x
    if str(last) not in wins:
        raise ValueError("the end is missing")
    for i, at in block["moves"].items():
        for p, worth in at.items():
            if (int(i), int(p)) not in steps or not 0 < len(worth) <= 64:
                raise ValueError(f"not a reviewed decision: {i}, {p}")
            for a, x in worth.items():
                if int(a) < 0 or not isinstance(x, list) or len(x) != 3 or not all(number(w) and 0 <= w <= 1 for w in x):
                    raise ValueError(f"not what a move is worth: {i}, {p}")
            moves.setdefault(str(int(i)), {})[str(int(p))] = {str(int(a)): x for a, x in worth.items()}
    return {"v": VERSION, "by": by, "wins": wins, "moves": moves}


class Analyses:
    def __init__(self, root: Path, play, saved: SavedGames | None = None):
        self.root, self.play, self.saved = Path(root) / FOLDER, play, saved
        self._cv = threading.Condition()
        self._queue: OrderedDict[str, tuple[str, dict, str | None]] = OrderedDict()     # path -> (game, raw, session)
        self._live: OrderedDict[str, tuple[str, dict]] = OrderedDict()      # session -> (game, the log so far)
        self._parts: OrderedDict[str, dict] = OrderedDict()                 # session -> block so far
        self._now: tuple[str, float, dict | None] | None = None             # the one being worked on
        self._done: OrderedDict[str, dict | None] = OrderedDict()           # None: it failed
        # (queue, now and done go by path and fingerprint: ``_key``)
        self._thread: threading.Thread | None = None
        self._closing = False

    # ------------------------------------------------------------- asking
    def get(self, rel: str, game: str, raw: dict, here: bool = False) -> dict:
        """``{"state": "done" | "working" | "off", "progress", "block"}``.
        Starts the work if nobody has yet; ``block`` may be partial or None.
        ``here``: the page would rather do it itself. Then, unless it is done, the state is
        ``yours`` if it can, and ``job`` what it needs."""
        if isinstance(raw.get("analysis"), dict):
            return {"state": "done", "progress": 1.0, "block": raw["analysis"]}
        key = self._key(rel, raw)
        with self._cv:
            hit = self._known(key)
        if hit is None:
            block = self._stored(rel, fingerprint(raw))
            with self._cv:
                if block is not None:
                    self._keep(key, block)
                hit = self._known(key)
        if here and (hit is None or hit["state"] == "working"):
            job = self._job(game, raw)
            if job:
                return {"state": "yours", "progress": 0.0, "block": None, "job": job}
        if hit is None:
            with self._cv:
                hit = self._known(key)
                if hit is None:
                    if self._factory(game, raw) is None or len(self._queue) >= MAX_QUEUE or self._closing:
                        return {"state": "off", "progress": 0.0, "block": None}
                    self._queue[key] = (game, raw, None)
                    self._wake()
                    hit = self._known(key)
        return hit

    def _job(self, game: str, raw: dict) -> dict | None:
        if self._factory(game, raw) is None:
            return None
        bot = self._bots(game, raw)[0]["id"]
        rel = bot.removeprefix(AGENT_PREFIX)
        needs = browser.needs(game, rel, self.play.agents.resolve(rel))
        return needs and {**needs, "by": bot, "log": raw}

    def offer(self, rel: str, game: str, raw: dict, block: Any) -> bool:
        """Keep what a player's page worked out (ValueError if it can't be right), unless
        the game has its analysis already."""
        if self.peek(rel, raw) is not None:
            return False
        if self._factory(game, raw) is None:
            raise ValueError("this game has no analysis")
        block = checked(block, raw, self._bots(game, raw)[0]["id"])
        key = self._key(rel, raw)
        with self._cv:
            self._queue.pop(key, None)
            self._keep(key, block)
        self._store(rel, {**block, "of": fingerprint(raw)})
        return True

    def peek(self, rel: str, raw: dict) -> dict | None:
        """The finished block of a log if there is one; starts nothing."""
        if isinstance(raw.get("analysis"), dict):
            return raw["analysis"]
        with self._cv:
            block = self._done.get(self._key(rel, raw))
        return block or self._stored(rel, fingerprint(raw))

    @staticmethod
    def _key(rel: str, raw: dict) -> str:
        return f"{fingerprint(raw)} {rel}"

    def _wake(self) -> None:
        if self._thread is None:
            self._thread = threading.Thread(target=self._work, name="analysis", daemon=True)
            self._thread.start()
        self._cv.notify_all()

    # ------------------------------------------------------------- live games
    def follow(self, sid: str, game: str, raw: dict) -> None:
        """Session ``sid`` has got as far as ``raw``: work on that when there is time."""
        with self._cv:
            if self._closing:
                return
            self._live[sid] = (game, raw)       # keeps its turn if it was waiting already
            while len(self._live) > MAX_LIVE:
                self._live.popitem(last=False)
            self._wake()

    def finish(self, sid: str, rel: str, game: str, raw: dict) -> None:
        """Session ``sid`` is over and saved as ``rel``: do what is left of it."""
        with self._cv:
            self._live.pop(sid, None)
            if not self._closing and len(self._queue) < MAX_LIVE:
                self._queue[self._key(rel, raw)] = (game, raw, sid)
                self._wake()

    def _known(self, key: str) -> dict | None:
        if key in self._done:
            self._done.move_to_end(key)
            block = self._done[key]
            return {"state": "done" if block else "off", "progress": 1.0 if block else 0.0, "block": block}
        if self._now is not None and self._now[0] == key:
            return {"state": "working", "progress": round(self._now[1], 3), "block": self._now[2]}
        if key in self._queue:
            return {"state": "working", "progress": 0.0, "block": None}
        return None

    def _keep(self, key: str, block: dict | None) -> None:
        self._done[key] = block
        self._done.move_to_end(key)
        while len(self._done) > KEEP:
            self._done.popitem(last=False)

    def close(self) -> None:
        with self._cv:
            self._closing = True
            self._cv.notify_all()

    # ------------------------------------------------------------- working
    def _bots(self, game: str, raw: dict) -> list[dict]:
        """The trained bots for a game with as many players as this one."""
        return self.play.agents.listing(game, table_size(raw, make_env(game).spec.n_players))

    def _factory(self, game: str, raw: dict) -> Any:
        """The game's analyst class, or None if it, its native module or a
        trained bot for this many players is missing here."""
        try:
            return game_attr(game, "ANALYSIS_FACTORY") if self._bots(game, raw) else None
        except ImportError as e:
            log.warning("no move analysis for %s here (%s)", game, e)
            return None

    def _pause(self) -> None:
        if self._closing:
            raise InterruptedError
        self.play.wait_quiet()

    def _work(self) -> None:
        while True:
            with self._cv:
                self._cv.wait_for(lambda: self._queue or self._live or self._closing)
                if self._closing:
                    return
                if not self._queue:         # nobody is waiting: go on with a game being played
                    sid, (game, raw) = self._live.popitem(last=False)
                    key = None
                else:
                    key, (game, raw, sid) = self._queue.popitem(last=False)
                    self._now = (key, 0.0, None)
                known = self._parts.pop(sid, None) if sid else None
            if key is None:
                if not self._go_on(sid, game, raw, known):
                    return
                continue
            block = None
            try:
                if self._factory(game, raw) is not None:
                    block = self.analyse(key, game, raw, known)
                    of, _, rel = key.partition(" ")
                    self._store(rel, {**block, "of": of})
            except InterruptedError:
                return
            except Exception:  # noqa: BLE001 - the replay works without it
                log.exception("could not analyse %s", key)
            with self._cv:
                self._keep(key, block)
                self._now = None

    def _go_on(self, sid: str, game: str, raw: dict, known: dict | None) -> bool:
        """Catch up with a live game. False: the server is stopping."""
        block = known
        try:
            if self._factory(game, raw) is not None:
                block = self.analyse(None, game, raw, known)
        except InterruptedError:
            return False
        except Exception:  # noqa: BLE001 - tried again in full when the game is over
            log.exception("could not follow a game of %s", game)
        if block:
            with self._cv:
                self._parts[sid] = {**block, "actions": raw["actions"]}
                while len(self._parts) > MAX_LIVE:      # abandoned games
                    self._parts.popitem(last=False)
        return True

    def analyse(self, key: str | None, game: str, raw: dict, known: dict | None = None) -> dict:
        """The block of a log. ``key``: whose progress ``get`` shows (None: nobody's)."""
        t0 = time.perf_counter()
        bot = self._bots(game, raw)[0]["id"]
        agent, _, _ = self.play.agents.agent(bot.partition(":")[2])
        if known and known.get("by") != bot:        # another bot was installed meanwhile
            known = None
        if known:
            known = still_true(known, raw)
        block: dict = {}
        for share, part in self._factory(game, raw)(agent.params, self._pause).run(raw, known):
            # a copy: requests read it while the work goes on
            block = json.loads(json.dumps({"v": VERSION, "by": bot, **part}))
            if key is not None:
                with self._cv:
                    self._now = (key, share, block)
        if key is not None:
            log.info("analysed %s in %.0f s", key, time.perf_counter() - t0)
        return block

    # ------------------------------------------------------------- storing
    def _file(self, rel: str) -> Path:
        return self.root / f"{hashlib.sha256(rel.encode()).hexdigest()[:32]}.ev"

    def _store(self, rel: str, block: dict) -> None:
        text = json.dumps(block, separators=(",", ":"))
        try:
            self.root.mkdir(parents=True, exist_ok=True)
            tmp = self._file(rel).with_suffix(".tmp")
            tmp.write_text(text, encoding="utf-8")
            os.replace(tmp, self._file(rel))
        except OSError as e:
            log.warning("analysis not kept on disk (%s)", e)
        if self.saved is not None:
            try:
                self.saved.put_analysis(rel, text)
            except Unavailable:      # worked out again some other day
                pass

    def _stored(self, rel: str, of: str) -> dict | None:
        try:
            text = self._file(rel).read_text(encoding="utf-8")
        except OSError:
            text = None
            if self.saved is not None:
                try:
                    text = self.saved.analysis(rel)
                except Unavailable:
                    pass
        try:
            block = json.loads(text) if text else None
        except ValueError:
            return None
        return block if isinstance(block, dict) and (block.get("v"), block.get("of")) == (VERSION, of) else None
