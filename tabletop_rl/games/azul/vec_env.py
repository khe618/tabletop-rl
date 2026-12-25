"""Batched Azul (``tabletop_rl.rl.vecenv.VecGameEnv``) over ``azul_core.VecEnv``: the same
engine as ``AzulEnv``, so a seed deals the same game in both."""

from __future__ import annotations

from typing import Mapping, Sequence

import azul_core as _ac
import numpy as np

from tabletop_rl.rl.env import EnvSpec

from .env import BOTS, MARGIN_CLIP, MARGIN_COEF, N_PLAYERS, AzulEnv, game_log


class AzulVecEnv:
    """``n_envs`` games stepped in Rust; slot ``i`` starts from seed ``seed + i``."""

    name = AzulEnv.name
    scripted_names = BOTS
    eval_opponents = AzulEnv.eval_opponents

    def __init__(self, n_envs: int, seed: int = 0, margin_coef: float = MARGIN_COEF,
                 margin_clip: float = MARGIN_CLIP, n_players: int = N_PLAYERS):
        v = _ac.VecEnv(int(n_envs), int(seed), float(margin_coef), float(margin_clip), int(n_players))
        obs_dim, n_actions, _ = _ac.sizes(int(n_players))
        self._v = v
        self.n_envs = int(n_envs)
        self.spec = EnvSpec(self.name, obs_dim, n_actions, int(n_players))
        # the hot-loop calls go straight to the extension
        self.to_act = v.to_act
        self.observe_into = v.observe_into
        self.masks_into = v.masks_into
        self.step = v.step
        self.done = v.done
        self.rewards = v.rewards
        self.reset = v.reset

    def scripted_act(self, name: str, env_ids, seats, seed: int) -> np.ndarray:
        if name not in BOTS:
            raise ValueError(f"unknown scripted bot {name!r}; have {BOTS}")
        return self._v.bot_act(env_ids, seats, name, int(seed) & (2 ** 64 - 1))

    def score_breakdown(self, env_id: int) -> list[dict[str, int]]:
        return self._v.scores(int(env_id))

    def export_log(self, env_id: int, annotations: Mapping | None = None,
                   players: Sequence[str] | None = None) -> dict:
        v, e = self._v, int(env_id)
        return game_log(self.spec.n_players, v.seed(e), v.history(e), annotations, players,
                        v.scores(e) if v.done([e])[0] else None)


VEC_ENV_FACTORY = AzulVecEnv

__all__ = ["VEC_ENV_FACTORY", "AzulVecEnv"]
