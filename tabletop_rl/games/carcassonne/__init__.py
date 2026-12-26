"""Carcassonne: lay tiles to grow cities, roads and fields, and place meeples on them.

The base game by Klaus-Jürgen Wrede with its original rules, fields included, and our own
drawings and wording. The rules, the scripted bots and the network are in Rust
(``rust/carcassonne_core``); ``env.py`` has the environment, ``agent.py`` the trained bot as
a player, ``analysis.py`` win chances and what a move cost for game reviews, ``train.py`` its
trainer (torch) and ``plugin.py`` what the site shows. There is no Python version of the
rules, so without a module that loads the game is left out.
"""

try:
    from .env import ENV_FACTORY, CarcassonneEnv
    from .plugin import PLUGIN, CarcassonnePlugin
except ImportError as e:
    if getattr(e, "name", None) != "carcassonne_core":     # there, but too old: say so
        import sys
        print(f"warning: Carcassonne is left out: {e}", file=sys.stderr, flush=True)
    __all__ = []
else:
    AGENT_FACTORY = "tabletop_rl.games.carcassonne.agent:from_file"
    ANALYSIS_FACTORY = "tabletop_rl.games.carcassonne.analysis:Analyst"
    ENGINE = "carcassonne_core"       # the module that a web page needs too (ui/browser.py)
    __all__ = ["AGENT_FACTORY", "ANALYSIS_FACTORY", "ENV_FACTORY", "PLUGIN", "CarcassonneEnv", "CarcassonnePlugin"]
