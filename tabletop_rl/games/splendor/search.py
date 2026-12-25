"""Thinking ahead in Splendor: ``tabletop_rl.rl.search`` for each turn's main choice
(not for giving back gems, picking a noble or how to pay). Needs ``splendor_core``."""

from __future__ import annotations

from tabletop_rl.rl import search

from .engine import N_ACTIONS
from .env import OBS_DIM, OBS_LAYOUT
from .vec_env import SplendorVecEnv

_TURN = OBS_LAYOUT["phase"].start      # the first of the four phases


class Searcher(search.Searcher):
    def __init__(self, params, **kw):
        super().__init__(params, lambda k: SplendorVecEnv(k)._v, OBS_DIM, N_ACTIONS, lambda obs: obs[:, _TURN] > 0, **kw)
