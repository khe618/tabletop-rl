"""Thinking ahead in live games of Azul: the tree search of ``azul_core.Net``."""

from __future__ import annotations

import logging
import threading
import time

import azul_core as _ac
import numpy as np

log = logging.getLogger(__name__)
SIMS_PER_SAMPLE = 100       # ``samples`` is the site's setting for all games (8 by default)


def rust_net(params: dict) -> _ac.Net:
    """``azul_core.Net`` from numpy params (``rl.npolicy``), with its network for positions
    between rounds if it has one (``between.py``)."""
    if params.get("blocks"):
        raise ValueError("azul_core's network has no residual blocks")
    x = {k.removeprefix("between."): v for k, v in params.get("extra", {}).items()}
    between = ([(x["W0"], x["b0"]), (x["W1"], x["b1"])], (x["v_W"], x["v_b"]), x["seat"]) if x else None
    return _ac.Net(params["trunk"], params["pi"], params["v"], between)


class Lookahead:
    """``think(env, p, logits, rng)``: better log-odds for every action, or None to keep the
    network's own. A search that takes ``seconds`` stops there and uses what it has found."""

    def __init__(self, params: dict, samples: int = 8, seconds: float = 1.5):
        self.sims, self.seconds = SIMS_PER_SAMPLE * int(samples), float(seconds)
        self.net = rust_net(params)
        self._lock = threading.Lock()
        self.moves = self.late = self.failed = 0
        self.total = self.longest = 0.0

    def think(self, env, p: int, logits: np.ndarray, rng) -> np.ndarray | None:
        if env.spec.n_players != self.net.n_players:
            return None
        t0 = time.perf_counter()
        try:
            action, moves, _, sims = self.net.search(env.game, self.sims, rng.getrandbits(63), seconds=self.seconds)
        except Exception:  # noqa: BLE001 - never cost anyone the game
            log.exception("thinking ahead failed")
            with self._lock:
                self.failed += 1
            return None
        took = time.perf_counter() - t0
        with self._lock:
            self.moves += 1
            self.late += sims < self.sims and len(moves) > 1
            self.total += took
            self.longest = max(self.longest, took)
        out = np.full(len(logits), logits.min(), dtype=np.float32)
        ids = [m[0] for m in moves]
        out[ids] = np.array([m[1] for m in moves], dtype=np.float32) - max(m[1] for m in moves)
        out[action] = max(out[action], 1e-3)     # the search's choice, even if an untried move looks as good
        return out

    def stats(self) -> dict:
        return {"samples": self.sims, "limit_ms": round(1000 * self.seconds), "moves": self.moves,
                "mean_ms": round(1000 * self.total / self.moves) if self.moves else None,
                "longest_ms": round(1000 * self.longest), "too_slow": self.late, "failed": self.failed}
