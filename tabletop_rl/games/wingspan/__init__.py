"""Wingspan for two to five players, base game. The rules, observations and scripted bots are
in Rust (``rust/wingspan_core``); the card data is in ``data/``.

``ENV_FACTORY`` builds the training environment (``env.WingspanEnv``) and
``VEC_ENV_FACTORY`` names the batched one (``vec_env.py``); ``PLUGIN`` shows it on
the site (``replay_plugin.py``) and ``ANALYSIS_FACTORY`` works out win chances and what
a move cost for game reviews (``analysis.py``), and ``LOOKAHEAD_FACTORY`` is how its bots think ahead in live games
(``search.py``, ``lookahead.py``). All need the ``wingspan_core`` module. There is no
Python version of the rules, so without a module that loads none of the names
exists and the game is left out.
"""

try:
    from .env import ENV_FACTORY, WingspanEnv, replay
    from .replay_plugin import PLUGIN
except ImportError as e:
    if getattr(e, "name", None) != "wingspan_core":     # there, but too old: say so
        import sys
        print(f"warning: Wingspan is left out: {e}", file=sys.stderr, flush=True)
    __all__ = []
else:
    ANALYSIS_FACTORY = "tabletop_rl.games.wingspan.analysis:Analyst"
    LOOKAHEAD_FACTORY = "tabletop_rl.games.wingspan.lookahead:Lookahead"
    ENGINE = "wingspan_core"       # the module that a web page needs too (ui/browser.py)
    VEC_ENV_FACTORY = "tabletop_rl.games.wingspan.vec_env:WingspanVecEnv"
    __all__ = ["ANALYSIS_FACTORY", "ENV_FACTORY", "LOOKAHEAD_FACTORY", "PLUGIN", "VEC_ENV_FACTORY", "WingspanEnv", "replay"]
