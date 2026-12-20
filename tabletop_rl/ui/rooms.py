"""Online rooms: a game shared by link, one seat per device.

Game-agnostic. A room is a lobby of seats (``open`` | ``human`` | ``bot``)
for one game; once every seat is filled the host starts it, and it is played
on ``PlayManager``'s ordinary ``Session`` machinery (same rules, bots, logs).
The room owns that session: it is not registered with the hot-seat
``/api/play`` endpoints.

Secrets. Creating a room returns a host token and seat 0's token; joining a
seat returns that seat's token. Only their sha256 digests are stored, and
they are compared in constant time. A seat's private view is only ever given
to the holder of that seat's token; everybody else gets the spectator view
(``play_view(env, None, ...)``: public information only). While a game runs
its seed stays hidden (it determines every hand).

Live updates. Every change bumps ``Room.version`` and pushes
``{"type": "state", "version", "state", "seats": [{connected, away_since,
away_seconds}]}`` to the room's WebSocket connections; presence changes push
the same message. Room changes run in sync code (FastAPI's threadpool), so a
connection is registered with its event loop and an ``asyncio.Queue``, and
every push goes through ``loop.call_soon_threadsafe(queue.put_nowait, msg)``.
A ``("close", code)`` item in a queue tells the socket to close.

Limits for a public server: ``MAX_ROOMS`` live rooms, names of at most
``NAME_MAX`` characters, ``CREATE_LIMIT`` rooms per IP per ``CREATE_WINDOW``
seconds, rooms untouched for ``IDLE_SECONDS`` dropped (lazily, and by the
app's periodic ``cleanup``). The clock (``RoomManager.clock``) is injectable.
"""

from __future__ import annotations

import hashlib
import hmac
import itertools
import secrets
import threading
import time
import unicodedata
from collections import deque
from dataclasses import dataclass, field
from typing import Any, Callable

from tabletop_rl.rl.env import make_env

from .play import PlayError, PlayManager, Session

MAX_ROOMS = 50
NAME_MAX = 24
IDLE_SECONDS = 2 * 3600
CREATE_LIMIT = 10           # rooms per IP ...
CREATE_WINDOW = 10 * 60     # ... per this many seconds
AWAY_BEFORE_REPLACE = 120   # seconds a human must be away before the host may replace them
CLEANUP_EVERY = 5 * 60      # seconds between the app's idle-room sweeps

CLOSE_GONE = 4410           # socket close code: the room was dropped
CLOSE_SEAT_LOST = 4403      # socket close code: the token's seat was freed / replaced


def clean_name(raw: Any) -> str:
    """A display name: control/format characters removed, whitespace
    collapsed, at most ``NAME_MAX`` characters. Empty -> ``PlayError``."""
    text = "".join(c for c in str(raw or "")
                   if unicodedata.category(c) not in ("Cc", "Cf", "Zl", "Zp", "Cs", "Co", "Cn"))
    text = " ".join(text.split())[:NAME_MAX].strip()
    if not text:
        raise PlayError("a name is required")
    return text


def _digest(token: str) -> bytes:
    return hashlib.sha256(token.encode()).digest()


def _matches(token: str | None, digest: bytes | None) -> bool:
    if not token or digest is None:
        return False
    return hmac.compare_digest(_digest(token), digest)


@dataclass
class RoomSeat:
    kind: str = "open"              # "open" | "human" | "bot"
    name: str = ""
    bot: str | None = None
    token_hash: bytes | None = None
    replaced_by_bot: bool = False   # a human's seat the host handed to a bot mid-game
    away_since: float | None = None  # human seats: when its last socket closed (or it was taken)


@dataclass
class Conn:
    seat: int | None
    loop: Any                       # the socket's asyncio loop
    queue: Any                      # its asyncio.Queue


@dataclass
class Room:
    id: str
    game: str
    title: str
    n_players: int
    options: dict
    seed: int | None
    host_hash: bytes
    seats: list[RoomSeat]
    created: float
    touched: float
    state: str = "lobby"            # "lobby" | "playing" | "over"
    session: Session | None = None
    version: int = 1
    conns: dict[int, Conn] = field(default_factory=dict)
    lock: threading.RLock = field(default_factory=threading.RLock)


class RoomManager:
    def __init__(self, play: PlayManager, clock: Callable[[], float] = time.time):
        self.play = play
        self.clock = clock
        self.rooms: dict[str, Room] = {}
        self._lock = threading.Lock()
        self._creates: dict[str, deque] = {}
        self._conn_ids = itertools.count(1)

    # ------------------------------------------------------------- helpers
    def _players(self, game: str, options: dict | None) -> int:
        """The seat count of ``game`` with ``options`` (which must be valid)."""
        self.play._plugin(game)
        try:
            env = make_env(game, **(options or {}))
            env.reset(1)
        except Exception as e:  # noqa: BLE001 - any refusal of the options is the caller's error
            raise PlayError(f"bad options: {e}") from None
        return env.spec.n_players

    def _bot_ids(self, game: str) -> dict[str, str]:
        return {b["id"]: b["label"] for b in self.play.bots(game)}

    @staticmethod
    def _seat_index(room: Room, seat: Any) -> int:
        if not isinstance(seat, int) or isinstance(seat, bool) or not 0 <= seat < len(room.seats):
            raise PlayError(f"no seat {seat!r}")
        return seat

    def _rate_check(self, ip: str | None) -> None:
        now = self.clock()
        for key in list(self._creates):
            q = self._creates[key]
            while q and now - q[0] >= CREATE_WINDOW:
                q.popleft()
            if not q:
                del self._creates[key]
        if ip is None:
            return
        q = self._creates.setdefault(ip, deque())
        if len(q) >= CREATE_LIMIT:
            raise PlayError("too many rooms created from this address; try again in a few minutes", 429)
        q.append(now)

    # ------------------------------------------------------------- rooms
    def create(self, game: str, name: Any, options: dict | None = None, seed: int | None = None,
               ip: str | None = None) -> tuple[Room, str, str]:
        """A new room with its creator (the host) in seat 0.
        Returns ``(room, host_token, seat_token)``."""
        name = clean_name(name)
        n = self._players(game, options)
        self.cleanup()
        with self._lock:
            if len(self.rooms) >= MAX_ROOMS:
                raise PlayError("the server is full (too many open rooms); try again later", 409)
            self._rate_check(ip)
            rid = secrets.token_urlsafe(8)[:10]
            while rid in self.rooms:
                rid = secrets.token_urlsafe(8)[:10]
            host_token, seat_token = secrets.token_urlsafe(18), secrets.token_urlsafe(18)
            now = self.clock()
            seats = [RoomSeat() for _ in range(n)]
            seats[0] = RoomSeat("human", name, token_hash=_digest(seat_token), away_since=now)
            room = Room(id=rid, game=game, title=self.play._plugin(game).title, n_players=n,
                        options=dict(options or {}), seed=seed, host_hash=_digest(host_token),
                        seats=seats, created=now, touched=now)
            self.rooms[rid] = room
        return room, host_token, seat_token

    def get(self, rid: str) -> Room:
        self.cleanup()
        room = self.rooms.get(rid)
        if room is None:
            raise PlayError(f"no room {rid!r}", 404)
        return room

    def cleanup(self) -> int:
        """Drop rooms untouched for ``IDLE_SECONDS`` and close their sockets."""
        now = self.clock()
        with self._lock:
            idle = [r for r in self.rooms.values() if now - r.touched >= IDLE_SECONDS]
            for r in idle:
                del self.rooms[r.id]
        for r in idle:
            with r.lock:
                for conn in list(r.conns.values()):
                    self._push(conn, ("close", CLOSE_GONE))
                r.conns.clear()
        return len(idle)

    def touch(self, room: Room) -> None:
        room.touched = self.clock()

    # ------------------------------------------------------------- tokens
    def seat_of(self, room: Room, token: str | None) -> int | None:
        """The seat whose token ``token`` is (None if none)."""
        found = None
        for i, s in enumerate(room.seats):   # compare against every seat: constant work
            if _matches(token, s.token_hash):
                found = i
        return found

    def is_host(self, room: Room, token: str | None) -> bool:
        return _matches(token, room.host_hash)

    def require_seat(self, room: Room, token: str | None) -> int:
        seat = self.seat_of(room, token)
        if seat is None:
            raise PlayError("this needs your seat's token (missing, wrong, or the seat was freed)", 403)
        return seat

    def require_host(self, room: Room, token: str | None) -> None:
        if not self.is_host(room, token):
            raise PlayError("only the host can do this (bad or missing host token)", 403)

    # ------------------------------------------------------------- lobby
    def join(self, room: Room, seat: Any, name: Any) -> str:
        """Take an open seat; returns its token. During a game this takes a
        seat the host freed (the player comes back, or someone new sits)."""
        name = clean_name(name)
        with room.lock:
            seat = self._seat_index(room, seat)
            if room.state == "over":
                raise PlayError("the game is over", 409)
            rs = room.seats[seat]
            if rs.kind != "open":
                raise PlayError(f"seat {seat} is taken", 409)
            token = secrets.token_urlsafe(18)
            if room.state == "playing":
                self.play.set_seat_human(room.session, seat, name)
            room.seats[seat] = RoomSeat("human", name, token_hash=_digest(token), away_since=self.clock())
            self._changed(room)
        return token

    def set_seat(self, room: Room, seat: Any, kind: Any, bot: Any = None) -> None:
        """Host: make a seat ``open`` (removing its player; their token stops
        working) or, in the lobby, a ``bot``. During a game an opened seat
        keeps being played by whoever played it until someone joins it."""
        with room.lock:
            seat = self._seat_index(room, seat)
            if room.state == "over":
                raise PlayError("the game is over", 409)
            if kind == "open":
                if room.seats[seat].kind == "open":
                    return
                self._drop_seat_conns(room, seat)
                room.seats[seat] = RoomSeat("open")
            elif kind == "bot":
                if room.state != "lobby":
                    raise PlayError("during a game, replace a player with a bot instead", 409)
                bots = self._bot_ids(room.game)
                if bot not in bots:
                    raise PlayError(f"unknown bot {bot!r}")
                self._drop_seat_conns(room, seat)
                room.seats[seat] = RoomSeat("bot", bots[bot], bot=bot)
            else:
                raise PlayError("kind must be 'open' or 'bot'")
            self._changed(room)

    def set_options(self, room: Room, body: dict) -> None:
        """Host, lobby only: ``options`` (game options object or null) and/or
        ``seed`` (int or null), whichever keys are present."""
        with room.lock:
            if room.state != "lobby":
                raise PlayError("the game has started", 409)
            options, seed = room.options, room.seed
            if "options" in body:
                options = body["options"] or {}
                if not isinstance(options, dict):
                    raise PlayError("options must be an object")
            if "seed" in body:
                seed = body["seed"]
                if seed is not None and (not isinstance(seed, int) or isinstance(seed, bool)):
                    raise PlayError("seed must be an integer")
            n = self._players(room.game, options)
            if n != len(room.seats):   # a game whose options change its seat count
                for i in range(n, len(room.seats)):
                    self._drop_seat_conns(room, i)
                room.seats = (room.seats + [RoomSeat() for _ in range(n)])[:n]
                room.n_players = n
            room.options, room.seed = dict(options), seed
            self._changed(room)

    def start(self, room: Room) -> None:
        with room.lock:
            if room.state != "lobby":
                raise PlayError("the game has already started", 409)
            empty = [i for i, s in enumerate(room.seats) if s.kind == "open"]
            if empty:
                raise PlayError("every seat needs a player or a bot (open: "
                                + ", ".join(str(i) for i in empty) + ")", 409)
            seats = [{"kind": "human", "name": s.name} if s.kind == "human"
                     else {"kind": "bot", "bot": s.bot} for s in room.seats]
            room.session = self.play.new(room.game, seats, room.seed, room.options, register=False)
            for rs, ps in zip(room.seats, room.session.seats):
                if rs.kind == "bot":
                    rs.name = ps.name
            self._after_step(room)

    # ------------------------------------------------------------- playing
    def replace_with_bot(self, room: Room, seat: Any, bot: Any) -> None:
        """Host: a bot takes over a seat whose human has been away for at
        least ``AWAY_BEFORE_REPLACE`` seconds (or a seat the host opened)."""
        with room.lock:
            seat = self._seat_index(room, seat)
            if room.state != "playing":
                raise PlayError("there is no game in progress", 409)
            rs = room.seats[seat]
            if rs.kind == "bot":
                raise PlayError(f"seat {seat} is already a bot", 409)
            if rs.kind == "human":
                if self._connected(room, seat):
                    raise PlayError(f"{rs.name} is connected", 409)
                away = self.clock() - (rs.away_since if rs.away_since is not None else self.clock())
                if away < AWAY_BEFORE_REPLACE:
                    raise PlayError(f"{rs.name} has been away for {int(away)} s; a player can be "
                                    f"replaced after {AWAY_BEFORE_REPLACE} s", 409)
            if bot not in self._bot_ids(room.game):
                raise PlayError(f"unknown bot {bot!r}")
            name = rs.name or room.session.seats[seat].name
            self._drop_seat_conns(room, seat)
            self.play.set_seat_bot(room.session, seat, bot)
            room.seats[seat] = RoomSeat("bot", name, bot=bot, replaced_by_bot=True)
            self._after_step(room)

    def act(self, room: Room, seat: int, index: int) -> None:
        with room.lock:
            if room.state != "playing":
                raise PlayError("there is no game in progress", 409)
            self.play.act(room.session, seat, index)
            self._after_step(room)

    def view(self, room: Room, seat: int | None) -> dict:
        """Seat ``seat``'s view (or a spectator's, ``seat`` None)."""
        with room.lock:
            if room.session is None:
                raise PlayError("the game has not started", 409)
            out = self.play.view(room.session, seat)
            out["status"] = self._status(room)
            out["you"] = seat
            out["version"] = room.version
            return out

    def _after_step(self, room: Room) -> None:
        if room.session is not None and room.session.env.done:
            room.state = "over"
        elif room.session is not None:
            room.state = "playing"
        self._changed(room)

    # ------------------------------------------------------------- reading
    def _status(self, room: Room) -> dict:
        st = self.play.status(room.session)
        st.pop("id", None)
        if room.state != "over":
            st.pop("seed", None)   # the seed determines every hand
        return st

    def _connected(self, room: Room, seat: int) -> bool:
        return any(c.seat == seat for c in room.conns.values())

    def presence(self, room: Room) -> list[dict]:
        now = self.clock()
        out = []
        for i, s in enumerate(room.seats):
            connected = self._connected(room, i)
            away = s.away_since if s.kind == "human" and not connected else None
            out.append({"connected": connected, "away_since": away,
                        "away_seconds": int(now - away) if away is not None else None})
        return out

    def public(self, room: Room, you: int | None = None, host: bool = False) -> dict:
        """The room as anyone may see it (no tokens, no hidden information)."""
        with room.lock:
            plugin = self.play._plugin(room.game)
            seats = [{"kind": s.kind, "name": s.name, "bot": s.bot,
                      "replaced_by_bot": s.replaced_by_bot, **p}
                     for s, p in zip(room.seats, self.presence(room))]
            d: dict[str, Any] = {
                "id": room.id, "game": room.game, "game_title": room.title,
                "renderer": f"/static/{plugin.renderer}",
                "stylesheet": f"/static/{plugin.stylesheet}" if plugin.stylesheet else None,
                "n_players": room.n_players, "options": room.options,
                # the host sees the seed they chose; everyone sees it once the game is over
                "seed": (room.session.seed if room.state == "over" else
                         room.seed if host else None),
                "state": room.state, "version": room.version, "seats": seats,
                "you": you, "host": host,
                "status": None, "context": None, "log_path": None,
            }
            if room.session is not None:
                d["status"] = self._status(room)
                d["context"] = self.play.context(room.session)
                d["log_path"] = room.session.log_path
            return d

    # ------------------------------------------------------------- sockets
    def message(self, room: Room) -> dict:
        return {"type": "state", "version": room.version, "state": room.state,
                "seats": self.presence(room)}

    @staticmethod
    def _push(conn: Conn, item: Any) -> None:
        try:
            conn.loop.call_soon_threadsafe(conn.queue.put_nowait, item)
        except RuntimeError:   # the socket's loop is closed: it is going away anyway
            pass

    def _broadcast(self, room: Room) -> None:
        msg = self.message(room)
        for conn in list(room.conns.values()):
            self._push(conn, msg)

    def _changed(self, room: Room) -> None:
        room.version += 1
        room.touched = self.clock()
        self._broadcast(room)

    def _drop_seat_conns(self, room: Room, seat: int) -> None:
        """The seat's token stops working: its sockets are closed."""
        for cid, conn in list(room.conns.items()):
            if conn.seat == seat:
                self._push(conn, ("close", CLOSE_SEAT_LOST))
                del room.conns[cid]

    def connect(self, room: Room, seat: int | None, loop: Any, queue: Any) -> int:
        """Register a socket (``seat`` None: a spectator). Everyone gets the
        new presence; the newcomer gets the current state."""
        with room.lock:
            cid = next(self._conn_ids)
            conn = Conn(seat, loop, queue)
            was = seat is not None and self._connected(room, seat)
            room.conns[cid] = conn
            room.touched = self.clock()
            if seat is not None and not was:
                self._broadcast(room)
            else:
                self._push(conn, self.message(room))
            return cid

    def disconnect(self, room: Room, cid: int) -> None:
        with room.lock:
            conn = room.conns.pop(cid, None)
            if conn is None or conn.seat is None:
                return
            if not self._connected(room, conn.seat):
                rs = room.seats[conn.seat]
                if rs.kind == "human":
                    rs.away_since = self.clock()
                self._broadcast(room)
