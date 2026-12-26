"""Thinking ahead in Ticket to Ride: ``tabletop_rl.rl.search``. Needs ``ttr_core``."""

from __future__ import annotations

from tabletop_rl.rl import search

from .convert import players_of
from .engine import N_ACTIONS, N_PLAYERS
from .env import OBS_LAYOUT, obs_dim
from .vec_env import TicketToRideVecEnv

_PHASE = OBS_LAYOUT["phase"]           # setup, turn, second card, choosing tickets (with any number of players)
HINT = 8.0     # how strongly the tickets guessed for the others follow their routes (docs/experiments/ttr-05)


def copies(k: int, n_players: int = N_PLAYERS):
    """A Rust ``VecEnv`` for ``k`` copies of a game (``fork``), in which the others hold tickets
    that fit the routes they have built. With any tickets at all, they would seem to be failing them."""
    v = TicketToRideVecEnv(k, n_players=n_players)._v
    v.hint = HINT
    return v


class Searcher(search.Searcher):
    """``n_players``: read off the weights if left out (3 if ``params`` is a function)."""

    def __init__(self, params, n_players: int | None = None, **kw):
        n = n_players or (N_PLAYERS if callable(params) else players_of(params))
        super().__init__(params, lambda k: copies(k, n), obs_dim(n), N_ACTIONS, lambda obs: obs[:, _PHASE].any(1),
                         n_players=n, **kw)
