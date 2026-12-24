"""Lantern Lines, an original three-player railway game: collect cargo, build tracks
across an island, join the towns on your secret contracts.

``engine.py`` has the rules (``data/map.json`` the island), ``env.py`` the training
environment (``ENV_FACTORY``), ``bots.py`` the scripted bots and ``plugin.py`` what the
site shows (``PLUGIN``). It is all Python and numpy: no native module.
"""

from .env import ENV_FACTORY, LanternLinesEnv
from .plugin import PLUGIN, LanternLinesPlugin

__all__ = ["ENV_FACTORY", "LanternLinesEnv", "LanternLinesPlugin", "PLUGIN"]
