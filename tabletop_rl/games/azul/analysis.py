"""What each move of a finished game was worth, for the site's game reviews (the contract is
in ``tabletop_rl/ui/analysis.py``).

Every number is a share of wins (ties split) over many playouts with the network in all
seats. Later rounds are drawn anew each time, since nobody could know them. The moves compared
at a decision meet the same draws: ``loss`` is how much less often a move wins than the best of
them, and ``se`` the standard error of that difference.
"""

from __future__ import annotations

from typing import Callable, Iterator

import numpy as np

from .env import AzulEnv
from .lookahead import rust_net

TOP, MIN_PROB = 4, 0.02
CHANCES = 128            # playouts for the win chances at a step
BLOCK = 32               # deals added to a decision at a time
FEW, MANY = 160, 480     # deals per decision: at first, and while the played move's loss is unclear
CLEAR = 2.0              # standard errors


class Analyst:
    """``pause()`` is called often, and may block while a live game needs the processor."""

    def __init__(self, params: dict, pause: Callable[[], None] | None = None, seed: int = 0):
        self.net, self.pause = rust_net(params), pause or (lambda: None)
        self.rng = np.random.default_rng(seed)

    def _play(self, game, actions: list[int], deals: int) -> np.ndarray:
        self.pause()
        return self.net.playouts(game, actions, deals, int(self.rng.integers(0, 2 ** 62)))

    def run(self, raw: dict, known: dict | None = None) -> Iterator[tuple[float, dict]]:
        n = len(raw["players"])
        if n != self.net.n_players:
            raise ValueError(f"the network plays games for {self.net.n_players}, not {n}")
        known = known or {}
        block: dict = {"wins": dict(known.get("wins") or {}),
                       "moves": {i: dict(m) for i, m in (known.get("moves") or {}).items()}}
        review = {(int(i), int(p)) for p, at in ((raw.get("review") or {}).get("steps") or {}).items() for i in at}
        notes = raw.get("annotations") or {}
        env = AzulEnv(n_players=n)
        env.reset(raw["seed"])
        for i, (p, a) in enumerate(raw["actions"]):
            at, seat = str(i), str(p)
            if at not in block["wins"]:
                block["wins"][at] = self._play(env.game, [-1], CHANCES)[0].mean(0).round(4).tolist()
            if (i, p) in review and seat not in block["moves"].get(at, {}):
                probs = ((notes.get(at) or {}).get(seat) or {}).get("probs") or {}
                worth = self._decision(env.game, int(a), {int(k): q for k, q in probs.items()})
                if worth:
                    block["moves"].setdefault(at, {})[seat] = worth
            env.step({p: a})
            yield (i + 1) / (len(raw["actions"]) + 1), block
        if env.done:
            keys = [(q["total"], q["full_rows"]) for q in env.score_breakdown()]
            ties = keys.count(max(keys))
            block["wins"][str(len(raw["actions"]))] = [round((k == max(keys)) / ties, 4) for k in keys]
        yield 1.0, block

    def _decision(self, game, played: int, probs: dict[int, float]) -> dict[str, list[float]]:
        """``{action: [win, loss, se]}``; {} if there was nothing to compare."""
        cands = [a for a in sorted(probs, key=lambda a: -probs[a])[:TOP] if probs[a] >= MIN_PROB]
        cands += [played] if played not in cands else []
        if len(cands) < 2:
            return {}
        j, p, got = cands.index(played), game.turn, np.zeros((len(cands), 0))
        while True:
            got = np.concatenate([got, self._play(game, cands, BLOCK)[:, :, p]], 1)
            n, win = got.shape[1], got.mean(1)
            gap = got[win.argmax()] - got
            loss, se = gap.mean(1), gap.std(1) / n ** 0.5
            if n >= MANY or (n >= FEW and (loss[j] == 0 or loss[j] >= 2 * CLEAR * se[j])):
                break
        return {str(a): [round(float(x), 4) for x in (win[q], loss[q], se[q])] for q, a in enumerate(cands)}
