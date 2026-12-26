"""Patchwork, Uwe Rosenberg's game for two: buy patches and fill a quilt.

The rules are the published ones; the drawings and the wording are our own. The rules,
observations, scripted bots and tree search are in Rust (``rust/patchwork_core``);
``rust/patchwork_core/src/state.rs`` explains the rules. Here are the environment (``env.py``), the trained bot as a player (``agent.py``), what a move
cost in a game review (``analysis.py``), its training on tree search (``train.py``, torch) and
what the site shows (``plugin.py``).

There is no Python version of the rules, so without a ``patchwork_core`` that loads the game is
left out.
"""

try:
    from .env import ENV_FACTORY, PatchworkEnv
    from .plugin import PLUGIN, PatchworkPlugin
except ImportError as e:
    if getattr(e, "name", None) != "patchwork_core":     # there, but too old: say so
        import sys
        print(f"warning: Patchwork is left out: {e}", file=sys.stderr, flush=True)
    __all__ = []
else:
    AGENT_FACTORY = "tabletop_rl.games.patchwork.agent:from_file"
    ANALYSIS_FACTORY = "tabletop_rl.games.patchwork.analysis:Analyst"
    ENGINE = "patchwork_core"       # the module that a web page needs too (ui/browser.py)
    __all__ = ["AGENT_FACTORY", "ANALYSIS_FACTORY", "ENV_FACTORY", "PLUGIN", "PatchworkEnv", "PatchworkPlugin"]
