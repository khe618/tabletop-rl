"""Checkpoints as players (torch-free).

The trainer writes a numpy export (``.npz``) next to every ``.pt`` checkpoint
(``ckpt_XXXX.npz``, ``latest.npz``), so evaluation workers load weights without
importing torch. ``load_params`` reads an ``.npz`` directly; given a ``.pt`` it
uses the sibling ``.npz`` when there is one and otherwise falls back to torch
(main process only -- it also writes the ``.npz`` so the next load is cheap).

``.npz`` layout: ``trunk_W{i}``, ``trunk_b{i}``, ``pi_W``, ``pi_b``, ``v_W``,
``v_b`` (float32, ``npolicy`` format; residual networks also ``block{i}_*`` and
``norm_*``, networks with item layers ``items.*``, and ``extra.*``: more weights that only
the game's own code reads) and ``meta`` (a JSON string: ``net``,
``game``, ``env_kwargs``, ``iteration``, ``total_games``).

``PolicyAgent`` plays from numpy params: ``act(env, p, rng)`` (the scripted-bot
signature) and ``act_annotated`` which also returns what the replay viewer shows
as "bot thinking": ``{"probs": {action: p} over legal actions, "value": v}``.
"""

from __future__ import annotations

import io
import json
import os
from pathlib import Path
from typing import Any

import numpy as np

from .env import game_attr
from .npolicy import forward

NPZ_SUFFIX = ".npz"


# --------------------------------------------------------------------------- #
# Export / load
# --------------------------------------------------------------------------- #
def params_to_arrays(params: dict) -> dict[str, np.ndarray]:
    out = {}
    for i, (W, b) in enumerate(params["trunk"]):
        out[f"trunk_W{i}"], out[f"trunk_b{i}"] = W, b
    out["pi_W"], out["pi_b"] = params["pi"]
    out["v_W"], out["v_b"] = params["v"]
    for i, (gb, a, b) in enumerate(params.get("blocks") or ()):
        for name, (W, c) in zip(("norm", "a", "b"), (gb, a, b)):
            out[f"block{i}_{name}_W"], out[f"block{i}_{name}_b"] = W, c
    if params.get("blocks"):
        out["norm_W"], out["norm_b"] = params["norm"]
    out = {k: np.ascontiguousarray(v, dtype=np.float32) for k, v in out.items()}
    if params.get("items"):
        out.update((f"items.{k}", np.asarray(v)) for k, v in params["items"]["arrays"].items())
    out.update((f"extra.{k}", v) for k, v in params.get("extra", {}).items())
    return out


def arrays_to_params(z) -> dict:
    n = sum(1 for k in z.keys() if k.startswith("trunk_W"))
    f = lambda k: np.ascontiguousarray(z[k], dtype=np.float32)  # noqa: E731
    out = {"trunk": [(f(f"trunk_W{i}"), f(f"trunk_b{i}")) for i in range(n)],
           "pi": (f("pi_W"), f("pi_b")), "v": (f("v_W"), f("v_b"))}
    nb = sum(1 for k in z.keys() if k.startswith("block") and k.endswith("_a_W"))
    if nb:
        out["blocks"] = [tuple((f(f"block{i}_{m}_W"), f(f"block{i}_{m}_b")) for m in ("norm", "a", "b"))
                         for i in range(nb)]
        out["norm"] = (f("norm_W"), f("norm_b"))
    items = {k[6:]: np.array(z[k]) for k in z.keys() if k.startswith("items.")}
    if items:
        out["items"] = _items(items)
    extra = {k[6:]: np.ascontiguousarray(z[k], dtype=np.float32) for k in z.keys() if k.startswith("extra.")}
    if extra:
        out["extra"] = extra
    return out


def _items(arrays: dict[str, np.ndarray]) -> dict:
    """``ItemLayers``' weights by their torch names -> what ``npolicy`` reads (``arrays`` kept for saving)."""
    def wb(name):
        return np.array(arrays[f"{name}.weight"].T, dtype=np.float32, order="C"), arrays[f"{name}.bias"]
    groups = []
    for i, row in enumerate(arrays["table"].tolist()):
        groups.append(((*row[:3], [a for a in row[3:] if a >= 0]), wb(f"read.{i}"), wb(f"act.{i}")))
    return {"arrays": arrays, "rest": arrays["rest"], "ctx": wb("ctx"), "mix": wb("mix"), "out": wb("out"),
            "z": np.array(arrays["z.weight"].T, dtype=np.float32, order="C"), "groups": groups}


def save_npz(path: str | Path, params: dict, meta: dict | None = None) -> Path:
    """Write ``params`` (+ JSON ``meta``) atomically to ``path``."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "wb") as fh:   # a file handle: np.savez would append ".npz" to a name
        np.savez(fh, meta=np.array(json.dumps(meta or {})), **params_to_arrays(params))
    os.replace(tmp, path)
    return path


def load_npz(path: str | Path) -> tuple[dict, dict]:
    with np.load(path, allow_pickle=False) as z:
        meta = json.loads(str(z["meta"])) if "meta" in z.files else {}
        return arrays_to_params(z), meta


def params_to_state_dict(params: dict) -> dict:
    """The numpy parameters as ``PolicyNet.load_state_dict`` takes them (not for networks with item layers)."""
    import torch
    out = {}

    def put(name, pair):
        out[f"{name}.weight"] = torch.from_numpy(np.array(pair[0].T, order="C"))
        out[f"{name}.bias"] = torch.from_numpy(np.array(pair[1]))

    for i, pair in enumerate(params["trunk"]):
        put(f"trunk.{i}", pair)
    put("pi", params["pi"])
    put("v", params["v"])
    for i, block in enumerate(params.get("blocks") or ()):
        for name, pair in zip(("norm", "a", "b"), block):
            put(f"blocks.{i}.{name}", pair)
    if params.get("blocks"):
        put("norm", params["norm"])
    return out


def state_dict_to_params(sd: dict) -> dict:
    """``PolicyNet.state_dict()`` (torch tensors or arrays) -> numpy params."""
    def arr(k):
        v = sd[k]
        v = v.detach().float().cpu().numpy() if hasattr(v, "detach") else np.asarray(v)
        return np.asarray(v, dtype=np.float32)
    n = sum(1 for k in sd if k.startswith("trunk.") and k.endswith(".weight"))
    wb = lambda pre: (np.array(arr(f"{pre}.weight").T, order="C"), arr(f"{pre}.bias").copy())  # noqa: E731
    out = {"trunk": [wb(f"trunk.{i}") for i in range(n)], "pi": wb("pi"), "v": wb("v")}
    nb = sum(1 for k in sd if k.startswith("blocks.") and k.endswith(".a.weight"))
    if nb:       # (a layer norm's weight is a vector, which .T leaves as it is)
        out["blocks"] = [tuple(wb(f"blocks.{i}.{m}") for m in ("norm", "a", "b")) for i in range(nb)]
        out["norm"] = wb("norm")
    items = {k[6:]: sd[k] for k in sd if k.startswith("items.")}
    if items:
        out["items"] = _items({k: v.detach().cpu().numpy().copy() if hasattr(v, "detach") else np.asarray(v)
                               for k, v in items.items()})
    return out


def ckpt_meta(ck: dict) -> dict:
    cfg = ck.get("config") or {}
    return {"net": ck.get("net"), "game": cfg.get("game"), "env_kwargs": cfg.get("env_kwargs") or {},
            "iteration": ck.get("iteration"), "total_games": ck.get("total_games")}


def npz_path(path: str | Path) -> Path:
    return Path(path).with_suffix(NPZ_SUFFIX)


def load_params(path: str | Path, write_npz: bool = True) -> tuple[dict, dict]:
    """``(numpy params, meta)`` from a ``.npz`` or ``.pt`` checkpoint."""
    path = Path(path)
    if path.suffix == NPZ_SUFFIX:
        return load_npz(path)
    side = npz_path(path)
    if side.exists() and side.stat().st_mtime >= path.stat().st_mtime - 1:
        return load_npz(side)
    import torch   # fallback for checkpoints written before the npz export existed
    ck = torch.load(path, map_location="cpu", weights_only=False)
    params, meta = state_dict_to_params(ck["model"]), ckpt_meta(ck)
    if write_npz:
        try:
            save_npz(side, params, meta)
        except OSError:
            pass
    return params, meta


def load_agent(data: bytes, name: str) -> tuple[Any, dict]:
    """The player in an ``.npz`` file and the file's facts. A game whose bot isn't a policy
    network names its own ``AGENT_FACTORY``: ``factory(arrays, name)``. Such a player
    may have ``ahead(samples, seconds)``: itself, thinking ahead, with ``stats()``."""
    with np.load(io.BytesIO(data), allow_pickle=False) as z:
        meta = json.loads(str(z["meta"])) if "meta" in z.files else {}
        own = game_attr(meta.get("game"), "AGENT_FACTORY")
        return own(z, name) if own else PolicyAgent(arrays_to_params(z), greedy=True, name=name), meta


def thinking_ahead(agent: Any, game: str, samples: int, seconds: float) -> tuple[Any, Any]:
    """``agent`` of :func:`load_agent`, thinking ahead if the game offers it (``ahead``, or a
    ``LOOKAHEAD_FACTORY`` in its package), and what has its ``stats()`` (None: it doesn't)."""
    if hasattr(agent, "ahead"):           # the game's own kind of player
        deep = agent.ahead(samples, seconds)
        return deep, deep
    make = game_attr(game, "LOOKAHEAD_FACTORY")
    if make is None:
        return agent, None
    look = make(agent.params, samples, seconds)
    return PolicyAgent(agent.params, greedy=True, name=agent.name, think=look.think), look


def label_of(path: str | Path) -> str:
    """Short name of a checkpoint file: ``ckpt_0050``, ``latest``."""
    return Path(path).stem


# --------------------------------------------------------------------------- #
# Agent
# --------------------------------------------------------------------------- #
def _softmax_legal(logits: np.ndarray, legal: np.ndarray, temperature: float) -> np.ndarray:
    z = logits[legal].astype(np.float64) / max(temperature, 1e-8)
    z -= z.max()
    e = np.exp(z)
    return e / e.sum()


class PolicyAgent:
    """A network player. ``greedy``: argmax of the masked logits; otherwise
    sample from ``softmax(logits / temperature)``. ``rng`` (anything with
    ``.random()``: ``random.Random`` or a numpy ``Generator``) drives sampling."""

    def __init__(self, params: dict, greedy: bool = True, temperature: float = 1.0,
                 name: str = "policy", think=None):
        self.think = think      # ``(env, p, logits, rng)`` -> better logits, or None (look-ahead)
        self.params, self.greedy, self.temperature, self.name = params, greedy, float(temperature), name

    def _eval(self, env, p: int, rng: Any):
        # a game may keep some legal moves from bots, such as a longer way to do the same
        mask = getattr(env, "bot_mask", env.legal_mask)(p)
        logits, value = forward(self.params, env.observe(p)[None], mask[None])
        legal = np.flatnonzero(mask)
        if len(legal) == 0:
            raise RuntimeError(f"player {p} must act but has no legal action")
        logits = logits[0]
        if self.think is not None and len(legal) > 1:
            better = self.think(env, p, logits, rng)
            logits = logits if better is None else better
        return logits, float(value[0]), legal

    def _choose(self, logits, legal, probs, rng) -> int:
        if self.greedy or len(legal) == 1:
            return int(legal[int(np.argmax(logits[legal]))])
        u = rng.random()
        i = int(np.searchsorted(np.cumsum(probs), u, side="right"))
        return int(legal[min(i, len(legal) - 1)])

    def act(self, env, p: int, rng: Any) -> int:
        logits, _, legal = self._eval(env, p, rng)
        probs = None if self.greedy else _softmax_legal(logits, legal, self.temperature)
        return self._choose(logits, legal, probs, rng)

    def act_annotated(self, env, p: int, rng: Any) -> tuple[int, dict]:
        """``(action, {"probs": {action: p} over legal actions, "value": v})``.
        Probabilities are the policy's distribution (at ``temperature``)."""
        logits, value, legal = self._eval(env, p, rng)
        probs = _softmax_legal(logits, legal, self.temperature)
        a = self._choose(logits, legal, probs, rng)
        return a, {"probs": {int(k): float(q) for k, q in zip(legal, probs)}, "value": value}

    __call__ = act
