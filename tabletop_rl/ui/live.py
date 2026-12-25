"""Games being played right now, for anyone to watch.

Both kinds of game are here: those against bots or on a shared screen
(``play.py``) and online rooms (``rooms.py``). A watcher gets what a room's
spectator gets, public information only: ``play_view(env, None, ...)``.

A game is listed once a person has made a move, and until ``LIVE_SECONDS``
after the last one. It is known by its session's id, which is no use for
playing: moves need the game's token, and a room's own id (its link, with
which anyone may take an open seat) is never given out here.

Everything comes from memory, so asking often costs little and never wakes the
database. A table is drawn once for each change however many people watch, and
asking never waits for a bot that is thinking (it holds the game's lock):
watchers see the table as it was until the bots have moved.
"""

from __future__ import annotations

import json
import re
import time
import zlib
from typing import Any

from .play import GONE_NAME, PlayError, PlayManager, Session
from .rooms import RoomManager

LIVE_SECONDS = 5 * 60       # a game without a move by a person for longer isn't listed
STEPS = 12                  # moves before now that come along, to show a bot's turn move by move
FIRST_WAIT = 10.0           # seconds the first look at a game may wait for its bots

_SEAT = re.compile(r"^P\d+ ")


def _renamed(label: str, old: str, new: str) -> str:
    """A score sheet's column, "P1 Ann" or "P1 Ann · more", under another name."""
    at = m.end() if (m := _SEAT.match(label)) else 0
    return label[:at] + new + label[at + len(old):] if label.startswith(old, at) else label


class LiveGames:
    def __init__(self, play: PlayManager, rooms: RoomManager):
        self.play = play
        self.rooms = rooms

    def _sessions(self) -> list[Session]:
        return [*list(self.play.sessions.values()),
                *(r.session for r in list(self.rooms.rooms.values()) if r.session is not None)]

    def _names(self, s: Session) -> list[str]:
        """"You" is the name when none is typed; to anyone else that is a guest."""
        return [GONE_NAME if x.user in self.play._gone or x.name == "You" else x.name for x in s.seats]

    def listing(self) -> list[dict]:
        """The games being played, the latest move first."""
        now = time.monotonic()
        on = [s for s in self._sessions()
              if s.moved is not None and now - s.moved < LIVE_SECONDS and not s.env.done]
        on.sort(key=lambda s: -s.moved)
        return [{"id": s.id, "game": s.game, "game_title": s.plugin.title,
                 "seconds": max(0, int(time.time() - s.created)),
                 "seats": [{"kind": x.kind, "name": n} for x, n in zip(s.seats, self._names(s))]} for s in on]

    def table(self, sid: str, since: str | None = None) -> str:
        """A game as JSON for a watcher, or ``{"version"}`` alone if it is
        still the ``since`` they have."""
        s = next((x for x in self._sessions() if x.id == sid), None)
        if s is None:
            raise PlayError("this game isn't on the server any more", 404)
        if s.lock.acquire(timeout=0 if s.watched else FIRST_WAIT):
            try:
                names = self._names(s)
                state = (s.moves, sorted(s.chosen), [x.kind for x in s.seats], names, s.log_path)     # a move may be taken back
                version = f"{s.step}-{zlib.crc32(repr(state).encode()):08x}"
                if s.watched is None or s.watched[0] != version:
                    s.watched = (version, json.dumps({"version": version, **self._show(s, names)}))
            finally:
                s.lock.release()
        if s.watched is None:
            raise PlayError("the bots are thinking; try again in a moment", 503)
        version, text = s.watched
        return json.dumps({"version": version}) if version == since else text

    def _show(self, s: Session, names: list[str]) -> dict[str, Any]:
        """What a watcher sees (the game's lock is held)."""
        status = self.play.status(s)
        for seat, name in zip(status["seats"], names):
            seat["name"] = name
        if not status["done"]:
            del status["seed"]          # it determines every hand
        if status["final"]:
            status["final"] = {**status["final"], "players": [
                _renamed(p, x.name, n) for p, x, n in zip(status["final"]["players"], s.seats, names)]}
        return {"game_title": s.plugin.title, "renderer": f"/static/{s.plugin.renderer}",
                "stylesheet": f"/static/{s.plugin.stylesheet}" if s.plugin.stylesheet else None,
                "context": s.plugin.play_context(s.env, names), "status": status,
                "view": s.plugin.play_view(s.env, None, s.prev, s.step), "history": list(s.public_history or []),
                "steps": self.play._missed(s, None, s.step - STEPS)}
