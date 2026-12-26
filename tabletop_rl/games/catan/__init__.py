"""Catan: settle an island of hexes, trade for what you lack, and be the first to ten points.

The base game by Klaus Teuber for four, with the original rules and this site's own drawings and words. The
rules, observations and scripted bots are in Rust (``rust/catan_core``);
``rust/catan_core/src/state.rs`` explains the rules and ``board.rs`` has the island. Here are the environment (``env.py``), the batched one for training
(``vec_env.py``), thinking ahead (``search.py``, ``lookahead.py``), what a move cost in a game
review (``analysis.py``) and what the site shows (``plugin.py``).

There is no Python version of the rules, so without a ``catan_core`` that loads the game is
left out.
"""

try:
    from .env import ENV_FACTORY, CatanEnv
    from .plugin import PLUGIN, CatanPlugin
except ImportError as e:
    if getattr(e, "name", None) != "catan_core":     # there, but too old: say so
        import sys
        print(f"warning: Catan is left out: {e}", file=sys.stderr, flush=True)
    __all__ = []
else:
    VEC_ENV_FACTORY = "tabletop_rl.games.catan.vec_env:CatanVecEnv"
    LOOKAHEAD_FACTORY = "tabletop_rl.games.catan.lookahead:Lookahead"
    ANALYSIS_FACTORY = "tabletop_rl.games.catan.analysis:Analyst"
    ENGINE = "catan_core"       # the module that a web page needs too (ui/browser.py)
    __all__ = ["ANALYSIS_FACTORY", "ENV_FACTORY", "LOOKAHEAD_FACTORY", "PLUGIN", "CatanEnv", "CatanPlugin",
               "VEC_ENV_FACTORY"]
