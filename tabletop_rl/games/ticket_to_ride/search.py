"""Thinking ahead in Ticket to Ride: ``tabletop_rl.rl.search``. Needs ``ttr_core``."""

from __future__ import annotations

from tabletop_rl.rl import search

from .engine import N_ACTIONS
from .env import OBS_DIM, OBS_LAYOUT
from .vec_env import TicketToRideVecEnv

_PHASE = OBS_LAYOUT["phase"]           # setup, turn, second card, choosing tickets


class Searcher(search.Searcher):
    def __init__(self, params, **kw):
        super().__init__(params, lambda k: TicketToRideVecEnv(k)._v, OBS_DIM, N_ACTIONS,
                         lambda obs: obs[:, _PHASE].any(1), **kw)
