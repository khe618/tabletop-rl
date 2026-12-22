"""Generic replay-viewer backend (FastAPI). Knows nothing about any game:
everything game-specific comes from a ``GamePlugin`` (see ``plugins.py``).

Endpoints
---------
``GET /``                    the landing page (old ``/#log=``, ``#play=``, ``#room=``
                             links are forwarded to ``/play`` by the page itself)
``GET /play``                the viewer / play app
``GET /games/{name}``        a game's hub page (404 for unknown or unlisted games)
``GET /developers``          the developer guide; ``GET /llms.txt`` its plain-text map
``GET /sitemap.xml``         the public pages, for search engines
``GET /static/...``          frontend files (generic shell + game renderers)
``GET /api/games``           installed games (+ ``rules`` URL when the plugin has a rules page,
                             + ``about`` / ``hub`` when the plugin lists itself publicly)
``GET /api/games/{n}/reference``  the plugin's static reference data (``plugin.reference()``)
``GET /rules/{name}``        the plugin's rules page (``plugin.rules_page``, under ui/static)
``GET /api/logs?mine=a,b``   the log list: every log under the logs directory
                             (recursive) plus the samples directory; with
                             ``public`` only the samples plus the ``mine`` paths
``GET /api/logs/{path}``     one log: meta, views, final, annotations, review
                             (``review.py``; None unless a person played), context
                             (samples live under ``@samples/``)

Play mode (see ``play.py``)
``GET  /api/play/games``            games whose plugin can be played
``GET  /api/play/bots?game=``       agent checkpoints + scripted bots for a game
``POST /api/play/new``              ``{game, seats: [{kind, bot?, name?}], options?}``
                                    (the reply's ``token`` is shown only here). Nobody picks
                                    the seed: it is server-random (``seed`` -> 400) and shown
                                    once the game is over
``GET  /api/play/{id}``             status + static render context (public)
``GET  /api/play/{id}/view?seat=s`` seat ``s``'s view (hidden information removed);
                                    header ``X-Play-Token`` required
``POST /api/play/{id}/act``         ``{seat, action_index}``; ``X-Play-Token`` required

Online rooms (see ``rooms.py``; seat token in ``X-Seat-Token``, host token in
``X-Host-Token``; tokens appear only in the create / join replies)
``POST /api/rooms``                 ``{game, name, options?}`` -> ``{room, host_token,
                                    seat: 0, seat_token}`` (the creator hosts and sits in seat 0;
                                    the seed is always server-random, shown once the game is over)
``GET  /api/rooms/{id}``            public room state (+ ``you`` / ``host`` for valid tokens)
``POST /api/rooms/{id}/join``       ``{seat, name}`` -> ``{room, seat, seat_token}``; 409 if taken
``POST /api/rooms/{id}/seats/{s}``  host: ``{kind: "open"|"bot", bot?}``
``POST /api/rooms/{id}/options``    host, lobby: ``{options?}``
``POST /api/rooms/{id}/start``      host, lobby
``POST /api/rooms/{id}/replace/{s}`` host, playing: ``{bot}`` for a seat away >= 120 s
``GET  /api/rooms/{id}/view``       the token's seat view, or without a token the spectator view
``POST /api/rooms/{id}/act``        ``{action_index}``; seat token required
``WS   /ws/rooms/{id}``             first message from the client: ``{"type": "auth", token}``
                                    (token null: a spectator) within ``AUTH_TIMEOUT`` s, else
                                    closed 4401; a wrong token closes 4403, too many sockets 4429.
                                    Then pushes ``{"type": "state", version, state, seats:
                                    [presence]}``; ``{"type": "ping"}`` gets ``{"type": "pong"}``

Request bodies are capped at ``MAX_BODY`` bytes (413).

Client address (rate limits, per-address caps). Render's edge is
Cloudflare, which sets ``CF-Connecting-IP`` to the visitor's address and
overwrites any value a client sends. A deploy behind such an edge names the
header in the ``CLIENT_IP_HEADER`` env var (render.yaml does); it then wins
when present. Unset (the default), it is ignored, since elsewhere a client
could send it. ``GET /api/whoami``
shows the address you are counted under, to check a deploy. Otherwise the
socket peer is the proxy, and ``X-Forwarded-For`` is
``<whatever the client sent>, ..., <client IP as the proxy saw it>``: the
proxy appends the real address, so only the LAST entry can be trusted (the
earlier ones are client-supplied and spoofable). ``TRUSTED_PROXY_HOPS`` (env,
default 1) is how many trusted proxies append to the header: the address
used is the entry that many places from the end. Without the header (local
runs) it is the socket peer.
"""

from __future__ import annotations

import asyncio
import json
import os
import secrets
import threading
import time
from collections import OrderedDict
from contextlib import asynccontextmanager, suppress
from pathlib import Path
from typing import Any

from fastapi import Body, FastAPI, Header, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from starlette.requests import HTTPConnection

from .play import PlayError, PlayManager
from .plugins import GamePlugin, Registry, discover
from .review import review_of
from .rooms import CLEANUP_EVERY, CLOSE_AUTH, PRESENCE_EVERY, Outbox, RoomManager, close_code
from .saved import PATH as SAVED_PATH
from .saved import SavedGames, Unavailable, answer, share_state

STATIC_DIR = Path(__file__).parent / "static"
MAX_BODY = 64 * 1024           # bytes per request body
AUTH_TIMEOUT = 5.0             # seconds a room socket has to send its auth message


def _trusted_hops() -> int:
    try:
        return max(1, int(os.environ.get("TRUSTED_PROXY_HOPS", "1")))
    except ValueError:
        return 1


def _ip_header() -> str:
    """A header the edge in front of the app sets to the visitor's address
    and that clients cannot forge, e.g. ``cf-connecting-ip`` behind
    Cloudflare (Render's edge), which overwrites it. Opt-in via the
    ``CLIENT_IP_HEADER`` env var: trusted only where the deploy sets it."""
    return os.environ.get("CLIENT_IP_HEADER", "").strip().lower()


def _origin(request: Request) -> str:
    """The site's public origin for absolute links (sitemap, llms.txt):
    ``SITE_URL`` when set, else the request's host, with the scheme the edge
    proxy reports in ``X-Forwarded-Proto`` (uvicorn behind Render sees http)."""
    site = os.environ.get("SITE_URL", "").strip().rstrip("/")
    if site:
        return site
    proto = request.headers.get("x-forwarded-proto", "").split(",")[0].strip() or request.url.scheme
    return f"{proto}://{request.url.netloc}"


def client_address(conn: HTTPConnection) -> tuple[str | None, str]:
    """``(address, where it came from)``: the edge's client-IP header when
    present, else the ``X-Forwarded-For`` entry appended by the outermost
    trusted proxy, else the socket peer."""
    name = _ip_header()
    if name:
        v = conn.headers.get(name, "").strip()
        if v:
            return v, name
    hops = [h.strip() for h in conn.headers.get("x-forwarded-for", "").split(",") if h.strip()]
    if hops:
        return hops[-min(_trusted_hops(), len(hops))], "x-forwarded-for"
    return (conn.client.host if conn.client else None), "peer"


def client_ip(conn: HTTPConnection) -> str | None:
    """The client's address, used for the per-address limits."""
    return client_address(conn)[0]


class BodyLimit:
    """Refuse (413) a request body over ``limit`` bytes: by its
    Content-Length, and by counting what actually arrives (chunked bodies)."""

    def __init__(self, app, limit: int = MAX_BODY):
        self.app = app
        self.limit = limit

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        length = dict(scope.get("headers") or []).get(b"content-length")
        if length is not None and (not length.strip().isdigit() or int(length) > self.limit):
            return await PlainTextResponse("request body too large", 413)(scope, receive, send)
        seen = 0
        started = False

        async def limited():
            nonlocal seen
            msg = await receive()
            if msg["type"] == "http.request":
                seen += len(msg.get("body", b""))
                if seen > self.limit:
                    # an HTTPException passes FastAPI's body parsing unchanged
                    raise HTTPException(413, "request body too large")
            return msg

        async def tracked(msg):
            nonlocal started
            if msg["type"] == "http.response.start":
                started = True
            await send(msg)

        try:
            await self.app(scope, limited, tracked)
        except HTTPException as e:
            if e.status_code != 413 or started:
                raise
            await PlainTextResponse("request body too large", 413)(scope, receive, send)


class RevalidatedStatic(StaticFiles):
    """Static files the browser must revalidate (ETag -> 304) on every use,
    so a deploy never leaves a visitor on stale JS/CSS modules."""

    def file_response(self, *args, **kwargs):
        resp = super().file_response(*args, **kwargs)
        resp.headers["Cache-Control"] = "no-cache"
        return resp
SAMPLES_PREFIX = "@samples/"   # URL prefix of the samples directory's logs
MAX_MINE = 50                  # ``mine`` paths honoured per listing request
UNKNOWN_FOR = 600.0            # seconds to remember that the database lacks a path
MAX_UNKNOWN = 5000


class LogStore:
    """Finds logs on disk and caches what the plugins make of them.

    Logs come from ``root`` (path = relative path) and, optionally, a samples
    directory (path = ``@samples/`` + relative path). A path that starts with
    ``@samples/`` never refers to the logs directory, so the two cannot collide.
    With ``saved`` (the database), a played game missing from the disk is
    fetched back into ``root`` first."""

    def __init__(self, root: Path, registry: Registry, cache_size: int = 16,
                 samples: Path | None = None, saved: SavedGames | None = None):
        self.saved = saved
        self._unknown: OrderedDict[str, float] = OrderedDict()   # paths the database doesn't have
        self._answering = threading.Lock()
        self.root = Path(root).resolve()
        self.samples = Path(samples).resolve() if samples is not None else None
        self.registry = registry
        self._meta: dict[str, tuple[float, dict | None]] = {}
        self._detail: OrderedDict[tuple[str, float], dict] = OrderedDict()
        self._cache_size = cache_size

    def _restore(self, rels: list[str]) -> None:
        """Bring back those of ``rels`` that only the database still has."""
        if self.saved is None:
            return
        now = time.monotonic()
        want = [r for r in rels if SAVED_PATH.fullmatch(r) and self._inside(self.root, r) is None
                and now - self._unknown.get(r, -UNKNOWN_FOR) >= UNKNOWN_FOR]
        if not want:
            return
        found = self.saved.fetch(want)
        for rel, text in found.items():
            self._write(self.root / rel, text)
        for rel in want:
            if rel not in found:
                self._unknown[rel] = now
                self._unknown.move_to_end(rel)
        while len(self._unknown) > MAX_UNKNOWN:
            self._unknown.popitem(last=False)

    @staticmethod
    def _write(path: Path, text: str) -> None:
        """All at once, so nobody reads half a file."""
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(f"{path.name}.{secrets.token_hex(4)}.tmp")
        tmp.write_text(text, encoding="utf-8")
        os.replace(tmp, path)

    def share(self, rel: str, seat: int, token: str, yes: bool) -> list[dict]:
        """Record whether the person holding ``token`` lets the site show their
        game; returns everyone's answers."""
        if not SAVED_PATH.fullmatch(rel):
            raise HTTPException(404, f"no saved game {rel!r}")
        with self._answering:
            path = self.resolve(rel)
            raw = json.loads(path.read_text(encoding="utf-8"))
            if not answer(raw, seat, token, yes):
                raise HTTPException(403, "only someone who played this game can answer")
            text = json.dumps(raw, separators=(",", ":"))
            self._write(path, text)
            if self.saved is not None:
                self.saved.put(rel, str(raw.get("game") or ""), raw, text)
            for key in [k for k in list(self._detail) if k[0] == rel]:
                self._detail.pop(key, None)
        return share_state(raw)

    @staticmethod
    def _inside(root: Path, rel: str) -> Path | None:
        """``root/rel`` if it is an existing ``.json`` file strictly inside ``root``."""
        if not rel or "\x00" in rel:
            return None
        try:
            p = (root / rel).resolve()
        except (OSError, ValueError):
            return None
        if root not in p.parents or p.suffix != ".json" or not p.is_file():
            return None
        return p

    def find(self, rel: str) -> Path | None:
        if rel.startswith(SAMPLES_PREFIX):
            if self.samples is None:
                return None
            return self._inside(self.samples, rel[len(SAMPLES_PREFIX):])
        if rel.startswith("@samples"):
            return None
        return self._inside(self.root, rel)

    def resolve(self, rel: str) -> Path:
        try:
            self._restore([rel])
        except Unavailable:
            raise HTTPException(503, "saved games can't be reached right now; try again in a minute") from None
        p = self.find(rel)
        if p is None:
            raise HTTPException(404, f"no log {rel!r}")
        return p

    def _read(self, path: Path) -> tuple[GamePlugin | None, Any]:
        raw = json.loads(path.read_text(encoding="utf-8"))
        return self.registry.for_raw(raw), raw

    def listing(self, public: bool = False, mine: list[str] | None = None) -> list[dict]:
        """Samples first, then the logs directory: all of it, or with
        ``public`` only the ``mine`` paths that name logs inside it."""
        found: list[tuple[Path, str]] = []
        if self.samples is not None and self.samples.is_dir():
            found += [(p, SAMPLES_PREFIX + p.relative_to(self.samples).as_posix())
                      for p in sorted(self.samples.rglob("*.json"))]
        if not public:
            if self.root.is_dir():
                found += [(p, p.relative_to(self.root).as_posix())
                          for p in sorted(self.root.rglob("*.json"))
                          if not p.relative_to(self.root).as_posix().startswith("@samples")]
        else:
            seen = set()
            with suppress(Unavailable):      # list what is here
                self._restore((mine or [])[:MAX_MINE])
            for rel in (mine or [])[:MAX_MINE]:
                if rel.startswith("@samples"):
                    continue
                p = self._inside(self.root, rel)
                if p is None or p in seen:
                    continue
                seen.add(p)
                found.append((p, p.relative_to(self.root).as_posix()))
        out = []
        for path, rel in found:
            mtime = path.stat().st_mtime
            hit = self._meta.get(rel)
            if hit is None or hit[0] != mtime:
                hit = (mtime, self._entry(path, rel))
                self._meta[rel] = hit
            if hit[1] is not None:
                out.append(hit[1])
        return out

    def _entry(self, path: Path, rel: str) -> dict | None:
        try:
            plugin, raw = self._read(path)
        except (OSError, ValueError):
            return None
        if plugin is None:
            return None
        group = "samples" if rel.startswith(SAMPLES_PREFIX) else str(Path(rel).parent.as_posix())
        entry: dict[str, Any] = {"path": rel, "dir": group,
                                 "game": plugin.name, "game_title": plugin.title}
        try:
            log = plugin.load_log(path)
            entry.update(plugin.meta(log))
            if raw.get("note"):
                entry["note"] = str(raw["note"])
            if entry.get("annotated"):
                rows = plugin.annotations(log)
                review = review_of(raw, rows, entry.get("players") or [])   # also marks its rows
                if review:
                    entry["review"] = [{k: p[k] for k in ("seat", "name", "decisions", "agreed")}
                                       for p in review["players"]]
                entry["closest"] = self._closest(rows)
        except Exception as e:  # noqa: BLE001 - show unreadable logs, don't hide them
            entry["error"] = f"{type(e).__name__}: {e}"
        return entry

    @staticmethod
    def _closest(annotations: dict[int, list[dict]]) -> dict | None:
        """The decision a bot was least sure of (its likeliest move has the
        lowest probability), shown beside a listed replay."""
        best = None
        for step, rows in annotations.items():
            for r in rows:
                if r.get("review"):     # a person's decision
                    continue
                moves = sorted(r.get("moves", []), key=lambda m: -m["p"])[:3]
                if len(moves) > 1 and (best is None or moves[0]["p"] < best["moves"][0]["p"]):
                    best = {"seat": r["seat"], "step": step, "moves": [
                        {"label": m["label"], "p": round(m["p"], 4), "chosen": m["chosen"]} for m in moves]}
        return best

    def detail(self, rel: str) -> dict:
        path = self.resolve(rel)
        key = (rel, path.stat().st_mtime)
        if key in self._detail:
            self._detail.move_to_end(key)
            return self._detail[key]
        try:
            plugin, raw = self._read(path)
        except (OSError, ValueError) as e:
            raise HTTPException(422, f"cannot read {rel}: {e}") from None
        if plugin is None:
            raise HTTPException(422, f"no game plugin recognises {rel}")
        try:
            log = plugin.load_log(path)
            ctx = plugin.context(log) if hasattr(plugin, "context") else {}
            meta, rows = plugin.meta(log), plugin.annotations(log)
            data = {
                "path": rel,
                "game": plugin.name,
                "game_title": plugin.title,
                "renderer": f"/static/{plugin.renderer}",
                "stylesheet": f"/static/{plugin.stylesheet}" if plugin.stylesheet else None,
                "meta": meta,
                "views": plugin.views(log),
                "final": plugin.final(log),
                "review": review_of(raw, rows, meta.get("players") or []),   # marks its rows, so before them
                "annotations": {str(k): v for k, v in rows.items()},
                "context": ctx,
                "share": share_state(raw),
            }
        except Exception as e:  # noqa: BLE001
            raise HTTPException(422, f"{plugin.name} could not replay {rel}: "
                                     f"{type(e).__name__}: {e}") from None
        self._detail[key] = data
        while len(self._detail) > self._cache_size:
            self._detail.popitem(last=False)
        return data


def create_app(logs_dir: str | Path = "logs", plugins: list[GamePlugin] | None = None,
               runs_dir: str | Path = "runs", public: bool = False,
               samples_dir: str | Path | None = None, saved: SavedGames | None = None) -> FastAPI:
    """``public``: the server faces the internet, so the log list shows only
    the samples and the logs a browser names as its own (``?mine=``). ``saved``: also keep
    finished games there; the app closes it when it stops."""
    registry = Registry(discover() if plugins is None else plugins)
    store = LogStore(Path(logs_dir), registry,
                     samples=Path(samples_dir) if samples_dir is not None else None, saved=saved)
    play = PlayManager(registry, Path(logs_dir), Path(runs_dir), saved)
    rooms = RoomManager(play)

    async def _sweep() -> None:
        ticks = max(1, round(CLEANUP_EVERY / PRESENCE_EVERY))
        n = 0
        while True:
            await asyncio.sleep(PRESENCE_EVERY)
            # both wait on room locks, which bot turns hold: never on the event loop
            await asyncio.to_thread(rooms.refresh_presence)
            n += 1
            if n % ticks == 0:
                await asyncio.to_thread(rooms.cleanup)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        task = asyncio.create_task(_sweep())
        try:
            yield
        finally:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task
            if saved is not None:
                await asyncio.to_thread(saved.close)

    app = FastAPI(
        title="tabletop-rl",
        summary="Self-play RL bots for tabletop games: play them, watch them, drive them from your own code.",
        description=("Play a game against the bots over HTTP: `POST /api/play/new`, then read "
                     "`/api/play/{id}/view` and send moves to `/api/play/{id}/act`. "
                     "A worked example is at [/developers](/developers)."),
        lifespan=lifespan)
    app.add_middleware(BodyLimit, limit=MAX_BODY)
    app.state.store = store
    app.state.rooms = rooms

    @app.get("/api/whoami", include_in_schema=False)
    def whoami(request: Request) -> dict:
        """The address the per-address limits count you under (your own
        address only), and which header it came from: a deploy check."""
        ip, source = client_address(request)
        hops = [h for h in request.headers.get("x-forwarded-for", "").split(",") if h.strip()]
        return {"ip": ip, "source": source, "forwarded_hops": len(hops)}

    @app.get("/api/storage", include_in_schema=False)
    def storage() -> dict:
        """Where finished games are kept, and whether that works: a deploy check."""
        if saved is None:
            return {"kept_in": "files"}
        return {"kept_in": "database", "working": saved.ready, "waiting": saved.waiting}

    @app.get("/robots.txt", include_in_schema=False)
    def robots(request: Request) -> PlainTextResponse:
        return PlainTextResponse(f"User-agent: *\nAllow: /\nSitemap: {_origin(request)}/sitemap.xml\n")
    app.state.play = play

    def _play(fn, *a, **kw):
        try:
            return fn(*a, **kw)
        except PlayError as e:
            raise HTTPException(e.status, str(e)) from None

    def _render_info(plugin: GamePlugin) -> dict:
        return {"renderer": f"/static/{plugin.renderer}",
                "stylesheet": f"/static/{plugin.stylesheet}" if plugin.stylesheet else None,
                "game_title": plugin.title}

    @app.get("/api/play/games")
    def play_games() -> list[dict]:
        return play.playable()

    @app.get("/api/play/bots")
    def play_bots(game: str) -> list[dict]:
        return _play(play.bots, game)

    @app.post("/api/play/new")
    def play_new(body: dict = Body(...)) -> dict:
        seats = body.get("seats")
        if not isinstance(seats, list) or not all(isinstance(x, dict) for x in seats):
            raise HTTPException(400, "seats must be a list of objects")
        if "seed" in body:
            raise HTTPException(400, "seed is not accepted: every game gets a random seed")
        options = body.get("options")
        if options is not None and not isinstance(options, dict):
            raise HTTPException(400, "options must be an object")
        s = _play(play.new, str(body.get("game", "")), seats, None, options)
        return {**_status(s), **_render_info(s.plugin), "context": play.context(s),
                "token": s.token}

    def _status(s) -> dict:
        st = play.status(s)
        if not st["done"]:
            st.pop("seed")   # the seed determines every hand: shown once the game is over
        return st

    @app.get("/api/play/{sid}")
    def play_get(sid: str) -> dict:
        s = _play(play.get, sid)
        return {**_status(s), **_render_info(s.plugin), "context": play.context(s)}

    @app.get("/api/play/{sid}/view")
    def play_view(sid: str, seat: int,
                  x_play_token: str | None = Header(None)) -> dict:
        s = _play(play.get, sid)
        _play(play.check_token, s, x_play_token)
        out = _play(play.view, s, seat)
        out["status"] = _status(s)
        return out

    @app.post("/api/play/{sid}/act")
    def play_act(sid: str, body: dict = Body(...),
                 x_play_token: str | None = Header(None)) -> dict:
        s = _play(play.get, sid)
        _play(play.check_token, s, x_play_token)
        seat, index = body.get("seat"), body.get("action_index")
        if not isinstance(seat, int) or not isinstance(index, int):
            raise HTTPException(400, "seat and action_index must be integers")
        _play(play.act, s, seat, index)
        return _status(s)

    # ------------------------------------------------------------- rooms
    def _int(v: Any) -> bool:
        return isinstance(v, int) and not isinstance(v, bool)

    @app.post("/api/rooms")
    def room_create(request: Request, body: dict = Body(...)) -> dict:
        options = body.get("options")
        if options is not None and not isinstance(options, dict):
            raise HTTPException(400, "options must be an object")
        if body.get("seed") is not None:
            raise HTTPException(400, "a room's seed is always random")
        room, host_token, seat_token = _play(rooms.create, str(body.get("game", "")), body.get("name"),
                                             options, client_ip(request))
        return {"room": rooms.public(room, you=0, host=True), "host_token": host_token,
                "seat": 0, "seat_token": seat_token}

    @app.get("/api/rooms/{rid}")
    def room_get(rid: str, x_seat_token: str | None = Header(None),
                 x_host_token: str | None = Header(None)) -> dict:
        room = _play(rooms.get, rid)
        return rooms.state(room, x_seat_token, x_host_token)

    @app.post("/api/rooms/{rid}/join")
    def room_join(rid: str, body: dict = Body(...)) -> dict:
        room = _play(rooms.get, rid)
        seat = body.get("seat")
        if not _int(seat):
            raise HTTPException(400, "seat must be an integer")
        token = _play(rooms.join, room, seat, body.get("name"))
        return {"room": rooms.public(room, you=seat), "seat": seat, "seat_token": token}

    @app.post("/api/rooms/{rid}/seats/{seat}")
    def room_seat(rid: str, seat: int, body: dict = Body(...),
                  x_host_token: str | None = Header(None)) -> dict:
        room = _play(rooms.get, rid)
        _play(rooms.require_host, room, x_host_token)
        _play(rooms.set_seat, room, seat, body.get("kind"), body.get("bot"))
        return rooms.public(room, host=True)

    @app.post("/api/rooms/{rid}/options")
    def room_options(rid: str, body: dict = Body(...),
                     x_host_token: str | None = Header(None)) -> dict:
        room = _play(rooms.get, rid)
        _play(rooms.require_host, room, x_host_token)
        _play(rooms.set_options, room, body)
        return rooms.public(room, host=True)

    @app.post("/api/rooms/{rid}/start")
    def room_start(rid: str, x_host_token: str | None = Header(None)) -> dict:
        room = _play(rooms.get, rid)
        _play(rooms.require_host, room, x_host_token)
        _play(rooms.start, room)
        return rooms.public(room, host=True)

    @app.post("/api/rooms/{rid}/replace/{seat}")
    def room_replace(rid: str, seat: int, body: dict = Body(...),
                     x_host_token: str | None = Header(None)) -> dict:
        room = _play(rooms.get, rid)
        _play(rooms.require_host, room, x_host_token)
        _play(rooms.replace_with_bot, room, seat, body.get("bot"))
        return rooms.public(room, host=True)

    @app.get("/api/rooms/{rid}/view")
    def room_view(rid: str, x_seat_token: str | None = Header(None)) -> dict:
        room = _play(rooms.get, rid)
        return _play(rooms.view, room, x_seat_token)

    @app.post("/api/rooms/{rid}/act")
    def room_act(rid: str, body: dict = Body(...),
                 x_seat_token: str | None = Header(None)) -> dict:
        room = _play(rooms.get, rid)
        index = body.get("action_index")
        if not _int(index):
            raise HTTPException(400, "action_index must be an integer")
        seat = _play(rooms.act, room, x_seat_token, index)
        return rooms.public(room, you=seat)

    @app.websocket("/ws/rooms/{rid}")
    async def room_socket(websocket: WebSocket, rid: str) -> None:
        await websocket.accept()   # accept first so a browser sees the close code
        try:
            room = await asyncio.to_thread(rooms.get, rid)   # may run cleanup, which takes room locks
        except PlayError:
            await websocket.close(code=4404)
            return
        # the seat token comes in the first message, never in the URL (proxy logs)
        try:
            first = json.loads(await asyncio.wait_for(websocket.receive_text(), AUTH_TIMEOUT))
        except (asyncio.TimeoutError, ValueError, KeyError):
            await websocket.close(code=CLOSE_AUTH)
            return
        except WebSocketDisconnect:
            return
        if not isinstance(first, dict) or first.get("type") != "auth":
            await websocket.close(code=CLOSE_AUTH)
            return
        token = first.get("token")
        token = token if isinstance(token, str) else None
        outbox = Outbox()
        loop = asyncio.get_running_loop()
        # room calls wait on the room's lock, which bot turns hold: run them in
        # worker threads so one busy room never stalls the event loop
        fut = loop.run_in_executor(None, rooms.connect, room, token, loop, outbox,
                                   client_ip(websocket))
        try:
            cid, _seat = await asyncio.shield(fut)
        except PlayError as e:
            await websocket.close(code=close_code(e))
            return
        except asyncio.CancelledError:
            # cancelled while connecting: undo the registration once it lands
            def undo(f) -> None:
                if not f.cancelled() and f.exception() is None:
                    loop.run_in_executor(None, rooms.disconnect, room, f.result()[0])
            fut.add_done_callback(undo)
            raise

        async def send() -> None:
            while True:
                item = await outbox.get()
                if isinstance(item, tuple):   # ("close", code)
                    await websocket.close(code=item[1])
                    return
                await websocket.send_json(item)

        async def receive() -> None:
            while True:
                text = await websocket.receive_text()
                if len(text) > 1024:
                    continue
                try:
                    msg = json.loads(text)
                except ValueError:
                    continue
                if isinstance(msg, dict) and msg.get("type") == "ping":
                    await asyncio.to_thread(rooms.heartbeat, room, cid)
                    outbox.put({"type": "pong"})

        tasks = [asyncio.create_task(send()), asyncio.create_task(receive())]
        try:
            await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        finally:
            # submitted before any await, so it runs even if this handler is cancelled
            gone = loop.run_in_executor(None, rooms.disconnect, room, cid)
            for task in tasks:
                task.cancel()
            # asyncio.wait, not gather: a gather cancelled meanwhile re-raises its
            # children's CancelledError, which the server's cancel scope (e.g. on
            # shutdown) cannot tell from its own
            await asyncio.wait([*tasks, gone])

    def _listed(plugin: GamePlugin) -> bool:
        """Whether a game shows on the landing page and gets a hub (its plugin
        carries an ``about`` dict with at least a ``tagline``)."""
        about = getattr(plugin, "about", None)
        return isinstance(about, dict) and bool(about.get("tagline"))

    def _rules_file(plugin: GamePlugin) -> Path | None:
        rel = getattr(plugin, "rules_page", None)
        if not rel:
            return None
        path = (STATIC_DIR / rel).resolve()
        return path if STATIC_DIR.resolve() in path.parents and path.is_file() else None

    @app.get("/api/games")
    def games() -> list[dict]:
        out = []
        for p in registry.plugins:
            g = {"name": p.name, "title": p.title}
            if _rules_file(p):
                g["rules"] = f"/rules/{p.name}"
            if _listed(p):
                g["about"] = p.about
                g["hub"] = f"/games/{p.name}"
            out.append(g)
        return out

    @app.get("/api/games/{name}/reference")
    def game_reference(name: str) -> dict:
        p = registry.by_name.get(name)
        if p is None or not hasattr(p, "reference"):
            raise HTTPException(404, f"no reference data for {name!r}")
        return p.reference()

    @app.get("/rules/{name}", include_in_schema=False)
    def rules(name: str) -> FileResponse:
        p = registry.by_name.get(name)
        path = _rules_file(p) if p is not None else None
        if path is None:
            raise HTTPException(404, f"no rules page for {name!r}")
        return FileResponse(path, media_type="text/html")

    @app.get("/api/logs")
    def list_logs(mine: str = "") -> list[dict]:
        paths = [m.strip() for m in mine.split(",") if m.strip()] if public else []
        return store.listing(public=public, mine=paths)

    @app.post("/api/logs/share")
    def share_log(body: dict = Body(...), x_seat_token: str | None = Header(None)) -> dict:
        """Let the site show a finished game as an example, without names, or
        take that back (``{path, seat, yes}``). ``X-Seat-Token``: your seat's
        token in a room, or the game's token otherwise. Everyone who played
        has to agree."""
        path, seat, yes = body.get("path"), body.get("seat"), body.get("yes")
        if not isinstance(path, str) or not _int(seat) or not isinstance(yes, bool):
            raise HTTPException(400, "path, seat and yes are required")
        if not x_seat_token:
            raise HTTPException(403, "only someone who played this game can answer")
        return {"share": store.share(path, seat, x_seat_token, yes)}

    @app.get("/api/logs/{rel:path}")
    def get_log(rel: str) -> dict:
        return store.detail(rel)

    # Site pages (landing, developers, llms.txt) live in static/site/: they are
    # copy about this deployment's games, unlike the game-agnostic shell.
    def _page(name: str) -> FileResponse:
        return FileResponse(STATIC_DIR / name, media_type="text/html", headers={"Cache-Control": "no-cache"})

    @app.get("/", include_in_schema=False)
    def landing() -> FileResponse:
        return _page("site/landing.html")

    @app.get("/play", include_in_schema=False)
    def viewer() -> FileResponse:
        return _page("index.html")

    @app.get("/games", include_in_schema=False)
    def games_page() -> FileResponse:
        return _page("site/games.html")

    @app.get("/watch", include_in_schema=False)
    def watch_page() -> FileResponse:
        return _page("site/watch.html")

    @app.get("/how-it-learns", include_in_schema=False)
    def how_it_learns() -> FileResponse:
        return _page("site/how-it-learns.html")

    @app.get("/games/{name}", include_in_schema=False)
    def hub(name: str) -> FileResponse:
        p = registry.by_name.get(name)
        if p is None or not _listed(p):
            raise HTTPException(404, f"no game page for {name!r}")
        return _page("hub.html")

    @app.get("/developers", include_in_schema=False)
    def developers() -> FileResponse:
        return _page("site/developers.html")

    @app.get("/llms.txt", include_in_schema=False)
    def llms_txt(request: Request) -> PlainTextResponse:
        base = _origin(request)
        games = "\n".join(f"- [{p.title}]({base}/games/{p.name}): {p.about['tagline']}"
                          + (f" Rules: {base}/rules/{p.name}" if _rules_file(p) else "")
                          for p in registry.plugins if _listed(p))
        text = (STATIC_DIR / "site" / "llms.txt").read_text(encoding="utf-8")
        return PlainTextResponse(text.replace("{base}", base).replace("{games}", games),
                                 media_type="text/markdown; charset=utf-8")

    @app.get("/sitemap.xml", include_in_schema=False)
    def sitemap(request: Request) -> PlainTextResponse:
        base = _origin(request)
        paths = ["/", "/games", "/watch", "/how-it-learns", "/developers"]
        for p in registry.plugins:
            if _listed(p):
                paths.append(f"/games/{p.name}")
                if _rules_file(p):
                    paths.append(f"/rules/{p.name}")
        urls = "".join(f"<url><loc>{base}{x}</loc></url>" for x in paths)
        return PlainTextResponse('<?xml version="1.0" encoding="UTF-8"?>'
                                 f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{urls}</urlset>',
                                 media_type="application/xml")

    app.mount("/static", RevalidatedStatic(directory=STATIC_DIR), name="static")
    return app
