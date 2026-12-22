"""Numpy-only policy forward pass, used by rollout workers.

Workers never import torch (memory: each torch import costs hundreds of MB).
The learner exports its weights with ``policy.PolicyNet.numpy_params()`` into
the plain-dict format below, and workers run this forward pass on batches.

Params format (all float32)::

    {"trunk": [(W0, b0), (W1, b1), ...],   # W: (in, out); ReLU after each
     "pi": (Wp, bp),                         # (hidden, action_dim)
     "v":  (Wv, bv)}                         # (hidden, 1)

Residual networks add ``"blocks": [((g, b), (Wa, ba), (Wb, bb)), ...]`` and
``"norm": (g, b)`` (layer-norm gain and bias); the last trunk layer then has no
ReLU of its own, each block adds ``relu(norm(h) Wa) Wb``, and a final norm +
ReLU precedes the heads.
"""

from __future__ import annotations

import numpy as np

MASK_VALUE = -1e9   # logit of an illegal action (finite, so no NaNs anywhere)


def _norm(h: np.ndarray, gb: tuple) -> np.ndarray:
    x = h - h.mean(axis=1, keepdims=True)
    x /= np.sqrt(np.einsum("ij,ij->i", x, x)[:, None] / x.shape[1] + 1e-5)
    x *= gb[0]
    x += gb[1]
    return x


def forward(params: dict, obs: np.ndarray, mask: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """``(masked_logits (n, A) float32, value (n,) float32)``."""
    h = np.asarray(obs, dtype=np.float32)
    blocks = params.get("blocks")
    last = len(params["trunk"]) - 1
    for i, (W, b) in enumerate(params["trunk"]):
        h = h @ W
        h += b
        if not blocks or i < last:
            np.maximum(h, 0.0, out=h)
    if blocks:
        for gb, (Wa, ba), (Wb, bb) in blocks:
            x = _norm(h, gb) @ Wa
            x += ba
            np.maximum(x, 0.0, out=x)
            h += x @ Wb
            h += bb
        h = np.maximum(_norm(h, params["norm"]), 0.0)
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
