"""Which decisions does a Ticket to Ride bot get wrong? Self-play of its likeliest moves; on a
sample of decisions every likely move is played out to the end many times, and what the best
one gains over the bot's own is added up by kind of decision.

    python scripts/ttr_mistakes.py models/ttr3/latest.npz --games 100

The better move is chosen on half of the play-outs and its gain measured on the other
half (and the other way round), so luck doesn't count as a mistake. Gains are in reward: 1 = one
place up for certain (2 = last to first).
"""

from __future__ import annotations

import argparse
from collections import defaultdict

import numpy as np

from tabletop_rl.games.ticket_to_ride import engine as g
from tabletop_rl.games.ticket_to_ride.env import OBS_LAYOUT
from tabletop_rl.games.ticket_to_ride.search import Searcher
from tabletop_rl.rl.agents import load_params
from tabletop_rl.rl.npolicy import forward, log_softmax
from tabletop_rl.rl.search import one_thread_pool

KINDS = ((g.DRAW_OPEN, "deck card"), (g.DRAW_OPEN + g.LOCO, "face-up color"), (g.DRAW_TICKETS, "face-up locomotive"),
         (g.PASS, "draw tickets"), (g.KEEP, "pass"), (g.BUILD, "keep tickets"), (g.N_ACTIONS, "build"))
PARTS = ((0, "0-9 trains used"), (10, "10-19"), (20, "20-29"), (30, "30-39"), (40, "40 on"))
_TRAINS = OBS_LAYOUT["me.trains"].start


def kind(a: int) -> str:
    return next(name for end, name in KINDS if a < end)


def work(job):
    params, games, seed, sims, frac = job
    s_ = Searcher(params, sims=sims, seed=seed)
    rng = np.random.default_rng([seed, 1])
    v = s_.make(games)
    for i in range(games):
        v.reset(i, seed + i)
    rows, seen = [], 0
    while True:
        e, s = v.to_act()
        if not len(e):
            return rows, seen
        o, m = np.empty((len(e), s_.obs_dim), np.float32), np.empty((len(e), s_.n_actions), bool)
        v.observe_into(o, e, s)
        v.masks_into(m, e, s)
        lg = forward(params, o, m)[0]
        act, p = lg.argmax(1), np.exp(log_softmax(lg))
        main = s_.main(o)
        seen += int(main.sum())
        jobs = [j for j in s_.candidates(o, lg) if rng.random() < frac]
        for (i, c), x in zip(jobs, s_.measure(v, e, s, jobs)):
            half, gain, better = sims // 2, 0.0, []
            for a, b in ((x[:, :half], x[:, half:]), (x[:, half:], x[:, :half])):
                k = int(a.mean(1).argmax())
                gain += (b[k].mean() - b[0].mean()) / 2          # c[0] is the bot's own move
                better.append(int(c[k]))
            rows.append((round((1 - o[i, _TRAINS]) * g.TRAINS), int(c[0]), better[0], better[1], gain, float(p[i, c[0]])))
        v.step(e, s, act)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("agent")
    ap.add_argument("--games", type=int, default=100)
    ap.add_argument("--sims", type=int, default=48)
    ap.add_argument("--frac", type=float, default=0.08, help="share of decisions examined")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--seed", type=int, default=77)
    a = ap.parse_args()
    params, n = load_params(a.agent)[0], 25
    jobs = [(params, n, a.seed * 1_000_000 + i * n, a.sims, a.frac) for i in range(a.games // n)]
    with one_thread_pool(a.workers) as pool:
        res = pool.map(work, jobs, chunksize=1)
    rows = [r for x in res for r in x[0]]
    seats = 3 * n * len(jobs)
    scale = 1 / (a.frac * seats)                                 # per player and game
    gain = np.array([r[4] for r in rows])
    print(f"{len(rows)} decisions examined; {sum(x[1] for x in res) / seats:.1f} decisions per player and game, "
          f"{len(rows) * scale:.1f} of them with a real choice")
    print(f"one better move is worth {gain.mean():+.4f} +/- {1.96 * gain.std() / len(gain) ** .5:.4f}; "
          f"over a game {gain.sum() * scale:+.2f}")

    def table(title, key):
        groups = defaultdict(list)
        for r in rows:
            for k, w in key(r):
                groups[k].append((r[4], w))
        print(f"\n{title:<46}{'per game':>9}{'gain each':>11}{'+/-':>7}{'total':>8}")
        order = sorted(groups.items(), key=lambda x: -sum(g_ * w for g_, w in x[1]))
        for k, xs in order[:14]:
            x, w = np.array(xs).T
            mean = (x * w).sum() / w.sum()
            print(f"{k:<46}{w.sum() * scale:>9.2f}{mean:>+11.4f}"
                  f"{1.96 * x.std() / max(1, len(x)) ** .5:>7.4f}{(x * w).sum() * scale:>+8.3f}")

    table("when", lambda r: [(next(n for lo, n in reversed(PARTS) if r[0] >= lo), 1)])
    table("the bot's move", lambda r: [(kind(r[1]), 1)])
    table("the bot's move -> the better one", lambda r: [
        (f"{kind(r[1])} -> {'same move' if b == r[1] else kind(b)}", .5) for b in r[2:4]])
    routes = lambda r, b: "same" if g.B_ROUTE[r - g.BUILD] == g.B_ROUTE[b - g.BUILD] else "another"      # noqa: E731
    table("a build -> a better build: the route", lambda r: [
        (routes(r[1], b), .5) for b in r[2:4] if r[1] >= g.BUILD and b >= g.BUILD and b != r[1]])
    table("how sure the bot was", lambda r: [(f"{int(min(r[5], .999) * 5) * 20}-{int(min(r[5], .999) * 5) * 20 + 20}%", 1)])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
