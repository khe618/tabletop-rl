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
"""

from __future__ import annotations

import time

import numpy as np

from tabletop_rl.rl.npolicy import forward, log_softmax, sample

from .env import OBS_DIM, OBS_LAYOUT, SevenWondersEnv  # noqa: F401
from .vec_env import SevenWondersVecEnv, _wc

N_ACT = _wc.ACTION_SIZE
_PICK = OBS_LAYOUT["decision"].start


def numpy_net(params: dict, rng: np.random.Generator):
    """``net(obs, mask) -> (sampled actions, values)`` for ``Searcher``."""
    def net(o, m):
        logits, value = forward(params, o, m)
        return sample(logits, rng)[0], value
    return net


class Searcher:
    """``params``: numpy weights, or a function like ``numpy_net``'s (the
    trainer passes one that runs on the graphics card)."""

    def __init__(self, params, sims: int = 64, top: int = 5, min_prob: float = 0.02,
                 horizon: int | None = None, eta: float = 10.0, seed: int = 0):
        self.sims, self.top, self.min_prob = sims, top, min_prob
        self.horizon, self.eta = horizon, eta
        self.rng = np.random.default_rng(seed)
        self.params = params
        self.net = params if callable(params) else self.numpy_net()
        self.v = None
        self.cap = 0

    def numpy_net(self):
        return numpy_net(self.params, self.rng)

    def _room(self, k: int) -> None:
        if k > self.cap:
            self.cap = k
            self.v = SevenWondersVecEnv(k)._v
            self.obs = np.empty((3 * k, OBS_DIM), np.float32)
            self.mask = np.empty((3 * k, N_ACT), bool)

    def improve(self, src, envs, seats, obs, logits, deadline: float | None = None):
        """Improved log-probabilities for a batch of ``pick`` decisions; rows of
        other kinds, or with one real candidate, keep the network's.
        Returns ``(new logits, per-row {action: average result} or None)``.
        ``deadline`` (``time.perf_counter()``): TimeoutError once it has passed."""
        logp = log_softmax(logits)
        jobs = []
        for i in range(len(envs)):
            if not obs[i, _PICK]:
                continue
            c = np.argsort(-logp[i])[:self.top]
            c = c[np.exp(logp[i, c]) >= self.min_prob]
            if len(c) > 1:
                jobs.append((i, c))
        new, info = logp.copy(), [None] * len(envs)
        if not jobs:
            return new, info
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
            left[e[mine & ~fresh & (o[:, _PICK] > 0)]] -= 1
            first[e[fresh]] = -1
            go = on[e]
            for d in v.step(e[go], s[go], a[go]).tolist():
                out[d] = v.rewards(d)[me[d]]
                on[d] = False
        at = 0
        for i, c in jobs:
            q = out[at:at + len(c) * S].reshape(len(c), S).mean(1)
            at += len(c) * S
            z = logp[i, c] + self.eta * (q - q.mean())
            mass = np.log(np.exp(logp[i, c]).sum())
            new[i, c] = z - np.log(np.exp(z - z.max()).sum()) - z.max() + mass
            info[i] = dict(zip(c.tolist(), q.tolist()))
        return new, info


def _match(job) -> tuple[np.ndarray, int]:
    """Games of the searcher (one seat) against two copies of ``opp``; first-place shares."""
    params, opp, games, seed, kw = job
    rng = np.random.default_rng([seed, 9])
    v = SevenWondersVecEnv(games, seed=seed)._v
    s_ = Searcher(params, seed=seed, **kw) if kw is not None else None
    share, searched = np.zeros(games), 0
    while True:
        e, s = v.to_act()
        if not len(e):
            break
        o, m = np.empty((len(e), OBS_DIM), np.float32), np.empty((len(e), N_ACT), bool)
        v.observe_into(o, e, s)
        v.masks_into(m, e, s)
        a = np.zeros(len(e), np.int64)
        mine = s == e % 3
        lg = forward(params, o[mine], m[mine])[0]
        if s_ is not None and mine.any():
            lg, info = s_.improve(v, e[mine], s[mine], o[mine], lg)
            searched += sum(x is not None for x in info)
        a[mine] = lg.argmax(1)
        a[~mine] = forward(opp, o[~mine], m[~mine])[0].argmax(1)
        for d in v.step(e, s, a).tolist():
            r = np.asarray(v.rewards(d))
            share[d] = r[d % 3] > np.delete(r, d % 3).max()
            tie = np.isclose(r, r.max()).sum()
            if tie > 1 and np.isclose(r[d % 3], r.max()):
                share[d] = 1 / tie
    del rng
    return share, searched


def main(argv=None) -> int:
    import argparse
    import multiprocessing as mp

    from tabletop_rl.rl.agents import load_params
    ap = argparse.ArgumentParser(description="How much does thinking ahead help? One searching seat, two not.")
    ap.add_argument("--agent", required=True)
    ap.add_argument("--opp", help="default: the agent itself, without search")
    ap.add_argument("--games", type=int, default=480)
    ap.add_argument("--batch", type=int, default=12)
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--sims", type=int, default=64, help="0: no search")
    ap.add_argument("--top", type=int, default=5)
    ap.add_argument("--horizon", type=int, default=-1, help="-1: to the end")
    ap.add_argument("--eta", type=float, default=10.0)
    a = ap.parse_args(argv)
    p = load_params(a.agent)[0]
    opp = load_params(a.opp)[0] if a.opp else p
    kw = None if a.sims == 0 else dict(sims=a.sims, top=a.top, eta=a.eta,
                                       horizon=None if a.horizon < 0 else a.horizon)
    jobs = [(p, opp, a.batch, a.seed * 1_000_000 + i * a.batch, kw) for i in range(a.games // a.batch)]
    t = time.time()
    with mp.get_context("spawn").Pool(a.workers) as pool:
        res = pool.map(_match, jobs, chunksize=1)
    x = np.concatenate([r[0] for r in res])
    n = sum(r[1] for r in res)
    dt = time.time() - t
    print(f"sims {a.sims} horizon {a.horizon} eta {a.eta}: first {100 * x.mean():.1f}% "
          f"± {196 * x.std() / len(x) ** 0.5:.1f} ({len(x)} games, {dt:.0f}s"
          + (f", {1000 * dt * a.workers / n:.0f} ms per searched move on one core)" if n else ")"), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
