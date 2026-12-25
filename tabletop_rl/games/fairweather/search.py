"""Thinking ahead in Fairweather: ``tabletop_rl.rl.search`` for every decision. Matches:

    python -m tabletop_rl.rl.search --game fairweather --a models/fairweather-v1/latest.npz --a-sims 8 \\
        --a-horizon 12 --b models/fairweather-v1/latest.npz --games 400
"""

from __future__ import annotations

import numpy as np

from tabletop_rl.rl import search

from .env import MARGIN_CLIP, MARGIN_COEF, N_ACTIONS, OBS_DIM, _fc

HORIZON = 12       # of the player's own decisions, about three of its days


def make(n: int) -> _fc.VecEnv:
    return _fc.VecEnv(n, 0, MARGIN_COEF, MARGIN_CLIP)


class Searcher(search.Searcher):
    def __init__(self, params, horizon: int | None = HORIZON, **kw):
        super().__init__(params, make, OBS_DIM, N_ACTIONS, lambda obs: np.ones(len(obs), dtype=bool), horizon=horizon, **kw)
