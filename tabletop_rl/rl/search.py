"""Think ahead at play time: try the likeliest moves out and shift towards the better ones.

For a decision, every candidate move is played in many copies of the game whose
hidden cards are redealt at random from what the player can't see
(``VecEnv.fork``), with the network playing all seats afterwards. The result is
the network's own probabilities, reweighted by ``exp(eta * average result)``: one
step of mirror descent from the network's policy, after the search of Sokota et
al., "The Update-Equivalence Framework for Decision-Time Planning"
(arXiv:2304.13138). All candidates meet the same deals, so luck mostly cancels.

``horizon``: how many of the player's own later decisions to play before asking
the value network (None = to the end of the game).

Matches, one seat of A against B in all the others, each a network with or without search:

    python -m tabletop_rl.rl.search --game splendor --a models/splendor-v2/latest.npz --a-sims 16 \\
        --b models/splendor-v2/latest.npz --games 1000

The game's ``search`` module provides ``Searcher(params, **settings)``.
"""

from __future__ import annotations

import argparse
import importlib
import multiprocessing as mp
import os
import time
from typing import Callable

import numpy as np

from .npolicy import MASK_VALUE, forward, log_softmax, sample


def numpy_net(params: dict, rng: np.random.Generator):
    """``net(obs, mask) -> (sampled actions, values)`` for ``Searcher``."""
    def net(o, m):
        logits, value = forward(params, o, m)
        return sample(logits, rng)[0], value
    return net


class Searcher:
    """``params``: numpy weights, or a function like ``numpy_net``'s (the
    trainer passes one that runs on the graphics card).

    ``make(k)`` builds the game's Rust ``VecEnv`` (one with ``fork``) with ``k``
    slots; ``main(obs)`` says for each row whether it is a decision worth searching
    (the others, such as how to pay, keep the network's choice). ``clock(obs)`` says which of
    the player's decisions ``horizon`` counts, if not all of those."""

    def __init__(self, params, make: Callable, obs_dim: int, n_actions: int, main: Callable, sims: int = 64,
                 top: int = 5, min_prob: float = 0.02, horizon: int | None = None, eta: float = 10.0, seed: int = 0,
                 n_players: int = 3, clock: Callable | None = None):
        self.n_players = n_players
        self.clock = clock or main
        self.make, self.obs_dim, self.n_actions, self.main = make, obs_dim, n_actions, main
        self.sims, self.top, self.min_prob = sims, top, min_prob
        self.horizon, self.eta = horizon, eta
        self.rng = np.random.default_rng(seed)
        self.params = params
        self.net = params if callable(params) else self.numpy_net()
        self.v = None
        self.cap = 0
        self.lots = 0           # of ``sims``, that the last ``improve`` made

    def numpy_net(self):
        return numpy_net(self.params, self.rng)

    def _room(self, k: int) -> None:
        if k > self.cap:
            self.cap = k
            self.v = self.make(k)
            self.obs = np.empty((self.n_players * k, self.obs_dim), np.float32)
            self.mask = np.empty((self.n_players * k, self.n_actions), bool)

    def candidates(self, obs, logits) -> list[tuple[int, np.ndarray]]:
        """(row, its likeliest actions) for every row with a real choice."""
        logp, jobs = log_softmax(logits), []
        for i in np.flatnonzero(self.main(obs)):
            c = np.argsort(-logp[i])[:self.top]
            c = c[(logits[i, c] > MASK_VALUE) & (np.exp(logp[i, c]) >= self.min_prob)]
            if len(c) > 1:
                jobs.append((int(i), c))
        return jobs

    def measure(self, src, envs, seats, jobs, deadline: float | None = None) -> list[np.ndarray]:
        """For each (row, actions): the results, shape (actions, sims). A column is
        one deal of the hidden cards, the same for every action."""
        if not jobs:
            return []
        S = self.sims
        total = sum(len(c) for _, c in jobs) * S
        self._room(total)
        v = self.v
        me = np.zeros(self.cap, np.int64)
        first = np.full(self.cap, -1, np.int64)
        on = np.zeros(self.cap, bool)
        left = np.full(self.cap, 1 << 30 if self.horizon is None else self.horizon, np.int64)
        out = np.zeros(self.cap)
        at = 0
        for i, c in jobs:
            ids = np.arange(at, at + len(c) * S)
            seeds = np.tile(self.rng.integers(0, 2 ** 62, S), len(c))
            v.fork(src, int(envs[i]), int(seats[i]), ids, seeds)
            me[ids], first[ids] = seats[i], np.repeat(c, S)
            at += len(ids)
        on[:at] = True
        while on.any():
            if deadline is not None and time.perf_counter() > deadline:
                raise TimeoutError("out of time")
            e, s = v.to_act()
            keep = on[e]
            e, s = e[keep], s[keep]
            k = len(e)
            o, m = self.obs[:k], self.mask[:k]
            v.observe_into(o, e, s)
            v.masks_into(m, e, s)
            a, val = self.net(o, m)
            mine = s == me[e]
            fresh = mine & (first[e] >= 0)
            a[fresh] = first[e[fresh]]
            stop = mine & ~fresh & (left[e] <= 0)
            if stop.any():
                out[e[stop]] = val[stop]
                on[e[stop]] = False
            left[e[mine & ~fresh & self.clock(o)]] -= 1
            first[e[fresh]] = -1
            go = on[e]
            for d in v.step(e[go], s[go], a[go]).tolist():
                out[d] = v.rewards(d)[me[d]]
                on[d] = False
        parts, at = [], 0
        for _, c in jobs:
            parts.append(out[at:at + len(c) * S].reshape(len(c), S))
            at += len(c) * S
        return parts

    def improve(self, src, envs, seats, obs, logits, deadline: float | None = None, times: int = 1,
                more_until: float | None = None):
        """Improved log-probabilities for a batch of ``main`` decisions; rows of
        other kinds, or with one real candidate, keep the network's.
        Returns ``(new logits, per-row {action: average result} or None)``.
        ``deadline`` (``time.perf_counter()``): TimeoutError once it has passed.
        ``times``: so many times the ``sims``, one lot after another. After the first, only
        those that should be done by ``more_until`` (the deadline, if left out)."""
        logp, jobs = log_softmax(logits), self.candidates(obs, logits)
        new, info = logp.copy(), [None] * len(envs)
        lots, took = [], 0.0            # of each: the average results, by row and action
        end = deadline if more_until is None else more_until
        for _ in range(times if jobs else 0):
            start = time.perf_counter()
            if lots and end is not None and start + took > end:
                break
            try:
                lots.append([x.mean(1) for x in self.measure(src, envs, seats, jobs, deadline)])
            except TimeoutError:
                if not lots:
                    raise
                break
            took = time.perf_counter() - start
        self.lots = len(lots)
        for (i, c), *x in zip(jobs, *lots):
            q = np.mean(x, axis=0)
            new[i, c] = self.reweigh(logp[i, c], q)
            info[i] = dict(zip(c.tolist(), q.tolist()))
        return new, info

    def reweigh(self, logp: np.ndarray, q: np.ndarray) -> np.ndarray:
        """The log-probabilities of one row's candidates, shifted towards better average results."""
        z = logp + self.eta * (q - q.mean())
        return z - np.log(np.exp(z - z.max()).sum()) - z.max() + np.log(np.exp(logp).sum())


def _match(job) -> tuple[np.ndarray, int, float]:
    """A's share of first place in each game, how many moves A searched, and the time that took."""
    game, a, b, games, seed, kw_a, kw_b, env_kw = job
    make = importlib.import_module(f"tabletop_rl.games.{game}.search").Searcher
    # a player without search still needs the shapes that a Searcher knows
    players = [(p, None if isinstance(p, str) else make(p, seed=[seed, k], **env_kw, **(kw or {})), kw is not None)
               for k, (p, kw) in enumerate(((a, kw_a), (b, kw_b)))]
    dims = players[0][1]
    v = dims.make(games)
    for i in range(games):
        v.reset(i, seed + i)
    share, searched, spent = np.zeros(games), 0, 0.0
    while True:
        e, s = v.to_act()
        if not len(e):
            return share, searched, spent
        o, m = np.empty((len(e), dims.obs_dim), np.float32), np.empty((len(e), dims.n_actions), bool)
        v.observe_into(o, e, s)
        v.masks_into(m, e, s)
        act = np.zeros(len(e), np.int64)
        for k, (p, searcher, on) in enumerate(players):
            mine = (s != e % dims.n_players) == bool(k)
            if not mine.any():
                continue
            if searcher is None:
                act[mine] = v.bot_act(e[mine], s[mine], p, seed)
                continue
            lg = forward(p, o[mine], m[mine])[0]
            if on:
                t = time.perf_counter()
                lg, info = searcher.improve(v, e[mine], s[mine], o[mine], lg)
                if k == 0:
                    spent += time.perf_counter() - t
                    searched += sum(x is not None for x in info)
            act[mine] = lg.argmax(1)
        for d in v.step(e, s, act).tolist():
            r = np.asarray(v.rewards(d))
            top = np.isclose(r, r.max())
            share[d] = top[d % dims.n_players] / top.sum()


def one_thread_pool(workers: int):
    """A process pool whose numpy keeps to one thread each; with more, they fight over
    the cores and play many times slower."""
    names = ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS")
    saved = {k: os.environ.get(k) for k in names}
    os.environ.update(dict.fromkeys(names, "1"))
    try:
        return mp.get_context("spawn").Pool(workers)
    finally:
        for k, v in saved.items():
            os.environ.pop(k) if v is None else os.environ.update({k: v})


def match(game: str, a: dict, b: dict | str, games: int, kw_a: dict | None = None, kw_b: dict | None = None, seed: int = 1,
          workers: int = 4, batch: int = 24, env_kwargs: dict | None = None) -> dict:
    """First places of A (one seat, each in turn) against B in all the others (weights, or a scripted
    bot's name), all playing their likeliest move; equal strength is 100% over the number of players. ``kw``: search settings, None for none."""
    if kw_a is None and kw_b is None:
        batch = max(batch, 300)
    n = max(1, round(games / batch))
    jobs = [(game, a, b, batch, seed * 10_000_000 + i * batch, kw_a, kw_b, env_kwargs or {}) for i in range(n)]
    with one_thread_pool(workers) as pool:
        res = pool.map(_match, jobs, chunksize=1)
    x = np.concatenate([r[0] for r in res])
    moves = sum(r[1] for r in res)
    return {"first": 100 * x.mean(), "margin": 196 * x.std() / len(x) ** 0.5, "games": len(x),
            "ms_per_move": 1000 * sum(r[2] for r in res) / moves if moves else None}


def main(argv=None) -> int:
    from .agents import load_params
    ap = argparse.ArgumentParser(description="One seat of A against B in all the others.")
    ap.add_argument("--game", required=True)
    ap.add_argument("--games", type=int, default=1000)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--batch", type=int, default=24, help="games at once in a worker")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--players", type=int, help="how many play, in a game for several numbers")
    for k in "ab":
        ap.add_argument(f"--{k}", required=True,
                        help="weights (.npz)" + (", or a scripted bot" if k == "b" else ""))
        ap.add_argument(f"--{k}-sims", type=int, default=0, help="0: no search")
        ap.add_argument(f"--{k}-top", type=int, default=5)
        ap.add_argument(f"--{k}-min-prob", type=float, default=0.02, help="moves less likely than this aren't tried")
        ap.add_argument(f"--{k}-horizon", type=int, default=-1, help="-1: to the end of the game")
        ap.add_argument(f"--{k}-eta", type=float, default=15.0)
    x = vars(ap.parse_args(argv))

    def kw(k):
        h = x[f"{k}_horizon"]
        return dict(sims=x[f"{k}_sims"], top=x[f"{k}_top"], min_prob=x[f"{k}_min_prob"], eta=x[f"{k}_eta"],
                    horizon=None if h < 0 else h) if x[f"{k}_sims"] else None
    t = time.time()
    b = load_params(x["b"])[0] if x["b"].endswith(".npz") else x["b"]
    r = match(x["game"], load_params(x["a"])[0], b, x["games"], kw("a"), kw("b"), x["seed"],
              x["workers"], x["batch"], {"n_players": x["players"]} if x["players"] else None)
    ms = f", {r['ms_per_move']:.0f} ms per searched move" if r["ms_per_move"] else ""
    print(f"A {kw('a')} against B {kw('b')}: first {r['first']:.1f}% +/- {r['margin']:.1f} "
          f"({r['games']} games, {time.time() - t:.0f}s{ms})", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
