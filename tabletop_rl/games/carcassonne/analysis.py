"""What each move of a finished game was worth, for the site's game reviews (the contract is
in ``tabletop_rl/ui/analysis.py``).

Playing a game to its end takes the network a tenth of a second, too long to do thousands of
times. So each of many futures (the tiles to come, reshuffled) is played for one round of the
table, and the network then says how each seat stands: its expected placing and margin. ``FIT``
turns that into the chance to finish first. It comes from what happened in games the network
played against itself, and is checked on others:

    python -m tabletop_rl.games.carcassonne.analysis models/carcassonne-4p-v1/latest.npz --players 4

Close to the end the futures are played out and the wins counted. Moves compared at a decision
meet the same futures: ``loss`` is how much less often a move wins than the best of them, and
``se`` the standard error of that difference.
"""

from __future__ import annotations

import argparse
from typing import Callable, Iterator

import numpy as np

from .agent import load
from .env import KINDS, CarcassonneEnv

TILES = sum(k["count"] for k in KINDS)
# by number of players: the weights of ``features`` for the site's bot at that table; run this
# module again when that bot changes
FIT = {2: (0.11, 0.86, 1.85, -1.04, 1.82), 3: (-0.30, 0.58, 3.61, -0.26, 0.32),
       4: (-0.20, 0.35, 4.48, -0.48, 0.12), 5: (-0.37, 0.42, 4.50, -0.45, 0.52)}
LATE = 12                # tiles left from which games are played to the end
CHANCES = 16             # futures for the win chances at a step
TOP, MIN_PROB = 4, 0.02
BLOCK = 24               # futures added to a decision at a time
FEW, MANY = 24, 96       # futures per move: at first, and while the played move's loss is unclear
CLEAR = 2.0              # standard errors


def features(placing, margin, left) -> np.ndarray:
    """A margin says more the fewer tiles are left."""
    u, a = np.asarray(left) / TILES, np.arctanh(np.clip(placing, -.99, .99))
    return np.stack([np.ones_like(u), a, margin / np.sqrt(u + 0.02), u, a * u], -1)


def chance(weights, standing: np.ndarray) -> np.ndarray:
    """Each seat's chance to finish first, from ``Net.outlook`` (..., seats, 3)."""
    x = standing.astype(np.float64)
    placing, margin, left = np.moveaxis(x, -1, 0)
    over = left < 0             # then ``placing`` is its share of first place
    p = 1 / (1 + np.exp(-features(placing, margin, np.maximum(left, 0)) @ np.asarray(weights)))
    p = np.where(over, placing, p)
    return p / p.sum(-1, keepdims=True)


class Analyst:
    """``pause()`` is called often, and may block while a live game needs the processor."""

    def __init__(self, net, pause: Callable[[], None] | None = None, seed: int = 0):
        self.net, self.pause = net, pause or (lambda: None)
        self.rng = np.random.default_rng(seed)

    def _play(self, game, actions: list[int], n: int, left: int) -> np.ndarray:
        """Chances to finish first: (actions, futures, seats)."""
        self.pause()
        turns = TILES if left <= LATE else self.seats
        return chance(FIT[self.seats], self.net.outlook(game, actions, turns, n, int(self.rng.integers(0, 2 ** 62))))

    def run(self, raw: dict, known: dict | None = None) -> Iterator[tuple[float, dict]]:
        self.seats = len(raw["players"])
        if self.seats not in FIT:
            raise ValueError(f"no win chances for {self.seats} players yet (FIT)")
        known = known or {}
        block: dict = {"wins": dict(known.get("wins") or {}),
                       "moves": {i: dict(m) for i, m in (known.get("moves") or {}).items()}}
        review = {(int(i), int(p)) for p, at in ((raw.get("review") or {}).get("steps") or {}).items() for i in at}
        notes = raw.get("annotations") or {}
        env = CarcassonneEnv(n_players=self.seats)
        env.reset(raw["seed"])
        for i, (p, a) in enumerate(raw["actions"]):
            at, seat, view = str(i), str(p), env.view()
            if at not in block["wins"] and view["phase"] == "lay":
                block["wins"][at] = self._play(env.game, [-1], CHANCES, view["left"])[0].mean(0).round(4).tolist()
            if (i, p) in review and seat not in block["moves"].get(at, {}):
                probs = ((notes.get(at) or {}).get(seat) or {}).get("probs") or {}
                worth = self._decision(env.game, int(a), {int(k): q for k, q in probs.items()}, p, view["left"])
                if worth:
                    block["moves"].setdefault(at, {})[seat] = worth
            env.step({p: a})
            yield (i + 1) / (len(raw["actions"]) + 1), block
        if env.done:
            score = np.array([s["total"] for s in env.score_breakdown()])
            top = score == score.max()
            block["wins"][str(len(raw["actions"]))] = (top / top.sum()).round(4).tolist()
        yield 1.0, block

    def _decision(self, game, played: int, probs: dict[int, float], p: int, left: int) -> dict[str, list[float]]:
        """``{action: [win, loss, se]}``; {} if there was nothing to compare."""
        cands = [a for a in sorted(probs, key=lambda a: -probs[a])[:TOP] if probs[a] >= MIN_PROB]
        cands += [played] if played not in cands else []
        if len(cands) < 2:
            return {}
        j, got = cands.index(played), np.zeros((len(cands), 0))
        while True:
            got = np.concatenate([got, self._play(game, cands, BLOCK, left)[:, :, p]], 1)
            n, win = got.shape[1], got.mean(1)
            gap = got[win.argmax()] - got
            loss, se = gap.mean(1), gap.std(1) / n ** 0.5
            if n >= MANY or (n >= FEW and (loss[j] == 0 or loss[j] >= 2 * CLEAR * se[j])):
                break
        return {str(a): [round(float(x), 4) for x in (win[q], loss[q], se[q])] for q, a in enumerate(cands)}


def fit(rows: np.ndarray) -> np.ndarray:
    """Weights that turn how a seat stood into its share of first place (logistic
    regression). ``rows``: ``Net.trace``."""
    x, y = features(*rows[:, :3].T.astype(np.float64)), rows[:, 3]
    w = np.zeros(x.shape[1])
    for _ in range(30):
        p = 1 / (1 + np.exp(-x @ w))
        w += np.linalg.solve((x * (p * (1 - p) + 1e-9)[:, None]).T @ x + 1e-6 * np.eye(len(w)), x.T @ (y - p))
    return w


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description="Fit the win chances of a network and check them on other games.")
    ap.add_argument("agent")
    ap.add_argument("--players", type=int, default=3)
    ap.add_argument("--games", type=int, default=1000, help="to fit on; half as many more to check")
    ap.add_argument("--seed", type=int, default=5_000_000)
    a = ap.parse_args(argv)
    net = load(a.agent)
    w = fit(net.trace(a.games, a.seed, a.players))
    print("weights:", tuple(w.round(2).tolist()))
    test = net.trace(a.games // 2, a.seed + a.games, a.players)
    p, y, left = 1 / (1 + np.exp(-features(*test[:, :3].T.astype(np.float64)) @ w)), test[:, 3], test[:, 2]
    for lo, hi in ((48, TILES), (24, 48), (0, 24)):
        print(f"{lo} to {hi} tiles left: said, and what came of it (turns)")
        for b in range(10):
            m = (left >= lo) & (left < hi) & (p >= b / 10) & (p < (b + 1) / 10)
            if m.sum() >= 100:
                print(f"  {p[m].mean():5.0%} {y[m].mean():5.0%}  ({m.sum()})")


if __name__ == "__main__":
    main()
