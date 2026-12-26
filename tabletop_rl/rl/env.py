"""The game-agnostic environment interface the trainer talks to.

Nothing in ``tabletop_rl.rl`` knows any particular game. A game plugs in by
exposing ``ENV_FACTORY`` (a callable ``(**kw) -> GameEnv``) in a subpackage of
``tabletop_rl.games``; ``make_env(name)`` finds it by the subpackage name, the same
way the replay viewer discovers ``PLUGIN`` (``tabletop_rl/ui/plugins.py``).

``GameEnv`` protocol (simultaneous-move, n players, fixed action space):

- ``spec: EnvSpec`` -- name, obs_dim, action_dim, n_players.
- ``obs_layout: dict[str, slice]`` -- named parts of the observation vector
  (documentation / debugging; the trainer only needs ``obs_dim``).
- ``scripted_names: tuple[str, ...]`` -- names accepted by ``scripted``.
- ``player_counts: tuple[int, ...]`` (optional) -- every number of players the
  game can be set up for, as ``ENV_FACTORY(n_players=k)``. ``spec`` is the one
  for that many, so sizes may differ between counts; without ``n_players`` the
  factory gives the game's usual count. Leave it out if there is only one.
- ``reset(seed) -> None`` -- start a new episode, fully determined by ``seed``.
- ``to_act() -> list[int]`` -- players who must decide now (empty when done).
  Decisions where only some players act (e.g. a follow-up choice) are ordinary
  steps with fewer players here.
- ``observe(p) -> np.ndarray`` (float32, shape ``(obs_dim,)``) -- only what
  player ``p`` may know. Do not mutate the returned array (it may be cached).
- ``legal_mask(p) -> np.ndarray`` (bool, ``(action_dim,)``) -- all False if
  ``p`` is not to act. Do not mutate.
- ``step({p: action_index}) -> None`` -- one entry per player in ``to_act()``.
- ``done -> bool``.
- ``rewards() -> np.ndarray`` (float32, ``(n_players,)``) -- terminal reward
  per player (only meaningful when ``done``).
- ``scripted(name) -> callable(env, p, rng) -> action_index`` -- a built-in
  opponent; ``rng`` is a ``random.Random`` owned by the caller.
- ``export_log(annotations=None, players=None) -> dict`` -- a JSON-able log of
  the episode. ``annotations``: ``{decision_index: {seat: {"probs":
  {action_index: p}, "value": v}}}``; ``players``: a label per seat (who
  played it). Games with a replay plugin return a log that plugin opens.
"""

from __future__ import annotations

import importlib
import pkgutil
from dataclasses import dataclass
from typing import Any, Callable, Mapping, NamedTuple, Protocol, Sequence, runtime_checkable

import numpy as np

GAMES_PACKAGE = "tabletop_rl.games"
FACTORY_ATTR = "ENV_FACTORY"


@dataclass(frozen=True)
class EnvSpec:
    name: str
    obs_dim: int
    action_dim: int
    n_players: int


ScriptedPolicy = Callable[[Any, int, Any], int]


@runtime_checkable
class GameEnv(Protocol):
    spec: EnvSpec
    obs_layout: dict[str, slice]
    scripted_names: tuple[str, ...]

    def reset(self, seed: int) -> None: ...

    def to_act(self) -> list[int]: ...

    def observe(self, p: int) -> np.ndarray: ...

    def legal_mask(self, p: int) -> np.ndarray: ...

    def step(self, actions: Mapping[int, int]) -> None: ...

    @property
    def done(self) -> bool: ...

    def rewards(self) -> np.ndarray: ...

    def scripted(self, name: str) -> ScriptedPolicy: ...

    def export_log(self, annotations: Mapping | None = None,
                   players: Sequence[str] | None = None) -> dict: ...


# --------------------------------------------------------------------------- #
# Shared helpers for game implementations
# --------------------------------------------------------------------------- #
def placement_rewards(keys: Sequence[Any]) -> np.ndarray:
    """Placing reward per player from a sortable key per player (higher is
    better): best +1 ... worst -1, linear in the place, and players with equal
    keys share the average of the places they occupy (so the rewards always
    sum to 0)."""
    n = len(keys)
    if n == 1:
        return np.zeros(1, dtype=np.float32)
    vals = [1.0 - 2.0 * i / (n - 1) for i in range(n)]
    order = sorted(range(n), key=lambda p: keys[p], reverse=True)
    out = np.zeros(n, dtype=np.float32)
    i = 0
    while i < n:
        j = i
        while j + 1 < n and keys[order[j + 1]] == keys[order[i]]:
            j += 1
        avg = sum(vals[i:j + 1]) / (j - i + 1)
        for k in range(i, j + 1):
            out[order[k]] = avg
        i = j + 1
    return out


def margin_rewards(scores: Sequence[float], coef: float, clip: float = 20.0) -> np.ndarray:
    """``coef * clip(own - best opponent, -clip, clip)`` per player."""
    s = np.asarray(scores, dtype=np.float64)
    out = np.zeros(len(s), dtype=np.float32)
    for p in range(len(s)):
        best = max(s[q] for q in range(len(s)) if q != p)
        out[p] = coef * float(np.clip(s[p] - best, -clip, clip))
    return out


# --------------------------------------------------------------------------- #
# Registry
# --------------------------------------------------------------------------- #
def _factory_of(module_name: str):
    try:
        m = importlib.import_module(module_name)
    except ModuleNotFoundError as e:
        if e.name == module_name:
            return None
        raise
    return getattr(m, FACTORY_ATTR, None)


def available_envs(package: str = GAMES_PACKAGE) -> dict[str, Callable[..., GameEnv]]:
    """``{name: factory}`` for every subpackage of ``package`` exposing
    ``ENV_FACTORY`` (the name is the subpackage's last component)."""
    try:
        pkg = importlib.import_module(package)
    except ImportError:
        return {}
    out = {}
    for mod in pkgutil.iter_modules(pkg.__path__, prefix=package + "."):
        if not mod.ispkg:
            continue
        f = _factory_of(mod.name)
        if f is not None:
            out[mod.name.rsplit(".", 1)[1]] = f
    return out


def make_env(name: str, package: str = GAMES_PACKAGE, **kw: Any) -> GameEnv:
    """A new environment of game ``name`` (a subpackage of ``package``)."""
    f = _factory_of(f"{package}.{name}") if name.isidentifier() else None
    if f is None:
        raise ValueError(f"unknown game {name!r}; available: {sorted(available_envs(package))}")
    return f(**kw)


def game_attr(game: str | None, attr: str) -> Any:
    """What a game's package names as ``"module:attr"`` under ``attr``, or None."""
    path = getattr(importlib.import_module(f"{GAMES_PACKAGE}.{game}"), attr, None) if game else None
    if not path:
        return None
    mod, _, name = path.partition(":")
    return getattr(importlib.import_module(mod), name)


def player_counts(env: GameEnv) -> tuple[int, ...]:
    """How many can play ``env``'s game, fewest first (``GameEnv.player_counts``)."""
    return tuple(sorted(getattr(env, "player_counts", None) or (env.spec.n_players,)))


# --------------------------------------------------------------------------- #
# Rollout helper
# --------------------------------------------------------------------------- #
class RolloutResult(NamedTuple):
    rewards: np.ndarray        # per player
    decisions: int             # env.step calls
    per_seat: list[int]        # decisions taken by each seat


def random_rollout(env: GameEnv, seed: int) -> RolloutResult:
    """Play one episode with uniformly random legal actions for every seat."""
    rng = np.random.default_rng(seed)
    env.reset(seed)
    n = env.spec.n_players
    per_seat = [0] * n
    steps = 0
    while not env.done:
        acts = {}
        for p in env.to_act():
            legal = np.flatnonzero(env.legal_mask(p))
            if len(legal) == 0:
                raise RuntimeError(f"player {p} must act but has no legal action")
            acts[p] = int(legal[rng.integers(len(legal))])
            per_seat[p] += 1
        env.step(acts)
        steps += 1
    return RolloutResult(env.rewards(), steps, per_seat)
