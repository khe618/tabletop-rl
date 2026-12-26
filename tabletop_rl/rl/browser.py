"""Bots that think in the player's browser: what their game's engine there reads
(``rust/browser``; ``ui/play.py`` says how a game offers it)."""

from __future__ import annotations

import numpy as np


def network_file(layers: list[tuple[np.ndarray, np.ndarray]]) -> bytes:
    """The (weights, biases) of each layer: how many layers, the inputs and outputs of each, then
    the numbers as 16-bit floats, which play as well as 32-bit ones at half the size."""
    head = np.array([len(layers), *(n for w, _ in layers for n in w.shape)], dtype="<u4")
    return head.tobytes() + b"".join(np.asarray(x, dtype="<f2").tobytes() for wb in layers for x in wb)
