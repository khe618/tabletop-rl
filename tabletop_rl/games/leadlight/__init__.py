"""Leadlight: fill a window with colored glass before the day is over.

An original game for two, built on the rules of the tile-laying classic Patchwork, with its
own theme, name, drawings and wording. The rules, observations, scripted bots and tree search
are in Rust (``rust/leadlight_core``); ``rust/leadlight_core/src/state.rs`` explains the rules.
Here are the environment (``env.py``), the trained bot as a player (``agent.py``), what a move
cost in a game review (``analysis.py``), its training on tree search (``train.py``, torch) and
what the site shows (``plugin.py``).

There is no Python version of the rules, so without a ``leadlight_core`` that loads the game is
left out.
"""

try:
    from .env import ENV_FACTORY, LeadlightEnv
    from .plugin import PLUGIN, LeadlightPlugin
except ImportError as e:
    if getattr(e, "name", None) != "leadlight_core":     # there, but too old: say so
        import sys
        print(f"warning: Leadlight is left out: {e}", file=sys.stderr, flush=True)
    __all__ = []
else:
    AGENT_FACTORY = "tabletop_rl.games.leadlight.agent:from_file"
    ANALYSIS_FACTORY = "tabletop_rl.games.leadlight.analysis:Analyst"
    __all__ = ["AGENT_FACTORY", "ANALYSIS_FACTORY", "ENV_FACTORY", "PLUGIN", "LeadlightEnv", "LeadlightPlugin"]
