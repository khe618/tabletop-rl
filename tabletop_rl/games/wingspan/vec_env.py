"""Batched Wingspan (``tabletop_rl.rl.vecenv.VecGameEnv``) over
``wingspan_core.VecEnv``: the same games, observations, masks, rewards and options
as ``WingspanEnv``, and a seed deals the same game in both."""

from __future__ import annotations

from typing import Mapping, Sequence

import numpy as np
import wingspan_core as _wc

from tabletop_rl.rl.env import EnvSpec

from .env import BOTS, CATEGORIES, MARGIN_CLIP, MARGIN_COEF, N_PLAYERS, WingspanEnv, game_log


class WingspanVecEnv:
    """``n_envs`` games stepped in Rust; slot ``i`` starts from seed ``seed + i``."""

    name = WingspanEnv.name
    scripted_names = BOTS
    eval_opponents = WingspanEnv.eval_opponents

    def __init__(self, n_envs: int, seed: int = 0, strong_birds: bool | str = "mix",
                 margin_coef: float = MARGIN_COEF, margin_clip: float = MARGIN_CLIP, n_players: int = N_PLAYERS):
        if n_players != N_PLAYERS:
            raise ValueError("Wingspan supports 2 players only")
        v = _wc.VecEnv(int(n_envs), seed=int(seed), strong_birds=strong_birds,
                       margin_coef=float(margin_coef), margin_clip=float(margin_clip))
        self._v = v
        self.n_envs = int(n_envs)
        self.spec = EnvSpec(self.name, v.obs_dim, v.action_dim, N_PLAYERS)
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

    # for the training-only value network (rl/critic.py): the opponent's hand and bonus cards
    priv_dim: int = _wc.PRIV_DIM
    outcome_dim = N_PLAYERS * (len(CATEGORIES) + 1)

    def privileged(self, env_ids: np.ndarray, seats: np.ndarray) -> np.ndarray:
        out = np.empty((len(env_ids), self.priv_dim), np.uint8)
        self._v.privileged_into(out, env_ids, seats)
        return out

    def outcome(self, env_id: int) -> np.ndarray:
        """Final points by category and in total, scaled, one row per seat."""
        return np.array([[v / (100 if k == "total" else 30) for k, v in d.items()]
                         for d in self._v.scores(int(env_id))], np.float32)

    def score_breakdown(self, env_id: int) -> list[dict[str, int]]:
        return self._v.scores(int(env_id))

    def seed(self, env_id: int) -> int:
        return self._v.seed(int(env_id))

    def export_log(self, env_id: int, annotations: Mapping | None = None,
                   players: Sequence[str] | None = None) -> dict:
        v, e = self._v, int(env_id)
        over = bool(v.done([e])[0])
        return game_log(v.seed(e), v.strong_birds(e), v.action_history(e), annotations, players,
                        v.scores(e) if over else None, v.game(e).winners() if over else None)


VEC_ENV_FACTORY = WingspanVecEnv

__all__ = ["VEC_ENV_FACTORY", "WingspanVecEnv"]
