"""Thinking ahead in Dominion: ``tabletop_rl.rl.search`` for every decision.

Matches, one seat of A against B in all the others, each seat as often:

    python -m tabletop_rl.games.dominion.search --a models/dominion-v1/latest.npz --a-sims 64 \\
        --b models/dominion-v1/latest.npz --games 400

``--b`` can also be a scripted bot's name. The number of players is the one A was trained for.
"""

from __future__ import annotations

import argparse
import multiprocessing as mp
import os
import time

import numpy as np

from tabletop_rl.rl import search
from tabletop_rl.rl.npolicy import forward

from .env import BOTS, MARGIN_CLIP, MARGIN_COEF, N_ACTIONS, PLAYER_COUNTS, _sc, shape

HORIZON = 5        # of the player's own decisions, one or two turns


def players_of(params: dict) -> int:
    """The number of players a network was trained for: how much it reads says so."""
    items = params.get("items")
    dim = len(items["rest"]) + sum(g[0][1] * g[0][2] for g in items["groups"]) if items else len(params["trunk"][0][0])
    for n in PLAYER_COUNTS:
        if shape(n)[2] == dim:
            return n
    raise ValueError(f"no number of players goes with {dim} observations")


class Searcher(search.Searcher):
    def __init__(self, params, horizon: int | None = HORIZON, **kw):
        self.n_players = n = players_of(params)
        super().__init__(params, lambda k: _sc.VecEnv(k, 0, MARGIN_COEF, MARGIN_CLIP, n_players=n), shape(n)[2], N_ACTIONS,
                         lambda obs: np.ones(len(obs), dtype=bool), horizon=horizon, **kw)


def _match(job) -> tuple[list[float], float, int]:
    a, b, games, seed, kw = job
    n = players_of(a)
    players = [(p, Searcher(p, seed=[seed, i], **k) if k else None) for i, (p, k) in enumerate(zip((a, b), kw))]
    v = _sc.VecEnv(games, 0, MARGIN_COEF, MARGIN_CLIP, n_players=n)
    for i in range(games):
        v.reset(i, seed + i // n)            # A plays every deal from every seat
    spent, searched, turn = 0.0, 0, 0
    while True:
        e, s = v.to_act()
        if not len(e):
            won = [v.view(i)["winners"] for i in range(games)]
            return [(i % n in w) / len(w) for i, w in enumerate(won)], spent, searched
        turn += 1
        act = np.zeros(len(e), np.int64)
        for k, (p, searcher) in enumerate(players):
            mine = (s != e % n) == bool(k)
            if not mine.any():
                continue
            ei, si = e[mine], s[mine]
            if isinstance(p, str):
                act[mine] = v.bot_act(ei, si, p, seed + turn)
                continue
            o, m = np.empty((len(ei), shape(n)[2]), np.float32), np.empty((len(ei), N_ACTIONS), bool)
            v.observe_into(o, ei, si)
            v.masks_into(m, ei, si)
            lg = forward(p, o, m)[0]
            if searcher:
                t = time.perf_counter()
                lg, info = searcher.improve(v, ei, si, o, lg)
                if k == 0:
                    spent += time.perf_counter() - t
                    searched += sum(x is not None for x in info)
            act[mine] = lg.argmax(1)
        v.step(e, s, act)


def match(a: dict, b: dict | str, games: int, kw_a: dict | None = None, kw_b: dict | None = None, seed: int = 1,
          workers: int = 4) -> dict:
    """How often A wins (a shared win counts in part; 1 in ``n`` is even), all playing their likeliest move. ``kw``: search settings, None for none."""
    seats = players_of(a)
    batch = seats * (10 if kw_a or kw_b else 125)
    n = max(1, round(games / batch))
    jobs = [(a, b, batch, seed * 10_000_000 + i * batch, (kw_a, kw_b)) for i in range(n)]
    # the batches are small: more threads in every worker only get in each other's way (40 times slower)
    os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
    with mp.get_context("spawn").Pool(workers) as pool:
        res = pool.map(_match, jobs, chunksize=1)
    x = np.array([w for r in res for w in r[0]])
    deals = x.reshape(-1, seats).mean(1)     # the games of a deal aren't independent
    moves = sum(r[2] for r in res)
    return {"win": 100 * x.mean(), "margin": 196 * deals.std() / len(deals) ** 0.5, "games": len(x),
            "ms_per_move": 1000 * sum(r[1] for r in res) / moves if moves else None}


def main(argv=None) -> int:
    from tabletop_rl.rl.agents import load_params
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--games", type=int, default=1000)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--seed", type=int, default=1)
    for k in "ab":
        ap.add_argument(f"--{k}", required=True, help="weights (.npz)" + (", or a scripted bot" if k == "b" else ""))
        ap.add_argument(f"--{k}-sims", type=int, default=0, help="0: no search")
        ap.add_argument(f"--{k}-top", type=int, default=5)
        ap.add_argument(f"--{k}-horizon", type=int, default=HORIZON, help="-1: to the end of the game")
        ap.add_argument(f"--{k}-eta", type=float, default=10.0)
    x = vars(ap.parse_args(argv))

    def kw(k):
        h = x[f"{k}_horizon"]
        return dict(sims=x[f"{k}_sims"], top=x[f"{k}_top"], eta=x[f"{k}_eta"], horizon=None if h < 0 else h) if x[f"{k}_sims"] else None
    b = x["b"] if x["b"] in BOTS else load_params(x["b"])[0]
    t = time.time()
    r = match(load_params(x["a"])[0], b, x["games"], kw("a"), kw("b"), x["seed"], x["workers"])
    ms = f", {r['ms_per_move']:.0f} ms per searched move" if r["ms_per_move"] else ""
    print(f"A {kw('a')} against B {kw('b')}: wins {r['win']:.1f}% +/- {r['margin']:.1f} ({r['games']} games, "
          f"{time.time() - t:.0f}s{ms})", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
