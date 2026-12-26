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

``"items"`` (``ItemLayers`` below) is for games whose table holds sets of like things,
such as cards: each thing goes through the same weights wherever it lies, so the
network can't judge a card by its place, and what it learns about one place holds for all.
"""

from __future__ import annotations

import numpy as np

try:
    from dense_core import product      # in a web page, where numpy is slow at this (rust/dense_core)
except ImportError:
    WIDE = 1000

    def product(x: np.ndarray, w: np.ndarray) -> np.ndarray:
        """``x @ w``. A wide ``x`` is an observation, which is mostly zeros, and in the same
        places for copies of one game: columns with nothing in them are left out."""
        if len(w) >= WIDE:
            some = np.flatnonzero(x.any(0))
            if 2 * len(some) < len(w):
                return x[:, some] @ w[some]
        return x @ w

MASK_VALUE = -1e9   # logit of an illegal action (finite, so no NaNs anywhere)


def _norm(h: np.ndarray, gb: tuple) -> np.ndarray:
    x = h - h.mean(axis=1, keepdims=True)
    x /= np.sqrt(np.einsum("ij,ij->i", x, x)[:, None] / x.shape[1] + 1e-5)
    x *= gb[0]
    x += gb[1]
    return x


def _items_in(it: dict, obs: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """What the trunk reads (the rest of the observation, and each group's average and
    largest values), and all things: ``(things, n, width)``, group after group.

    ``it``: ``rest`` (columns outside the groups), ``ctx`` and ``mix`` and ``out`` (W, b),
    ``z`` (W), maybe ``own`` (each thing's own numbers), and ``groups``: ``(start, things, width, action starts), (W, b), (W, b)`` each."""
    n, rest = len(obs), obs[:, it["rest"]]
    about = product(rest, it["ctx"][0])
    about += it["ctx"][1]
    d, k_all = about.shape[1], sum(g[0][1] for g in it["groups"])
    if "own" in it:
        return _named_items_in(it, obs, rest, about, k_all)
    x, at = np.empty((k_all, n, d), np.float32), 0
    for (start, k, width, _), (W, b), _ in it["groups"]:
        own = obs[:, start:start + k * width].reshape(n, k, width).transpose(1, 0, 2).reshape(k * n, width)
        x[at:at + k] = product(own, W).reshape(k, n, d)
        x[at:at + k] += b
        at += k
    x += about
    np.maximum(x, 0.0, out=x)
    x = product(x.reshape(k_all * n, d), it["mix"][0])
    x += it["mix"][1]
    x = np.maximum(x, 0.0, out=x).reshape(k_all, n, d)
    parts, at = [rest], 0
    for (_, k, _, _), _, _ in it["groups"]:
        parts += [x[at:at + k].sum(0) / np.float32(k), x[at:at + k].max(0)]
        at += k
    return np.concatenate(parts, axis=1), x


def _named_items_in(it: dict, obs: np.ndarray, rest: np.ndarray, about: np.ndarray, k_all: int) -> tuple[np.ndarray, np.ndarray]:
    """The same for things with numbers of their own: those whose facts are all 0 are left out."""
    x, parts, at = np.zeros((k_all, len(obs), about.shape[1]), np.float32), [rest], 0
    for (start, k, width, _), (W, b), _ in it["groups"]:
        facts = obs[:, start:start + k * width].reshape(len(obs), k, width)
        row, i = np.nonzero(facts.any(axis=2))
        y = facts[row, i] @ W
        y += b
        y += about[row]
        y += it["own"][at + i]
        y = np.maximum(y, 0.0, out=y) @ it["mix"][0]
        y += it["mix"][1]
        x[at + i, row] = np.maximum(y, 0.0, out=y)
        parts += [x[at:at + k].sum(0) / np.float32(k), x[at:at + k].max(0)]
        at += k
    return np.concatenate(parts, axis=1), x


def _items_out(it: dict, h: np.ndarray, x: np.ndarray, logits: np.ndarray) -> None:
    """Each thing's own actions, from the thing and the trunk's view of everything."""
    n, d, at = len(h), x.shape[2], 0
    view = product(h, it["z"])
    view += it["out"][1]
    for (_, k, _, acts), _, (W, b) in it["groups"]:
        if acts:
            y = product(x[at:at + k].reshape(k * n, d), it["out"][0]).reshape(k, n, d)
            y += view
            y = (product(np.maximum(y, 0.0, out=y).reshape(k * n, d), W) + b).reshape(k, n, -1)
            for j, a in enumerate(acts):
                logits[:, a:a + k] = y[:, :, j].T
        at += k


def obs_dim(params: dict) -> int:
    """How long the observations are that this network reads."""
    it = params.get("items")
    if it:
        return len(it["rest"]) + sum(k * width for (_, k, width, _), _, _ in it["groups"])
    return params["trunk"][0][0].shape[0]


def forward(params: dict, obs: np.ndarray, mask: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """``(masked_logits (n, A) float32, value (n,) float32)``."""
    h = np.asarray(obs, dtype=np.float32)
    items = params.get("items")
    if items:
        h, things = _items_in(items, h)
    blocks = params.get("blocks")
    last = len(params["trunk"]) - 1
    for i, (W, b) in enumerate(params["trunk"]):
        h = product(h, W)
        h += b
        if not blocks or i < last:
            np.maximum(h, 0.0, out=h)
    if blocks:
        for gb, (Wa, ba), (Wb, bb) in blocks:
            x = product(_norm(h, gb), Wa)
            x += ba
            np.maximum(x, 0.0, out=x)
            h += product(x, Wb)
            h += bb
        h = np.maximum(_norm(h, params["norm"]), 0.0)
    Wp, bp = params["pi"]
    logits = product(h, Wp)
    logits += bp
    if items:
        _items_out(items, h, things, logits)
    logits = np.where(mask, logits, np.float32(MASK_VALUE))
    Wv, bv = params["v"]
    value = (product(h, Wv) + bv)[:, 0]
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
