"""Thinking ahead in Wingspan: ``tabletop_rl.rl.search`` for the questions of a turn and of setup.

Matches, one seat of A against B in the others:

    python -m tabletop_rl.rl.search --game wingspan --players 2 --a models/wingspan-v1/latest.npz \\
        --a-sims 16 --a-horizon 4 --a-eta 100 --b models/wingspan-v1/latest.npz --games 1000
"""

from __future__ import annotations

import numpy as np
import wingspan_core as _wc

from tabletop_rl.rl import search
from tabletop_rl.rl.npolicy import obs_dim

from .env import DECISIONS, PLAYER_COUNTS, env_spec, obs_layout

HORIZON = 4        # of the player's own turns


def players_of(params: dict) -> int:
    """How many play in the games that a network was made for."""
    return {env_spec(n).obs_dim: n for n in PLAYER_COUNTS}[obs_dim(params)]


class Searcher(search.Searcher):
    """``skip``: questions (``env.DECISIONS``) that keep the network's answer. ``horizon`` counts
    whole turns, not questions. ``n_players``: read off the weights if left out."""

    def __init__(self, params, n_players: int | None = None, horizon: int | None = HORIZON,
                 skip: tuple[str, ...] = (), **kw):
        n = n_players or players_of(params)
        spec, asked = env_spec(n), obs_layout(n)["decision"]
        turn = asked.start + DECISIONS.index("turn")
        on = np.array([d not in skip for d in DECISIONS])
        super().__init__(params, lambda k: _wc.VecEnv(k, n_players=n), spec.obs_dim, spec.action_dim,
                         lambda obs: on[obs[:, asked].argmax(1)], horizon=horizon, n_players=n,
                         clock=lambda obs: obs[:, turn] > 0, **kw)
