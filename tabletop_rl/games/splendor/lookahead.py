"""Thinking ahead in a live game of Splendor (``tabletop_rl.rl.lookahead``).
Importing this module needs ``splendor_core``."""

from __future__ import annotations

from tabletop_rl.rl import lookahead
from tabletop_rl.rl.npolicy import obs_dim

from .env import LAYOUTS
from .search import Searcher
from .vec_env import SplendorVecEnv, _sc

if not hasattr(_sc.VecEnv, "fork"):
    raise ImportError("splendor_core is older than VecEnv.fork; rebuild it")


class Lookahead(lookahead.Lookahead):
    """Playouts stop after three own moves and ask the network who is ahead, so each is short
    and there is time for twice the ``samples``. Better than playing to the end, and faster
    (docs/experiments/splendor-09). Moves that the network finds unlikely
    are tried too, as some of them turn out best (splendor-12). A player's
    browser has time for four times the samples, and with so many, six own moves beat three
    (docs/experiments/deeper-thinking.md)."""

    MORE = 4

    def __init__(self, params: dict, samples: int = 8, seconds: float = 1.5, top: int = 10,
                 min_prob: float = 0.003, eta: float = 40.0, horizon: int | None = 3):
        self.n = next(n for n, x in LAYOUTS.items() if x.dim == obs_dim(params))     # players
        self.horizon = horizon
        super().__init__(Searcher(params, self.n, sims=2 * int(samples), top=top, min_prob=min_prob, eta=eta,
                                  horizon=horizon), seconds)

    def in_page(self, worker: int = 0, workers: int = 1) -> None:
        super().in_page(worker, workers)
        self._search.horizon = self.horizon and 2 * self.horizon

    def mirror(self, env):
        v = SplendorVecEnv(1, n_players=self.n)._v
        v.reset(0, env.seed)               # a seed deals the same game in both engines
        for p, a in env.history:
            v.step([0], [p], [a])
        return v
