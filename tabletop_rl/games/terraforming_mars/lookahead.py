"""Thinking ahead in a live game of Terraforming Mars (``tabletop_rl.rl.lookahead``)."""

from __future__ import annotations

from tabletop_rl.rl import lookahead

from .env import N_PLAYERS
from .search import HORIZON, Searcher

PLAYOUTS = 4            # for each sample the site asks for: a few days of Terraforming Mars are quick to play out


class Lookahead(lookahead.Lookahead):
    def __init__(self, params: dict, samples: int = 8, seconds: float = 1.5, top: int = 5, eta: float = 40.0):
        # more players: fewer and shorter play-outs, because a person waits for all of the bots
        self._make = lambda n: Searcher(params, sims=PLAYOUTS * int(samples) // (1 if n < 4 else 2), top=top, eta=eta, n_players=n,
                                        horizon=max(4, 2 * HORIZON // max(n, 2)))
        self._sizes = {N_PLAYERS: self._make(N_PLAYERS)}
        super().__init__(self._sizes[N_PLAYERS], seconds)

    def mirror(self, env):
        n = env.spec.n_players
        if n not in self._sizes:
            self._sizes[n] = self._make(n)
        self._search = self._sizes[n]        # one table at a time: the caller holds the lock
        return env.game                      # already in Rust, and only read
