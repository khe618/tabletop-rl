"""Ticket to Ride (the base game with the USA map): collect train
cards, claim routes, join the cities on your secret tickets.

``engine.py`` has the rules (``data/map.json`` the board), ``env.py`` the training
environment (``ENV_FACTORY``), ``bots.py`` the scripted bots and ``plugin.py`` what the
site shows (``PLUGIN``). ``VEC_ENV_FACTORY`` names the batched environment for training
(``vec_env.py``) and ``LOOKAHEAD_FACTORY`` what lets the site's bots think ahead
(``lookahead.py``); both need the ``ttr_core`` module (``rust/ttr_core``). Everything else
is Python and numpy.
"""

from .env import ENV_FACTORY, TicketToRideEnv
from .plugin import PLUGIN, TicketToRidePlugin

VEC_ENV_FACTORY = "tabletop_rl.games.ticket_to_ride.vec_env:TicketToRideVecEnv"
LOOKAHEAD_FACTORY = "tabletop_rl.games.ticket_to_ride.lookahead:Lookahead"

__all__ = ["ENV_FACTORY", "LOOKAHEAD_FACTORY", "VEC_ENV_FACTORY", "TicketToRideEnv", "TicketToRidePlugin", "PLUGIN"]
