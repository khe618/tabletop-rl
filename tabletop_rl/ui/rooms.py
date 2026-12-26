"""Online rooms: a game shared by link, one seat per device.

Game-agnostic. A room is a lobby of seats (``open`` | ``human`` | ``bot``)
for one game; once every seat is filled the host starts it, and it is played
on ``PlayManager``'s ordinary ``Session`` machinery (same rules, bots, logs).
The room owns that session: it is not registered with the hot-seat
``/api/play`` endpoints.

Secrets. Creating a room returns a host token and the host's seat token; joining a
seat returns that seat's token. Only their sha256 digests are stored, and
they are compared in constant time, always inside the room's lock (so a
seat cannot change hands between checking a token and using it). A seat's
private view is only ever given to the holder of that seat's token;
everybody else gets the spectator view (``play_view(env, None, ...)``:
public information only). The seed determines every hand, so nobody
chooses it: ``start`` draws a large random one (``random_seed``) and it is
revealed only once the game is over.

Presence. A human seat counts as connected while it has a WebSocket open or
its token was used on an HTTP request (room state, view, move) in the last
``PRESENT_SECONDS`` (a browser that fell back to polling is not "away").

Live updates. Every change bumps ``Room.version`` and pushes
``{"type": "state", "version", "state", "seats": [{connected, away_since,
away_seconds}]}`` to the room's WebSocket connections; presence changes push
the same message. Room changes run in sync code (FastAPI's threadpool), so a
connection is registered with its event loop and an ``Outbox``, and every
push goes through ``loop.call_soon_threadsafe(outbox.put, msg)``. An outbox
holds at most ``QUEUE_MAX`` messages (each is a full snapshot, so the oldest
are dropped first); a ``("close", code)`` item tells the socket to close.

Limits for a public server: ``MAX_ROOMS`` live rooms, at most
``MAX_ROOMS_PER_IP`` of them created by one address, ``CREATE_LIMIT`` rooms
per IP per ``CREATE_WINDOW`` seconds, names of at most ``NAME_MAX``
characters, ``MAX_SOCKETS_PER_ROOM`` sockets per room and
``MAX_SOCKETS_PER_IP`` per address. Rooms are dropped (lazily, and by the
app's periodic ``cleanup``): a lobby ``LOBBY_SECONDS`` after its last change,
a finished game ``OVER_SECONDS`` after it ended, a running game after
``IDLE_SECONDS`` without a change or activity by a seat / the host (requests
without a valid token and spectator sockets never keep a room alive). The
clock (``RoomManager.clock``) is injectable.

Restarts. With a database every change to a lobby or a running game is kept
there (``SavedGames.keep``; never the creator's address), and ``get`` brings a
room back that this server doesn't know. During a deploy the new server gets
the requests while old sockets still hang on the old one: ``leave_taken`` finds the
rooms the new one has, and closes their sockets so that the browsers connect again.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import itertools
import logging
import re
import secrets
import threading
import time
import unicodedata
from collections import deque
from dataclasses import dataclass, field
from typing import Any, Callable

from tabletop_rl.rl.env import make_env, player_counts

from .play import CANT_REACH, GONE_NAME, PlayError, PlayManager, Session, random_seed
from .saved import Unavailable

log = logging.getLogger(__name__)

MAX_ROOMS = 50
MAX_ROOMS_PER_IP = 3        # live rooms created from one address
NAME_MAX = 24
IDLE_SECONDS = 2 * 3600     # a running game without a change or seat / host activity
LOBBY_SECONDS = 30 * 60     # a lobby without a change
OVER_SECONDS = 15 * 60      # a finished game, after it ended
CREATE_LIMIT = 10           # rooms per IP ...
CREATE_WINDOW = 10 * 60     # ... per this many seconds
AWAY_BEFORE_REPLACE = 120   # seconds a human must be away before the host may replace them
PRESENT_SECONDS = 10        # a seat whose token was used this recently is connected
PRESENCE_EVERY = 3          # seconds between checks for presence that lapsed on its own
CLEANUP_EVERY = 60          # seconds between the app's room sweeps
MAX_SOCKETS_PER_ROOM = 24
MAX_SOCKETS_PER_IP = 12
KEEP_SECONDS = 24 * 3600    # a running game's copy in the database, after its last change
RID = re.compile(r"[A-Za-z0-9_-]{10}")
WATCH_SECONDS = 10 * 60     # rooms changed this recently are looked up in ``leave_taken``
QUEUE_MAX = 16              # messages waiting per socket

CLOSE_GONE = 4410           # socket close code: the room was dropped
CLOSE_SEAT_LOST = 4403      # socket close code: the token's seat was freed / replaced
CLOSE_LIMIT = 4429          # socket close code: too many sockets (room or address)
CLOSE_CHANGED = 4411        # socket close code: an update broke the game (play.CHANGED)
CLOSE_RETRY = 4503          # socket close code: connect again
CLOSE_AUTH = 4401           # socket close code: no auth message in time

_CLOSE_FOR = {403: CLOSE_SEAT_LOST, 404: CLOSE_GONE, 410: CLOSE_GONE, 429: CLOSE_LIMIT, 503: CLOSE_RETRY}


def close_code(e: PlayError) -> int:
    """The socket close code for a refused ``connect``."""
    return _CLOSE_FOR.get(e.status, 4400)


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


class Outbox:
    """A socket's outgoing messages. ``put`` / ``get`` run on the socket's
    event loop. At most ``maxsize`` messages wait: the oldest are dropped
    first (every "state" message is a full snapshot, so a newer one
    supersedes it). A ``("close", code)`` item drops whatever is waiting,
    ignores anything after it, and is what ``get`` returns from then on."""

    def __init__(self, maxsize: int = QUEUE_MAX):
        self.maxsize = maxsize
        self.items: deque = deque()
        self.closing: int | None = None
        self._ready = asyncio.Event()

    def put(self, item: Any) -> None:
        if self.closing is not None:
            return
        if isinstance(item, tuple):
            self.closing = item[1]
            self.items.clear()
        else:
            self.items.append(item)
            while len(self.items) > self.maxsize:
                self.items.popleft()
        self._ready.set()

    async def get(self) -> Any:
        while True:
            if self.items:
                return self.items.popleft()
            if self.closing is not None:
                return ("close", self.closing)
            self._ready.clear()
            await self._ready.wait()


@dataclass
class RoomSeat:
    kind: str = "open"              # "open" | "human" | "bot"
    name: str = ""
    bot: str | None = None
    token_hash: bytes | None = None
    replaced_by_bot: bool = False   # a human's seat the host handed to a bot mid-game
    away_since: float | None = None  # human seats: when its last socket closed (or it was taken)
    last_seen: float | None = None  # human seats: the last HTTP request with its token
    user: int | None = None         # human seats: the account that took it (accounts.py)


@dataclass
class Conn:
    seat: int | None
    loop: Any                       # the socket's asyncio loop
    outbox: Any                     # its Outbox
    ip: str | None = None


@dataclass
class Room:
    id: str
    game: str
    title: str
    n_players: int
    options: dict
    host_hash: bytes
    seats: list[RoomSeat]
    created: float
    touched: float                  # last change or seat / host activity
    changed: float = 0.0            # last change
    ip: str | None = None           # the creator's address (per-address room cap)
    seed: int | None = None         # drawn by ``start``; server-side only until the game is over
    over_at: float | None = None
    state: str = "lobby"            # "lobby" | "playing" | "over"
    moved: bool = False             # another server has it now
    session: Session | None = None
    version: int = 1
    conns: dict[int, Conn] = field(default_factory=dict)
    sent_presence: tuple | None = None   # connected flags in the last broadcast
    lock: threading.RLock = field(default_factory=threading.RLock)


class RoomManager:
    def __init__(self, play: PlayManager, clock: Callable[[], float] = time.time):
        self.play = play
        self.clock = clock
        self.rooms: dict[str, Room] = {}
        self._lock = threading.Lock()
        self._restoring = threading.Lock()
        self._creates: dict[str, deque] = {}
        self._ip_sockets: dict[str, int] = {}
        self._conn_ids = itertools.count(1)

    # ------------------------------------------------------------- helpers
    def _players(self, game: str, options: dict | None) -> tuple[int, dict]:
        """The seat count of ``game`` with ``options`` (which must be valid), and the
        options with that count in them if the game has several."""
        env, options = self.play.table(game, options)
        try:
            env.reset(1)
        except Exception as e:  # noqa: BLE001 - any refusal of the options is the caller's error
            raise PlayError(f"bad options: {e}") from None
        return env.spec.n_players, options

    def _bot_ids(self, game: str, players: int) -> dict[str, str]:
        """The bots for ``players`` seats: each one's id and the name it plays under."""
        bots = self.play.bots(game, players)
        only = sum(b.get("kind") == "agent" for b in bots) == 1        # then its version says nothing
        return {b["id"]: b["label"] if b.get("kind") != "agent" else "Bot" if only else f"Bot {b['run']}" for b in bots}

    def _first_seats(self, game: str, n: int, seats: list | None) -> tuple[int, list[RoomSeat]]:
        """The host's seat in a new room for ``n``, and all its seats (``create``)."""
        if seats is None:
            seats = [{"kind": "you"}] + [{"kind": "open"}] * (n - 1)
        if not isinstance(seats, list) or not all(isinstance(s, dict) for s in seats):
            raise PlayError("seats must be a list of objects")
        kinds = [s.get("kind") for s in seats]
        if len(seats) != n or kinds.count("you") != 1 or not all(k in ("you", "bot", "open") for k in kinds):
            raise PlayError(f"this table has {n} seats: one 'you', the others 'bot' or 'open'")
        bots = self._bot_ids(game, n) if "bot" in kinds else {}
        for s in seats:
            if s["kind"] == "bot" and not (isinstance(s.get("bot"), str) and s["bot"] in bots):
                raise PlayError(f"unknown bot {s.get('bot')!r}")
        return kinds.index("you"), [RoomSeat("bot", bots[s["bot"]], bot=s["bot"]) if s["kind"] == "bot" else RoomSeat()
                                    for s in seats]

    def _resize(self, room: Room, n: int) -> None:
        """Make it a table for ``n``. Open seats go first, then bots, the last ones first;
        never a person. Everyone keeps their order, and bots that can't play with ``n``
        make way for one that can."""
        people = sum(s.kind == "human" for s in room.seats)
        if people > n:
            raise PlayError(f"{people} people have a seat; remove someone to play with {n}", 409)
        spare = sorted(range(len(room.seats)), key=lambda i: (("open", "bot", "human").index(room.seats[i].kind), -i))
        gone = set(spare[:max(0, len(room.seats) - n)])
        stay = [i for i in range(len(room.seats)) if i not in gone]
        for conn in room.conns.values():
            if conn.seat is not None:       # sockets belong to people, and people stay
                conn.seat = stay.index(conn.seat)
        bots = self._bot_ids(room.game, n)
        usual = next(iter(bots), None)
        other = lambda: RoomSeat("bot", bots[usual], bot=usual) if usual else RoomSeat()   # noqa: E731
        room.seats = [other() if s.kind == "bot" and s.bot not in bots else s for s in (room.seats[i] for i in stay)]
        room.seats += [RoomSeat() for _ in range(n - len(stay))]
        room.n_players = n

    @staticmethod
    def _seat_index(room: Room, seat: Any) -> int:
        if not isinstance(seat, int) or isinstance(seat, bool) or not 0 <= seat < len(room.seats):
            raise PlayError(f"no seat {seat!r}")
        return seat

    def _rate_check(self, ip: str | None) -> None:
        """Call with ``self._lock`` held."""
        now = self.clock()
        for key in list(self._creates):
            q = self._creates[key]
            while q and now - q[0] >= CREATE_WINDOW:
                q.popleft()
            if not q:
                del self._creates[key]
        if ip is None:
            return
        if sum(1 for r in self.rooms.values() if r.ip == ip) >= MAX_ROOMS_PER_IP:
            raise PlayError(f"this address already has {MAX_ROOMS_PER_IP} open rooms; "
                            "finish or leave one first", 429)
        q = self._creates.setdefault(ip, deque())
        if len(q) >= CREATE_LIMIT:
            raise PlayError("too many rooms created from this address; try again in a few minutes", 429)
        q.append(now)

    # ------------------------------------------------------------- rooms
    def create(self, game: str, name: Any, options: dict | None = None,
               ip: str | None = None, user: int | None = None,
               seats: list | None = None) -> tuple[Room, int, str, str]:
        """A new room. ``seats``: ``{kind: "you" | "bot" | "open", bot?}`` for each seat, the
        creator's (the host's) being "you"; without it they are in seat 0 and the rest is open.
        Returns ``(room, seat, host_token, seat_token)``."""
        name = clean_name(name)
        n, options = self._players(game, options)
        host, made = self._first_seats(game, n, seats)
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
            made[host] = RoomSeat("human", name, token_hash=_digest(seat_token), away_since=now, user=user)
            room = Room(id=rid, game=game, title=self.play._plugin(game).title, n_players=n,
                        options=options, host_hash=_digest(host_token),
                        seats=made, created=now, touched=now, changed=now, ip=ip)
            self.rooms[rid] = room
        with room.lock:
            self._keep(room)
        return room, host, host_token, seat_token

    def get(self, rid: str) -> Room:
        self.cleanup()
        room = self.rooms.get(rid)
        if room is None and self.play.saved is not None and RID.fullmatch(rid):
            with self._restoring:
                room = self.rooms.get(rid) or self._restore(rid)
        if room is None:
            raise PlayError(f"no room {rid!r}", 404)
        return room

    # ------------------------------------------------------------- outliving a restart
    def _keep(self, room: Room) -> None:
        """Bring the database's copy of a room up to date (``room.lock`` held)."""
        saved = self.play.saved
        if saved is None or room.moved:
            return
        try:
            if room.state == "over":
                saved.forget(f"room:{room.id}")
                return
            gone = self.play._gone
            seats = [{"kind": s.kind, "name": GONE_NAME if s.user in gone else s.name, "bot": s.bot,
                      "token": s.token_hash.hex() if s.token_hash else None, "replaced_by_bot": s.replaced_by_bot,
                      "user": None if s.user in gone else s.user} for s in room.seats]
            state = {"room": {"id": room.id, "game": room.game, "options": room.options, "host": room.host_hash.hex(),
                              "seats": seats, "created": room.created, "seed": room.seed, "version": room.version},
                     "session": self.play.dump(room.session) if room.session is not None else None}
            named = seats + (state["session"]["seats"] if state["session"] else [])
            saved.keep(f"room:{room.id}", room.game, state, [s["user"] for s in named if s["user"] is not None],
                       LOBBY_SECONDS if room.state == "lobby" else KEEP_SECONDS)
        except Exception:  # noqa: BLE001 - never cost anyone the game
            log.exception("could not keep a room of %s", room.game)

    def _restore(self, rid: str) -> Room | None:
        """The room as the database has it, if it does."""
        try:
            kept = self.play.saved.take(f"room:{rid}")
        except Unavailable:
            raise PlayError(CANT_REACH, 503) from None
        if kept is None:
            return None
        d, now = kept["room"], self.clock()
        session = self.play.restore(kept["session"]) if kept["session"] else None
        seats = [RoomSeat(s["kind"], s["name"], s["bot"], bytes.fromhex(s["token"]) if s["token"] else None,
                          s["replaced_by_bot"], away_since=now if s["kind"] == "human" else None, user=s["user"])
                 for s in d["seats"]]
        if session is not None:
            for rs, ps in zip(seats, session.seats):
                if rs.kind == "bot":
                    rs.bot = ps.bot         # another one, if an update replaced it
        room = Room(id=rid, game=d["game"], title=self.play._plugin(d["game"]).title, n_players=len(seats),
                    options=d["options"], host_hash=bytes.fromhex(d["host"]), seats=seats, created=d["created"],
                    touched=now, changed=now, seed=d["seed"], state="playing" if session else "lobby",
                    session=session, version=d["version"] + 1)
        with self._lock:
            if len(self.rooms) >= MAX_ROOMS:
                raise PlayError("the server is full (too many open rooms); try again later", 503)
            self.rooms[rid] = room
        return room

    def let_go(self, key: str) -> None:
        """Another server has the room kept under ``key`` now: send its sockets there."""
        kind, _, rid = key.partition(":")
        if kind != "room":
            return
        with self._lock:
            room = self.rooms.pop(rid, None)
        if room is None:
            return
        room.moved = True
        with room.lock:
            for cid in list(room.conns):
                self._push(self._remove_conn(room, cid), ("close", CLOSE_RETRY))

    def leave_taken(self) -> None:
        """Let go of rooms with sockets here that another server has by now."""
        saved, now = self.play.saved, self.clock()
        if saved is None:
            return
        with self._lock:
            keys = [f"room:{r.id}" for r in self.rooms.values()
                    if r.conns and r.state != "over" and now - r.changed < WATCH_SECONDS]
        if keys:
            try:
                for key in saved.taken(keys):
                    self.let_go(key)
            except Unavailable:
                pass

    def gone(self, user: int) -> None:
        """Account ``user`` is being deleted: no copy still to be written has its name."""
        with self._lock:
            rooms = list(self.rooms.values())
        for room in rooms:
            with room.lock:
                if any(s.user == user for s in [*room.seats, *(room.session.seats if room.session else ())]):
                    self._keep(room)

    def _expired(self, r: Room, now: float) -> bool:
        if r.state == "over":
            return now - (r.over_at if r.over_at is not None else r.touched) >= OVER_SECONDS
        if r.state == "lobby":
            return now - r.changed >= LOBBY_SECONDS
        return now - r.touched >= IDLE_SECONDS

    def cleanup(self) -> int:
        """Drop expired rooms (see the module doc) and close their sockets."""
        now = self.clock()
        with self._lock:
            idle = [r for r in self.rooms.values() if self._expired(r, now)]
            for r in idle:
                del self.rooms[r.id]
        for r in idle:
            if self.play.saved is not None and r.state != "over":
                self.play.saved.forget(f"room:{r.id}")
            with r.lock:
                for cid in list(r.conns):
                    conn = self._remove_conn(r, cid)
                    self._push(conn, ("close", CLOSE_GONE))
        return len(idle)

    def touch(self, room: Room) -> None:
        room.touched = self.clock()

    # ------------------------------------------------------------- tokens
    def seat_of(self, room: Room, token: str | None) -> int | None:
        """The seat whose token ``token`` is (None if none). Call with
        ``room.lock`` held when the answer is acted on."""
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

    def _seen(self, room: Room, seat: int) -> None:
        """Seat ``seat``'s token was just used (``room.lock`` held)."""
        now = self.clock()
        rs = room.seats[seat]
        was = self._connected(room, seat, now)
        rs.last_seen = now
        room.touched = now
        if not was and rs.kind == "human":
            self._broadcast(room)

    # ------------------------------------------------------------- lobby
    def join(self, room: Room, seat: Any, name: Any, user: int | None = None) -> str:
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
                self.play.set_seat_human(room.session, seat, name, user)
            room.seats[seat] = RoomSeat("human", name, token_hash=_digest(token), away_since=self.clock(), user=user)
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
                bots = self._bot_ids(room.game, room.n_players)
                if bot not in bots:
                    raise PlayError(f"unknown bot {bot!r}")
                self._drop_seat_conns(room, seat)
                room.seats[seat] = RoomSeat("bot", bots[bot], bot=bot)
            else:
                raise PlayError("kind must be 'open' or 'bot'")
            self._changed(room)

    def set_options(self, room: Room, body: dict) -> None:
        """Host, lobby only: ``options`` (game options object or null), whose
        ``n_players`` sets the number of seats of a game that has several.
        A seed cannot be chosen (it would reveal every hand to the host)."""
        with room.lock:
            if room.state != "lobby":
                raise PlayError("the game has started", 409)
            if body.get("seed") is not None:
                raise PlayError("a room's seed is always random")
            options = room.options
            if "options" in body:
                options = body["options"] or {}
                if not isinstance(options, dict):
                    raise PlayError("options must be an object")
            n, options = self._players(room.game, {"n_players": room.n_players, **options})
            if n != len(room.seats):
                self._resize(room, n)
            room.options = options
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
                     else {"kind": "bot", "bot": s.bot, "name": s.name} for s in room.seats]
            if room.seed is None:
                room.seed = random_seed()
            room.session = self.play.new(room.game, seats, room.seed, room.options, register=False)
            for rs, ps in zip(room.seats, room.session.seats):
                if rs.kind == "bot":
                    rs.name = ps.name
                else:
                    ps.user = rs.user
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
                start = self._away_start(rs)
                away = self.clock() - (start if start is not None else self.clock())
                if away < AWAY_BEFORE_REPLACE:
                    raise PlayError(f"{rs.name} has been away for {int(away)} s; a player can be "
                                    f"replaced after {AWAY_BEFORE_REPLACE} s", 409)
            if bot not in self._bot_ids(room.game, room.n_players):
                raise PlayError(f"unknown bot {bot!r}")
            name = rs.name or room.session.seats[seat].name
            # swap first: if the bot cannot take the seat, the player keeps it
            self.play.set_seat_bot(room.session, seat, bot)
            self._drop_seat_conns(room, seat)
            room.seats[seat] = RoomSeat("bot", name, bot=bot, replaced_by_bot=True)
            self._after_step(room)

    def act(self, room: Room, token: str | None, index: int, then: list[int] | None = None,
            step: int | None = None, reviews: bool = False) -> int:
        """The move ``index`` by the seat whose token is ``token``; returns that seat
        (``reviews``: as in ``PlayManager.act``)."""
        with room.lock:
            seat = self.require_seat(room, token)
            if room.state != "playing":
                raise PlayError("there is no game in progress", 409)
            self._seen(room, seat)
            self.play.act(room.session, seat, index, then, step, reviews=reviews)
            self._after_step(room)
            return seat

    def played(self, rid: str, token: str | None, log_path: str) -> bool:
        """Is ``token`` a seat's in the room whose game was saved as ``log_path``?"""
        room = self.rooms.get(rid)
        if room is None:
            return False
        with room.lock:
            return bool(room.session and room.session.log_path == log_path and self.seat_of(room, token) is not None)

    def undo(self, room: Room, token: str | None, step: int | None = None) -> int:
        """Take back the last move of the seat whose token is ``token``."""
        with room.lock:
            seat = self.require_seat(room, token)
            if room.state != "playing":
                raise PlayError("there is no game in progress", 409)
            self._seen(room, seat)
            self.play.undo(room.session, seat, step)
            self._after_step(room)
            return seat

    def view(self, room: Room, token: str | None, since: int | None = None) -> dict:
        """The view of the seat whose token is ``token`` (a wrong token is
        refused), or with no token a spectator's (``since`` as in ``PlayManager.view``)."""
        with room.lock:
            seat = self.require_seat(room, token) if token else None
            if room.session is None:
                raise PlayError("the game has not started", 409)
            if seat is not None:
                self._seen(room, seat)
            out = self.play.view(room.session, seat, since)
            out["status"] = self._status(room)
            out["you"] = seat
            out["version"] = room.version
            return out

    def _after_step(self, room: Room) -> None:
        if room.session is not None and room.session.env.done:
            if room.state != "over":
                room.over_at = self.clock()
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

    def _has_socket(self, room: Room, seat: int) -> bool:
        return any(c.seat == seat for c in room.conns.values())

    def _connected(self, room: Room, seat: int, now: float | None = None) -> bool:
        if self._has_socket(room, seat):
            return True
        seen = room.seats[seat].last_seen
        now = self.clock() if now is None else now
        return seen is not None and now - seen < PRESENT_SECONDS

    @staticmethod
    def _away_start(s: RoomSeat) -> float | None:
        times = [t for t in (s.away_since, s.last_seen) if t is not None]
        return max(times) if times else None

    def presence(self, room: Room) -> list[dict]:
        now = self.clock()
        out = []
        for i, s in enumerate(room.seats):
            connected = self._connected(room, i, now)
            away = self._away_start(s) if s.kind == "human" and not connected else None
            out.append({"connected": connected, "away_since": away,
                        "away_seconds": int(now - away) if away is not None else None})
        return out

    def state(self, room: Room, seat_token: str | None, host_token: str | None) -> dict:
        """``public`` for whoever holds these tokens (resolved under the lock;
        a valid one counts as activity)."""
        with room.lock:
            you = self.seat_of(room, seat_token)
            host = self.is_host(room, host_token)
            if you is not None:
                self._seen(room, you)
            elif host:
                self.touch(room)
            return self.public(room, you=you, host=host)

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
                "n_players": room.n_players, "player_counts": list(player_counts(make_env(room.game))),
                "options": room.options,
                "chosen": [c["on"] for c in getattr(plugin, "play_choices", ()) if room.options.get(c["option"])],
                # the seed determines every hand: shown to everyone once the game is over
                "seed": room.session.seed if room.state == "over" else None,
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
    def _push(conn: Conn | None, item: Any) -> None:
        if conn is None:
            return
        try:
            conn.loop.call_soon_threadsafe(conn.outbox.put, item)
        except RuntimeError:   # the socket's loop is closed: it is going away anyway
            pass

    def refresh_presence(self) -> int:
        """Broadcast rooms whose connected flags changed without an event:
        HTTP-only presence (``last_seen``) lapses by time alone, and nobody
        would otherwise tell the host that a polling player left."""
        with self._lock:
            live = list(self.rooms.values())
        n = 0
        for r in live:
            with r.lock:
                if not r.conns:
                    continue
                flags = tuple(p["connected"] for p in self.presence(r))
                if flags != r.sent_presence:
                    self._broadcast(r)
                    n += 1
        return n

    def _broadcast(self, room: Room) -> None:
        msg = self.message(room)
        room.sent_presence = tuple(p["connected"] for p in msg["seats"])
        for conn in list(room.conns.values()):
            self._push(conn, msg)

    def _changed(self, room: Room) -> None:
        room.version += 1
        room.touched = room.changed = self.clock()
        self._keep(room)
        self._broadcast(room)

    def _remove_conn(self, room: Room, cid: int) -> Conn | None:
        """Unregister socket ``cid`` (``room.lock`` held)."""
        conn = room.conns.pop(cid, None)
        if conn is not None and conn.ip is not None:
            with self._lock:
                left = self._ip_sockets.get(conn.ip, 0) - 1
                if left > 0:
                    self._ip_sockets[conn.ip] = left
                else:
                    self._ip_sockets.pop(conn.ip, None)
        return conn

    def _drop_seat_conns(self, room: Room, seat: int) -> None:
        """The seat's token stops working: its sockets are closed."""
        for cid, conn in list(room.conns.items()):
            if conn.seat == seat:
                self._push(self._remove_conn(room, cid), ("close", CLOSE_SEAT_LOST))

    def connect(self, room: Room, token: str | None, loop: Any, outbox: Any,
                ip: str | None = None) -> tuple[int, int | None]:
        """Register a socket for the seat whose token is ``token`` (none: a
        spectator). Refused (``PlayError``; see ``close_code``) for a wrong
        token, a room that has been dropped, or too many sockets. Everyone
        gets the new presence; the newcomer gets the current state.
        Returns ``(connection id, seat)``."""
        with room.lock:
            if room.moved:
                raise PlayError("connect again", 503)
            if self.rooms.get(room.id) is not room:
                raise PlayError("this room is gone", 410)
            seat = None
            if token:
                seat = self.require_seat(room, token)
            if len(room.conns) >= MAX_SOCKETS_PER_ROOM:
                raise PlayError("too many connections to this room", 429)
            with self._lock:
                if ip is not None:
                    if self._ip_sockets.get(ip, 0) >= MAX_SOCKETS_PER_IP:
                        raise PlayError("too many connections from this address", 429)
                    self._ip_sockets[ip] = self._ip_sockets.get(ip, 0) + 1
            cid = next(self._conn_ids)
            conn = Conn(seat, loop, outbox, ip)
            was = seat is not None and self._connected(room, seat)
            room.conns[cid] = conn
            if seat is not None:
                self.touch(room)
            if seat is not None and not was:
                self._broadcast(room)
            else:
                self._push(conn, self.message(room))
            return cid, seat

    def heartbeat(self, room: Room, cid: int) -> None:
        """A socket's ping: activity if it belongs to a seat (spectators'
        pings keep nothing alive)."""
        with room.lock:
            conn = room.conns.get(cid)
            if conn is not None and conn.seat is not None:
                self.touch(room)

    def disconnect(self, room: Room, cid: int) -> None:
        with room.lock:
            conn = self._remove_conn(room, cid)
            if conn is None or conn.seat is None:
                return
            if not self._has_socket(room, conn.seat):
                rs = room.seats[conn.seat]
                if rs.kind == "human":
                    rs.away_since = self.clock()
                self._broadcast(room)
