"""Azul (the base game): take tiles, fill lines, and build a wall that scores.

The rules, observations, scripted bots and tree search are in Rust (``rust/azul_core``);
``rust/azul_core/src/state.rs`` explains the rules. Here are the environment (``env.py``,
``ENV_FACTORY``), the batched one (``vec_env.py``), what lets the site's bots think ahead
(``lookahead.py``), what a move cost in a game review (``analysis.py``), training on that search (``train.py``) and what the site shows
(``plugin.py``, ``PLUGIN``).

There is no Python version of the rules, so without an ``azul_core`` that loads the game is
left out.
"""

try:
    from .env import ENV_FACTORY, AzulEnv
except ImportError as e:
    if getattr(e, "name", None) != "azul_core":     # there, but too old: say so
        import sys
        print(f"warning: Azul is left out: {e}", file=sys.stderr, flush=True)
    __all__ = []
else:
    from .plugin import PLUGIN, AzulPlugin

    VEC_ENV_FACTORY = "tabletop_rl.games.azul.vec_env:AzulVecEnv"
    LOOKAHEAD_FACTORY = "tabletop_rl.games.azul.lookahead:Lookahead"
    ANALYSIS_FACTORY = "tabletop_rl.games.azul.analysis:Analyst"
    ENGINE = "azul_core"       # the module that a web page needs too (ui/browser.py)
    __all__ = ["ANALYSIS_FACTORY", "ENV_FACTORY", "LOOKAHEAD_FACTORY", "PLUGIN", "VEC_ENV_FACTORY",
               "AzulEnv", "AzulPlugin"]
