"""Dominion, the base game for two to four: build a deck card by card, and end with the most points.

The original rules and cards of the second edition, in our own words and with our own
drawings. The rules, observations and scripted bots are in Rust (``rust/dominion_core``);
``rust/dominion_core/src/state.rs`` explains the rules and ``cards.rs`` has the cards. Here
are the environment (``env.py``), the batched one for training (``vec_env.py``), thinking ahead
(``search.py``, ``lookahead.py``), what a move cost in a game review (``analysis.py``) and what
the site shows (``plugin.py``).

There is no Python version of the rules, so without a ``dominion_core`` that loads the game is
left out.
"""

try:
    from .env import ENV_FACTORY, DominionEnv
    from .plugin import PLUGIN, DominionPlugin
except ImportError as e:
    if getattr(e, "name", None) != "dominion_core":     # there, but too old: say so
        import sys
        print(f"warning: Dominion is left out: {e}", file=sys.stderr, flush=True)
    __all__ = []
else:
    VEC_ENV_FACTORY = "tabletop_rl.games.dominion.vec_env:DominionVecEnv"
    LOOKAHEAD_FACTORY = "tabletop_rl.games.dominion.lookahead:Lookahead"
    ANALYSIS_FACTORY = "tabletop_rl.games.dominion.analysis:Analyst"
    ENGINE = "dominion_core"       # the module that a web page needs too (ui/browser.py)
    __all__ = ["ANALYSIS_FACTORY", "ENV_FACTORY", "LOOKAHEAD_FACTORY", "PLUGIN", "DominionEnv", "DominionPlugin",
               "VEC_ENV_FACTORY"]
