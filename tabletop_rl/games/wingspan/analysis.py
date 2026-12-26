"""What each move of a finished game was worth, for the site's game reviews (the contract is
in ``tabletop_rl/ui/analysis.py``).

Every number is a share of wins (ties split) over many copies of the game, played to the end by
the network in all seats. What a player can't see is dealt again in each copy (``VecEnv.fork``).

- The chances to win are worked out where a turn begins, half of them from each seat's own view.
- A reviewed decision tries the bot's likeliest answers and the one given, all on the same deals.
  ``loss`` is how much less often an answer wins than the best of them, and ``se`` that
  difference's standard error. A game asks some hundred questions of each player, and one copy
  takes about 10 ms, so an answer the bot would have given itself is not tried.
"""

from __future__ import annotations

from typing import Callable, Iterator

import numpy as np
import wingspan_core as _wc

from tabletop_rl.rl.npolicy import forward, sample
from tabletop_rl.ui.review import CLEAR, COSTLY

from .env import WingspanEnv, env_spec

SLOTS = 64               # copies at a time
ROUGH, MORE = 32, 64     # copies for the chances at a step: at first, and once the moves are done
TOP, MIN_PROB = 3, 0.05
SURE = 0.6               # an answer the bot gives this often isn't tried
BLOCK = 16               # deals added to a decision at a time
FEW, MANY = 48, 128      # deals per decision: at first, and while the given answer's loss is unclear


class Analyst:
    """``params``: numpy weights. ``pause()`` is called between plies, and may block while a
    live game needs the processor."""

    def __init__(self, params: dict, pause: Callable[[], None] | None = None, seed: int = 0,
                 rough: int = ROUGH, more: int = MORE, few: int = FEW, many: int = MANY):
        self.params, self.pause = params, pause or (lambda: None)
        self.rng = np.random.default_rng(seed)
        self.rough, self.more, self.few, self.many = rough, more, few, max(few, many)

    def _table(self, players: int) -> None:
        """Room for copies of a game of ``players``."""
        spec, self.seats = env_spec(players), players
        self.v, self.src = _wc.VecEnv(SLOTS, n_players=players), _wc.VecEnv(1, n_players=players)
        self.obs = np.empty((players * SLOTS, spec.obs_dim), np.float32)
        self.mask = np.empty((players * SLOTS, spec.action_dim), bool)

    def _play(self, game, jobs: list[tuple[int, int, int]]) -> np.ndarray:
        """``jobs``: (seat whose view it is, that seat's answer or -1, deal seed), at most
        ``SLOTS``. Each seat's share of the win, a row per job."""
        v, k = self.v, len(jobs)
        self.src.set_state(0, game)
        for i, (seat, _, seed) in enumerate(jobs):
            v.fork(self.src, 0, seat, [i], [seed])
        me = np.array([j[0] for j in jobs])
        first = np.array([j[1] for j in jobs])
        out, left = np.zeros((k, self.seats)), k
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
                out[d] = wins(v.game(d))
                left -= 1
        return out

    def _seeds(self, n: int) -> list[int]:
        return self.rng.integers(0, 2 ** 62, n).tolist()

    def _chances(self, game, copies: int) -> np.ndarray:
        """Wins of each seat in ``copies`` copies, as many from every seat's view."""
        jobs = [(p, -1, sd) for p in range(self.seats) for sd in self._seeds(max(1, copies // self.seats))]
        return sum(self._play(game, jobs[i:i + SLOTS]).sum(0) for i in range(0, len(jobs), SLOTS)) / len(jobs)

    def run(self, raw: dict, known: dict | None = None) -> Iterator[tuple[float, dict]]:
        self._table(len(raw["players"]))
        known = known or {}
        block: dict = {"wins": dict(known.get("wins") or {}),
                       "moves": {i: dict(m) for i, m in (known.get("moves") or {}).items()}}
        review = {(int(i), int(p)) for p, at in ((raw.get("review") or {}).get("steps") or {}).items() for i in at}
        notes = raw.get("annotations") or {}
        turns, asked = [], []
        env = WingspanEnv(strong_birds=bool(raw["strong_birds"]), n_players=self.seats)
        env.reset(raw["seed"])
        for i, step in enumerate(raw["actions"]):
            if str(i) not in block["wins"] and (i == 0 or env.game.current()["kind"] == "turn"):
                turns.append((i, env.game.copy()))
            for p, a in step:
                probs = ((notes.get(str(i)) or {}).get(str(p)) or {}).get("probs") or {}
                cands = candidates(int(a), {int(k): q for k, q in probs.items()})
                if (i, p) in review and str(p) not in block["moves"].get(str(i), {}) and cands:
                    asked.append((i, p, int(a), cands, env.game.copy()))
            env.step({p: a for p, a in step})
        if env.done:
            block["wins"][str(len(raw["actions"]))] = wins(env.game).tolist()

        total = len(turns) * (self.rough + self.more) + len(asked) * TOP * self.few or 1
        done, rough = 0, {}
        for i, game in turns:
            rough[i] = self._chances(game, self.rough)
            block["wins"][str(i)] = rough[i].round(4).tolist()
            done += self.rough
            yield done / total, block
        for i, p, a, cands, game in asked:
            block["moves"].setdefault(str(i), {})[str(p)] = self._decision(game, p, a, cands)
            done += TOP * self.few
            yield done / total, block
        for i, game in turns:
            x = (rough[i] * self.rough + self._chances(game, self.more) * self.more) / (self.rough + self.more)
            block["wins"][str(i)] = x.round(4).tolist()
            done += self.more
            yield done / total, block
        yield 1.0, block

    def _decision(self, game, p: int, played: int, cands: list[int]) -> dict[str, list[float]]:
        """``{action: [win, loss, se]}``"""
        k, j, got = len(cands), cands.index(played), np.zeros((len(cands), 0))
        while True:
            seeds = self._seeds(min(BLOCK, SLOTS // k, self.many))
            res = self._play(game, [(p, a, sd) for a in cands for sd in seeds])
            got = np.concatenate([got, res[:, p].reshape(k, -1)], 1)
            n, win = got.shape[1], got.mean(1)
            gap = got[win.argmax()] - got
            loss, se = gap.mean(1), gap.std(1) / n ** 0.5
            if n >= self.many or n >= 2 * BLOCK and loss[j] + CLEAR * se[j] < COSTLY or (n >= self.few and (loss[j] == 0 or loss[j] >= 2 * CLEAR * se[j])):
                break       # clear either way, or too small to matter
        return {str(a): [round(float(x), 4) for x in (win[q], loss[q], se[q])] for q, a in enumerate(cands)}


def candidates(played: int, probs: dict[int, float]) -> list[int]:
    """The answers to compare; none if the bot would have given the same one."""
    if probs.get(played, 0) >= SURE:
        return []
    cands = [a for a in sorted(probs, key=lambda a: -probs[a])[:TOP] if probs[a] >= MIN_PROB]
    cands += [played] if played not in cands else []
    return cands if len(cands) > 1 else []


def wins(game) -> np.ndarray:
    """1 for the seat that won a finished game, shared if several did."""
    out = np.zeros(len(game.scores()))
    out[game.winners()] = 1 / len(game.winners())
    return out
