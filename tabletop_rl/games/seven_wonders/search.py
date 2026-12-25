"""7 Wonders names for the look-ahead in ``tabletop_rl/rl/search.py``."""

from __future__ import annotations

from tabletop_rl.rl import search as _search
from tabletop_rl.rl.npolicy import forward  # noqa: F401  (scripts import it from here)

from .env import OBS_DIM, SevenWondersEnv  # noqa: F401
from .vec_env import _wc

N_ACT = _wc.ACTION_SIZE


class Searcher(_search.Searcher):
    def __init__(self, params, **kw):
        super().__init__(SevenWondersEnv.name, params, **kw)
