"""Thinking ahead in a live game of Ticket to Ride (``tabletop_rl.rl.lookahead``).
Importing this module needs ``ttr_core``."""

from __future__ import annotations

from tabletop_rl.rl import lookahead

from .search import Searcher
from .vec_env import TicketToRideVecEnv


class Lookahead(lookahead.Lookahead):
    """Playouts stop after three own moves and ask the network who is ahead: as good as
    longer ones, and there is time for twice the ``samples``."""

    def __init__(self, params: dict, samples: int = 8, seconds: float = 1.5, top: int = 5, eta: float = 40.0,
                 horizon: int | None = 3):
        super().__init__(Searcher(params, sims=2 * int(samples), top=top, eta=eta, horizon=horizon), seconds)

    def mirror(self, env):
        v = TicketToRideVecEnv(1, n_players=env.n_players)._v
        v.reset(0, env.seed)               # a seed deals the same game in both engines
        for acts in env.history:
            v.step([0] * len(acts), list(acts), list(acts.values()))
        return v
