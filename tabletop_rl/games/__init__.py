"""Game implementations for the game-agnostic tooling (replay viewer, later the
trainer).

Each subpackage is one game. A subpackage that exposes ``PLUGIN`` (an object
following ``tabletop_rl.ui.plugins.GamePlugin``) is picked up automatically by the
replay viewer; nothing outside the subpackage needs to know the game exists.
"""
