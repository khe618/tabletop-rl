"""Thinking ahead in a live game of Wingspan (``tabletop_rl.rl.lookahead``)."""

from __future__ import annotations

import wingspan_core as _wc

from tabletop_rl.rl import lookahead

from .search import Searcher, players_of

# By number of players: turns ahead, and deals per answer for each of ``samples``. A person waits
# for all the other seats, and every seat is played in every copy, so larger tables get less.
DEPTH = {2: (4, 2), 3: (3, 1), 4: (2, 1), 5: (1, 1)}
PAGE = 2.0       # seconds: with less, this is the free server, which has no time for twice the deals


class Lookahead(lookahead.Lookahead):
    def __init__(self, params: dict, samples: int = 8, seconds: float = 1.5, top: int = 5, eta: float = 100.0):
        horizon, times = DEPTH[players_of(params)]
        sims = int(samples) * (times if seconds > PAGE else 1)
        super().__init__(Searcher(params, sims=sims, top=top, eta=eta, horizon=horizon), seconds)

    def mirror(self, env):
        v = _wc.VecEnv(1, n_players=env.spec.n_players)
        v.set_state(0, env.game)            # the engine is the same, and copies it whole
        return v
