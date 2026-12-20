"""Game-agnostic reinforcement-learning tooling (environment interface, trainer,
evaluation). Must never import a specific game: games plug in through
``tabletop_rl.rl.env.make_env`` (see ``env.py``)."""

from .env import (
    EnvSpec, GameEnv, RolloutResult, available_envs, make_env, margin_rewards,
    placement_rewards, random_rollout,
)

from .vecenv import VecGameEnv, make_vec_env, resolve_vec

__all__ = ["VecGameEnv", "make_vec_env", "resolve_vec", "EnvSpec", "GameEnv", "RolloutResult", "available_envs", "make_env",
           "margin_rewards", "placement_rewards", "random_rollout"]
