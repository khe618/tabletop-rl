"""Saltroad: build a caravan card by card, and bring home the most prestige.

An original deck-building game for two, with its own cards, rules, name and drawings. The
rules, observations and scripted bots are in Rust (``rust/saltroad_core``);
``rust/saltroad_core/src/state.rs`` explains the rules and ``cards.rs`` has the cards. Here
are the environment (``env.py``), the batched one for training (``vec_env.py``), thinking ahead
(``search.py``, ``lookahead.py``), what a move cost in a game review (``analysis.py``) and what
the site shows (``plugin.py``).

There is no Python version of the rules, so without a ``saltroad_core`` that loads the game is
left out.
"""

try:
    from .env import ENV_FACTORY, SaltroadEnv
    from .plugin import PLUGIN, SaltroadPlugin
except ImportError as e:
    if getattr(e, "name", None) != "saltroad_core":     # there, but too old: say so
        import sys
        print(f"warning: Saltroad is left out: {e}", file=sys.stderr, flush=True)
    __all__ = []
else:
    VEC_ENV_FACTORY = "tabletop_rl.games.saltroad.vec_env:SaltroadVecEnv"
    LOOKAHEAD_FACTORY = "tabletop_rl.games.saltroad.lookahead:Lookahead"
    ANALYSIS_FACTORY = "tabletop_rl.games.saltroad.analysis:Analyst"
    __all__ = ["ANALYSIS_FACTORY", "ENV_FACTORY", "LOOKAHEAD_FACTORY", "PLUGIN", "SaltroadEnv", "SaltroadPlugin",
               "VEC_ENV_FACTORY"]
