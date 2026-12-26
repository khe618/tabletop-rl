"""Terraforming Mars: make a planet livable, card by card.

The published base game for two to five players: its rules, its 208 project cards, its corporations and
the Tharsis map, with drawings and wording of our own. (The game for one is there too, but the site
doesn't offer it.) The rules, observations and scripted bots are in Rust (``rust/terraforming_mars_core``);
``rust/terraforming_mars_core/src/state.rs`` explains the rules and ``cards.rs`` has the cards. Here
are the environment (``env.py``), the batched one for training (``vec_env.py``), thinking ahead
(``search.py``, ``lookahead.py``), what a move cost in a game review (``analysis.py``) and what
the site shows (``plugin.py``).

There is no Python version of the rules, so without a ``terraforming_mars_core`` that loads the game is
left out.
"""

try:
    from .env import ENV_FACTORY, TerraformingMarsEnv
    from .plugin import PLUGIN, TerraformingMarsPlugin
except ImportError as e:
    if getattr(e, "name", None) != "terraforming_mars_core":     # there, but too old: say so
        import sys
        print(f"warning: Terraforming Mars is left out: {e}", file=sys.stderr, flush=True)
    __all__ = []
else:
    VEC_ENV_FACTORY = "tabletop_rl.games.terraforming_mars.vec_env:TerraformingMarsVecEnv"
    LOOKAHEAD_FACTORY = "tabletop_rl.games.terraforming_mars.lookahead:Lookahead"
    ANALYSIS_FACTORY = "tabletop_rl.games.terraforming_mars.analysis:Analyst"
    ENGINE = "terraforming_mars_core"       # the module that a web page needs too (ui/browser.py)
    __all__ = ["ANALYSIS_FACTORY", "ENGINE", "ENV_FACTORY", "LOOKAHEAD_FACTORY", "PLUGIN", "TerraformingMarsEnv", "TerraformingMarsPlugin",
               "VEC_ENV_FACTORY"]
