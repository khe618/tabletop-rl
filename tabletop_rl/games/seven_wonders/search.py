"""Thinking ahead in 7 Wonders: ``tabletop_rl.rl.search`` for card choices."""

from __future__ import annotations

import time

import numpy as np

from tabletop_rl.rl import search
from tabletop_rl.rl.npolicy import forward, log_softmax, sample  # noqa: F401

from .env import OBS_DIM, OBS_LAYOUT, SevenWondersEnv  # noqa: F401
from .vec_env import SevenWondersVecEnv, _wc

N_ACT = _wc.ACTION_SIZE
_PICK = OBS_LAYOUT["decision"].start


class Searcher(search.Searcher):
    def __init__(self, params, **kw):
        super().__init__(params, lambda k: SevenWondersVecEnv(k)._v, OBS_DIM, N_ACT, lambda obs: obs[:, _PICK] > 0, **kw)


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
