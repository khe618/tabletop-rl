"""Thinking ahead in a live game of Dominion (``tabletop_rl.rl.lookahead``)."""

from __future__ import annotations

from tabletop_rl.rl import lookahead

from .search import Searcher, players_of

PLAYOUTS = 8            # for each sample the site asks for: a turn or two of Dominion is quick to play out


class Lookahead(lookahead.Lookahead):
    def __init__(self, params: dict, samples: int = 8, seconds: float = 1.5, top: int = 5, eta: float = 10.0):
        super().__init__(Searcher(params, sims=PLAYOUTS * int(samples), top=top, eta=eta), seconds)
        self.players = players_of(params)

    def mirror(self, env):
        if env.spec.n_players != self.players:
            raise ValueError(f"this bot knows Dominion for {self.players}, not {env.spec.n_players}")
        return env.game                      # already in Rust, and only read
