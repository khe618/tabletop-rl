"""What each move of a finished game was worth, for the site's game reviews (the contract is
in ``tabletop_rl/ui/analysis.py``).

Every number is a share of wins over many ways the game could have gone on: what the player
to act couldn't know is dealt anew each time, the network plays all seats for some turns, and
its value network says who is then how likely to win. The moves compared at a decision meet
the same deals: ``loss`` is how much less often a move wins than the best of them, and
``se`` the standard error of that difference.
"""

from __future__ import annotations

from typing import Callable, Iterator

import numpy as np

from .env import DominionEnv
from .search import Searcher

TOP, MIN_PROB = 4, 0.02
CHANCES = 48             # deals for the win chances at a step
BLOCK = 32               # deals added to a decision at a time
FEW, MANY = 96, 320      # per move: at first, and while the played move's loss is unclear
CLEAR = 2.0              # standard errors
ANY = -1                 # as a move: whatever the network likes


class Analyst:
    """``pause()`` is called often, and may block while a live game needs the processor."""

    def __init__(self, params: dict, pause: Callable[[], None] | None = None, seed: int = 0):
        self.pause = pause or (lambda: None)
        self.search = Searcher(params, seed=seed)

    def _play(self, env: DominionEnv, p: int, actions: list[int], n: int) -> np.ndarray:
        """Seat ``p``'s chance to win in each deal after each move: (actions, n)"""
        self.pause()
        self.search.sims = n
        x, = self.search.measure(env.game, [0], [p], [(0, np.array(actions))])
        return self._share(x)

    def _share(self, x: np.ndarray) -> np.ndarray:
        """Results as shares of the win: 1 in ``n`` of them is a result of 0 (``env.rewards``)."""
        n = self.search.n_players
        return np.clip((x * (n - 1) + 1) / n, 0, 1)

    def _chances(self, env: DominionEnv) -> list[float]:
        """Every seat's chance to win, as far as it can tell; they add up to 1."""
        self.pause()
        n, self.search.sims = self.search.n_players, CHANCES
        x = self.search.measure(env.game, [0] * n, list(range(n)), [(p, np.array([ANY])) for p in range(n)])
        win = np.array([self._share(q).mean() for q in x])
        return (win / win.sum()).tolist() if win.sum() else [1 / n] * n

    def run(self, raw: dict, known: dict | None = None) -> Iterator[tuple[float, dict]]:
        known = known or {}
        block: dict = {"wins": dict(known.get("wins") or {}),
                       "moves": {i: dict(m) for i, m in (known.get("moves") or {}).items()}}
        review = {(int(i), int(p)) for p, at in ((raw.get("review") or {}).get("steps") or {}).items() for i in at}
        notes = raw.get("annotations") or {}
        n = self.search.n_players
        env = DominionEnv(n_players=n)
        env.reset(raw["seed"])
        for i, (p, a) in enumerate(raw["actions"]):
            at, seat = str(i), str(p)
            if at not in block["wins"]:
                if n > 2:
                    block["wins"][at] = [round(x, 4) for x in self._chances(env)]
                else:
                    x = round(float(self._play(env, p, [ANY], CHANCES).mean()), 4)
                    block["wins"][at] = [x, round(1 - x, 4)][::1 if p == 0 else -1]
            if (i, p) in review and seat not in block["moves"].get(at, {}):
                probs = ((notes.get(at) or {}).get(seat) or {}).get("probs") or {}
                worth = self._decision(env, p, int(a), {int(k): q for k, q in probs.items()})
                if worth:
                    block["moves"].setdefault(at, {})[seat] = worth
            env.step({p: a})
            yield (i + 1) / (len(raw["actions"]) + 1), block
        if env.done:
            won = env.game.view(0)["winners"]
            block["wins"][str(len(raw["actions"]))] = [(p in won) / len(won) for p in range(n)]
        yield 1.0, block

    def _decision(self, env: DominionEnv, p: int, played: int, probs: dict[int, float]) -> dict[str, list[float]]:
        """``{action: [win, loss, se]}``; {} if there was nothing to compare."""
        cands = [a for a in sorted(probs, key=lambda a: -probs[a])[:TOP] if probs[a] >= MIN_PROB]
        cands += [played] if played not in cands else []
        if len(cands) < 2:
            return {}
        j, got = cands.index(played), np.zeros((len(cands), 0))
        while True:
            got = np.concatenate([got, self._play(env, p, cands, BLOCK)], 1)
            n, win = got.shape[1], got.mean(1)
            gap = got[win.argmax()] - got
            loss, se = gap.mean(1), gap.std(1) / n ** 0.5
            if n >= MANY or (n >= FEW and (loss[j] == 0 or loss[j] >= 2 * CLEAR * se[j])):
                break
        return {str(a): [round(float(x), 4) for x in (win[q], loss[q], se[q])] for q, a in enumerate(cands)}
