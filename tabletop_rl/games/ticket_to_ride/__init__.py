"""Ticket to Ride (the base game with the USA map): collect train
cards, claim routes, join the cities on your secret tickets.

``engine.py`` has the rules (``data/map.json`` the board), ``env.py`` the training
environment (``ENV_FACTORY``), ``bots.py`` the scripted bots and ``plugin.py`` what the
site shows (``PLUGIN``). It is all Python and numpy: no native module.
"""

from .env import ENV_FACTORY, TicketToRideEnv
from .plugin import PLUGIN, TicketToRidePlugin

__all__ = ["ENV_FACTORY", "TicketToRideEnv", "TicketToRidePlugin", "PLUGIN"]
