"""7 Wonders (2nd edition) adapter for the game-agnostic tooling.

``PLUGIN`` is the replay-viewer plugin (see ``replay_plugin.py``);
``ENV_FACTORY`` builds the training environment (``env.SevenWondersEnv``);
``VEC_ENV_FACTORY`` names the batched Rust environment (``vec_env.py``,
imported only when used: it needs the ``wonders_core`` extension);
``LOOKAHEAD_FACTORY`` names what lets the site's bots think ahead (same rule);
``ANALYSIS_FACTORY`` names what works out the cost of each move for reviews (same rule).
"""

from .env import ENV_FACTORY, SevenWondersEnv
from .replay_plugin import PLUGIN, SevenWondersPlugin

VEC_ENV_FACTORY = "tabletop_rl.games.seven_wonders.vec_env:SevenWondersVecEnv"
LOOKAHEAD_FACTORY = "tabletop_rl.games.seven_wonders.lookahead:Lookahead"
ANALYSIS_FACTORY = "tabletop_rl.games.seven_wonders.analysis:Analyst"
ENGINE = "wonders_core"       # the module that a web page needs too (ui/browser.py)

__all__ = ["ANALYSIS_FACTORY", "ENV_FACTORY", "LOOKAHEAD_FACTORY", "PLUGIN", "SevenWondersEnv", "SevenWondersPlugin", "VEC_ENV_FACTORY"]
