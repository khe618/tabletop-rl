"""Optional batched environments (``VecGameEnv``) for the game-agnostic tooling.

A game may offer, next to ``ENV_FACTORY``, a batched implementation that steps
many episodes per call (e.g. a native extension). It exposes
``VEC_ENV_FACTORY`` in its package: either a callable ``(n_envs, seed=0, **kw)
-> VecGameEnv`` or a string ``"module.path:attr"`` naming one, which is
imported only when the batched env is requested (so a missing native module
never breaks ``make_env``). ``kw`` are the same env kwargs ``ENV_FACTORY``
takes. Rollouts and evaluation use the batched env when the game has one and
fall back to the per-env ``GameEnv`` path otherwise (``resolve_vec``).

``VecGameEnv`` protocol (``n_envs`` slots; all ids / seats / actions are
int64 numpy arrays):

- ``spec: EnvSpec``, ``n_envs: int``, ``scripted_names: tuple[str, ...]``.
- ``reset(env_id, seed)`` -- start a new episode in slot ``env_id``, fully
  determined by ``seed``. Slots start from seeds ``seed .. seed + n_envs - 1``;
  callers that do not want a slot simply never act in it.
- ``to_act() -> (env_ids, seats)`` -- every (slot, seat) that must decide now
  and has not staged an action yet; finished slots contribute nothing.
- ``observe_into(out, env_ids, seats)`` -- float32 ``(k, obs_dim)`` rows.
- ``masks_into(out, env_ids, seats)`` -- bool ``(k, action_dim)`` rows.
- ``step(env_ids, seats, actions) -> finished env ids`` -- stages one action
  per row; a slot advances once all of its seats in ``to_act()`` have one.
- ``done(env_ids=None) -> bool array``; ``rewards(env_id) -> float32 (n,)``
  (terminal reward per seat, like ``GameEnv.rewards``).
- ``scripted_act(name, env_ids, seats, seed) -> actions`` -- a built-in
  opponent acting for every row in one call (randomness from ``seed``).
- ``score_breakdown(env_id) -> list[dict] | None`` -- optional, as in
  ``GameEnv``.
- ``export_log(env_id, annotations=None, players=None) -> dict`` -- the
  slot's current episode as a JSON-able log (same annotations contract as
  ``GameEnv.export_log``), before the slot is reset.
"""

from __future__ import annotations

import importlib
import sys
from typing import Any, Callable, Protocol, Sequence, runtime_checkable

import numpy as np

from .env import GAMES_PACKAGE, EnvSpec

VEC_FACTORY_ATTR = "VEC_ENV_FACTORY"
VEC_MODES = ("auto", "on", "off")


@runtime_checkable
class VecGameEnv(Protocol):
    spec: EnvSpec
    n_envs: int
    scripted_names: tuple[str, ...]

    def reset(self, env_id: int, seed: int) -> None: ...

    def to_act(self) -> tuple[np.ndarray, np.ndarray]: ...

    def observe_into(self, out: np.ndarray, env_ids: np.ndarray, seats: np.ndarray) -> None: ...

    def masks_into(self, out: np.ndarray, env_ids: np.ndarray, seats: np.ndarray) -> None: ...

    def step(self, env_ids: np.ndarray, seats: np.ndarray, actions: np.ndarray) -> np.ndarray: ...

    def done(self, env_ids: np.ndarray | None = None) -> np.ndarray: ...

    def rewards(self, env_id: int) -> np.ndarray: ...

    def scripted_act(self, name: str, env_ids: np.ndarray, seats: np.ndarray,
                     seed: int) -> np.ndarray: ...

    def export_log(self, env_id: int, annotations: Any = None,
                   players: Sequence[str] | None = None) -> dict: ...


class VecUnavailable(RuntimeError):
    """The game has no batched env, or its implementation cannot be loaded."""


def vec_factory(name: str, package: str = GAMES_PACKAGE) -> Callable[..., VecGameEnv]:
    """The game's ``VEC_ENV_FACTORY`` (resolving a ``"module:attr"`` string).
    Raises ``VecUnavailable`` with a one-line reason."""
    if not name.isidentifier():
        raise VecUnavailable(f"unknown game {name!r}")
    try:
        m = importlib.import_module(f"{package}.{name}")
    except ModuleNotFoundError as e:
        raise VecUnavailable(f"unknown game {name!r}") from e
    f = getattr(m, VEC_FACTORY_ATTR, None)
    if f is None:
        raise VecUnavailable(f"game {name!r} has no batched env")
    if isinstance(f, str):
        mod, _, attr = f.partition(":")
        try:
            f = getattr(importlib.import_module(mod), attr)
        except ImportError as e:
            raise VecUnavailable(f"batched env of {name!r} not loadable ({e})") from e
    return f


def make_vec_env(name: str, n_envs: int, seed: int = 0, package: str = GAMES_PACKAGE,
                 **kw: Any) -> VecGameEnv:
    return vec_factory(name, package)(int(n_envs), seed=int(seed), **kw)


def resolve_vec(name: str, mode: str = "auto", package: str = GAMES_PACKAGE,
                warn: bool = True) -> bool:
    """Whether to use the batched env: ``off`` never; ``on`` always (raises
    ``VecUnavailable`` if it cannot be loaded); ``auto`` when the game has one
    and it loads (prints a one-line warning to stderr when the game declares
    one that does not load, e.g. an unbuilt native module)."""
    if mode not in VEC_MODES:
        raise ValueError(f"vec_env must be one of {VEC_MODES}, got {mode!r}")
    if mode == "off":
        return False
    try:
        vec_factory(name, package)
        return True
    except VecUnavailable as e:
        if mode == "on":
            raise
        if warn and "has no batched env" not in str(e) and "unknown game" not in str(e):
            print(f"warning: {e}; using the per-env path", file=sys.stderr, flush=True)
        return False


__all__ = ["VEC_FACTORY_ATTR", "VEC_MODES", "VecGameEnv", "VecUnavailable", "make_vec_env",
           "resolve_vec", "vec_factory"]
