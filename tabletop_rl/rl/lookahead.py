"""Thinking ahead in a live game (the site's bots): ``search.Searcher`` on a Python ``GameEnv``.

The live game runs on the Python engine and the search on the Rust one, so the
game so far is replayed into a ``VecEnv`` first. If the seat doesn't see exactly
the same there, or a move takes longer than ``seconds``, the caller gets None
and plays the network's own move: a slow server costs strength, never the game.
"""

from __future__ import annotations

import logging
import threading
import time

import numpy as np

from .npolicy import log_softmax
from .search import Searcher

log = logging.getLogger(__name__)
REST = 20      # after running out of time, this many moves go without a search


class Lookahead:
    """``think(env, p, logits, rng)`` -> improved log-probabilities, or None for the network's own.
    A game's subclass makes the ``searcher`` and copies a live game into Rust (``mirror``).

    Several of these, each in a worker of its own, can share a decision (``ui/in_page.py``): each
    thinks with deals of its own and leaves what it found in ``found``, and with everybody's
    in ``given``, ``think`` only draws the conclusion, the same one in each."""

    MORE = 1        # so many times the samples in a player's browser, which has more time than the server
    given: list | None = None
    found: dict | None = None

    def __init__(self, searcher: Searcher, seconds: float):
        self.seconds = float(seconds)
        self._search = searcher
        self._lock = threading.Lock()       # the search reuses its buffers
        self.times, self.worker = 1, 0
        self.rest = REST        # less in a page; doubles up to REST while moves keep taking too long
        self._again = 0
        self._rest = 0
        self.moves = self.late = self.failed = 0
        self.total = self.longest = 0.0

    @property
    def shares(self) -> bool:
        """Is it worth having several workers?"""
        return self.MORE > 1

    def in_page(self, worker: int = 0, workers: int = 1) -> None:
        """From now on, think as a player's browser can (``ui/in_page.py``), as one of ``workers``.
        ``MORE`` lots of samples between them if they fit into half of ``seconds``, or else as many
        as do, so a slow phone costs strength and not patience."""
        self.times, self.worker = max(1, self.MORE // workers), worker
        self.rest = 1           # the first moves are slow, until the browser has compiled the engine well

    def mirror(self, env):
        """``env``'s game so far, in slot 0 of a Rust ``VecEnv``."""
        raise NotImplementedError

    def think(self, env, p: int, logits: np.ndarray, rng) -> np.ndarray | None:
        obs = env.observe(p)
        if not self._search.main(obs[None])[0]:
            return None
        if self.given is not None:
            return self._conclude(logits)
        self.found = None
        t0 = time.perf_counter()
        if not self._lock.acquire(timeout=self.seconds):
            return None
        try:
            if self._rest > 0:
                self._rest -= 1
                return None
            v = self.mirror(env)
            seen = np.empty((1, len(obs)), np.float32)
            v.observe_into(seen, np.array([0]), np.array([p]))
            if not np.array_equal(seen[0], obs):
                raise RuntimeError("the two engines disagree about the game")
            seed = int(rng.random() * 2 ** 53)
            self._search.rng = np.random.default_rng([seed, self.worker] if self.worker else seed)
            self._search.net = self._search.numpy_net()
            better, info = self._search.improve(v, [0], [p], obs[None], logits[None],
                                                deadline=t0 + self.seconds, times=self.times,
                                                more_until=t0 + self.seconds / 2)
            if info[0] is None:         # one real candidate: nothing to compare
                return None
            self.found = {"actions": list(info[0]), "results": list(info[0].values()), "lots": self._search.lots}
            took = time.perf_counter() - t0
            self.moves += 1
            self._again = 0
            self.total += took
            self.longest = max(self.longest, took)
            return better[0]
        except TimeoutError:
            self.late += 1
            self._rest = self._again = min(REST, 2 * self._again or self.rest)
            log.warning("thinking ahead took over %.1f s; the next %d moves go without", self.seconds, self._rest)
        except Exception:  # noqa: BLE001 - never cost anyone the game
            self.failed += 1
            log.exception("thinking ahead failed")
        finally:
            self._lock.release()
        return None

    def _conclude(self, logits: np.ndarray) -> np.ndarray | None:
        """What ``think`` returns, from what several of these have ``found``."""
        if not self.given:
            return None
        c = self.given[0]["actions"]
        q = np.average([x["results"] for x in self.given], axis=0, weights=[x["lots"] for x in self.given])
        better = log_softmax(logits[None])[0]
        better[c] = self._search.reweigh(better[c], q)
        return better

    def stats(self) -> dict:
        return {"samples": self._search.sims * self.times, "limit_ms": round(1000 * self.seconds), "moves": self.moves,
                "mean_ms": round(1000 * self.total / self.moves) if self.moves else None,
                "longest_ms": round(1000 * self.longest), "too_slow": self.late, "failed": self.failed}
