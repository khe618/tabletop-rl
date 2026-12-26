"""Thinking ahead in a live game of 7 Wonders (``tabletop_rl.rl.lookahead``).
The bots of a table think one after another, so at a larger one each gets less
time (``share``), and people wait no longer than with three players.
Importing this module needs ``wonders_core``."""

from __future__ import annotations

from tabletop_rl.rl import lookahead
from tabletop_rl.rl.lookahead import REST  # noqa: F401

from .engine.game import action_index, new_game
from .search import Searcher, _wc, players_of

if not hasattr(_wc.VecEnv, "fork"):
    raise ImportError("wonders_core is older than VecEnv.fork; rebuild it")


def mirror(env):
    """``env``'s game so far, in slot 0 of a Rust ``VecEnv``."""
    s = env.state
    v = _wc.VecEnv(1, n_players=s.n_players)
    v.set_state(0, new_game(env.seed, n_players=s.n_players, wonders=list(s.wonders), sides=list(s.sides)).to_dict())
    for acts in env._actions:
        seats = list(acts)
        v.step([0] * len(seats), seats, [action_index(acts[p]) for p in seats])
    return v


def share(n_players: int) -> float:
    """A bot's part of ``seconds``: whole with two bots at the table, as with three players."""
    return min(1.0, 2 / (n_players - 1))


class Lookahead(lookahead.Lookahead):
    def __init__(self, params: dict, samples: int = 8, seconds: float = 1.5, top: int = 5, eta: float = 15.0):
        super().__init__(Searcher(params, sims=int(samples), top=top, eta=eta), seconds * share(players_of(params)))

        if players_of(params) == 3:
            self.MORE = 4       # with five players it won nothing (docs/experiments/deeper-thinking.md)

    def mirror(self, env):
        return mirror(env)
