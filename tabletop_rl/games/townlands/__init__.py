"""Townlands: lay tiles to grow towns, lanes and meadows, and settle folk on them.

An original game built on the rules of the tile-laying classic Carcassonne, with its own
name, drawings and wording. The rules, the scripted bots and the network are in Rust
(``rust/townlands_core``); ``env.py`` has the environment, ``agent.py`` the trained bot as
a player, ``train.py`` its trainer (torch) and ``plugin.py`` what the site shows. There is
no Python version of the rules, so without a module that loads the game is left out.
"""

try:
    from .env import ENV_FACTORY, TownlandsEnv
    from .plugin import PLUGIN, TownlandsPlugin
except ImportError as e:
    if getattr(e, "name", None) != "townlands_core":     # there, but too old: say so
        import sys
        print(f"warning: Townlands is left out: {e}", file=sys.stderr, flush=True)
    __all__ = []
else:
    AGENT_FACTORY = "tabletop_rl.games.townlands.agent:from_file"
    __all__ = ["AGENT_FACTORY", "ENV_FACTORY", "PLUGIN", "TownlandsEnv", "TownlandsPlugin"]
