"""7 Wonders (2nd edition) adapter for the game-agnostic tooling.

``PLUGIN`` is the replay-viewer plugin (see ``replay_plugin.py``);
``ENV_FACTORY`` builds the training environment (``env.SevenWondersEnv``).
"""

from .env import ENV_FACTORY, SevenWondersEnv
from .replay_plugin import PLUGIN, SevenWondersPlugin

__all__ = ["ENV_FACTORY", "PLUGIN", "SevenWondersEnv", "SevenWondersPlugin"]
