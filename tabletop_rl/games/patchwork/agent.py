"""The trained Patchwork bot as a player.

Its network judges all places of a piece with the same weights
(``rust/patchwork_core/src/net.rs``), so it isn't a ``PolicyAgent``. ``Agent`` has what play
mode asks of one: ``act`` and ``act_annotated``.
"""

from __future__ import annotations

import time
from typing import Any

import patchwork_core as _lc
import numpy as np

from tabletop_rl.rl.agents import arrays_to_params
from tabletop_rl.rl.browser import network_file

SIMS_PER_SAMPLE = 1000      # ``samples`` is the site's setting for all games (8 by default)
SHOWN = 24                  # moves whose odds are kept in a log; a piece can have 448 places (as in page.rs)


def rust_net(params: dict) -> _lc.Net:
    """``patchwork_core.Net`` from numpy params (``rl.npolicy``)."""
    return _lc.Net(params["trunk"], params["pi"], params["v"])


class Agent:
    """Looks at ``sims`` positions per move (0: only the network's opinion), for up to
    ``seconds``. In a player's browser (``rust/patchwork_core/src/page.rs``) it can look at more."""

    brain = {"module": "games/patchwork.wasm", "positions": 24_000}

    def __init__(self, params: dict, name: str = "patchwork", sims: int = 0, seconds: float = 1.5):
        self.params, self.name, self.sims, self.seconds = params, name, int(sims), float(seconds)
        self.net = rust_net(params)
        self.moves = self.late = 0
        self.total = self.longest = 0.0

    def ahead(self, samples: int, seconds: float) -> "Agent":
        """This player, thinking ahead in live games (``play.py``)."""
        return Agent(self.params, self.name, SIMS_PER_SAMPLE * int(samples), seconds)

    def position(self, env, p: int) -> bytes:
        """What the browser needs to choose for ``p``. Nothing in this game is hidden."""
        return env.game.position()

    def network(self) -> bytes:
        return network_file([*self.params["trunk"], self.params["pi"], self.params["v"]])

    def stats(self) -> dict:
        """How long its moves took, for ``/api/thinking``."""
        return {"samples": self.sims, "limit_ms": round(1000 * self.seconds), "moves": self.moves,
                "mean_ms": round(1000 * self.total / self.moves) if self.moves else None,
                "longest_ms": round(1000 * self.longest), "too_slow": self.late}

    def act_annotated(self, env, p: int, rng: Any) -> tuple[int, dict]:
        """``(action, {"probs": {action: share}, "value": expected result, +1 to -1})``"""
        if p not in env.to_act():
            raise RuntimeError(f"player {p} must act but has no legal action")
        t0 = time.perf_counter()
        if self.sims:
            action, moves, value, sims = self.net.search(env.game, self.sims, rng.getrandbits(63), seconds=self.seconds)
            self.late += sims < self.sims and len(moves) > 1
        else:
            value, moves = self.net.eval(env.game)
            action = max(moves, key=lambda m: m[1])[0]
        took = time.perf_counter() - t0
        self.moves, self.total, self.longest = self.moves + 1, self.total + took, max(self.longest, took)
        z = np.array([m[1] for m in moves])
        q = np.exp(z - z.max())
        q /= q.sum()
        ids = [m[0] for m in moves]
        # the search's choice comes first, even if a move it hardly tried looks as good
        j = ids.index(action)
        q[j] = max(q[j], q.max())
        q /= q.sum()
        keep = {int(i) for i in np.argsort(-q, kind="stable")[:SHOWN]} | {j}
        return int(action), {"probs": {int(ids[i]): float(q[i]) for i in sorted(keep, key=lambda i: (-q[i], i != j))},
                             "value": float(np.clip(value, -1, 1))}

    def act(self, env, p: int, rng: Any) -> int:
        return self.act_annotated(env, p, rng)[0]

    __call__ = act


def from_file(arrays: Any, name: str, sims: int = 0, seconds: float = 1.5) -> Agent:
    """What play mode calls for this game's ``.npz`` files (``AGENT_FACTORY``)."""
    return Agent(arrays_to_params(arrays), name, sims, seconds)
