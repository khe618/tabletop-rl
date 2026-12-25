"""Batched Ticket to Ride (``tabletop_rl.rl.vecenv.VecGameEnv``) over ``ttr_core.VecEnv``:
the same deals, observations, masks, rewards and scripted bots as ``TicketToRideEnv``
(``tests/test_rust_ttr.py`` compares them), so its logs replay in Python."""

from __future__ import annotations

import os
from typing import Mapping, Sequence

import numpy as np
import ttr_core as _tc

from tabletop_rl.rl.env import EnvSpec

from .engine import N_ACTIONS, N_PLAYERS
from .env import MARGIN_CLIP, MARGIN_COEF, OBS_DIM, TicketToRideEnv, game_log

if (_tc.OBS_DIM, _tc.N_ACTIONS) != (OBS_DIM, N_ACTIONS):
    raise ImportError("ttr_core is out of date: rebuild it (rust/ttr_core/README.md)")


class TicketToRideVecEnv:
    """``n_envs`` games stepped in Rust; slot ``i`` starts from seed ``seed + i``."""

    name = TicketToRideEnv.name
    scripted_names = TicketToRideEnv.scripted_names
    eval_opponents = TicketToRideEnv.eval_opponents

    def __init__(self, n_envs: int, seed: int = 0, margin_coef: float = MARGIN_COEF,
                 margin_clip: float = MARGIN_CLIP, n_players: int = N_PLAYERS):
        if n_players != N_PLAYERS:
            raise ValueError("this environment is for 3 players")
        v = _tc.VecEnv(int(n_envs), int(seed), float(margin_coef), float(margin_clip),
                       float(os.environ.get("TTR_NUDGE") or 0))
        self._v = v
        self.n_envs = int(n_envs)
        self.spec = EnvSpec(self.name, OBS_DIM, N_ACTIONS, N_PLAYERS)
        # the hot-loop calls go straight to the extension
        self.to_act = v.to_act
        self.observe_into = v.observe_into
        self.masks_into = v.masks_into
        self.step = v.step
        self.done = v.done
        self.rewards = v.rewards
        self.reset = v.reset

    def scripted_act(self, name: str, env_ids, seats, seed: int) -> np.ndarray:
        if name not in self.scripted_names:
            raise ValueError(f"unknown scripted bot {name!r}; have {self.scripted_names}")
        return self._v.bot_act(env_ids, seats, name, int(seed) & (2 ** 64 - 1))

    def score_breakdown(self, env_id: int) -> list[dict[str, int]]:
        return self._v.scores(int(env_id))

    def export_log(self, env_id: int, annotations: Mapping | None = None,
                   players: Sequence[str] | None = None) -> dict:
        v, e = self._v, int(env_id)
        return game_log(v.seed(e), v.history(e), annotations, players, v.scores(e) if v.done([e])[0] else None)


VEC_ENV_FACTORY = TicketToRideVecEnv

__all__ = ["VEC_ENV_FACTORY", "TicketToRideVecEnv"]
