"""Splendor (the base game): collect gems, buy cards that make the next ones
cheaper, and be the first to 15 points.

``engine.py`` has the rules (``data/cards.json`` the cards and nobles), ``env.py`` the
training environment (``ENV_FACTORY``), ``bots.py`` the scripted bots and ``plugin.py``
what the site shows (``PLUGIN``). ``VEC_ENV_FACTORY`` names the batched environment for
training (``vec_env.py``) and ``LOOKAHEAD_FACTORY`` what lets the site's bots think ahead
(``lookahead.py``), ``ANALYSIS_FACTORY`` what a move cost in a review (``analysis.py``): all need the ``splendor_core`` module (``rust/splendor_core``).
Everything else is Python and numpy.
"""

from .env import ENV_FACTORY, SplendorEnv
from .plugin import PLUGIN, SplendorPlugin

VEC_ENV_FACTORY = "tabletop_rl.games.splendor.vec_env:SplendorVecEnv"
LOOKAHEAD_FACTORY = "tabletop_rl.games.splendor.lookahead:Lookahead"
ANALYSIS_FACTORY = "tabletop_rl.games.splendor.analysis:Analyst"
ENGINE = "splendor_core"       # the module that a web page needs too (ui/browser.py)

__all__ = ["ANALYSIS_FACTORY", "ENV_FACTORY", "LOOKAHEAD_FACTORY", "VEC_ENV_FACTORY", "SplendorEnv", "SplendorPlugin", "PLUGIN"]
