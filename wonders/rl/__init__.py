"""Game-agnostic reinforcement-learning tooling (environment interface, trainer,
evaluation). Must never import a specific game: games plug in through
``wonders.rl.env.make_env`` (see ``env.py``)."""

from .env import (
    EnvSpec, GameEnv, RolloutResult, available_envs, make_env, margin_rewards,
    placement_rewards, random_rollout,
)

__all__ = ["EnvSpec", "GameEnv", "RolloutResult", "available_envs", "make_env",
           "margin_rewards", "placement_rewards", "random_rollout"]
