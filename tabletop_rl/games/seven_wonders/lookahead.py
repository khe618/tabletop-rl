"""Thinking ahead in a live game (the site's bots): ``search.Searcher`` on a ``SevenWondersEnv``.

The live game runs on the Python engine and the search on the Rust one, so the
game so far is replayed into a ``VecEnv`` first. If the seat doesn't see exactly
the same there, or a move takes longer than ``seconds``, the caller gets None
and plays the network's own move: a slow server costs strength, never the game.
Importing this module needs ``wonders_core``.
"""

from __future__ import annotations

import logging
import threading
import time

import numpy as np

from .engine.game import action_index, new_game
from .env import N_PLAYERS, OBS_LAYOUT
from .search import Searcher, _wc

log = logging.getLogger(__name__)
_PICK = OBS_LAYOUT["decision"].start
REST = 20      # after running out of time, this many moves go without a search

if not hasattr(_wc.VecEnv, "fork"):
    raise ImportError("wonders_core is older than VecEnv.fork; rebuild it")


def mirror(env):
    """``env``'s game so far, in slot 0 of a Rust ``VecEnv``."""
    s = env.state
    v = _wc.VecEnv(1)
    v.set_state(0, new_game(env.seed, n_players=N_PLAYERS, wonders=list(s.wonders), sides=list(s.sides)).to_dict())
    for acts in env._actions:
        seats = list(acts)
        v.step([0] * len(seats), seats, [action_index(acts[p]) for p in seats])
    return v


class Lookahead:
    """``think(env, p, logits, rng)`` -> improved log-probabilities, or None for the network's own."""

    def __init__(self, params: dict, samples: int = 8, seconds: float = 1.5, top: int = 5, eta: float = 15.0):
        self.seconds = float(seconds)
        self._search = Searcher(params, sims=int(samples), top=top, eta=eta)
        self._lock = threading.Lock()       # the search reuses its buffers
        self._rest = 0
        self.moves = self.late = self.failed = 0
        self.total = self.longest = 0.0

    def think(self, env, p: int, logits: np.ndarray, rng) -> np.ndarray | None:
        obs = env.observe(p)
        if not obs[_PICK]:
            return None
        t0 = time.perf_counter()
        if not self._lock.acquire(timeout=self.seconds):
            return None
        try:
            if self._rest > 0:
                self._rest -= 1
                return None
            v = mirror(env)
            if not np.array_equal(v.observe(0, p), obs):
                raise RuntimeError("the two engines disagree about the game")
            self._search.rng = np.random.default_rng(int(rng.random() * 2 ** 53))
            self._search.net = self._search.numpy_net()
            better, info = self._search.improve(v, [0], [p], obs[None], logits[None],
                                                deadline=t0 + self.seconds)
            if info[0] is None:         # one real candidate: nothing to compare
                return None
            took = time.perf_counter() - t0
            self.moves += 1
            self.total += took
            self.longest = max(self.longest, took)
            return better[0]
        except TimeoutError:
            self.late += 1
            self._rest = REST
            log.warning("thinking ahead took over %.1f s; the next %d moves go without", self.seconds, REST)
        except Exception:  # noqa: BLE001 - never cost anyone the game
            self.failed += 1
            log.exception("thinking ahead failed")
        finally:
            self._lock.release()
        return None

    def stats(self) -> dict:
        return {"samples": self._search.sims, "limit_ms": round(1000 * self.seconds), "moves": self.moves,
                "mean_ms": round(1000 * self.total / self.moves) if self.moves else None,
                "longest_ms": round(1000 * self.longest), "too_slow": self.late, "failed": self.failed}
