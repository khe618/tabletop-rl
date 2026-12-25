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

A game can be searched if its batched environment (``rl/vecenv.py``) has a raw
engine in ``_v`` with ``fork(src, env, seat, slots, seeds)``. An optional
``thinks_about(obs)`` says which rows are worth it (default: all).
"""

from __future__ import annotations

import time

import numpy as np

from .npolicy import MASK_VALUE, forward, log_softmax, sample
from .vecenv import make_vec_env


def thinks_about(venv, obs: np.ndarray) -> np.ndarray:
    """Which rows are decisions to think ahead about."""
    f = getattr(venv, "thinks_about", None)
    return np.ones(len(obs), bool) if f is None else f(obs)


def numpy_net(params: dict, rng: np.random.Generator):
    """``net(obs, mask) -> (sampled actions, values)`` for ``Searcher``."""
    def net(o, m):
        logits, value = forward(params, o, m)
        return sample(logits, rng)[0], value
    return net


class Searcher:
    """``game``: its name. ``params``: numpy weights, or a function like ``numpy_net``'s (the
    trainer passes one that runs on the graphics card)."""

    def __init__(self, game: str, params, sims: int = 64, top: int = 5, min_prob: float = 0.02,
                 horizon: int | None = None, eta: float = 10.0, seed: int = 0, env_kw: dict | None = None):
        self.game, self.env_kw = game, env_kw or {}
        self.env = make_vec_env(game, 1, **self.env_kw)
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
            self.env = make_vec_env(self.game, k, **self.env_kw)
            self.v, spec = self.env._v, self.env.spec
            self.obs = np.empty((spec.n_players * k, spec.obs_dim), np.float32)
            self.mask = np.empty((spec.n_players * k, spec.action_dim), bool)

    def improve(self, src, envs, seats, obs, logits, deadline: float | None = None):
        """Improved log-probabilities for a batch of decisions; rows that
        aren't worth it (``thinks_about``), or with one real candidate, keep the network's.
        Returns ``(new logits, per-row {action: average result} or None)``.
        ``deadline`` (``time.perf_counter()``): TimeoutError once it has passed."""
        logp = log_softmax(logits)
        jobs = []
        for i in np.flatnonzero(thinks_about(self.env, obs)).tolist():
            c = np.argsort(-logp[i])[:self.top]
            c = c[(np.exp(logp[i, c]) >= self.min_prob) & (logits[i, c] > MASK_VALUE / 2)]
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
            left[e[mine & ~fresh & thinks_about(self.env, o)]] -= 1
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


def win_share(r: np.ndarray, seat: int) -> float:
    """1 for winning, a share of it for a tie for first."""
    r = np.asarray(r)
    first = np.isclose(r, r.max())
    return float(first[seat]) / first.sum()


def match(game: str, params, opp, games: int, seed: int, kw: dict | None, net=None) -> tuple[np.ndarray, int]:
    """Games of the searcher (one seat, a different one for each game of a deal) against
    ``opp`` in the others, on ``games`` slots at once. First-place shares, one row per deal;
    and the number of decisions searched. ``params`` and ``opp`` as for ``Searcher``, but a
    function returns ``(logits, values)``. ``kw`` None: no search; else ``net`` plays its simulated
    games (default: ``params``)."""
    env = make_vec_env(game, games)
    v, n = env._v, env.spec.n_players
    if games % n:
        raise ValueError(f"games must be a multiple of {n}")
    for e in range(games):
        env.reset(e, seed + e // n)
    s_ = Searcher(game, net or params, seed=seed, **kw) if kw is not None else None
    run = [p if callable(p) else (lambda o, m, p=p: forward(p, o, m)) for p in (params, opp)]
    share, searched = np.zeros(games), 0
    while True:
        e, s = v.to_act()
        if not len(e):
            break
        o, m = np.empty((len(e), env.spec.obs_dim), np.float32), np.empty((len(e), env.spec.action_dim), bool)
        v.observe_into(o, e, s)
        v.masks_into(m, e, s)
        a = np.zeros(len(e), np.int64)
        mine = s == e % n
        if mine.any():
            lg = run[0](o[mine], m[mine])[0]
            if s_ is not None:
                lg, info = s_.improve(v, e[mine], s[mine], o[mine], lg)
                searched += sum(x is not None for x in info)
            a[mine] = lg.argmax(1)
        if (~mine).any():
            a[~mine] = run[1](o[~mine], m[~mine])[0].argmax(1)
        for d in v.step(e, s, a).tolist():
            share[d] = win_share(v.rewards(d), d % n)
    return share.reshape(-1, n), searched


def _match(job):
    return match(*job)


def main(argv=None) -> int:
    import argparse
    import multiprocessing as mp

    from .agents import load_params
    ap = argparse.ArgumentParser(description="How much does thinking ahead help? One searching seat, the others not.")
    ap.add_argument("--game", required=True)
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
    jobs = [(a.game, p, opp, a.batch, a.seed * 1_000_000 + i * a.batch, kw) for i in range(a.games // a.batch)]
    t = time.time()
    with mp.get_context("spawn").Pool(a.workers) as pool:
        res = pool.map(_match, jobs, chunksize=1)
    x = np.concatenate([r[0] for r in res]).mean(1)      # by deal: its games are not independent
    n = sum(r[1] for r in res)
    dt = time.time() - t
    print(f"sims {a.sims} horizon {a.horizon} eta {a.eta}: first {100 * x.mean():.1f}% "
          f"± {196 * x.std() / len(x) ** 0.5:.1f} ({a.games // a.batch * a.batch} games, {dt:.0f}s"
          + (f", {1000 * dt * a.workers / n:.0f} ms per searched move on one core)" if n else ")"), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
