"""Thinking ahead in a live game of 7 Wonders (``tabletop_rl.rl.lookahead``).
Importing this module needs ``wonders_core``."""

from __future__ import annotations

from tabletop_rl.rl import lookahead
from tabletop_rl.rl.lookahead import REST  # noqa: F401

from .engine.game import action_index, new_game
from .env import N_PLAYERS
from .search import Searcher, _wc

if not hasattr(_wc.VecEnv, "fork"):
    raise ImportError("wonders_core is older than VecEnv.fork; rebuild it")


def mirror(env):
    """``env``'s game so far, in slot 0 of a Rust ``VecEnv``."""
    s = env.state
    v = _wc.VecEnv(1)
    v.set_state(0, new_game(env.seed, n_players=N_PLAYERS, wonders=list(s.wonders), sides=list(s.sides)).to_dict())
    for acts in env._actions:
        seats = list(acts)
        v.step([0] * len(seats), seats, [action_index(acts[p]) for p in seats])
    return v


class Lookahead(lookahead.Lookahead):
    def __init__(self, params: dict, samples: int = 8, seconds: float = 1.5, top: int = 5, eta: float = 15.0):
        super().__init__(Searcher(params, sims=int(samples), top=top, eta=eta), seconds)

    def mirror(self, env):
        return mirror(env)
