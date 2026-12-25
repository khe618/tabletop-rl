"""Batched Chalkwater (``tabletop_rl.rl.vecenv.VecGameEnv``) over ``chalkwater_core.VecEnv``."""

from __future__ import annotations

from typing import Mapping, Sequence

import numpy as np
import chalkwater_core as _sc

from tabletop_rl.rl.env import EnvSpec

from .env import MARGIN_CLIP, MARGIN_COEF, N_ACTIONS, N_PLAYERS, OBS_DIM, ChalkwaterEnv, game_log


class ChalkwaterVecEnv:
    """``n_envs`` games; slot ``i`` starts from seed ``seed + i``."""

    name = ChalkwaterEnv.name
    scripted_names = ChalkwaterEnv.scripted_names
    eval_opponents = ChalkwaterEnv.eval_opponents

    def __init__(self, n_envs: int, seed: int = 0, margin_coef: float = MARGIN_COEF, margin_clip: float = MARGIN_CLIP,
                 n_players: int = N_PLAYERS):
        v = _sc.VecEnv(int(n_envs), int(seed), float(margin_coef), float(margin_clip), n_players=int(n_players))
        self._v = v
        self.n_envs = int(n_envs)
        self.spec = EnvSpec(self.name, OBS_DIM, N_ACTIONS, int(n_players))
        # the hot-loop calls go straight to the extension
        self.to_act = v.to_act
        self.observe_into = v.observe_into
        self.masks_into = v.masks_into
        self.step = v.step
        self.done = v.done
        self.rewards = v.rewards
        self.reset = v.reset

    def scripted_act(self, name: str, env_ids, seats, seed: int) -> np.ndarray:
        return self._v.bot_act(env_ids, seats, name, int(seed) & (2 ** 64 - 1))

    def score_breakdown(self, env_id: int) -> list[dict[str, int]]:
        return self._v.scores(int(env_id))

    def export_log(self, env_id: int, annotations: Mapping | None = None,
                   players: Sequence[str] | None = None) -> dict:
        v, e = self._v, int(env_id)
        return game_log(self.spec.n_players, v.seed(e), v.history(e), annotations, players, (v.scores(e), v.rewards(e)) if v.done([e])[0] else None)


VEC_ENV_FACTORY = ChalkwaterVecEnv
