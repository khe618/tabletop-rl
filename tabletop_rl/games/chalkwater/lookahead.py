"""Thinking ahead in a live game of Chalkwater (``tabletop_rl.rl.lookahead``)."""

from __future__ import annotations

from tabletop_rl.rl import lookahead

from .search import Searcher

PLAYOUTS = 4            # for each sample the site asks for: a few days of Chalkwater are quick to play out


class Lookahead(lookahead.Lookahead):
    def __init__(self, params: dict, samples: int = 8, seconds: float = 1.5, top: int = 5, eta: float = 40.0):
        super().__init__(Searcher(params, sims=PLAYOUTS * int(samples), top=top, eta=eta), seconds)

    def mirror(self, env):
        return env.game                      # already in Rust, and only read
