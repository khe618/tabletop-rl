"""What each move of a finished game was worth, for the site's game reviews (the contract is
in ``tabletop_rl/ui/analysis.py``).

Every number is a share of first places (ties split) over many copies of the game, played to
the end by the network in all seats. What a player can't see is dealt again in each copy
(``VecEnv.fork``), with tickets for the others that fit their routes (``search.copies``). In 96
games of the bot against itself the chances agreed with who won (docs/experiments/ttr-05).

- The chances to win are worked out where a turn begins, as many from each seat's own
  view, so they use only what the players could know, and add up to 1.
- A reviewed decision tries the bot's likeliest moves and the one played, all on the same deals.
  ``loss`` is how much less often a move wins than the best of them, and ``se`` that
  difference's standard error. A move the bot would have made itself is not tried.

Importing this module needs ``ttr_core``.
"""

from __future__ import annotations

from typing import Callable, Iterator

import numpy as np

from tabletop_rl.rl.npolicy import forward, sample
from tabletop_rl.ui.review import CLEAR, COSTLY

from .convert import players_of
from .engine import N_ACTIONS, TURN
from .env import TicketToRideEnv, obs_dim
from .search import copies
from .vec_env import TicketToRideVecEnv

SLOTS = 96               # copies at a time
ROUGH, MORE = 48, 96     # copies for the chances at a step: at first, and once the moves are done
TOP, MIN_PROB = 4, 0.05
SURE = 0.6               # a move the bot makes this often isn't tried
BLOCK = 16               # deals added to a decision at a time
FEW, MANY = 64, 160      # deals per decision: at first, and while the played move's loss is unclear


class Analyst:
    """``params``: numpy weights. ``pause()`` is called between plies, and may block while a
    live game needs the processor."""

    def __init__(self, params: dict, pause: Callable[[], None] | None = None, seed: int = 0,
                 rough: int = ROUGH, more: int = MORE, few: int = FEW, many: int = MANY):
        self.params, self.pause = params, pause or (lambda: None)
        self.rng = np.random.default_rng(seed)
        self.rough, self.more, self.few, self.many = rough, more, few, max(few, many)
        self.n = n = players_of(params)
        self.v = copies(SLOTS, n)
        self.obs = np.empty((n * SLOTS, obs_dim(n)), np.float32)
        self.mask = np.empty((n * SLOTS, N_ACTIONS), bool)

    def _play(self, src, i: int, jobs: list[tuple[int, int, int]]) -> np.ndarray:
        """Copies of game ``i`` of ``src``. ``jobs``: (seat whose view it is, that seat's move
        or -1, deal seed), at most ``SLOTS``. Each seat's share of first place, a row per job."""
        v, k = self.v, len(jobs)
        for slot, (seat, _, seed) in enumerate(jobs):
            v.fork(src, i, seat, [slot], [seed])
        me, first = np.array([j[0] for j in jobs]), np.array([j[1] for j in jobs])
        out, left = np.zeros((k, self.n)), k
        while left:
            self.pause()
            e, s = v.to_act()
            keep = e < k                # slots of an earlier, larger batch
            e, s = e[keep], s[keep]
            o, m = self.obs[:len(e)], self.mask[:len(e)]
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

    def _chances(self, src, i: int, copies: int) -> np.ndarray:
        """Each seat's share of first places in ``copies`` copies, as many from every seat's view."""
        jobs = [(p, -1, sd) for p in range(self.n) for sd in self._seeds(max(1, copies // self.n))]
        return sum(self._play(src, i, jobs[j:j + SLOTS]).sum(0) for j in range(0, len(jobs), SLOTS)) / len(jobs)

    def run(self, raw: dict, known: dict | None = None) -> Iterator[tuple[float, dict]]:
        known, actions = known or {}, raw["actions"]
        if len(raw["players"]) != self.n:
            raise ValueError(f"the network plays {self.n}-player games")
        block: dict = {"wins": dict(known.get("wins") or {}),
                       "moves": {i: dict(m) for i, m in (known.get("moves") or {}).items()}}
        review = {(int(i), int(p)) for p, at in ((raw.get("review") or {}).get("steps") or {}).items() for i in at}
        notes = raw.get("annotations") or {}
        turns, asked = [], []
        env, src = TicketToRideEnv(n_players=self.n), TicketToRideVecEnv(len(actions) or 1, n_players=self.n)._v      # src: every position, one per slot
        env.reset(raw["seed"])
        for i in range(len(actions)):
            src.reset(i, raw["seed"])
        for i, step in enumerate(actions):
            if str(i) not in block["wins"] and (i == 0 or env.state.phase == TURN):
                turns.append(i)
            for p, a in step:
                probs = ((notes.get(str(i)) or {}).get(str(p)) or {}).get("probs") or {}
                cands = candidates(int(a), {int(k): q for k, q in probs.items()})
                if (i, p) in review and str(p) not in block["moves"].get(str(i), {}) and cands:
                    asked.append((i, p, int(a), cands))
            env.step({p: a for p, a in step})
            later = [e for e in range(i + 1, len(actions)) for _ in step]
            if later:
                n = len(actions) - i - 1
                src.step(later, [p for p, _ in step] * n, [a for _, a in step] * n)
        if env.done:
            block["wins"][str(len(actions))] = firsts(env.rewards()).round(4).tolist()

        total = len(turns) * (self.rough + self.more) + len(asked) * TOP * self.few or 1
        done, rough = 0, {}
        for i in turns:
            rough[i] = self._chances(src, i, self.rough)
            block["wins"][str(i)] = rough[i].round(4).tolist()
            done += self.rough
            yield done / total, block
        for i, p, a, cands in asked:
            block["moves"].setdefault(str(i), {})[str(p)] = self._decision(src, i, p, a, cands)
            done += TOP * self.few
            yield done / total, block
        for i in turns:
            x = (rough[i] * self.rough + self._chances(src, i, self.more) * self.more) / (self.rough + self.more)
            block["wins"][str(i)] = x.round(4).tolist()
            done += self.more
            yield done / total, block
        yield 1.0, block

    def _decision(self, src, i: int, p: int, played: int, cands: list[int]) -> dict[str, list[float]]:
        """``{action: [win, loss, se]}``"""
        k, j, got = len(cands), cands.index(played), np.zeros((len(cands), 0))
        while True:
            seeds = self._seeds(min(BLOCK, SLOTS // k, self.many))
            res = self._play(src, i, [(p, a, sd) for a in cands for sd in seeds])
            got = np.concatenate([got, res[:, p].reshape(k, -1)], 1)
            n, win = got.shape[1], got.mean(1)
            gap = got[win.argmax()] - got          # on the same deals
            loss, se = gap.mean(1), gap.std(1) / n ** 0.5
            clear = loss[j] == 0 or loss[j] >= 2 * CLEAR * se[j]
            small = n >= 2 * BLOCK and loss[j] + CLEAR * se[j] < COSTLY
            if n >= self.many or small or (n >= self.few and clear):
                break
        return {str(a): [round(float(x), 4) for x in (win[q], loss[q], se[q])] for q, a in enumerate(cands)}


def candidates(played: int, probs: dict[int, float]) -> list[int]:
    """The moves to compare; none if the bot would have made the same one."""
    if probs.get(played, 0) >= SURE:
        return []
    cands = [a for a in sorted(probs, key=lambda a: -probs[a])[:TOP] if probs[a] >= MIN_PROB]
    cands += [played] if played not in cands else []
    return cands if len(cands) > 1 else []


def firsts(rewards) -> np.ndarray:
    """1 for the seat that finished first, shared if several did."""
    r = np.asarray(rewards, np.float64)
    top = np.isclose(r, r.max())
    return top / top.sum()
