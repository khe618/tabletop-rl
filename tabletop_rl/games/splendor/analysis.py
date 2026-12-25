"""What each move of a finished game was worth, for the site's game reviews (the contract is
in ``tabletop_rl/ui/analysis.py``).

Every number is a share of first places (ties split) over many playouts: copies of the game
with everything redealt that a player could not know (``VecEnv.fork``), played to the end by
the network in all seats.

- The chances to win at a step mix playouts from every seat's own view, so they use only what
  the players could know, and add up to 1.
- A reviewed decision tries the bot's likeliest moves and the one played, all on the same
  deals. ``loss`` is how much less often a move wins than the best of them, and ``se`` that
  difference's standard error.

Choosing how to pay for a card is left out: it hardly matters. Needs ``splendor_core``.
"""

from __future__ import annotations

from typing import Callable, Iterator

import numpy as np

from tabletop_rl.rl.npolicy import forward, obs_dim, sample

from . import engine as g
from .env import LAYOUTS, SplendorEnv
from .vec_env import SplendorVecEnv, _sc

if not hasattr(_sc.VecEnv, "fork"):
    raise ImportError("splendor_core is older than VecEnv.fork; rebuild it")

SLOTS = 96               # most playouts at a time
TOP, MIN_PROB = 4, 0.02
CHANCES = 96             # playouts for the chances to win at a step
DEALS = 24               # deals added to a decision at a time
FEW, MANY = 96, 192      # deals per decision: at first, and while the played move's loss is unclear
CLEAR = 2.0              # standard errors


class Analyst:
    """``params``: numpy weights, for the number of players in the games it is given.
    ``pause()`` is called often, and may block while a live game needs the processor."""

    def __init__(self, params: dict, pause: Callable[[], None] | None = None, seed: int = 0,
                 chances: int = CHANCES, few: int = FEW, many: int = MANY):
        self.params, self.pause = params, pause or (lambda: None)
        self.rng = np.random.default_rng(seed)
        self.chances, self.few, self.many = chances, few, max(few, many)

    def run(self, raw: dict, known: dict | None = None) -> Iterator[tuple[float, dict]]:
        n, actions, known = len(raw["players"]), raw["actions"], known or {}
        if obs_dim(self.params) != LAYOUTS[n].dim:
            raise ValueError(f"the network isn't for {n} players")
        self.n = n
        block: dict = {"wins": dict(known.get("wins") or {}),
                       "moves": {i: dict(m) for i, m in (known.get("moves") or {}).items()}}
        review = {(int(i), int(p)) for p, at in ((raw.get("review") or {}).get("steps") or {}).items() for i in at}
        notes = raw.get("annotations") or {}
        env = SplendorEnv(n_players=n)                     # says where the game is
        env.reset(raw["seed"])
        game = SplendorVecEnv(1, seed=raw["seed"], margin_coef=0.0, n_players=n)._v      # the same game, to copy
        self.v = SplendorVecEnv(SLOTS, margin_coef=0.0, n_players=n)._v
        for i, (p, a) in enumerate(actions):
            at, seat = str(i), str(p)
            if env.state.phase != g.PAY:
                if at not in block["wins"]:
                    jobs = [(q, -1) for q in range(n)] * -(-self.chances // n)
                    block["wins"][at] = self._play(game, jobs, self._seeds(len(jobs))).mean(0).round(4).tolist()
                if (i, p) in review and seat not in block["moves"].get(at, {}):
                    probs = ((notes.get(at) or {}).get(seat) or {}).get("probs") or {}
                    worth = self._decision(game, int(p), int(a), {int(k): x for k, x in probs.items()})
                    if worth:
                        block["moves"].setdefault(at, {})[seat] = worth
            env.step({p: a})
            game.step([0], [p], [a])
            yield (i + 1) / (len(actions) + 1), block
        if env.done:
            block["wins"][str(len(actions))] = firsts(game.rewards(0)).round(4).tolist()
        yield 1.0, block

    def _seeds(self, k: int) -> np.ndarray:
        return self.rng.integers(0, 2 ** 62, k)

    def _play(self, game, jobs: list[tuple[int, int]], seeds: np.ndarray) -> np.ndarray:
        """``jobs``: (the seat whose view it is, the move to begin with or -1). Everyone's share
        of first place, a row per job."""
        if len(jobs) > SLOTS:
            return np.concatenate([self._play(game, jobs[:SLOTS], seeds[:SLOTS]), self._play(game, jobs[SLOTS:], seeds[SLOTS:])])
        v, k = self.v, len(jobs)
        for i, (seat, _) in enumerate(jobs):
            v.fork(game, 0, seat, [i], seeds[i:i + 1])
        first = np.array([a for _, a in jobs])
        out = np.zeros((k, self.n))
        while True:
            self.pause()
            e, s = v.to_act()
            keep = e < k                    # slots of an earlier, larger batch are over or don't matter
            e, s = e[keep], s[keep]
            if not len(e):
                return out
            o = np.empty((len(e), LAYOUTS[self.n].dim), np.float32)
            m = np.empty((len(e), g.N_ACTIONS), bool)
            v.observe_into(o, e, s)
            v.masks_into(m, e, s)
            a = sample(forward(self.params, o, m)[0], self.rng)[0]
            a = np.where(first[e] >= 0, first[e], a)      # the seat to move is the same in every copy
            first[:] = -1
            for d in v.step(e, s, a).tolist():
                out[d] = firsts(v.rewards(d))

    def _decision(self, game, p: int, played: int, probs: dict[int, float]) -> dict[str, list[float]]:
        """``{action: [win, loss, se]}``; {} if there was nothing to compare."""
        cands = [a for a in sorted(probs, key=lambda a: -probs[a])[:TOP] if probs[a] >= MIN_PROB]
        cands += [played] if played not in cands else []
        if len(cands) < 2:
            return {}
        j, got = cands.index(played), np.zeros((len(cands), 0))
        while True:
            seeds = self._seeds(min(DEALS, self.few))
            res = self._play(game, [(p, a) for a in cands for _ in seeds], np.tile(seeds, len(cands)))
            got = np.concatenate([got, res[:, p].reshape(len(cands), -1)], 1)
            n, win = got.shape[1], got.mean(1)
            gap = got[win.argmax()] - got                 # on the same deals
            loss, se = gap.mean(1), gap.std(1) / n ** 0.5
            if n >= self.many or (n >= self.few and (loss[j] == 0 or loss[j] >= 2 * CLEAR * se[j])):
                break
        return {str(a): [round(float(x), 4) for x in (win[q], loss[q], se[q])] for q, a in enumerate(cands)}


def firsts(rewards) -> np.ndarray:
    """1 for the seat that finished first, shared if several did."""
    r = np.asarray(rewards, np.float64)
    top = np.isclose(r, r.max())
    return top / top.sum()
