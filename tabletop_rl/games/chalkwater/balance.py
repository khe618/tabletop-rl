"""How good each card is in the hands of a trained bot, to set prices by.

    python -m tabletop_rl.games.chalkwater.balance runs/chalkwater/latest.npz --games 40000

``first``: how much more often a player wins (in points of a percent) when the card is among the
ten (or founders: the two) they are first dealt to choose from. The deal is random, so nothing else explains it. ``kept``:
how often it is then kept, and ``built``: in how many games someone plays it.
"""

from __future__ import annotations

import argparse
import multiprocessing as mp
import os

import numpy as np

from tabletop_rl.rl.agents import load_params
from tabletop_rl.rl.npolicy import forward, sample

from .env import CARDS, DONE, K, MARGIN_CLIP, MARGIN_COEF, N_ACTIONS, N_PLAYERS, OBS_DIM, SELL, TAKE, _sc


def play(job) -> tuple[np.ndarray, ...]:
    """For each card: seats dealt it first, their wins, times kept, games in which it was played; and
    [games, wins of seat 0, years, points]."""
    params, games, seed, n = job
    v, rng = _sc.VecEnv(games, seed, MARGIN_COEF, MARGIN_CLIP, n_players=n), np.random.default_rng(seed)
    while True:
        e, s = v.to_act()
        if not len(e):
            break
        o, m = np.empty((len(e), OBS_DIM), np.float32), np.empty((len(e), N_ACTIONS), bool)
        v.observe_into(o, e, s)
        v.masks_into(m, e, s)
        v.step(e, s, sample(forward(params, o, m)[0], rng)[0])
    seen, won, kept, built, about = (np.zeros(n) for n in (K, K, K, K, 4))
    for i in range(games):
        h, r = v.history(i), v.rewards(i)
        for p in range(n):
            plans = v.first_plans(i, p)
            seen[plans] += 1
            won[plans] += r[p] > 0
            own = [a for q, a in h if q == p]
            first = own[:own.index(DONE)] if DONE in own else own
            kept[[a - TAKE for a in first if TAKE <= a < SELL]] += 1
        built[list({a for _, a in h if a < K})] += 1
        about += [1, r[0] > 0, v.view(i)["year"], sum(x["total"] for x in v.scores(i)) / n]
    return seen, won, kept, built, about


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("agent")
    ap.add_argument("--games", type=int, default=40000)
    ap.add_argument("--players", type=int, default=N_PLAYERS)
    ap.add_argument("--workers", type=int, default=4)
    a = ap.parse_args(argv)
    params, batch = load_params(a.agent)[0], 250
    os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
    with mp.get_context("spawn").Pool(a.workers) as pool:
        res = pool.map(play, [(params, batch, 10 ** 8 + i * batch, a.players) for i in range(a.games // batch)], chunksize=1)
    seen, won, kept, built, (n, first, years, points) = (sum(x) for x in zip(*res))
    print(f"{n:.0f} games: the first player wins {100 * first / n:.1f}%, {years / n:.2f} years, {points / n:.1f} points each")
    rate = won / seen
    gain = 100 * (rate - (won.sum() - won) / (seen.sum() - seen))
    for k in np.argsort(-gain):
        c = CARDS[k]
        print(f"{gain[k]:+5.1f} +/- {98 / seen[k] ** 0.5:.1f}  kept {100 * kept[k] / seen[k]:3.0f}%  built {100 * built[k] / n:3.0f}%  "
              f"{c['name']:<17} {c['cost']}  {c['need']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
