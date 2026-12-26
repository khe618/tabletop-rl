"""What each move of a finished game was worth, for the site's game reviews (the contract is
in ``tabletop_rl/ui/analysis.py``).

Every number is a share of wins over many ways the game could have gone on,
with the network playing all seats to the end of the game. The moves compared at a decision
meet the same dice and hidden cards: ``loss`` is how much less often a move wins than the best of them, and
``se`` the standard error of that difference.
"""

from __future__ import annotations

from typing import Callable, Iterator

import numpy as np

from .env import N_ACTIONS, N_PLAYERS, OBS_DIM, CatanEnv
from .search import Searcher, make, won

TOP, MIN_PROB = 4, 0.02
CHANCES = 48             # games played out for the win chances at a step
BLOCK = 24               # deals added to a decision at a time
FEW, MANY = 72, 240      # per move: at first, and while the played move's loss is unclear
CLEAR = 2.0              # standard errors
TALK = {"offer", "yes", "no"}        # changes nobody's chances by itself


class Analyst:
    """``pause()`` is called often, and may block while a live game needs the processor."""

    def __init__(self, params: dict, pause: Callable[[], None] | None = None, seed: int = 0):
        self.pause = pause or (lambda: None)
        self.search = Searcher(params, horizon=None, sims=BLOCK, seed=seed)

    def _chances(self, env: CatanEnv) -> list[float]:
        """Everyone's share of wins when the game is played out ``CHANCES`` times, everybody's cards as they are."""
        v, wins = make(CHANCES), np.zeros(env.spec.n_players)
        v.fork(env.game, 0, None, np.arange(CHANCES), self.search.rng.integers(0, 2 ** 62, CHANCES))
        o, m = np.empty((CHANCES, OBS_DIM), np.float32), np.empty((CHANCES, N_ACTIONS), bool)
        while True:
            e, s = v.to_act()
            if not len(e):
                return [round(float(x), 4) for x in wins / CHANCES]
            self.pause()
            v.observe_into(o, e, s)
            v.masks_into(m, e, s)
            for d in v.step(e, s, self.search.net(o[:len(e)], m[:len(e)])[0]).tolist():
                wins += won(v.rewards(d), len(wins))

    def run(self, raw: dict, known: dict | None = None) -> Iterator[tuple[float, dict]]:
        known = known or {}
        block: dict = {"wins": dict(known.get("wins") or {}),
                       "moves": {i: dict(m) for i, m in (known.get("moves") or {}).items()}}
        review = {(int(i), int(p)) for p, at in ((raw.get("review") or {}).get("steps") or {}).items() for i in at}
        notes = raw.get("annotations") or {}
        env = CatanEnv(n_players=raw.get("n_players", N_PLAYERS))
        env.reset(raw["seed"])
        for i, (p, a) in enumerate(raw["actions"]):
            at, seat = str(i), str(p)
            if at not in block["wins"]:
                talk = i > 0 and all(e[0] in TALK for e in env.events[-1])
                block["wins"][at] = (talk and block["wins"][str(i - 1)]) or self._chances(env)
            if (i, p) in review and seat not in block["moves"].get(at, {}):
                probs = ((notes.get(at) or {}).get(seat) or {}).get("probs") or {}
                worth = self._decision(env, p, int(a), {int(k): q for k, q in probs.items()})
                if worth:
                    block["moves"].setdefault(at, {})[seat] = worth
            env.step({p: a})
            yield (i + 1) / (len(raw["actions"]) + 1), block
        if env.done:
            block["wins"][str(len(raw["actions"]))] = [round(float(q), 4) for q in won(env.rewards(), env.spec.n_players)]
        yield 1.0, block

    def _decision(self, env: CatanEnv, p: int, played: int, probs: dict[int, float]) -> dict[str, list[float]]:
        """``{action: [win, loss, se]}``; {} if there was nothing to compare."""
        cands = [a for a in sorted(probs, key=lambda a: -probs[a])[:TOP] if probs[a] >= MIN_PROB]
        cands += [played] if played not in cands else []
        if len(cands) < 2:
            return {}
        j, got = cands.index(played), np.zeros((len(cands), 0))
        while True:
            self.pause()
            x, = self.search.measure(env.game, [0], [p], [(0, np.array(cands))])
            got = np.concatenate([got, won(x, env.spec.n_players)], 1)
            n, win = got.shape[1], got.mean(1)
            gap = got[win.argmax()] - got
            loss, se = gap.mean(1), gap.std(1) / n ** 0.5
            if n >= MANY or (n >= FEW and (loss[j] == 0 or loss[j] >= 2 * CLEAR * se[j])):
                break
        return {str(a): [round(float(x), 4) for x in (win[q], loss[q], se[q])] for q, a in enumerate(cands)}
