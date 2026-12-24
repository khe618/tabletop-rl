"""Splendor (the base game): collect gems, buy cards that make the next ones
cheaper, and be the first to 15 points.

``engine.py`` has the rules (``data/cards.json`` the cards and nobles), ``env.py`` the
training environment (``ENV_FACTORY``), ``bots.py`` the scripted bots and ``plugin.py``
what the site shows (``PLUGIN``). It is all Python and numpy: no native module.
"""

from .env import ENV_FACTORY, SplendorEnv
from .plugin import PLUGIN, SplendorPlugin

__all__ = ["ENV_FACTORY", "SplendorEnv", "SplendorPlugin", "PLUGIN"]
