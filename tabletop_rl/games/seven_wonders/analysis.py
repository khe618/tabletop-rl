"""What each move of a finished game was worth, for the site's game reviews.

Every number is a share of first places (ties split) over many playouts: copies
of the game whose hidden cards are redealt from what a player could see
(``VecEnv.fork``), played to the end by the network in all seats.

- The win chances at each decision mix playouts from every seat's own view, so
  they use only what the players could know, and add up to 1.
- A reviewed decision tries the bot's likeliest moves and the one played, all
  on the same deals. ``loss`` is how much less often a move wins than the best
  of them, and ``se`` that difference's standard error: a small loss with a
  large ``se`` means the moves can't be told apart.

Importing this module needs ``wonders_core``.
"""

from __future__ import annotations

from typing import Callable, Iterator

import numpy as np

from tabletop_rl.rl.npolicy import forward, sample

from .engine.game import action_index
from .engine.log import GameLog, initial_state
from .env import PLAYER_COUNTS, obs_dim
from .search import N_ACT, _wc

if not hasattr(_wc.VecEnv, "fork"):
    raise ImportError("wonders_core is older than VecEnv.fork; rebuild it")

SLOTS = 80              # most playouts at a time: more is no faster and takes memory
TOP, MIN_PROB = 4, 0.02
DEALS = 16              # deals added to a decision at a time
FEW, MANY = 96, 160     # deals per decision: at first, and while the played move's loss is unclear
CLEAR = 2.0             # standard errors


class Analyst:
    """``params``: numpy weights. ``pause()`` is called between plies, and may
    block while something more urgent needs the processor."""

    def __init__(self, params: dict, pause: Callable[[], None] | None = None, seed: int = 0,
                 few: int = FEW, many: int = MANY):
        self.params, self.pause = params, pause or (lambda: None)
        self.rng = np.random.default_rng(seed)
        self.few, self.many = few, max(few, many)
        width = next(iter(params["trunk"]))[0].shape[0]
        self.n = n = next(k for k in PLAYER_COUNTS if obs_dim(k) == width)      # what the network plays
        self.v = _wc.VecEnv(SLOTS, n_players=n)
        self.obs = np.empty((n * SLOTS, width), np.float32)
        self.mask = np.empty((n * SLOTS, N_ACT), bool)

    def _play(self, src, jobs: list[tuple[int, int, int, int]]) -> np.ndarray:
        """``jobs``: (game of ``src``, seat whose view it is, that seat's move or
        -1, deal seed). Each seat's share of first place, a row per job."""
        v, k = self.v, len(jobs)
        first = np.full(SLOTS, -1, np.int64)
        me = np.zeros(SLOTS, np.int64)
        for i, (env, seat, act, seed) in enumerate(jobs):
            v.fork(src, env, seat, [i], [seed])
            first[i], me[i] = act, seat
        out, left = np.zeros((k, self.n)), k
        while left:
            self.pause()
            e, s = v.to_act()
            keep = e < k                # slots of an earlier, larger batch are over anyway
            e, s = e[keep], s[keep]
            n = len(e)
            o, m = self.obs[:n], self.mask[:n]
            v.observe_into(o, e, s)
            v.masks_into(m, e, s)
            a = sample(forward(self.params, o, m)[0], self.rng)[0]
            forced = (s == me[e]) & (first[e] >= 0)
            a[forced] = first[e[forced]]
            first[e[forced]] = -1
            for d in v.step(e, s, a).tolist():
                out[d] = firsts(v.rewards(d))
                left -= 1
        return out

    def _seeds(self, n: int) -> list[int]:
        return self.rng.integers(0, 2 ** 62, n).tolist()

    def run(self, raw: dict, known: dict | None = None) -> Iterator[tuple[float, dict]]:
        """Go over a log, finished or as far as the game has got. ``known``: the
        final block of an earlier, shorter version of it, to go on from. Yields ``(share done, block)`` as it goes; the block
        (the same dict each time) only ever holds finished numbers::

            {"wins": {step: [share per seat]},
             "moves": {step: {seat: {action: [win, loss, se]}}}}
        """
        log = GameLog.from_dict(raw)
        if log.n_players != self.n:
            raise ValueError(f"the network plays {self.n}-player games")
        src, kinds = self._positions(log)
        steps = [i for i, kind in enumerate(kinds) if kind != "pay"]
        todo = [(int(i), int(p)) for p, at in ((raw.get("review") or {}).get("steps") or {}).items() for i in at]
        todo = sorted({(i, p) for i, p in todo if i in steps})
        block: dict = {"wins": dict((known or {}).get("wins") or {}),
                       "moves": {i: dict(m) for i, m in ((known or {}).get("moves") or {}).items()}}
        steps = [i for i in steps if str(i) not in block["wins"]]
        todo = [(i, p) for i, p in todo if str(p) not in block["moves"].get(str(i), {})]
        total, done = len(steps) * 2 + len(todo) * 3 or 1, 0

        # everyone's chances, roughly at first and then again
        sums = {i: np.zeros(self.n) for i in steps}
        counts = dict.fromkeys(steps, 0)

        def chances(i: int, rounds: int) -> None:
            for _ in range(rounds):
                n = min(DEALS, max(1, self.few // 2 // self.n))
                got = self._play(src, [(i, p, -1, sd) for p in range(self.n) for sd in self._seeds(n)])
                sums[i] += got.sum(0)
                counts[i] += len(got)
            block["wins"][str(i)] = [round(float(x), 4) for x in sums[i] / counts[i]]

        if log.placing:         # the game is over: the last position is its result
            block["wins"][str(len(log.actions))] = firsts(src.rewards(len(log.actions))).round(4).tolist()
        for i in steps:
            chances(i, 1)
            done += 1
            yield done / total, block
        for i, p in todo:
            moves = self._decision(src, i, p, action_index(log.actions[i][p]),
                                   (log.annotations.get(i, {}).get(p) or {}).get("probs") or {})
            if moves:
                block["moves"].setdefault(str(i), {})[str(p)] = moves
            done += 3
            yield done / total, block
        for i in steps:
            chances(i, 2)
            done += 1
            yield done / total, block
        yield 1.0, block

    @staticmethod
    def _positions(log: GameLog):
        """Every position of the game, one per slot, and each decision's kind."""
        n = len(log.actions)
        v, start = _wc.VecEnv(n + 1, n_players=log.n_players), initial_state(log).to_dict()
        for i in range(n + 1):
            v.set_state(i, start)
        kinds = []
        for i, acts in enumerate(log.actions):
            # payments are spotted by their action: no need to replay the game twice
            kinds.append("pay" if any(a.kind == "pay" for a in acts.values()) else "move")
            envs = [e for e in range(i + 1, n + 1) for _ in acts]
            v.step(envs, list(acts) * (n - i), [action_index(a) for a in acts.values()] * (n - i))
        return v, kinds

    def _decision(self, src, i: int, p: int, played: int, probs: dict[int, float]) -> dict[str, list[float]]:
        """``{action: [win, loss, se]}``; {} if there was nothing to compare."""
        likely = sorted(probs, key=lambda a: -probs[a])
        cands = [int(a) for a in likely[:TOP] if probs[a] >= MIN_PROB]
        cands += [played] if played not in cands else []
        if len(cands) < 2:
            return {}
        k, j = len(cands), cands.index(played)
        got = np.zeros((k, 0))
        while True:
            n = min(DEALS, SLOTS // k, self.many)
            seeds = self._seeds(n)
            res = self._play(src, [(i, p, a, sd) for a in cands for sd in seeds])
            got = np.concatenate([got, res[:, p].reshape(k, n)], 1)
            n = got.shape[1]
            win = got.mean(1)
            gap = got[win.argmax()] - got          # on the same deals
            loss, se = gap.mean(1), gap.std(1) / n ** 0.5
            if n >= self.many or (n >= self.few and (loss[j] == 0 or loss[j] >= 2 * CLEAR * se[j])):
                break
        return {str(a): [round(float(x), 4) for x in (win[q], loss[q], se[q])] for q, a in enumerate(cands)}


def firsts(rewards) -> np.ndarray:
    """1 for the seat that finished first, shared if several did."""
    r = np.asarray(rewards, np.float64)
    top = np.isclose(r, r.max())
    return top / top.sum()
