"""Thinking ahead in a live game of Catan (``tabletop_rl.rl.lookahead``)."""

from __future__ import annotations

from tabletop_rl.rl import lookahead

from .search import HORIZON, Searcher

DEEP = {"horizon": 15, "eta": 30.0}


class Lookahead(lookahead.Lookahead):
    """With several workers, each makes as many play-outs as one alone would, and they are ``DEEP``: that
    wins more, but takes too long for one (docs/experiments/deeper-thinking.md)."""

    shares = True

    def __init__(self, params: dict, samples: int = 8, seconds: float = 1.5, top: int = 5, eta: float = 15.0):
        super().__init__(Searcher(params, sims=int(samples), top=top, eta=eta), seconds)
        self.usual = {"horizon": HORIZON, "eta": eta}

    def in_page(self, worker: int = 0, workers: int = 1) -> None:
        super().in_page(worker, workers)
        for k, v in (DEEP if workers > 1 else self.usual).items():
            setattr(self._search, k, v)

    def mirror(self, env):
        return env.game                      # already in Rust, and only read
