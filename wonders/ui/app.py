"""Generic replay-viewer backend (FastAPI). Knows nothing about any game:
everything game-specific comes from a ``GamePlugin`` (see ``plugins.py``).

Endpoints
---------
``GET /``                    the viewer page
``GET /static/...``          frontend files (generic shell + game renderers)
``GET /api/logs``            every log under the logs directory (recursive)
``GET /api/logs/{path}``     one log: meta, views, final, annotations, context
"""

from __future__ import annotations

import json
from collections import OrderedDict
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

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


def create_app(logs_dir: str | Path = "logs", plugins: list[GamePlugin] | None = None) -> FastAPI:
    registry = Registry(discover() if plugins is None else plugins)
    store = LogStore(Path(logs_dir), registry)
    app = FastAPI(title="Replay viewer")
    app.state.store = store

    @app.get("/api/games")
    def games() -> list[dict]:
        return [{"name": p.name, "title": p.title} for p in registry.plugins]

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
