"""Play mode for the generic viewer: hot-seat games, each seat human or bot.

Game-agnostic. A game is played through its ``GameEnv`` (``tabletop_rl.rl.env``:
``make_env(name)``) and shown through its viewer plugin, which must offer the
play hooks (see ``plugins.py``): ``play_snapshot``, ``play_context``,
``play_view`` and ``play_events`` (and ``play_past_view``, if it has it).

Seeds. A deal is a pure function of its seed, so nobody chooses one: every
game gets a large random seed (``random_seed``), kept server-side until the
game is over (the saved log records it).

Sessions live in memory, and with a database a copy of each unfinished one is
kept there after every move (``dump``), so that a game goes on after the server
restarts: ``get`` brings it back by playing its moves again (``restore``). If an
update changed the game so that they no longer lead to the same choices, it says so
instead of showing another table. Each has a secret ``token`` (returned once when the
game is created); seat views and moves require it, so a game id alone does
not reveal anyone's hand. Bots act server-side as soon as they are
pending: trained agents (``agent:<run>/<file>.npz`` under the runs directory,
``tabletop_rl.rl.agents.PolicyAgent``, greedy) or the game's scripted bots
(``env.scripted(name)``). Agents think ahead where the game offers it
(``LOOKAHEAD_FACTORY`` in its package: ``factory(params, samples, seconds)`` with
``think`` and ``stats``) and its native module is installed; ``LOOKAHEAD_SAMPLES``
(0: off) and ``LOOKAHEAD_SECONDS`` (per move) set how much. A simultaneous decision resolves once every pending
seat has chosen. When the game ends the log (the env's ``export_log``, with
the agents' move probabilities and values as annotations, plus seat names and
kinds) is written under ``<logs>/play/`` so replay mode lists it, and to the
database when the server has one (``saved.py``).

Answers in advance. ``act`` takes the seat's next answers too, for a table that
asks several small questions as one (which cards to keep, how to pay). They are
given as the questions come up; the first that isn't legal drops the rest.

Bots in the browser. The page of someone who plays against bots thinks for them if it can,
which is faster than a small server. A page that is ready to says so with every move
(``browser``). The game then waits at the bots' decisions: ``status`` has what the page needs to
make them as ``thinking``, and ``bot_move`` takes them, or makes them here if the page can't.
There are two ways:

- A trained agent with ``position(env, p)`` (bytes), ``brain`` (its engine for web pages, a
  ``.wasm`` file under ``static/``, and how many ``positions`` to look at) and ``network()``
  (bytes) is small and fast (``rust/browser``, ``static/thinker.js``).
- Any other bot that thinks ahead runs as the Python code it is (``browser.py``,
  ``static/python.js``). The page plays the bots' decisions up to the next one of a person and
  sends them together, or some of them if they take long. It gets the seed and the moves, so it could show every card and what comes
  next: whoever looks spoils only their own game (Kenny doesn't mind). So this is for
  games of one person, and ``status`` has it only for the page with the game's token.

A room, which several people share, always thinks here.

Undo. A game whose env has ``undo_point(seat)``, ``can_undo(point)`` and
``undo(point)`` lets a person take back what they last sent, for as long as
``can_undo`` says that it gives nothing away.

Hidden information is the plugin's job: ``play_view(env, seat, ...)`` must
return only what ``seat`` may know. This module never sends a seat anything
else (bot annotations stay server-side until the game is over and saved).

Reviews. The game's default trained agent also looks at every decision a
person makes, from that seat's view (without thinking ahead), and its move probabilities are saved with
the log (``review.py``). Nobody sees them before the game is over: the status
only says which seats have a review once it is.

Player counts. A game may be set up for several (``GameEnv.player_counts``): the
number of seats says which, or a room's ``n_players`` option. A trained bot sits
only at tables of a size it was trained for (``bot_counts``).
"""

from __future__ import annotations

import base64
import hashlib
import io
import json
import logging
import math
import os
import pickle
import random
import hmac
import re
import secrets
import threading
import time
import uuid
import zlib
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

from tabletop_rl.rl.agents import PolicyAgent, load_agent, thinking_ahead
from tabletop_rl.rl.env import game_attr, make_env, player_counts

from . import browser as web
from .review import review_of
from .saved import SavedGames, Unavailable

log = logging.getLogger(__name__)

AGENT_PREFIX = "agent:"
MAX_SESSIONS = 64
# Random seeds: a deal is a pure function of its seed, so a small seed space
# could be searched for the one matching a player's own hand (+ the public
# setup), revealing everyone's cards. 53 bits keeps that out of reach and is
# still exact in a browser's JSON numbers (the seed is shown in replays).
SEED_BITS = 53
GONE_NAME = "Guest"   # what the games of a deleted account show (accounts.py)
KEEP_SECONDS = 7 * 86400   # an unfinished game's copy in the database, after its last move
SID = re.compile(r"[0-9a-f]{12}")
CANT_REACH = "saved games can't be reached right now; try again in a minute"
CHANGED = "an update to the site changed this game, so it can't be continued"
TRAIL = 40     # past positions kept, to show each move to those who haven't seen it
BROWSER_SECONDS = 1.2      # a bot's decision in the player's browser
PYTHON_SECONDS = 3.0       # the same for its Python code, which takes a fraction of that but on slow phones
HISTORY = 40   # events kept per seat for the "what happened" list


def random_seed() -> int:
    """A fresh unguessable game seed (1 .. 2**SEED_BITS - 1)."""
    return secrets.randbits(SEED_BITS) or 1


class PlayError(Exception):
    """A request the session refuses (HTTP 400, or ``status`` if given)."""

    def __init__(self, msg: str, status: int = 400):
        super().__init__(msg)
        self.status = status


# --------------------------------------------------------------------------- #
# Agent checkpoints
# --------------------------------------------------------------------------- #
def _read_shared(path: Path) -> bytes:
    """Read a file while letting its writer replace it meanwhile.

    The trainer rewrites ``latest.npz`` with ``os.replace``; on Windows that
    fails if a reader holds the file without FILE_SHARE_DELETE (which plain
    ``open`` does not grant), so open it with every share flag there."""
    if os.name != "nt":
        return path.read_bytes()
    import ctypes
    import msvcrt
    from ctypes import wintypes

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateFileW.restype = wintypes.HANDLE
    k32.CreateFileW.argtypes = (wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
                                wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE)
    GENERIC_READ, SHARE_ALL, OPEN_EXISTING = 0x80000000, 0x7, 3
    h = k32.CreateFileW(str(path), GENERIC_READ, SHARE_ALL, None, OPEN_EXISTING, 0x80, None)
    if h in (None, wintypes.HANDLE(-1).value):
        return path.read_bytes()
    fd = msvcrt.open_osfhandle(h, os.O_RDONLY | os.O_BINARY)
    with os.fdopen(fd, "rb") as fh:
        return fh.read()


def bot_counts(meta: dict, usual: int) -> tuple[int, ...]:
    """The player counts a checkpoint can play: its meta's ``players`` (a list, for a
    bot that knows several), else the ``n_players`` its environment was trained with,
    else the game's ``usual`` count."""
    many = meta.get("players")
    return tuple(many) if many else ((meta.get("env_kwargs") or {}).get("n_players") or usual,)


def table_size(raw: dict, usual: int) -> int:
    """How many played a saved game. Logs from before games had several counts may not say."""
    return raw.get("n_players") or len(raw.get("seats") or raw.get("players") or ()) or usual


class AgentCatalog:
    """Checkpoints under ``runs_dir``: ``<run>/latest.npz`` and each run's
    newest ``ckpt_*.npz``. Loaded agents are cached by (path, mtime)."""

    def __init__(self, runs_dir: Path):
        self.root = Path(runs_dir).resolve()
        self._meta: dict[Path, tuple[float, dict]] = {}
        self._agents: dict[Path, tuple[float, PolicyAgent, dict]] = {}
        self._networks: dict[str, tuple[Any, bytes, str]] = {}
        self._lock = threading.Lock()

    def meta(self, path: Path) -> dict:
        mt = path.stat().st_mtime
        hit = self._meta.get(path)
        if hit is None or hit[0] != mt:
            with np.load(io.BytesIO(_read_shared(path)), allow_pickle=False) as z:
                meta = json.loads(str(z["meta"])) if "meta" in z.files else {}
            hit = (mt, meta)
            self._meta[path] = hit
        return hit[1]

    def listing(self, game: str, players: int | None = None) -> list[dict]:
        """``[{id, label, kind: "agent", iteration, run, mtime, players}]``, newest run
        first: the bots for ``players`` seats (None: the game's usual number)."""
        out = []
        usual = make_env(game).spec.n_players
        if not self.root.is_dir():
            return out
        for run in self.root.iterdir():
            if not run.is_dir():
                continue
            files = []
            latest = run / "latest.npz"
            if latest.is_file():
                files.append(latest)
            ckpts = sorted(run.glob("ckpt_*.npz"))
            if ckpts:
                files.append(ckpts[-1])
            for f in files:
                try:
                    meta = self.meta(f)
                except (OSError, ValueError, KeyError):
                    continue
                if meta.get("game") not in (None, game):
                    continue
                counts = bot_counts(meta, usual)
                if (players or usual) not in counts:
                    continue
                it = meta.get("iteration")
                rel = f.relative_to(self.root).as_posix()
                out.append({"id": AGENT_PREFIX + rel, "kind": "agent", "run": run.name,
                            "file": f.stem, "iteration": it, "mtime": f.stat().st_mtime, "players": list(counts),
                            "label": f"{run.name} · {f.stem}" + (f" (it {it})" if it is not None else "")})
        # newest run first; within a run latest before the newest checkpoint
        newest: dict[str, float] = {}
        for e in out:
            newest[e["run"]] = max(newest.get(e["run"], 0.0), e["mtime"])
        out.sort(key=lambda e: (-newest[e["run"]], e["run"], e["file"] != "latest"))
        return out

    def resolve(self, rel: str) -> Path:
        p = (self.root / rel).resolve()
        if self.root not in p.parents or p.suffix != ".npz" or not p.is_file():
            raise PlayError(f"no agent checkpoint {rel!r}")
        return p

    def agent(self, rel: str) -> tuple[PolicyAgent, dict, Path]:
        path = self.resolve(rel)
        mt = path.stat().st_mtime
        with self._lock:
            hit = self._agents.get(path)
            if hit is None or hit[0] != mt:
                hit = (mt, *load_agent(_read_shared(path), rel))
                self._agents[path] = hit
        return hit[1], hit[2], path

    def network(self, rel: str) -> tuple[bytes, str]:
        """What the engine in a browser reads for agent ``rel``, and its version."""
        agent = self.agent(rel)[0]
        if not hasattr(agent, "network"):
            raise PlayError(f"{rel!r} doesn't think in the browser", 404)
        hit = self._networks.get(rel)
        if hit is None or hit[0] is not agent:
            data = agent.network()
            hit = self._networks[rel] = (agent, data, hashlib.sha256(data).hexdigest()[:16])
        return hit[1], hit[2]


# --------------------------------------------------------------------------- #
# Sessions
# --------------------------------------------------------------------------- #
@dataclass
class Seat:
    kind: str                  # "human" | "bot"
    name: str
    bot: str | None = None     # "agent:<rel>" or a scripted name
    policy: Any = None         # PolicyAgent or scripted callable
    agent: bool = False
    rng: random.Random | None = None
    user: int | None = None    # the account whose name it shows (accounts.py); a bot that took over keeps it
    late: bool = False         # taken over during the game: not in the account's numbers

    def public(self) -> dict:
        return {"kind": self.kind, "name": self.name, "bot": self.bot}


@dataclass
class Session:
    id: str
    game: str
    plugin: Any
    env: Any
    seats: list[Seat]
    seed: int
    created: float = field(default_factory=time.time)
    step: int = 0                                   # decisions resolved
    chosen: dict[int, int] = field(default_factory=dict)   # this decision's picks so far
    annotations: dict[int, dict[int, dict]] = field(default_factory=dict)
    reviewer: Any = None                            # Seat of the agent that reviews people's moves
    reviewed: dict[int, list[int]] = field(default_factory=dict)   # seat -> steps
    queued: dict[int, list[int]] = field(default_factory=dict)   # answers sent in advance
    undos: list[dict] = field(default_factory=list)   # what can be taken back, oldest first
    prev: Any = None                                # plugin snapshot before the last step
    history: list[list[str]] = field(default_factory=list)  # per seat
    public_history: list[str] | None = None         # a spectator's
    moved: float | None = None                      # when a person last made a move (time.monotonic)
    watched: tuple[str, str] | None = None          # what watchers see, by version (live.py)
    trail: list[tuple[int, bytes]] = field(default_factory=list)    # (step, position), for ``play_past_view``
    log_path: str | None = None
    final: dict | None = None
    options: dict = field(default_factory=dict)
    moves: list[list[list[int]]] = field(default_factory=list)      # by step: [seat, action] each
    choices: str = ""                               # hash of what everyone could choose from so far
    browser: bool = False                           # bots that can think in the player's browser do
    reviews: bool = False                           # so do reviews, once the game is over
    kept: str | None = None                         # its key in the database (a room keeps its own game)
    used: float = field(default_factory=time.monotonic)
    token: str = field(default_factory=lambda: secrets.token_urlsafe(18))   # "" once restored
    token_hash: str = ""
    lock: threading.Lock = field(default_factory=threading.Lock)

    def __post_init__(self) -> None:
        self.token_hash = self.token_hash or _digest(self.token)


def _digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _choices(before: str, env) -> str:
    """``before`` and the legal moves of everyone who must act now, hashed. The
    same all through a game played again means nobody sees another game."""
    h = hashlib.sha256(before.encode())
    for p in env.to_act():
        h.update(b"%d:" % p + np.packbits(np.asarray(env.legal_mask(p), dtype=bool)).tobytes())
    return h.hexdigest()


def _annotation(move: dict, mask) -> dict:
    """A bot's move as a player's browser sent it, checked, for the log."""
    legal = lambda a: isinstance(a, int) and not isinstance(a, bool) and 0 <= a < len(mask) and bool(mask[a])  # noqa: E731
    number = lambda x: isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)  # noqa: E731
    value, probs = move.get("value"), move.get("probs")
    if not legal(move.get("action")):
        raise PlayError(f"action {move.get('action')!r} is not legal for the bot")
    if not number(value) or not isinstance(probs, dict) or not 0 < len(probs) <= 64:
        raise PlayError("a bot's move needs its value and probs")
    try:
        probs = {int(a): p for a, p in probs.items()}
    except ValueError:
        raise PlayError("probs must be by action") from None
    if not all(legal(a) and number(p) and p >= 0 for a, p in probs.items()) or not 0 < sum(probs.values()) < 1.01:
        raise PlayError("probs must be shares of legal actions")
    return {"probs": {a: float(p) for a, p in probs.items()}, "value": max(-1.0, min(1.0, float(value)))}


def number_bots(seats: list[Seat]) -> None:
    """Tell bots with the same name apart: "Bot v2 1", "Bot v2 2"."""
    names = Counter(x.name for x in seats if x.kind == "bot")
    seen: Counter = Counter()
    for x in seats:
        if x.kind == "bot" and names[x.name] > 1:
            seen[x.name] += 1
            x.name = f"{x.name} {seen[x.name]}"


class PlayManager:
    def __init__(self, registry, logs_dir: Path, runs_dir: Path, saved: SavedGames | None = None):
        self.registry = registry
        self.saved = saved             # finished games also go here, if given
        self.logs_dir = Path(logs_dir)
        self.agents = AgentCatalog(Path(runs_dir))
        self.sessions: dict[str, Session] = {}
        self._lock = threading.Lock()
        self._restoring = threading.Lock()
        self._gone: set[int] = set()       # deleted accounts
        self.samples = int(os.environ.get("LOOKAHEAD_SAMPLES") or 8)
        self.seconds = float(os.environ.get("LOOKAHEAD_SECONDS") or 1.5)
        self._thinking: dict[str, tuple[PolicyAgent, PolicyAgent, Any]] = {}
        self._save_lock = threading.Lock()
        self.analyses = None           # analysis.Analyses: goes over games while they are played
        self._acting = 0               # games whose bots are choosing right now
        self._quiet = threading.Condition()

    def gone(self, user: int, really: bool = True) -> None:
        """Account ``user`` is being deleted (or, not ``really``, wasn't after
        all): games that end from now on don't show its name. On return, one
        that just ended has been handed to ``saved``, and no copy of one being
        played that is still to be written has it."""
        with self._save_lock:
            (self._gone.add if really else self._gone.discard)(user)
        for s in list(self.sessions.values()):
            if any(seat.user == user for seat in s.seats):
                with s.lock:
                    self._keep(s)

    # ------------------------------------------------------------- catalog
    def playable(self) -> list[dict]:
        out = []
        featured = lambda p: bool((getattr(p, "about", None) or {}).get("featured"))   # noqa: E731
        for p in sorted(self.registry.plugins, key=featured, reverse=True):    # the form starts with the first
            if hasattr(p, "play_view"):
                try:
                    env = make_env(p.name)
                except ValueError:   # a plugin without a GameEnv cannot be played
                    continue
                out.append({"name": p.name, "title": p.title, "n_players": env.spec.n_players,
                            "player_counts": list(player_counts(env)),
                            **({"choices": p.play_choices} if getattr(p, "play_choices", None) else {})})
        return out

    def table(self, game: str, options: dict | None = None, players: int | None = None) -> tuple[Any, dict]:
        """A new environment for ``players`` seats (None: what ``options`` say, else the
        game's usual number), and the options that make another like it."""
        title, options = self._plugin(game).title, dict(options or {})
        usual = make_env(game)
        counts = player_counts(usual)
        asked = options.pop("n_players", None)
        n = next((x for x in (asked, players) if x is not None), usual.spec.n_players)
        if isinstance(n, bool) or n not in counts:
            raise PlayError(f"{title} is for {' or '.join(map(str, counts))} players, not {n}")
        if players is not None and players != n:
            raise PlayError(f"{title} for {n} players needs exactly {n} seats")
        if len(counts) > 1:
            options["n_players"] = int(n)
        try:
            return make_env(game, **options), options
        except (TypeError, ValueError) as e:
            raise PlayError(f"bad options: {e}") from None

    def _plugin(self, game: str):
        p = self.registry.by_name.get(game)
        if p is None or not hasattr(p, "play_view"):
            raise PlayError(f"game {game!r} has no play mode")
        return p

    def bots(self, game: str, players: int | None = None) -> list[dict]:
        """Who can fill a seat at a table for ``players`` (None: the usual number), the
        default bot first."""
        env, _ = self.table(game, players=players)
        out = self.agents.listing(game, env.spec.n_players)
        first = getattr(self.registry.by_name[game], "first_bot", None)
        out += [{"id": n, "kind": "scripted", "label": f"{n} (scripted)"}
                for n in sorted(env.scripted_names, key=lambda n: n != first)]
        return out

    # ------------------------------------------------------------- thinking ahead
    def _thinker(self, game: str, rel: str, agent: PolicyAgent) -> PolicyAgent:
        """``agent``, thinking ahead if the game can and this server allows it."""
        if self.samples <= 0:
            return agent
        hit = self._thinking.get(rel)
        if hit is None or hit[0] is not agent:
            try:
                deep, look = thinking_ahead(agent, game, self.samples, self.seconds)
            except ImportError as e:
                log.warning("%s bots don't think ahead here (%s)", game, e)
                deep, look = agent, None
            hit = self._thinking[rel] = (agent, deep, look)
        return hit[1]

    def thinking(self) -> dict:
        """By agent used so far: how its thinking ahead is going (None: it doesn't)."""
        return {rel: look.stats() if look else None for rel, (_, _, look) in list(self._thinking.items())}

    # ------------------------------------------------------------- new game
    def _bot_seat(self, game: str, env, seed: int, i: int, bot: str, name: str,
                  think: bool = True) -> Seat:
        """A bot ``Seat`` for seat ``i`` (``bot``: ``agent:<rel>`` or a scripted name)."""
        rng = random.Random(seed * 1_000_003 + 7919 * i + 1)
        if bot.startswith(AGENT_PREFIX):
            agent, meta, _ = self.agents.agent(bot[len(AGENT_PREFIX):])
            if meta.get("game") not in (None, game):
                raise PlayError(f"{bot} was trained on {meta.get('game')!r}, not {game!r}")
            n, counts = env.spec.n_players, bot_counts(meta, make_env(game).spec.n_players)
            if n not in counts:
                raise PlayError(f"{bot} plays with {' or '.join(map(str, counts))} players, not {n}")
            net = meta.get("net") or {}
            if net.get("obs_dim") not in (None, env.spec.obs_dim) or \
                    net.get("action_dim") not in (None, env.spec.action_dim):
                raise PlayError(f"{bot} does not fit this game's observation/action sizes")
            if think:
                agent = self._thinker(game, bot[len(AGENT_PREFIX):], agent)
            it = meta.get("iteration")
            label = bot[len(AGENT_PREFIX):].removesuffix(".npz") + (f" it{it}" if it is not None else "")
            return Seat("bot", name or label, bot, agent, True, rng)
        if bot in env.scripted_names:
            return Seat("bot", name or bot, bot, env.scripted(bot), False, rng)
        raise PlayError(f"seat {i}: unknown bot {bot!r}")

    def new(self, game: str, seats: list[dict], seed: int | None = None,
            options: dict | None = None, register: bool = True, user: int | None = None,
            browser: bool = False) -> Session:
        """Start a game for account ``user``, who takes the first person's seat
        (``seed`` None: a random one; only server code and tests pass one,
        never a client). ``register`` False: the session is not kept in
        ``sessions`` (so the hot-seat endpoints cannot reach it; online rooms
        own theirs). ``browser``: the player's page is ready to think for the bots."""
        plugin = self._plugin(game)
        options = {**getattr(plugin, "play_options", {}), **(options or {})}
        env, options = self.table(game, options, len(seats))       # with the number of players in them
        n = len(seats)
        if seed is None:
            seed = random_seed()
        seed = int(seed)
        made = []
        for i, sd in enumerate(seats):
            kind = sd.get("kind")
            name = str(sd.get("name") or "").strip()[:40]
            if kind == "human":
                made.append(Seat("human", name or f"Player {i + 1}"))
                continue
            if kind != "bot":
                raise PlayError(f"seat {i}: kind must be 'human' or 'bot'")
            made.append(self._bot_seat(game, env, seed, i, str(sd.get("bot") or ""), name))
        first = next((x for x in made if x.kind == "human"), None)
        if first is not None:
            first.user = user
        number_bots(made)
        try:
            env.reset(seed)
        except ValueError as e:         # e.g. an option meant for another number of players
            raise PlayError(f"bad options: {e}") from None
        s = Session(id=uuid.uuid4().hex[:12], game=game, plugin=plugin, env=env, seats=made,
                    seed=seed, options=dict(options or {}), browser=browser)
        s.reviewer = self._reviewer(game, env, seed)
        self._begin(s)
        if register:
            s.kept = f"game:{s.id}"
        with s.lock:
            self._advance(s)
        if register:
            self._hold(s)
        return s

    @staticmethod
    def _begin(s: Session) -> None:
        """What everyone sees happen at the start of the game."""
        s.history = [list(s.plugin.play_events(None, s.env, p)) for p in range(len(s.seats))]
        s.public_history = list(s.plugin.play_events(None, s.env, None))

    def _hold(self, s: Session) -> None:
        with self._lock:
            if len(self.sessions) >= MAX_SESSIONS:   # drop the one unused for longest (the database may still have it)
                oldest = min(self.sessions.values(), key=lambda x: x.used)
                self.sessions.pop(oldest.id, None)
            self.sessions[s.id] = s

    # ------------------------------------------------------------- outliving a restart
    def dump(self, s: Session) -> dict:
        """An unfinished game as JSON, for ``restore`` (its lock, or its room's, is held)."""
        return {
            "id": s.id, "game": s.game, "options": s.options, "seed": s.seed, "created": s.created,
            "token": s.token_hash,
            "seats": [{"kind": x.kind, "name": GONE_NAME if x.user in self._gone else x.name, "bot": x.bot,
                       "user": None if x.user in self._gone else x.user, "late": x.late} for x in s.seats],
            "moves": s.moves, "chosen": s.chosen, "queued": s.queued, "choices": _choices(s.choices, s.env),
            "annotations": s.annotations, "reviewed": s.reviewed,
            "reviewer": s.reviewer.bot if s.reviewer else None,
        }

    def _keep(self, s: Session) -> None:
        """Bring the database's copy of a game up to date."""
        if self.saved is None or s.kept is None:
            return
        try:
            if s.env.done:
                self.saved.forget(s.kept)
            else:
                state = self.dump(s)
                self.saved.keep(s.kept, s.game, {"session": state},
                                [x["user"] for x in state["seats"] if x["user"] is not None], KEEP_SECONDS)
        except Exception:  # noqa: BLE001 - never cost anyone the game
            log.exception("could not keep a game of %s", s.game)

    def restore(self, d: dict) -> Session:
        """The game of a ``dump``, as it was. Refused (410) if the game or its
        rules have changed so that it can't be."""
        try:
            return self._replay(d)
        except Exception:  # noqa: BLE001 - whatever an update broke
            log.warning("can't continue a game of %s", d.get("game"), exc_info=True)
            raise PlayError(CHANGED, 410) from None

    def _replay(self, d: dict) -> Session:
        game, seed = d["game"], int(d["seed"])
        env, options = self.table(game, d["options"], len(d["seats"]))
        env.reset(seed)
        seats = []
        for i, x in enumerate(d["seats"]):
            if x["kind"] == "human":
                seat = Seat("human", x["name"])
            else:
                try:
                    seat = self._bot_seat(game, env, seed, i, x["bot"], x["name"])
                except PlayError:       # an update replaced it: the game's usual bot plays on
                    seat = self._bot_seat(game, env, seed, i, self.bots(game, len(d["seats"]))[0]["id"], x["name"])
                seat.rng = random.Random(f"{seed} {i} {len(d['moves'])}")
            seat.user, seat.late = x["user"], x["late"]
            seats.append(seat)
        s = Session(id=d["id"], game=game, plugin=self._plugin(game), env=env, seats=seats, seed=seed,
                    options=options, created=d["created"], token="", token_hash=d["token"])
        s.annotations = {int(i): {int(p): {**a, "probs": {int(k): v for k, v in a.get("probs", {}).items()}}
                                  for p, a in per.items()} for i, per in d["annotations"].items()}
        s.reviewed = {int(p): list(steps) for p, steps in d["reviewed"].items()}
        s.reviewer = self._reviewer(game, env, seed)
        again: set[tuple[int, int]] = set()
        if (s.reviewer.bot if s.reviewer else None) != d["reviewer"]:
            # another bot reviews from now on: it goes over the moves so far as well
            again = {(step, p) for p, steps in s.reviewed.items() for step in steps}
            s.reviewed = {}
            for step, p in again:
                s.annotations[step].pop(p, None)
        self._begin(s)

        def check(picks: dict[int, int]) -> None:
            for p, a in picks.items():
                if p not in env.to_act() or not 0 <= a < len(env.legal_mask(p)) or not env.legal_mask(p)[a]:
                    raise ValueError(f"step {s.step}: seat {p} can't choose {a}")
                if (s.step, p) in again:
                    self._review(s, p)

        for move in d["moves"]:
            picks = {int(p): int(a) for p, a in move}
            check(picks)
            self._step(s, picks)
        s.chosen = {int(p): int(a) for p, a in d["chosen"].items()}
        check(s.chosen)
        s.queued = {int(p): [int(a) for a in v] for p, v in d.get("queued", {}).items()}
        if env.done or _choices(s.choices, env) != d["choices"]:
            raise ValueError("the choices are not the same")
        if any(p not in s.chosen and seats[p].kind == "bot" for p in env.to_act()):
            s.browser = True        # it was waiting for the player's browser
            self._advance(s)        # and does so again, unless another bot has taken over
        return s

    def _reviewer(self, game: str, env, seed: int) -> Seat | None:
        """The agent that reviews people's moves: the game's default one, if any."""
        try:
            agents = self.agents.listing(game, env.spec.n_players)
            return self._bot_seat(game, env, seed, 0, agents[0]["id"], "", think=False) if agents else None
        except Exception:  # noqa: BLE001 - a game without a review is still a game
            log.exception("no reviewer for %s", game)
            return None

    @staticmethod
    def _review(s: Session, seat: int) -> None:
        """Save what the reviewer would do at the decision ``seat`` just made."""
        if s.reviewer is None:
            return
        try:
            _, ann = s.reviewer.policy.act_annotated(s.env, seat, s.reviewer.rng)
        except Exception:  # noqa: BLE001 - never cost anyone their move
            log.exception("review failed for %s", s.game)
            return
        s.annotations.setdefault(s.step, {})[seat] = ann
        s.reviewed.setdefault(seat, []).append(s.step)

    def get(self, sid: str) -> Session:
        s = self.sessions.get(sid)
        if s is None and self.saved is not None and SID.fullmatch(sid):
            with self._restoring:
                s = self.sessions.get(sid)
                if s is None:
                    try:
                        kept = self.saved.take(f"game:{sid}")
                    except Unavailable:
                        raise PlayError(CANT_REACH, 503) from None
                    if kept is not None:
                        s = self.restore(kept["session"])
                        s.kept = f"game:{sid}"
                        self._hold(s)
        if s is None:
            raise PlayError(f"no game {sid!r}", 404)
        s.used = time.monotonic()
        return s

    def let_go(self, key: str) -> None:
        """Another server has the game kept under ``key`` now."""
        kind, _, sid = key.partition(":")
        if kind == "game":
            self.sessions.pop(sid, None)

    @staticmethod
    def has_token(s: Session, token: str | None) -> bool:
        return bool(token) and hmac.compare_digest(_digest(token), s.token_hash)

    @classmethod
    def check_token(cls, s: Session, token: str | None) -> None:
        """Refuse (403) unless ``token`` is the session's secret."""
        if not cls.has_token(s, token):
            raise PlayError("this game belongs to another browser (bad or missing token)", 403)

    # ------------------------------------------------------------- acting
    def act(self, s: Session, seat: int, index: int, then: list[int] | None = None,
            step: int | None = None, browser: bool = False, reviews: bool = False) -> None:
        """Seat ``seat`` answers ``index``, and ``then`` to what it is asked next.
        ``step``: the decision the player was looking at, if known. After a
        restart the game may be a move behind what they saw. ``browser``: their
        page is ready to think for the bots. ``reviews``: it can work out what the
        moves were worth, after the game (``analysis.py``)."""
        with s.lock:
            if s.env.done:
                raise PlayError("the game is over", 409)
            if step is not None and step != s.step:
                raise PlayError("the table has changed; look again", 409)
            if not 0 <= seat < len(s.seats):
                raise PlayError(f"no seat {seat}")
            if s.seats[seat].kind != "human":
                raise PlayError(f"seat {seat} is a bot")
            if seat not in s.env.to_act():
                raise PlayError(f"seat {seat} is not to act now")
            if seat in s.chosen:
                raise PlayError(f"seat {seat} has already chosen")
            mask = s.env.legal_mask(seat)
            if not (0 <= index < len(mask)) or not mask[index]:
                raise PlayError(f"action {index} is not legal for seat {seat}")
            if hasattr(s.env, "undo_point"):
                s.undos.append({"seat": seat, "point": s.env.undo_point(seat), "step": s.step, "prev": s.prev, "choices": s.choices,
                                "history": list(s.history), "public_history": s.public_history})
            s.browser, s.reviews = browser, reviews
            s.queued[seat] = [int(a) for a in then or []]
            s.chosen[seat] = int(index)
            s.moved = time.monotonic()
            if not getattr(s.env, "wordy", lambda a: False)(index):     # part of a longer move, which bots don't know
                self._review(s, seat)
            self._advance(s)
            s.undos = [u for u in s.undos if not s.env.done and s.env.can_undo(u["point"])]

    def bot_move(self, s: Session, step: int, moves: list[dict] | None) -> None:
        """What the bots that the game waits for do (``thinking`` in ``status``), made by the
        player's browser: ``{seat, action, value, probs}`` each, the last two for the replay, in
        order, over as many decisions as need no person. None: the page couldn't, so
        think here, about this and what follows."""
        with s.lock:
            if self._awaited(s) is None or step != s.step:
                raise PlayError("the table has changed; look again", 409)
            try:
                if moves is None:
                    s.browser = False
                for m in moves or []:
                    self._bot_moves(s, m)
            finally:                        # the moves before one that is refused stand
                self._advance(s)
                s.undos = [u for u in s.undos if not s.env.done and s.env.can_undo(u["point"])]

    def _bot_moves(self, s: Session, move: dict) -> None:
        pending = [] if s.env.done else s.env.to_act()
        p = move.get("seat")
        if isinstance(p, bool) or p not in pending or p in s.chosen or not self._elsewhere(s, p):
            raise PlayError(f"no bot at seat {p!r} is to act now")
        note = _annotation(move, s.env.legal_mask(p))
        s.annotations.setdefault(s.step, {})[p] = note
        s.chosen[p] = move["action"]
        if all(q in s.chosen for q in pending):
            self._step(s, {q: s.chosen[q] for q in pending})

    def _elsewhere(self, s: Session, p: int) -> bool:
        """Does the player's browser think for the bot at seat ``p``?"""
        return s.browser and s.seats[p].kind == "bot" and (hasattr(s.seats[p].policy, "position") or self._in_python(s.game, s.seats, p))

    def _in_python(self, game: str, seats: list[Seat], p: int) -> bool:
        """Can it, by running the bot's Python (``browser.py``)? That takes the whole deal, everyone's
        cards included: so only in a game of one person, who may spoil it for nobody else. And
        a bot that doesn't think ahead isn't worth a page's while."""
        x = seats[p]
        ahead = x.agent and self._thinking.get(x.bot[len(AGENT_PREFIX):])
        return (bool(ahead) and ahead[2] is not None and not hasattr(x.policy, "position") and web.engine(game) is not None
                and sum(y.kind == "human" for y in seats) == 1)

    def _awaited(self, s: Session) -> int | None:
        """The bot whose decision the player's browser owes, if any."""
        if not s.browser or s.env.done:
            return None
        return next((p for p in s.env.to_act() if p not in s.chosen and self._elsewhere(s, p)), None)

    def _thinking_for(self, s: Session, private: bool) -> dict | None:
        p = self._awaited(s)
        if p is None:
            return None
        out = {"seat": p, "step": s.step}
        if hasattr(s.seats[p].policy, "position"):
            return {**out, "ms": round(1000 * BROWSER_SECONDS), **self._brain(s.seats[p]),
                    "position": base64.b64encode(s.seats[p].policy.position(s.env, p)).decode()}
        if private:         # for the player's page only: a game's id is no secret
            out["table"] = {"options": s.options, "seed": s.seed, "moves": s.moves, "chosen": s.chosen,
                            "bots": [q for q in range(len(s.seats)) if self._elsewhere(s, q)]}
        return out

    def python(self, s: Session) -> dict | None:
        """What the page loads to think for this game's bots with their own Python code, if
        it may. One network for all of them."""
        return self._python(s.game, s.seats)

    def _python(self, game: str, seats: list[Seat]) -> dict | None:
        bots = {x.bot for p, x in enumerate(seats) if self._in_python(game, seats, p)}
        if len(bots) != 1 or self.samples <= 0:
            return None
        rel = bots.pop()[len(AGENT_PREFIX):]
        return {**web.needs(game, rel, self.agents.resolve(rel)), "samples": self.samples, "seconds": PYTHON_SECONDS}

    def ahead(self, game: str, bot: str, players: int | None = None) -> dict:
        """The ``brains`` and ``python`` of a game that one person is about to begin against
        ``bot`` in every other seat, so that the page can load them already."""
        env, _ = self.table(game, players=players)
        seats = [Seat("human", ""), self._bot_seat(game, env, 0, 1, bot, "")]
        return {"brains": self._brains(seats), "python": self._python(game, seats)}

    def _brain(self, seat: Seat) -> dict:
        rel = seat.bot[len(AGENT_PREFIX):]
        return {"module": f"/static/{seat.policy.brain['module']}", "positions": seat.policy.brain["positions"],
                "network": f"/api/brains/{rel}?v={self.agents.network(rel)[1]}"}

    def brains(self, s: Session) -> list[dict]:
        """What the page may load to think for this game's bots."""
        return self._brains(s.seats)

    def _brains(self, seats: list[Seat]) -> list[dict]:
        return [self._brain(x) for x in seats if hasattr(x.policy, "position")] if self.samples > 0 else []

    def undo(self, s: Session, seat: int, step: int | None = None) -> None:
        """Take back what ``seat`` last sent (``step`` as in ``act``)."""
        with s.lock:
            if step is not None and step != s.step:
                raise PlayError("the table has changed; look again", 409)
            if not s.undos or s.undos[-1]["seat"] != seat or s.seats[seat].kind != "human":
                raise PlayError("there is nothing to take back", 409)
            u = s.undos.pop()
            s.env.undo(u["point"])
            s.step, s.prev, s.history, s.public_history = u["step"], u["prev"], u["history"], u["public_history"]
            s.choices, s.chosen, s.queued = u["choices"], {}, {}
            del s.moves[s.step:]
            s.trail = [t for t in s.trail if t[0] < s.step]
            s.annotations = {i: a for i, a in s.annotations.items() if i < s.step}
            s.reviewed = {p: kept for p, v in s.reviewed.items() if (kept := [i for i in v if i < s.step])}
            self._keep(s)

    def set_seat_bot(self, s: Session, seat: int, bot: str) -> None:
        """Hand seat ``seat`` to bot ``bot`` mid-game (it keeps the seat's
        name) and let it act at once if it is pending."""
        with s.lock:
            if s.env.done:
                raise PlayError("the game is over", 409)
            if not 0 <= seat < len(s.seats):
                raise PlayError(f"no seat {seat}")
            old = s.seats[seat]
            s.seats[seat] = self._bot_seat(s.game, s.env, s.seed, seat, str(bot or ""), old.name)
            s.seats[seat].user = old.user
            s.queued.pop(seat, None)
            s.undos = []
            self._advance(s)

    def set_seat_human(self, s: Session, seat: int, name: str, user: int | None = None) -> None:
        """Give seat ``seat`` (bot or human) to a human named ``name`` mid-game.
        A choice the seat already made for the current decision stands."""
        with s.lock:
            if not 0 <= seat < len(s.seats):
                raise PlayError(f"no seat {seat}")
            s.seats[seat] = Seat("human", name or f"Player {seat + 1}", user=user, late=True)

    def wait_quiet(self, longest: float = 30.0) -> None:
        """Wait until no bot is choosing a move (background work calls this,
        so that it doesn't slow down anyone's game)."""
        with self._quiet:
            self._quiet.wait_for(lambda: not self._acting, longest)

    def _advance(self, s: Session) -> None:
        with self._quiet:
            self._acting += 1
        step = s.step
        try:
            self._resolve(s)
        finally:
            with self._quiet:
                self._acting -= 1
                self._quiet.notify_all()
        if self.analyses is not None and s.step > step and s.reviewed and not s.reviews:
            try:
                if s.log_path is None:
                    self.analyses.follow(s.id, s.game, self._so_far(s))
            except Exception:  # noqa: BLE001 - never cost anyone the game
                log.exception("could not follow a game of %s", s.game)
        self._keep(s)

    @staticmethod
    def _so_far(s: Session, names: list[str] | None = None) -> dict:
        d = s.env.export_log(annotations=s.annotations, players=names)
        d.setdefault("n_players", len(s.seats))
        if s.reviewed:
            d["review"] = {"by": s.reviewer.bot, "steps": {str(p): list(v) for p, v in sorted(s.reviewed.items())}}
        return d

    def _resolve(self, s: Session) -> None:
        """Let pending bots choose; resolve every decision whose seats have
        all chosen; stop when a human must act or the game is over."""
        env = s.env
        while not env.done:
            pending = env.to_act()
            for p in pending:
                seat = s.seats[p]
                if p in s.chosen:
                    continue
                if seat.kind != "bot":
                    ahead = s.queued.get(p)
                    if ahead:
                        a, mask = ahead.pop(0), env.legal_mask(p)
                        if 0 <= a < len(mask) and mask[a]:
                            s.chosen[p] = a
                            self._review(s, p)
                        else:
                            ahead.clear()
                    continue
                if self._elsewhere(s, p):
                    continue        # until ``bot_move``
                if seat.agent:
                    a, ann = seat.policy.act_annotated(env, p, seat.rng)
                    s.annotations.setdefault(s.step, {})[p] = ann
                else:
                    a = seat.policy(env, p, seat.rng)
                s.chosen[p] = int(a)
            if any(p not in s.chosen for p in pending):
                return
            self._step(s, {p: s.chosen[p] for p in pending})
        if s.log_path is None:
            self._save(s)

    @staticmethod
    def _step(s: Session, picks: dict[int, int]) -> None:
        """Resolve one decision: ``picks`` by everyone who had to choose."""
        env = s.env
        s.choices = _choices(s.choices, env)
        s.prev = s.plugin.play_snapshot(env)
        if hasattr(s.plugin, "play_past_view"):
            s.trail = [*s.trail, (s.step, zlib.compress(pickle.dumps(s.prev), 1))][-TRAIL:]
        env.step(picks)
        s.moves.append([[p, a] for p, a in picks.items()])
        s.chosen = {}
        s.step += 1
        for p in range(len(s.seats)):
            ev = s.plugin.play_events(s.prev, env, p)
            if ev:
                s.history[p] = (s.history[p] + list(ev))[-HISTORY:]
        if s.public_history is not None:
            ev = s.plugin.play_events(s.prev, env, None)
            if ev:
                s.public_history = (s.public_history + list(ev))[-HISTORY:]

    def _save(self, s: Session) -> None:
        with self._save_lock:
            for seat in s.seats:
                if seat.user in self._gone:
                    seat.name = GONE_NAME
            self._write_log(s)

    def _write_log(self, s: Session) -> None:
        names = [seat.name for seat in s.seats]
        d = self._so_far(s, names)
        d["seats"] = [seat.public() for seat in s.seats]
        d["mode"] = "play"
        if any(seat.kind == "human" for seat in s.seats):
            d["public"] = True         # listed on the Watch page (LogStore.latest)
        stamp = time.strftime("%Y%m%d-%H%M%S")
        # no players' names: a name in a link could never be removed
        slug = re.sub(r"[^A-Za-z0-9]+", "-", s.game).strip("-")[:60] or "game"
        out_dir = self.logs_dir / "play"
        out_dir.mkdir(parents=True, exist_ok=True)
        path = out_dir / f"{stamp}_{slug}_seed{s.seed}_{secrets.token_hex(4)}.json"
        while path.exists():
            path = out_dir / f"{stamp}_{slug}_seed{s.seed}_{secrets.token_hex(4)}.json"
        text = json.dumps(d, separators=(",", ":"))
        path.write_text(text, encoding="utf-8")
        s.log_path = path.relative_to(self.logs_dir).as_posix()
        try:
            s.final = s.plugin.final(s.plugin.load_log(path))
        except Exception:  # noqa: BLE001 - the log is saved; the table is a nicety
            s.final = None
        if self.saved is not None:
            self.saved.put(s.log_path, s.game, d, text, self._links(s, d, names, path))
        if self.analyses is not None and s.reviewed and not s.reviews:
            self.analyses.finish(s.id, s.log_path, s.game, d)

    @staticmethod
    def _links(s: Session, raw: dict, names: list[str], path: Path) -> list[dict]:
        """The accounts whose names are in the game: the seat they played,
        their place and how often they chose the bot's move (None where the
        game doesn't say), and every seat ``named`` after them."""
        links: dict[int, dict] = {}
        for p, seat in enumerate(s.seats):
            if seat.user is None:
                continue
            k = links.setdefault(seat.user, {"user": seat.user, "seat": None, "place": None, "agreed": None,
                                             "decisions": None, "named": []})
            k["named"].append(p)
            if seat.kind == "human" and k["seat"] is None:
                k["seat"] = p
        if not links:
            return []
        try:
            placing = list((s.final or {}).get("placing") or [])
            review = review_of(raw, s.plugin.annotations(s.plugin.load_log(path)), names)
            by_seat = {r["seat"]: r for r in (review or {}).get("players", [])}
            for k in links.values():
                if k["seat"] not in placing or s.seats[k["seat"]].late:
                    continue
                k["place"] = placing.index(k["seat"]) + 1
                r = by_seat.get(k["seat"])
                if r:
                    k["agreed"], k["decisions"] = r["agreed"], r["decisions"]
        except Exception:  # noqa: BLE001 - the game still counts as theirs
            log.exception("no numbers for %s", s.game)
        return list(links.values())

    # ------------------------------------------------------------- reading
    def status(self, s: Session, private: bool = False) -> dict:
        """``private``: for the player's own page."""
        env = s.env
        pending = [] if env.done else env.to_act()
        return {
            "id": s.id, "game": s.game, "seed": s.seed, "step": s.step,
            "seats": [seat.public() for seat in s.seats],
            "to_act": pending,
            # humans who still owe a choice for the current decision
            "waiting": [p for p in pending if s.seats[p].kind == "human" and p not in s.chosen],
            "chosen": sorted(p for p in s.chosen if s.seats[p].kind == "human"),
            "undo": s.undos[-1]["seat"] if s.undos and not env.done else None,   # who may take something back
            "done": env.done,
            "log_path": s.log_path,
            "final": s.final,
            "reviewed": sorted(s.reviewed) if s.log_path else [],
            **({"thinking": t} if (t := self._thinking_for(s, private)) else {}),
        }

    def context(self, s: Session) -> dict:
        return s.plugin.play_context(s.env, [seat.name for seat in s.seats])

    @staticmethod
    def _missed(s: Session, seat: int | None, since: int) -> list[dict]:
        """The views of ``seat`` from step ``since`` up to the one before now."""
        out, prev = [], None
        for step, packed in s.trail:
            if step < since - 1:
                continue
            snap = pickle.loads(zlib.decompress(packed))
            if step >= since:
                out.append(s.plugin.play_past_view(snap, seat, prev, step))
            prev = snap
        return out

    def view(self, s: Session, seat: int | None, since: int | None = None) -> dict:
        """Seat ``seat``'s view, or (``seat`` None) a spectator's: public
        information only. ``since``: the step it saw last, to get ``steps`` too,
        the views from that one on, if the game can show them."""
        if seat is not None and not 0 <= seat < len(s.seats):
            raise PlayError(f"no seat {seat}")
        with s.lock:
            history = s.history[seat] if seat is not None else (s.public_history or [])
            return {"status": self.status(s),
                    "view": s.plugin.play_view(s.env, seat, s.prev, s.step),
                    "history": list(history),
                    **({"steps": self._missed(s, seat, since)} if since is not None else {})}
