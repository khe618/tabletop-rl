"""Generic replay-viewer backend (FastAPI). Knows nothing about any game:
everything game-specific comes from a ``GamePlugin`` (see ``plugins.py``).

Endpoints
---------
``GET /``                    the viewer page
``GET /static/...``          frontend files (generic shell + game renderers)
``GET /api/games``           installed games (+ ``rules`` URL when the plugin has a rules page)
``GET /api/games/{n}/reference``  the plugin's static reference data (``plugin.reference()``)
``GET /rules/{name}``        the plugin's rules page (``plugin.rules_page``, under ui/static)
``GET /api/logs``            every log under the logs directory (recursive)
``GET /api/logs/{path}``     one log: meta, views, final, annotations, context

Play mode (see ``play.py``)
``GET  /api/play/games``            games whose plugin can be played
``GET  /api/play/bots?game=``       agent checkpoints + scripted bots for a game
``POST /api/play/new``              ``{game, seats: [{kind, bot?, name?}], seed?, options?}``
``GET  /api/play/{id}``             status + static render context
``GET  /api/play/{id}/view?seat=s`` seat ``s``'s view (hidden information removed)
``POST /api/play/{id}/act``         ``{seat, action_index}``
"""

from __future__ import annotations

import json
from collections import OrderedDict
from pathlib import Path
from typing import Any

from fastapi import Body, FastAPI, HTTPException
from fastapi.responses import FileResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles

from .play import PlayError, PlayManager
from .plugins import GamePlugin, Registry, discover

STATIC_DIR = Path(__file__).parent / "static"


class LogStore:
    """Finds logs on disk and caches what the plugins make of them."""

    def __init__(self, root: Path, registry: Registry, cache_size: int = 16):
        self.root = Path(root).resolve()
        self.registry = registry
        self._meta: dict[str, tuple[float, dict | None]] = {}
        self._detail: OrderedDict[tuple[str, float], dict] = OrderedDict()
        self._cache_size = cache_size

    def resolve(self, rel: str) -> Path:
        p = (self.root / rel).resolve()
        if self.root not in p.parents or p.suffix != ".json" or not p.is_file():
            raise HTTPException(404, f"no log {rel!r}")
        return p

    def _read(self, path: Path) -> tuple[GamePlugin | None, Any]:
        raw = json.loads(path.read_text(encoding="utf-8"))
        return self.registry.for_raw(raw), raw

    def listing(self) -> list[dict]:
        out = []
        if not self.root.is_dir():
            return out
        for path in sorted(self.root.rglob("*.json")):
            rel = path.relative_to(self.root).as_posix()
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
        entry: dict[str, Any] = {"path": rel, "dir": str(Path(rel).parent.as_posix()),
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
               runs_dir: str | Path = "runs") -> FastAPI:
    registry = Registry(discover() if plugins is None else plugins)
    store = LogStore(Path(logs_dir), registry)
    play = PlayManager(registry, Path(logs_dir), Path(runs_dir))
    app = FastAPI(title="Replay viewer")
    app.state.store = store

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
        return {**play.status(s), **_render_info(s.plugin), "context": play.context(s)}

    @app.get("/api/play/{sid}")
    def play_get(sid: str) -> dict:
        s = _play(play.get, sid)
        return {**play.status(s), **_render_info(s.plugin), "context": play.context(s)}

    @app.get("/api/play/{sid}/view")
    def play_view(sid: str, seat: int) -> dict:
        s = _play(play.get, sid)
        return _play(play.view, s, seat)

    @app.post("/api/play/{sid}/act")
    def play_act(sid: str, body: dict = Body(...)) -> dict:
        s = _play(play.get, sid)
        seat, index = body.get("seat"), body.get("action_index")
        if not isinstance(seat, int) or not isinstance(index, int):
            raise HTTPException(400, "seat and action_index must be integers")
        _play(play.act, s, seat, index)
        return play.status(s)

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
    def list_logs() -> list[dict]:
        return store.listing()

    @app.get("/api/logs/{rel:path}")
    def get_log(rel: str) -> dict:
        return store.detail(rel)

    @app.get("/", include_in_schema=False)
    def index() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html")

    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
    return app
