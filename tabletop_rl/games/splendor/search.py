"""Thinking ahead in Splendor: ``tabletop_rl.rl.search`` for each turn's main choice
(not for giving back gems, picking a noble or how to pay). Needs ``splendor_core``."""

from __future__ import annotations

from tabletop_rl.rl import search

from .engine import N_ACTIONS
from .env import LAYOUTS, N
from .vec_env import SplendorVecEnv

_TURN = LAYOUTS[N].at["phase"].start      # the first of the four phases, with any number of players


class Searcher(search.Searcher):
    def __init__(self, params, n_players: int = N, **kw):
        super().__init__(params, lambda k: SplendorVecEnv(k, n_players=n_players)._v, LAYOUTS[n_players].dim, N_ACTIONS,
                         lambda obs: obs[:, _TURN] > 0, n_players=n_players, **kw)
