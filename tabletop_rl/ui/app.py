"""Generic replay-viewer backend (FastAPI). Knows nothing about any game:
everything game-specific comes from a ``GamePlugin`` (see ``plugins.py``).

Endpoints
---------
``GET /``                    the landing page (old ``/#log=``, ``#play=``, ``#room=``
                             links are forwarded to ``/play`` by the page itself)
``GET /play``                the play app
``GET /watch``               the newest finished games; ``GET /watch/game`` the replay viewer
``GET /games/{name}``        a game's hub page (404 for unknown or unlisted games)
``GET /developers``          the developer guide; ``GET /llms.txt`` its plain-text map
``GET /sitemap.xml``         the public pages, for search engines
``GET /static/...``          frontend files (generic shell + game renderers)
``GET /api/games``           installed games (+ ``rules`` URL when the plugin has a rules page,
                             + ``about`` / ``hub`` when the plugin lists itself publicly)
``GET /api/games/{n}/reference``  the plugin's static reference data (``plugin.reference()``)
``GET /rules/{name}``        the plugin's rules page (``plugin.rules_page``, under ui/static)
``GET /api/logs``            the log list: every log under the logs directory
                             (recursive) plus the samples directory; with
                             ``public`` only the newest finished games
``GET /api/analysis/{path}`` the win chances and what each move cost (``analysis.py``);
                           a page that can work them out itself asks with ``?here=1``
``POST /api/analysis/{path}`` what a player's page worked out
``GET /api/python/...``    what such a page loads (``browser.py``)
``GET /api/logs/{path}``     one log: meta, views, final, annotations, review
                             (``review.py``; None unless a person played), context
                             (samples live under ``@samples/``)

Play mode (see ``play.py``)
``GET  /api/play/games``            games whose plugin can be played
``GET  /api/play/bots?game=``       agent checkpoints + scripted bots for a game
``POST /api/play/new``              ``{game, seats: [{kind, bot?, name?}], options?}``; the seats set
                                    the number of players (``player_counts`` in /api/play/games)
                                    (the reply's ``token`` is shown only here). Nobody picks
                                    the seed: it is server-random (``seed`` -> 400) and shown
                                    once the game is over
``GET  /api/play/{id}``             status + static render context (public)
``GET  /api/play/{id}/view?seat=s`` seat ``s``'s view (hidden information removed);
                                    ``&since=n`` adds ``steps``, its views from step n on;
                                    header ``X-Play-Token`` required
``POST /api/play/{id}/act``         ``{seat, action_index, then?, step?}``; ``X-Play-Token`` required. ``step``
                                    (``status.step``): refuse (409) if the game isn't there
``POST /api/play/{id}/undo``        ``{seat, step?}``: take back the last move; token required

Watching (see ``live.py``)
``GET  /api/live``                  the games being played now
``GET  /api/live/{id}?since=v``     one of them as a spectator sees it (public information only);
                                    only its ``version`` if that is still ``v``

Online rooms (see ``rooms.py``; seat token in ``X-Seat-Token``, host token in
``X-Host-Token``; tokens appear only in the create / join replies)
``POST /api/rooms``                 ``{game, name, options?, seats?: [{kind: "you"|"bot"|"open", bot?}]}``
                                    -> ``{room, host_token, seat, seat_token}`` (the creator hosts, and sits
                                    in seat 0 with the rest open unless ``seats`` says otherwise; the seed is always server-random, shown once the game is over)
``GET  /api/rooms/{id}``            public room state (+ ``you`` / ``host`` for valid tokens)
``POST /api/rooms/{id}/join``       ``{seat, name}`` -> ``{room, seat, seat_token}``; 409 if taken
``POST /api/rooms/{id}/seats/{s}``  host: ``{kind: "open"|"bot", bot?}``
``POST /api/rooms/{id}/options``    host, lobby: ``{options?}``; ``options.n_players`` sets the number of seats
``POST /api/rooms/{id}/start``      host, lobby
``POST /api/rooms/{id}/replace/{s}`` host, playing: ``{bot}`` for a seat away >= 120 s
``GET  /api/rooms/{id}/view``       the token's seat view, or without a token the spectator view
``POST /api/rooms/{id}/act``        ``{action_index, then?, step?}``; seat token required
``POST /api/rooms/{id}/undo``       ``{step?}``: take back the last move; seat token required
``WS   /ws/rooms/{id}``             first message from the client: ``{"type": "auth", token}``
                                    (token null: a spectator) within ``AUTH_TIMEOUT`` s, else
                                    closed 4401; a wrong token closes 4403, too many sockets 4429.
                                    Then pushes ``{"type": "state", version, state, seats:
                                    [presence]}``; ``{"type": "ping"}`` gets ``{"type": "pong"}``

Accounts (see ``accounts.py``; only when the server has them)
``GET  /auth/google?next=/me``      to Google; ``/auth/google/callback`` back from it
``GET  /api/me``                    ``{available, user: {name} | null}``
``GET  /api/me/games``              the account's games, a page at a time, and totals
``GET  /api/me/profile``            how it is doing, game by game (``profile.py``)
``GET  /api/players/{id}``          the same for anyone to see, of listed games only; ``/games`` lists them
``GET  /api/players?log={path}``    the seats of a listed game that have such a profile
``POST /api/me/name|add|signout|delete``  same-origin only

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
import html
import json
import logging
import os
import re
import secrets
import threading
import time
import urllib.parse
from collections import OrderedDict
from contextlib import asynccontextmanager, suppress
from pathlib import Path
from typing import Any

from fastapi import Body, FastAPI, Header, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.requests import HTTPConnection

from .accounts import (PUBLIC_ID, SESSION_COOKIE, SESSION_SECONDS, SIGNIN_COOKIE, SIGNIN_SECONDS, Accounts,
                       SignInFailed, User)
from . import browser
from .analysis import Analyses
from .live import LiveGames
from .play import PlayError, PlayManager
from .plugins import GamePlugin, Registry, discover
from .profile import facts_of, summary
from .review import add_worth, review_of
from .rooms import (CLEANUP_EVERY, CLOSE_AUTH, CLOSE_CHANGED, CLOSE_RETRY, PRESENCE_EVERY, Outbox, RoomManager,
                    clean_name, close_code)
from .saved import PATH as SAVED_PATH
from .saved import SavedGames, Unavailable

STATIC_DIR = Path(__file__).parent / "static"
# The home page shows these games on its first screen, in this order; one that isn't on the site yet is left out.
HIGHLIGHTS: list[str] = json.loads((STATIC_DIR / "games" / "home_games.json").read_text(encoding="utf-8"))
log = logging.getLogger(__name__)
MAX_BODY = 64 * 1024           # bytes per request body
MAX_ANALYSIS = 512 * 1024      # of a finished game's analysis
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
        most = MAX_ANALYSIS if scope["path"].startswith("/api/analysis/") else self.limit
        length = dict(scope.get("headers") or []).get(b"content-length")
        if length is not None and (not length.strip().isdigit() or int(length) > most):
            return await PlainTextResponse("request body too large", 413)(scope, receive, send)
        seen = 0
        started = False

        async def limited():
            nonlocal seen
            msg = await receive()
            if msg["type"] == "http.request":
                seen += len(msg.get("body", b""))
                if seen > most:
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
PYTHON_TYPES = {".wasm": "application/wasm", ".mjs": "text/javascript", ".json": "application/json"}   # a page needs the right ones
SAMPLES_PREFIX = "@samples/"   # URL prefix of the samples directory's logs
UNKNOWN_FOR = 600.0            # seconds to remember that the database lacks a path
MAX_UNKNOWN = 5000
FACTS_SECONDS, FACTS_BATCH = 4.0, 10       # per visit to a profile; games fetched at a time
ACCOUNTS_DOWN = "accounts can't be reached right now; try again in a minute"
LATEST = 12                    # newest finished games marked ``latest``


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
        self._disk = threading.Lock()
        self._unknown: OrderedDict[str, float] = OrderedDict()   # paths the database doesn't have
        self._newest: list[str] = []      # the database's newest games, asked for now and then
        self._ask_again = 0.0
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
            with self._disk:       # a copy that appeared meanwhile is newer (``rewrite``)
                if self._inside(self.root, rel) is None:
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

    def latest(self) -> list[str]:
        """Paths of the newest games people finished here, newest first (a
        path starts with the time the game ended)."""
        now = time.monotonic()
        if self.saved is not None and now >= self._ask_again:
            # games finished since are on the disk, so asking rarely is enough
            with suppress(Unavailable):
                self._newest = self.saved.latest(LATEST)
                self._ask_again = now + UNKNOWN_FOR
        with suppress(Unavailable):
            self._restore(self._newest)
        here = [f"play/{p.name}" for p in (self.root / "play").glob("*.json")]
        out: list[str] = []
        for rel in sorted((r for r in here if SAVED_PATH.fullmatch(r)), reverse=True):
            entry = self._listed(self.root / rel, rel)
            if entry is not None and entry.get("public") and "error" not in entry:
                out.append(rel)
                if len(out) == LATEST:
                    break
        return out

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

    def listing(self, public: bool = False) -> list[dict]:
        """With ``public`` the newest games people finished, newest first;
        otherwise the samples, then the whole logs directory. Those newest
        games are marked ``latest``: true either way."""
        latest = self.latest()
        found = [(self.root / rel, rel) for rel in latest]
        if not public:
            found = []
            if self.samples is not None and self.samples.is_dir():
                found += [(p, SAMPLES_PREFIX + p.relative_to(self.samples).as_posix())
                          for p in sorted(self.samples.rglob("*.json"))]
            if self.root.is_dir():
                found += [(p, p.relative_to(self.root).as_posix())
                          for p in sorted(self.root.rglob("*.json"))
                          if not p.relative_to(self.root).as_posix().startswith("@samples")]
        out = []
        for path, rel in found:
            entry = self._listed(path, rel)
            if entry is not None:
                out.append({**entry, "latest": True} if rel in latest else entry)
        return out

    def entries(self, rels: list[str]) -> dict[str, dict]:
        """List entries of those of ``rels`` that exist, by path."""
        self._restore(rels)
        out = {}
        for rel in rels:
            p = self._inside(self.root, rel)
            entry = self._listed(p, rel) if p is not None else None
            if entry is not None:
                out[rel] = entry
        return out

    def rewrite(self, logs: dict[str, str]) -> None:
        """Replace the disk's copies of changed games."""
        for rel, text in logs.items():
            with self._disk:
                self._write(self.root / rel, text)
            self._meta.pop(rel, None)
            for key in [k for k in list(self._detail) if k[0] == rel]:
                self._detail.pop(key, None)

    def rename(self, raw: dict, names: list[str]) -> None:
        plugin = self.registry.for_raw(raw)
        if plugin is not None:
            plugin.rename(raw, names)

    def _listed(self, path: Path, rel: str) -> dict | None:
        mtime = path.stat().st_mtime
        hit = self._meta.get(rel)
        if hit is None or hit[0] != mtime:
            hit = (mtime, self._entry(path, rel))
            self._meta[rel] = hit
        return hit[1]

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
            if raw.get("public") is True:
                entry["public"] = True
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
            add_worth(rows, raw.get("analysis"))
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
                "wins": (raw.get("analysis") or {}).get("wins"),
                "context": ctx,
            }
        except Exception as e:  # noqa: BLE001
            raise HTTPException(422, f"{plugin.name} could not replay {rel}: "
                                     f"{type(e).__name__}: {e}") from None
        self._detail[key] = data
        while len(self._detail) > self._cache_size:
            self._detail.popitem(last=False)
        return data

    def facts(self, rels: dict[str, int], analyses: Analyses, seconds: float) -> dict[str, dict]:
        """``profile.facts_of`` the games ``{path: seat}``, by path: as many as
        fit in ``seconds``, at least one. A game that can't be read is left out."""
        out, end, todo = {}, time.monotonic() + seconds, list(rels)
        for i, rel in enumerate(todo):
            if i and time.monotonic() >= end:
                break
            if i % FACTS_BATCH == 0:
                self._restore(todo[i:i + FACTS_BATCH])
            path = self._inside(self.root, rel)
            if path is None:
                continue
            try:
                plugin, raw = self._read(path)
                if plugin is not None:
                    out[rel] = facts_of(plugin, raw, plugin.load_log(path), rels[rel], analyses.peek(rel, raw))
            except Exception:  # noqa: BLE001 - the rest of the profile still works
                log.exception("no profile numbers for %s", rel)
        return out

    def raw(self, rel: str) -> tuple[GamePlugin, dict]:
        path = self.resolve(rel)
        try:
            plugin, raw = self._read(path)
        except (OSError, ValueError) as e:
            raise HTTPException(422, f"cannot read {rel}: {e}") from None
        if plugin is None:
            raise HTTPException(422, f"no game plugin recognises {rel}")
        return plugin, raw

    def analysed(self, rel: str, analyses: Analyses, here: bool = False) -> dict:
        """What the moves of a game were worth, as far as that is known by now:
        the parts of ``detail`` it changes, and how far along it is (``here``, ``job``: ``Analyses.get``)."""
        plugin, raw = self.raw(rel)
        got = analyses.get(rel, plugin.name, raw, here)
        out = {"state": got["state"], "progress": got["progress"], **({"job": got["job"]} if "job" in got else {})}
        if got["block"]:
            data = self.detail(rel)
            rows = {int(k): [{**r, "moves": [dict(m) for m in r.get("moves") or []]} for r in v]
                    for k, v in data["annotations"].items()}
            add_worth(rows, got["block"])
            out |= {"wins": got["block"].get("wins"), "annotations": {str(k): v for k, v in rows.items()},
                    "review": review_of(raw, rows, data["meta"].get("players") or [])}
        return out


def create_app(logs_dir: str | Path = "logs", plugins: list[GamePlugin] | None = None,
               runs_dir: str | Path = "runs", public: bool = False,
               samples_dir: str | Path | None = None, saved: SavedGames | None = None,
               accounts: Accounts | None = None) -> FastAPI:
    """``public``: the server faces the internet, so the log list shows only
    the newest finished games. ``saved``: also keep
    finished games there; the app closes it when it stops. ``accounts``:
    offer signing in."""
    registry = Registry(discover() if plugins is None else plugins)
    store = LogStore(Path(logs_dir), registry,
                     samples=Path(samples_dir) if samples_dir is not None else None, saved=saved)
    play = PlayManager(registry, Path(logs_dir), Path(runs_dir), saved)
    rooms = RoomManager(play)
    live = LiveGames(play, rooms)
    if saved is not None:
        def let_go(key: str) -> None:
            play.let_go(key)
            rooms.let_go(key)
        saved.on_lost = let_go
    analyses = Analyses(Path(logs_dir), play, saved)
    if os.environ.get("LIVE_ANALYSIS", "1") != "0":
        play.analyses = analyses        # go over games while they are played

    async def _sweep() -> None:
        ticks = max(1, round(CLEANUP_EVERY / PRESENCE_EVERY))
        n = 0
        while True:
            await asyncio.sleep(PRESENCE_EVERY)
            # both wait on room locks, which bot turns hold: never on the event loop
            await asyncio.to_thread(rooms.refresh_presence)
            n += 1
            if n % 2 == 0:
                await asyncio.to_thread(rooms.leave_taken)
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
            analyses.close()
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
    app.state.accounts = accounts

    @app.get("/api/whoami", include_in_schema=False)
    def whoami(request: Request) -> dict:
        """The address the per-address limits count you under (your own
        address only), and which header it came from: a deploy check."""
        ip, source = client_address(request)
        hops = [h for h in request.headers.get("x-forwarded-for", "").split(",") if h.strip()]
        return {"ip": ip, "source": source, "forwarded_hops": len(hops)}

    @app.get("/api/thinking", include_in_schema=False)
    def thinking() -> dict:
        """How the bots' thinking ahead goes on this server: moves, time, fallbacks."""
        return play.thinking()

    @app.get("/api/storage", include_in_schema=False)
    def storage() -> dict:
        """Where games are kept, and whether that works: a deploy check."""
        if saved is None:
            return {"kept_in": "files"}
        return {"kept_in": "database", "working": saved.ready, "waiting": saved.waiting}

    # ------------------------------------------------------------- accounts
    def _user(request: Request) -> User | None:
        return accounts.user(request.cookies.get(SESSION_COOKIE)) if accounts is not None else None

    def _player(request: Request) -> int | None:
        """The account a new game or seat belongs to; a guest's if that can't be known."""
        try:
            user = _user(request)
        except Unavailable:
            return None
        return user.id if user else None

    def _me(request: Request, change: bool = True) -> User:
        """The signed-in user, for their own page's requests. ``change``: refuse
        one that another site may have sent."""
        if accounts is None:
            raise HTTPException(404, "this server has no accounts")
        if change and request.headers.get("origin") != accounts.site:
            raise HTTPException(403, "this request must come from the site itself")
        try:
            user = _user(request)
        except Unavailable:
            raise HTTPException(503, ACCOUNTS_DOWN) from None
        if user is None:
            raise HTTPException(401, "you're signed out")
        return user

    def _private(data: Any) -> JSONResponse:
        return JSONResponse(data, headers={"Cache-Control": "no-store"})

    def _db(fn, *args):
        try:
            return fn(*args)
        except Unavailable:
            raise HTTPException(503, ACCOUNTS_DOWN) from None

    @app.get("/auth/google", include_in_schema=False)
    def sign_in(next: str = "/me") -> RedirectResponse:
        if accounts is None:
            raise HTTPException(404, "this server has no accounts")
        url, cookie = accounts.begin(next)
        resp = RedirectResponse(url, 303, headers={"Cache-Control": "no-store"})
        resp.set_cookie(SIGNIN_COOKIE, cookie, max_age=SIGNIN_SECONDS, secure=True, httponly=True, samesite="lax")
        return resp

    @app.get("/auth/google/callback", include_in_schema=False)
    def signed_in(request: Request, code: str | None = None, state: str | None = None,
                  error: str | None = None) -> RedirectResponse:
        if accounts is None:
            raise HTTPException(404, "this server has no accounts")
        cookie = request.cookies.get(SIGNIN_COOKIE)
        token, target, problem = None, accounts.next_of(cookie), "cancelled"
        if error is None:
            try:
                if not accounts.allow(client_ip(request)):
                    raise SignInFailed("too many attempts")
                token, target = accounts.finish(code, state, cookie)
                problem = None
            except SignInFailed as e:
                log.warning("sign-in failed: %s", e)
                problem = "failed"
            except Unavailable:
                problem = "down"
        if problem:
            target = "/me?" + urllib.parse.urlencode({"signin": problem, **({"next": target} if target != "/me" else {})})
        resp = RedirectResponse(target, 303, headers={"Cache-Control": "no-store"})
        resp.delete_cookie(SIGNIN_COOKIE, secure=True, httponly=True, samesite="lax")
        if token is not None:
            resp.set_cookie(SESSION_COOKIE, token, max_age=SESSION_SECONDS, secure=True, httponly=True, samesite="lax")
        return resp

    @app.get("/api/me", include_in_schema=False)
    def me(request: Request) -> JSONResponse:
        try:
            user = _user(request)
        except Unavailable:
            return _private({"available": True, "user": None, "down": True})
        if user is None:
            return _private({"available": accounts is not None, "user": None})
        first = accounts.suggested(user)
        return _private({"available": True, "user": {"name": user.name, **({"suggested": first} if first else {})}})

    def _games(user: User, before: str | None, public: bool) -> JSONResponse:
        data = _db(accounts.games, user, before, public)
        # a game just finished may still be on its way to the database
        entries = _db(store.entries, [g["path"] for g in data["games"]])
        data["last"] = data["games"][-1]["path"] if data["games"] else None
        data["games"] = [{**entries[g["path"]], "seat": g["seat"]} for g in data["games"] if g["path"] in entries]
        if public:
            del data["numbers"]         # they count games that aren't listed
        return _private(data)

    adding_up = threading.Lock()

    def _profile(user: User, public: bool) -> JSONResponse:
        """An account's numbers (``profile.py``). ``pending``: games not in them
        yet; asking again works out more of those, for one visitor at a time."""
        data = _db(accounts.counted, user, public)
        rows = data["games"]
        todo = [r for r in rows if r["facts"] is None] + [r for r in rows if r["stale"]]
        if todo and adding_up.acquire(timeout=0 if public else 2 * FACTS_SECONDS):
            try:
                new = _db(store.facts, {r["path"]: r["seat"] for r in todo}, analyses, FACTS_SECONDS)
                _db(accounts.keep_facts, user, new)
            finally:
                adding_up.release()
            for r in todo:
                r["facts"] = new.get(r["path"], r["facts"])
        known = [r for r in rows if r["facts"] is not None]
        titles = {p.name: p.title for p in registry.plugins}
        return _private({"name": user.name, "since": data["since"], "link": f"/players/{data['id']}",
                         "pending": len(rows) - len(known), "games": summary(known, titles)})

    @app.get("/api/me/games", include_in_schema=False)
    def my_games(request: Request, before: str | None = None) -> JSONResponse:
        return _games(_me(request, change=False), before, public=False)

    @app.get("/api/me/profile", include_in_schema=False)
    def my_profile(request: Request) -> JSONResponse:
        return _profile(_me(request, change=False), public=False)

    def _someone(pid: str) -> User:
        user = _db(accounts.player, pid) if accounts is not None else None
        if user is None:
            raise HTTPException(404, "no such player")
        return user

    @app.get("/api/players", include_in_schema=False)
    def players_of(log: str) -> JSONResponse:
        return _private({"players": _db(accounts.players_of, log) if accounts is not None else []})

    @app.get("/api/players/{pid}", include_in_schema=False)
    def player_profile(pid: str) -> JSONResponse:
        return _profile(_someone(pid), public=True)

    @app.get("/api/players/{pid}/games", include_in_schema=False)
    def player_games(pid: str, before: str | None = None) -> JSONResponse:
        return _games(_someone(pid), before, public=True)

    @app.post("/api/me/name", include_in_schema=False)
    def my_name(request: Request, body: dict = Body(...)) -> JSONResponse:
        user = _me(request)
        name = _play(clean_name, body.get("name"))
        _db(accounts.set_name, user, name)
        return _private({"name": name})

    @app.post("/api/me/signout", include_in_schema=False)
    def sign_out(request: Request) -> JSONResponse:
        _me(request)
        _db(accounts.sign_out, request.cookies[SESSION_COOKIE])
        resp = _private({})
        resp.delete_cookie(SESSION_COOKIE, secure=True, httponly=True, samesite="lax")
        return resp

    @app.post("/api/me/delete", include_in_schema=False)
    def my_delete(request: Request, body: dict = Body(...)) -> JSONResponse:
        user = _me(request)
        if body.get("confirm") is not True:
            raise HTTPException(400, "confirm is required")
        play.gone(user.id)
        rooms.gone(user.id)
        try:
            changed = accounts.delete(user, store.rename)
        except Unavailable:
            play.gone(user.id, really=False)
            raise HTTPException(503, ACCOUNTS_DOWN) from None
        store.rewrite(changed)
        resp = _private({})
        resp.delete_cookie(SESSION_COOKIE, secure=True, httponly=True, samesite="lax")
        return resp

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
    def play_bots(game: str, players: int | None = None) -> list[dict]:
        return _play(play.bots, game, players)

    @app.get("/api/play/ahead", include_in_schema=False)
    def play_ahead(game: str, bot: str, players: int | None = None) -> dict:
        got = _play(play.ahead, game, bot, players)
        return {**got, "table": _render_info(registry.by_name[game])}

    @app.post("/api/play/new")
    def play_new(request: Request, body: dict = Body(...)) -> dict:
        seats = body.get("seats")
        if not isinstance(seats, list) or not all(isinstance(x, dict) for x in seats):
            raise HTTPException(400, "seats must be a list of objects")
        if "seed" in body:
            raise HTTPException(400, "seed is not accepted: every game gets a random seed")
        options = body.get("options")
        if options is not None and not isinstance(options, dict):
            raise HTTPException(400, "options must be an object")
        s = _play(play.new, str(body.get("game", "")), seats, None, options,
                  user=_player(request), browser=body.get("browser") is True)
        return {**_status(s), **_render_info(s.plugin), "context": play.context(s),
                "brains": play.brains(s), "python": play.python(s), "token": s.token}

    def _status(s, private: bool = True) -> dict:
        st = play.status(s, private)
        if not st["done"]:
            st.pop("seed")   # the seed determines every hand: shown once the game is over
        return st

    @app.get("/api/play/{sid}")
    def play_get(sid: str, x_play_token: str | None = Header(None)) -> dict:
        s = _play(play.get, sid)
        return {**_status(s, play.has_token(s, x_play_token)), **_render_info(s.plugin), "context": play.context(s),
                "brains": play.brains(s), "python": play.python(s)}

    @app.get("/api/play/{sid}/view")
    def play_view(sid: str, seat: int, since: int | None = None,
                  x_play_token: str | None = Header(None)) -> dict:
        s = _play(play.get, sid)
        _play(play.check_token, s, x_play_token)
        out = _play(play.view, s, seat, since)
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
        _play(play.act, s, seat, index, _then(body), _step(body), browser=body.get("browser") is True,
              reviews=body.get("reviews") is True)
        return _status(s)

    @app.post("/api/play/{sid}/bot", include_in_schema=False)
    def play_bot(sid: str, body: dict = Body(...),
                 x_play_token: str | None = Header(None)) -> dict:
        s = _play(play.get, sid)
        _play(play.check_token, s, x_play_token)
        moves = body.get("moves")
        if not _int(body.get("step")) or not (moves is None or isinstance(moves, list) and all(isinstance(m, dict) for m in moves)):
            raise HTTPException(400, "step must be an integer and moves a list of objects or null")
        _play(play.bot_move, s, body["step"], moves)
        return _status(s)

    @app.get("/api/brains/{rel:path}", include_in_schema=False)
    def brain(rel: str, v: str = "") -> Response:
        return _versioned(*_play(play.agents.network, rel), v)

    def _keep(version: str, asked: str) -> str:
        return "public, max-age=31536000, immutable" if asked == version else "no-cache"

    def _versioned(data: bytes, version: str, asked: str) -> Response:
        return Response(data, media_type="application/octet-stream", headers={"Cache-Control": _keep(version, asked)})

    @app.post("/api/play/{sid}/undo")
    def play_undo(sid: str, body: dict = Body(...),
                  x_play_token: str | None = Header(None)) -> dict:
        s = _play(play.get, sid)
        _play(play.check_token, s, x_play_token)
        if not _int(body.get("seat")):
            raise HTTPException(400, "seat must be an integer")
        _play(play.undo, s, body["seat"], _step(body))
        return _status(s)

    # ------------------------------------------------------------- watching
    @app.get("/api/live")
    def live_games() -> JSONResponse:
        return _private(live.listing())

    @app.get("/api/live/{sid}")
    def live_table(sid: str, since: str | None = None) -> Response:
        return Response(_play(live.table, sid, since), media_type="application/json",
                        headers={"Cache-Control": "no-store"})

    # ------------------------------------------------------------- rooms
    def _int(v: Any) -> bool:
        return isinstance(v, int) and not isinstance(v, bool)

    def _then(body: dict) -> list[int]:
        """The answers sent in advance (play.py)."""
        then = body.get("then") or []
        if not isinstance(then, list) or len(then) > 32 or not all(_int(a) for a in then):
            raise HTTPException(400, "then must be a list of up to 32 integers")
        return then

    def _step(body: dict) -> int | None:
        step = body.get("step")
        if step is not None and not _int(step):
            raise HTTPException(400, "step must be an integer")
        return step

    @app.post("/api/rooms")
    def room_create(request: Request, body: dict = Body(...)) -> dict:
        options = body.get("options")
        if options is not None and not isinstance(options, dict):
            raise HTTPException(400, "options must be an object")
        if body.get("seed") is not None:
            raise HTTPException(400, "a room's seed is always random")
        room, seat, host_token, seat_token = _play(rooms.create, str(body.get("game", "")), body.get("name"),
                                                   options, client_ip(request), _player(request), body.get("seats"))
        return {"room": rooms.public(room, you=seat, host=True), "host_token": host_token,
                "seat": seat, "seat_token": seat_token}

    @app.get("/api/rooms/{rid}")
    def room_get(rid: str, x_seat_token: str | None = Header(None),
                 x_host_token: str | None = Header(None)) -> dict:
        room = _play(rooms.get, rid)
        return rooms.state(room, x_seat_token, x_host_token)

    @app.post("/api/rooms/{rid}/join")
    def room_join(rid: str, request: Request, body: dict = Body(...)) -> dict:
        room = _play(rooms.get, rid)
        seat = body.get("seat")
        if not _int(seat):
            raise HTTPException(400, "seat must be an integer")
        token = _play(rooms.join, room, seat, body.get("name"), _player(request))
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
    def room_view(rid: str, since: int | None = None, x_seat_token: str | None = Header(None)) -> dict:
        room = _play(rooms.get, rid)
        return _play(rooms.view, room, x_seat_token, since)

    @app.post("/api/rooms/{rid}/act")
    def room_act(rid: str, body: dict = Body(...),
                 x_seat_token: str | None = Header(None)) -> dict:
        room = _play(rooms.get, rid)
        index = body.get("action_index")
        if not _int(index):
            raise HTTPException(400, "action_index must be an integer")
        seat = _play(rooms.act, room, x_seat_token, index, _then(body), _step(body), body.get("reviews") is True)
        return rooms.public(room, you=seat)

    @app.post("/api/rooms/{rid}/undo")
    def room_undo(rid: str, body: dict = Body(default={}), x_seat_token: str | None = Header(None)) -> dict:
        room = _play(rooms.get, rid)
        seat = _play(rooms.undo, room, x_seat_token, _step(body))
        return rooms.public(room, you=seat)

    @app.websocket("/ws/rooms/{rid}")
    async def room_socket(websocket: WebSocket, rid: str) -> None:
        await websocket.accept()   # accept first so a browser sees the close code
        try:
            room = await asyncio.to_thread(rooms.get, rid)   # may run cleanup, which takes room locks
        except PlayError as e:
            await websocket.close(code={404: 4404, 410: CLOSE_CHANGED}.get(e.status, CLOSE_RETRY))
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

    def _about(plugin: GamePlugin) -> dict:
        """The plugin's ``about``, with ``players`` in words from the counts the game can
        be played with, if there are several; ``highlight``, its place among the home page's
        games; and ``insight``, the figure scripts/game_insights.py made for it."""
        about = dict(plugin.about)
        if plugin.name in HIGHLIGHTS:
            about["highlight"] = HIGHLIGHTS.index(plugin.name)
        if (STATIC_DIR / "games" / f"{plugin.name}_insight.json").is_file():
            about["insight"] = f"/static/games/{plugin.name}_insight.json"
        counts = next((g["player_counts"] for g in play.playable() if g["name"] == plugin.name), [])
        if len(counts) < 2:
            return about
        run = counts[-1] - counts[0] == len(counts) - 1
        words = f"{counts[0]}–{counts[-1]}" if run else f"{', '.join(map(str, counts[:-1]))} or {counts[-1]}"
        return {**about, "players": f"{words} players"}

    @app.get("/api/games")
    def games() -> list[dict]:
        out = []
        for p in registry.plugins:
            g = {"name": p.name, "title": p.title}
            if _rules_file(p):
                g["rules"] = f"/rules/{p.name}"
            elif getattr(p, "rules_link", None):
                g["rules"] = p.rules_link
            if _listed(p):
                g["about"] = _about(p)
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
    def list_logs() -> list[dict]:
        return store.listing(public=public)

    @app.get("/api/analysis/{rel:path}")
    def get_analysis(rel: str, here: bool = False) -> dict:
        """What each move of a game was worth. The first request starts the
        work; ask again until ``state`` is no longer ``working``."""
        return store.analysed(rel, analyses, here)

    @app.post("/api/analysis/{rel:path}", include_in_schema=False)
    def offer_analysis(rel: str, request: Request, body: dict = Body(...)) -> dict:
        """The analysis that a page made, kept for everyone who opens the game. Only from
        someone who played in it: with ``token`` and the ``play`` or ``room`` it is for, or signed in."""
        plugin, raw = store.raw(rel)
        if not _took_part(request, rel, body):
            raise HTTPException(403, "only a player of this game can add its analysis")
        try:
            return {"kept": analyses.offer(rel, plugin.name, raw, body.get("block"))}
        except (ValueError, TypeError, AttributeError) as e:
            raise HTTPException(400, f"not an analysis of this game: {e}") from None

    def _took_part(request: Request, rel: str, body: dict) -> bool:
        token = str(body.get("token") or "")
        s = play.sessions.get(str(body.get("play") or ""))
        if s is not None and s.log_path == rel and play.has_token(s, token):
            return True
        if rooms.played(str(body.get("room") or ""), token, rel):
            return True
        try:
            user = _user(request)
            return user is not None and accounts.played(user, rel)
        except Unavailable:
            return False

    @app.get("/api/python/code.zip", include_in_schema=False)
    def python_code(v: str = "") -> Response:
        return _versioned(*browser.code(), v)

    @app.get("/api/python/files/{v}/{name}", include_in_schema=False)
    def python_file(request: Request, v: str, name: str) -> Response:
        """Python itself for the page. The version is in the path because these files load each other
        by name. Compressed here, so that it doesn't depend on what stands in front of the site."""
        names, version = browser.files()
        if name not in names:
            raise HTTPException(404, "no such file")
        headers = {"Cache-Control": _keep(version, v), "Vary": "Accept-Encoding"}
        kind = PYTHON_TYPES.get(Path(name).suffix, "application/octet-stream")
        gz = "gzip" in request.headers.get("accept-encoding", "") and browser.packed(name)
        if gz:
            return FileResponse(gz, media_type=kind, headers={**headers, "Content-Encoding": "gzip"})
        return FileResponse(browser.FILES / name, media_type=kind, headers=headers)

    @app.get("/api/python/network/{rel:path}", include_in_schema=False)
    def python_network(rel: str, v: str = "") -> Response:
        return _versioned(*browser.network(_play(play.agents.resolve, rel)), v)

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

    @app.get("/watch/game", include_in_schema=False)
    def replay_page() -> FileResponse:
        return _page("replay.html")

    @app.get("/me", include_in_schema=False)
    def me_page() -> FileResponse:
        return _page("site/me.html")

    @app.get("/players/{pid}", include_in_schema=False)
    def player_page(pid: str) -> FileResponse:
        if not PUBLIC_ID.fullmatch(pid):
            raise HTTPException(404, "no such player")
        return _page("site/player.html")

    @app.get("/privacy", include_in_schema=False)
    def privacy_page() -> FileResponse:
        return _page("site/privacy.html")

    # A blog post is a page in static/site/blog/, served at /blog/<file name>;
    # index.html there lists them by hand (tests check that it lists them all).
    posts = {f.stem: f for f in sorted((STATIC_DIR / "site" / "blog").glob("*.html")) if f.stem != "index"}

    @app.get("/blog", include_in_schema=False)
    def blog() -> FileResponse:
        return _page("site/blog/index.html")

    @app.get("/blog/{slug}", include_in_schema=False)
    def blog_post(slug: str) -> FileResponse:
        if slug not in posts:
            raise HTTPException(404, f"no blog post {slug!r}")
        return _page(f"site/blog/{slug}.html")

    @app.get("/how-it-learns", include_in_schema=False)
    def how_it_learns() -> RedirectResponse:        # the page the blog replaced
        return RedirectResponse("/blog/introducing-tabletop-rl", status_code=301)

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
        titles = {s: html.unescape(re.search(r"<h1[^>]*>(.*?)</h1>", f.read_text(encoding="utf-8"), re.S)[1]) for s, f in posts.items()}
        blog_list = "\n".join(f"- [{t}]({base}/blog/{s})" for s, t in titles.items())
        return PlainTextResponse(text.replace("{base}", base).replace("{games}", games).replace("{posts}", blog_list),
                                 media_type="text/markdown; charset=utf-8")

    @app.get("/sitemap.xml", include_in_schema=False)
    def sitemap(request: Request) -> PlainTextResponse:
        base = _origin(request)
        paths = ["/", "/games", "/watch", "/blog", *(f"/blog/{s}" for s in posts), "/developers", "/privacy"]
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
