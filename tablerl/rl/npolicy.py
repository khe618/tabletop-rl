"""Numpy-only policy forward pass, used by rollout workers.

Workers never import torch (memory: each torch import costs hundreds of MB).
The learner exports its weights with ``policy.PolicyNet.numpy_params()`` into
the plain-dict format below, and workers run this forward pass on batches.

Params format (all float32)::

    {"trunk": [(W0, b0), (W1, b1), ...],   # W: (in, out); ReLU after each
     "pi": (Wp, bp),                         # (hidden, action_dim)
     "v":  (Wv, bv)}                         # (hidden, 1)
"""

from __future__ import annotations

import numpy as np

MASK_VALUE = -1e9   # logit of an illegal action (finite, so no NaNs anywhere)


def forward(params: dict, obs: np.ndarray, mask: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """``(masked_logits (n, A) float32, value (n,) float32)``."""
    h = np.asarray(obs, dtype=np.float32)
    for W, b in params["trunk"]:
        h = h @ W
        h += b
        np.maximum(h, 0.0, out=h)
    Wp, bp = params["pi"]
    logits = h @ Wp
    logits += bp
    logits = np.where(mask, logits, np.float32(MASK_VALUE))
    Wv, bv = params["v"]
    value = (h @ Wv + bv)[:, 0]
    return logits, value


def log_softmax(logits: np.ndarray) -> np.ndarray:
    z = logits - logits.max(axis=1, keepdims=True)
    return z - np.log(np.exp(z).sum(axis=1, keepdims=True))


def sample(logits: np.ndarray, rng: np.random.Generator) -> tuple[np.ndarray, np.ndarray]:
    """Sample one action per row (Gumbel-max) from masked logits.
    Returns ``(actions int64, log-probs float32)``. Illegal actions carry
    ``MASK_VALUE`` and can never win against a finite legal logit."""
    g = rng.gumbel(size=logits.shape).astype(np.float32)
    a = np.argmax(logits + g, axis=1)
    lp = log_softmax(logits)
    return a, lp[np.arange(len(a)), a].astype(np.float32)


def greedy(logits: np.ndarray) -> np.ndarray:
    return np.argmax(logits, axis=1)


def probs(logits: np.ndarray) -> np.ndarray:
    return np.exp(log_softmax(logits))
