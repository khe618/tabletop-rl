"""7 Wonders (2nd edition) adapter for the game-agnostic tooling.

``PLUGIN`` is the replay-viewer plugin (see ``replay_plugin.py``). The
``GameEnv`` adapter for training will live next to it.
"""

from .replay_plugin import PLUGIN, SevenWondersPlugin

__all__ = ["PLUGIN", "SevenWondersPlugin"]
