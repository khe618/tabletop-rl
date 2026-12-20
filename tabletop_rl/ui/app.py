"""Generic replay-viewer backend (FastAPI). Knows nothing about any game:
everything game-specific comes from a ``GamePlugin`` (see ``plugins.py``).

Endpoints
---------
``GET /``                    the viewer page
``GET /static/...``          frontend files (generic shell + game renderers)
``GET /api/games``           installed games (+ ``rules`` URL when the plugin has a rules page)
``GET /api/games/{n}/reference``  the plugin's static reference data (``plugin.reference()``)
``GET /rules/{name}``        the plugin's rules page (``plugin.rules_page``, under ui/static)
``GET /api/logs?mine=a,b``   the log list: every log under the logs directory
                             (recursive) plus the samples directory; with
                             ``public`` only the samples plus the ``mine`` paths
``GET /api/logs/{path}``     one log: meta, views, final, annotations, context
                             (samples live under ``@samples/``)

Play mode (see ``play.py``)
``GET  /api/play/games``            games whose plugin can be played
``GET  /api/play/bots?game=``       agent checkpoints + scripted bots for a game
``POST /api/play/new``              ``{game, seats: [{kind, bot?, name?}], seed?, options?}``
                                    (the reply's ``token`` is shown only here)
``GET  /api/play/{id}``             status + static render context (public)
``GET  /api/play/{id}/view?seat=s`` seat ``s``'s view (hidden information removed);
                                    header ``X-Play-Token`` required
``POST /api/play/{id}/act``         ``{seat, action_index}``; ``X-Play-Token`` required

Online rooms (see ``rooms.py``; seat token in ``X-Seat-Token``, host token in
``X-Host-Token``; tokens appear only in the create / join replies)
``POST /api/rooms``                 ``{game, name, options?, seed?}`` -> ``{room, host_token,
                                    seat: 0, seat_token}`` (the creator hosts and sits in seat 0)
``GET  /api/rooms/{id}``            public room state (+ ``you`` / ``host`` for valid tokens)
``POST /api/rooms/{id}/join``       ``{seat, name}`` -> ``{room, seat, seat_token}``; 409 if taken
``POST /api/rooms/{id}/seats/{s}``  host: ``{kind: "open"|"bot", bot?}``
``POST /api/rooms/{id}/options``    host, lobby: ``{options?, seed?}``
``POST /api/rooms/{id}/start``      host, lobby
``POST /api/rooms/{id}/replace/{s}`` host, playing: ``{bot}`` for a seat away >= 120 s
``GET  /api/rooms/{id}/view``       the token's seat view, or without a token the spectator view
``POST /api/rooms/{id}/act``        ``{action_index}``; seat token required
``WS   /ws/rooms/{id}?token=``      pushes ``{"type": "state", version, state, seats: [presence]}``
"""

from __future__ import annotations

import asyncio
import json
from collections import OrderedDict
from contextlib import asynccontextmanager, suppress
from pathlib import Path
from typing import Any

from fastapi import Body, FastAPI, Header, HTTPException, Request, WebSocket
from fastapi.responses import FileResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles

from .play import PlayError, PlayManager
from .plugins import GamePlugin, Registry, discover
from .rooms import CLEANUP_EVERY, RoomManager

STATIC_DIR = Path(__file__).parent / "static"


class RevalidatedStatic(StaticFiles):
    """Static files the browser must revalidate (ETag -> 304) on every use,
    so a deploy never leaves a visitor on stale JS/CSS modules."""

    def file_response(self, *args, **kwargs):
        resp = super().file_response(*args, **kwargs)
        resp.headers["Cache-Control"] = "no-cache"
        return resp
SAMPLES_PREFIX = "@samples/"   # URL prefix of the samples directory's logs
MAX_MINE = 50                  # ``mine`` paths honoured per listing request


class LogStore:
    """Finds logs on disk and caches what the plugins make of them.

    Logs come from ``root`` (path = relative path) and, optionally, a samples
    directory (path = ``@samples/`` + relative path). A path that starts with
    ``@samples/`` never refers to the logs directory, so the two cannot collide."""

    def __init__(self, root: Path, registry: Registry, cache_size: int = 16,
                 samples: Path | None = None):
        self.root = Path(root).resolve()
        self.samples = Path(samples).resolve() if samples is not None else None
        self.registry = registry
        self._meta: dict[str, tuple[float, dict | None]] = {}
        self._detail: OrderedDict[tuple[str, float], dict] = OrderedDict()
        self._cache_size = cache_size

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
            plugin, _ = self._read(path)
        except (OSError, ValueError):
            return None
        if plugin is None:
            return None
        group = "samples" if rel.startswith(SAMPLES_PREFIX) else str(Path(rel).parent.as_posix())
        entry: dict[str, Any] = {"path": rel, "dir": group,
                                 "game": plugin.name, "game_title": plugin.title}
        try:
            entry.update(plugin.meta(plugin.load_log(path)))
        except Exception as e:  # noqa: BLE001 - show unreadable logs, don't hide them
            entry["error"] = f"{type(e).__name__}: {e}"
        return entry

    def detail(self, rel: str) -> dict:
        path = self.resolve(rel)
        key = (rel, path.stat().st_mtime)
        if key in self._detail:
            self._detail.move_to_end(key)
            return self._detail[key]
        try:
            plugin, _ = self._read(path)
        except (OSError, ValueError) as e:
            raise HTTPException(422, f"cannot read {rel}: {e}") from None
        if plugin is None:
            raise HTTPException(422, f"no game plugin recognises {rel}")
        try:
            log = plugin.load_log(path)
            ctx = plugin.context(log) if hasattr(plugin, "context") else {}
            data = {
                "path": rel,
                "game": plugin.name,
                "game_title": plugin.title,
                "renderer": f"/static/{plugin.renderer}",
                "stylesheet": f"/static/{plugin.stylesheet}" if plugin.stylesheet else None,
                "meta": plugin.meta(log),
                "views": plugin.views(log),
                "final": plugin.final(log),
                "annotations": {str(k): v for k, v in plugin.annotations(log).items()},
                "context": ctx,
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
               samples_dir: str | Path | None = None) -> FastAPI:
    """``public``: the server faces the internet, so the log list shows only
    the samples and the logs a browser names as its own (``?mine=``)."""
    registry = Registry(discover() if plugins is None else plugins)
    store = LogStore(Path(logs_dir), registry,
                     samples=Path(samples_dir) if samples_dir is not None else None)
    play = PlayManager(registry, Path(logs_dir), Path(runs_dir))
    rooms = RoomManager(play)

    async def _sweep() -> None:
        while True:
            await asyncio.sleep(CLEANUP_EVERY)
            rooms.cleanup()

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        task = asyncio.create_task(_sweep())
        try:
            yield
        finally:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task

    app = FastAPI(title="Replay viewer", lifespan=lifespan)
    app.state.store = store
    app.state.rooms = rooms

    @app.get("/robots.txt", include_in_schema=False)
    def robots() -> PlainTextResponse:
        return PlainTextResponse("User-agent: *\nAllow: /\n")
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
        seed = body.get("seed")
        if seed is not None and not isinstance(seed, int):
            raise HTTPException(400, "seed must be an integer")
        options = body.get("options")
        if options is not None and not isinstance(options, dict):
            raise HTTPException(400, "options must be an object")
        s = _play(play.new, str(body.get("game", "")), seats, seed, options)
        return {**play.status(s), **_render_info(s.plugin), "context": play.context(s),
                "token": s.token}

    @app.get("/api/play/{sid}")
    def play_get(sid: str) -> dict:
        s = _play(play.get, sid)
        return {**play.status(s), **_render_info(s.plugin), "context": play.context(s)}

    @app.get("/api/play/{sid}/view")
    def play_view(sid: str, seat: int,
                  x_play_token: str | None = Header(None)) -> dict:
        s = _play(play.get, sid)
        _play(play.check_token, s, x_play_token)
        return _play(play.view, s, seat)

    @app.post("/api/play/{sid}/act")
    def play_act(sid: str, body: dict = Body(...),
                 x_play_token: str | None = Header(None)) -> dict:
        s = _play(play.get, sid)
        _play(play.check_token, s, x_play_token)
        seat, index = body.get("seat"), body.get("action_index")
        if not isinstance(seat, int) or not isinstance(index, int):
            raise HTTPException(400, "seat and action_index must be integers")
        _play(play.act, s, seat, index)
        return play.status(s)

    # ------------------------------------------------------------- rooms
    def _client_ip(request: Request) -> str | None:
        fwd = request.headers.get("x-forwarded-for", "").split(",")[0].strip()
        if fwd:
            return fwd
        return request.client.host if request.client else None

    def _room_state(room, seat_token: str | None, host_token: str | None) -> dict:
        return rooms.public(room, you=rooms.seat_of(room, seat_token),
                            host=rooms.is_host(room, host_token))

    def _int(v: Any) -> bool:
        return isinstance(v, int) and not isinstance(v, bool)

    @app.post("/api/rooms")
    def room_create(request: Request, body: dict = Body(...)) -> dict:
        options, seed = body.get("options"), body.get("seed")
        if options is not None and not isinstance(options, dict):
            raise HTTPException(400, "options must be an object")
        if seed is not None and not _int(seed):
            raise HTTPException(400, "seed must be an integer")
        room, host_token, seat_token = _play(rooms.create, str(body.get("game", "")), body.get("name"),
                                             options, seed, _client_ip(request))
        return {"room": rooms.public(room, you=0, host=True), "host_token": host_token,
                "seat": 0, "seat_token": seat_token}

    @app.get("/api/rooms/{rid}")
    def room_get(rid: str, x_seat_token: str | None = Header(None),
                 x_host_token: str | None = Header(None)) -> dict:
        room = _play(rooms.get, rid)
        return _room_state(room, x_seat_token, x_host_token)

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
        seat = _play(rooms.require_seat, room, x_seat_token) if x_seat_token else None
        rooms.touch(room)
        return _play(rooms.view, room, seat)

    @app.post("/api/rooms/{rid}/act")
    def room_act(rid: str, body: dict = Body(...),
                 x_seat_token: str | None = Header(None)) -> dict:
        room = _play(rooms.get, rid)
        seat = _play(rooms.require_seat, room, x_seat_token)
        index = body.get("action_index")
        if not _int(index):
            raise HTTPException(400, "action_index must be an integer")
        _play(rooms.act, room, seat, index)
        return rooms.public(room, you=seat)

    @app.websocket("/ws/rooms/{rid}")
    async def room_socket(websocket: WebSocket, rid: str, token: str = "") -> None:
        await websocket.accept()   # accept first so a browser sees the close code
        try:
            room = rooms.get(rid)
        except PlayError:
            await websocket.close(code=4404)
            return
        seat = None
        if token:
            seat = rooms.seat_of(room, token)
            if seat is None:
                await websocket.close(code=4403)
                return
        queue: asyncio.Queue = asyncio.Queue()
        cid = rooms.connect(room, seat, asyncio.get_running_loop(), queue)

        async def send() -> None:
            while True:
                item = await queue.get()
                if isinstance(item, tuple):   # ("close", code)
                    await websocket.close(code=item[1])
                    return
                await websocket.send_json(item)

        async def receive() -> None:
            while True:
                text = await websocket.receive_text()
                try:
                    msg = json.loads(text)
                except ValueError:
                    continue
                if isinstance(msg, dict) and msg.get("type") == "ping":
                    rooms.touch(room)
                    queue.put_nowait({"type": "pong"})

        tasks = [asyncio.create_task(send()), asyncio.create_task(receive())]
        try:
            await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            rooms.disconnect(room, cid)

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

    @app.get("/api/logs/{rel:path}")
    def get_log(rel: str) -> dict:
        return store.detail(rel)

    @app.get("/", include_in_schema=False)
    def index() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html", headers={"Cache-Control": "no-cache"})

    app.mount("/static", RevalidatedStatic(directory=STATIC_DIR), name="static")
    return app
