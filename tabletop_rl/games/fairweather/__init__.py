"""Fairweather: settle a chain of islands, live by the weather, and trade for what you lack.

An original trading and settling game for three, with its own rules, name and drawings. The
rules, observations and scripted bots are in Rust (``rust/fairweather_core``);
``rust/fairweather_core/src/state.rs`` explains the rules and ``chart.rs`` has the map, the costs
and the orders. Here are the environment (``env.py``), the batched one for training
(``vec_env.py``), thinking ahead (``search.py``, ``lookahead.py``), what a move cost in a game
review (``analysis.py``) and what the site shows (``plugin.py``).

There is no Python version of the rules, so without a ``fairweather_core`` that loads the game is
left out.
"""

try:
    from .env import ENV_FACTORY, FairweatherEnv
    from .plugin import PLUGIN, FairweatherPlugin
except ImportError as e:
    if getattr(e, "name", None) != "fairweather_core":     # there, but too old: say so
        import sys
        print(f"warning: Fairweather is left out: {e}", file=sys.stderr, flush=True)
    __all__ = []
else:
    VEC_ENV_FACTORY = "tabletop_rl.games.fairweather.vec_env:FairweatherVecEnv"
    LOOKAHEAD_FACTORY = "tabletop_rl.games.fairweather.lookahead:Lookahead"
    ANALYSIS_FACTORY = "tabletop_rl.games.fairweather.analysis:Analyst"
    __all__ = ["ANALYSIS_FACTORY", "ENV_FACTORY", "LOOKAHEAD_FACTORY", "PLUGIN", "FairweatherEnv", "FairweatherPlugin",
               "VEC_ENV_FACTORY"]
