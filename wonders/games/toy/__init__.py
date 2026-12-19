"""Toy 3-player sealed-bid game (see ``env.py``): the second ``GameEnv``
implementation, proving the trainer has no 7 Wonders dependency."""

from .env import ENV_FACTORY, ToyEnv

__all__ = ["ENV_FACTORY", "ToyEnv"]
