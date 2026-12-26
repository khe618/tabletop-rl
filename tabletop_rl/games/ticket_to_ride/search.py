"""Thinking ahead in Ticket to Ride: ``tabletop_rl.rl.search``. Needs ``ttr_core``."""

from __future__ import annotations

from tabletop_rl.rl import search

from .engine import N_ACTIONS
from .env import OBS_DIM, OBS_LAYOUT
from .vec_env import TicketToRideVecEnv

_PHASE = OBS_LAYOUT["phase"]           # setup, turn, second card, choosing tickets
HINT = 8.0     # how strongly the tickets guessed for the others follow their routes (docs/experiments/ttr-05)


def copies(k: int):
    """A Rust ``VecEnv`` for ``k`` copies of a game (``fork``), in which the others hold tickets
    that fit the routes they have built. With any tickets at all, they would seem to be failing them."""
    v = TicketToRideVecEnv(k)._v
    v.hint = HINT
    return v


class Searcher(search.Searcher):
    def __init__(self, params, **kw):
        super().__init__(params, copies, OBS_DIM, N_ACTIONS, lambda obs: obs[:, _PHASE].any(1), **kw)
