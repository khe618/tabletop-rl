"""Rust scripted bots against the Python bots, statistically and per decision.

1. Tournaments: each matchup is played with seat rotation by the Python bots
   (``tabletop_rl.games.seven_wonders.sim.tournament``, Python deals) and by the Rust bots
   (``wonders_core.play_bot_games``, Rust deals). Per bot: first-place rate and
   mean total, with the difference in standard errors.
2. Decision match: Python games of greedy / science / military bots; at every
   decision the Rust bot is asked on the same state. Decisions where the Rust
   bot did not consult its RNG (no tie) must match exactly.

    .venv/Scripts/python scripts/rust_bot_parity.py [--py-games 1200] [--rust-games 12000]
"""

from __future__ import annotations

import argparse
import itertools
import math
import random
import time
from collections import Counter

import numpy as np
import wonders_core as wc

from tabletop_rl.games.seven_wonders.bots import make_bot
from tabletop_rl.games.seven_wonders.engine.game import action_index, legal_actions, new_game, step
from tabletop_rl.games.seven_wonders.sim import choose_wonders, tournament

MATCHUPS = [
    ("greedy", "random", "random"),
    ("military", "greedy", "greedy"),
    ("science", "greedy", "greedy"),
    ("mixed", "greedy", "greedy"),
    ("science", "military", "greedy"),
]


def rust_tournament(specs, games: int, seed0: int = 0) -> list[dict]:
    """Same rows as ``tabletop_rl.games.seven_wonders.sim.tournament`` (rotating seats) from Rust games."""
    perms = list(itertools.permutations(range(len(specs))))
    seeds = list(range(seed0, seed0 + -(-games // len(perms))))
    per: dict[str, dict[str, list]] = {}
    for perm in perms:
        bots = [specs[i] for i in perm]
        scores, ranks, _ = wc.play_bot_games(bots, seeds)
        for seat, i in enumerate(perm):
            a = per.setdefault(specs[i], {"first": [], "total": []})
            a["first"].append(ranks[:, seat] == 1)
            a["total"].append(scores[:, seat, -1])
    rows = []
    for name in dict.fromkeys(specs):
        first = np.concatenate(per[name]["first"]).astype(float)
        total = np.concatenate(per[name]["total"]).astype(float)
        rows.append({"bot": name, "seats": len(first), "first_rate": first.mean(),
                     "first_se": first.std() / math.sqrt(len(first)),
                     "total": total.mean(), "total_se": total.std() / math.sqrt(len(total))})
    return rows


def python_tournament(specs, games: int, seed0: int = 0) -> list[dict]:
    rows = tournament(list(specs), games, seed0=seed0)
    out = []
    for r in rows:
        n = r["seats"]
        p = r["first_rate"]
        out.append({"bot": r["bot"], "seats": n, "first_rate": p, "first_se": math.sqrt(p * (1 - p) / n),
                    "total": r["mean_score"]["total"], "total_se": None})
    return out


def python_total_se(specs, games: int, seed0: int = 0) -> dict[str, float]:
    """Python rows lack a score SD; estimate it from the Rust games (same game)."""
    return {r["bot"]: r["total_se"] * math.sqrt(r["seats"]) for r in rust_tournament(specs, 600, seed0 + 10**6)}


def decision_match(games: int = 150) -> Counter:
    stats: Counter = Counter()
    for seed in range(games):
        names = [["greedy", "science", "military"][(seed + k) % 3] for k in range(3)]
        bots = [make_bot(n) for n in names]
        w, sd = choose_wonders(seed)
        if seed % 3 == 0:   # power wonders: discard_build, seventh, free builds
            w = ["halikarnassos", "babylon", "olympia"]
            sd = ["night" if (seed >> k) & 1 else "day" for k in range(3)]
        s = new_game(seed, wonders=w, sides=sd)
        rng = random.Random(seed)
        while not s.is_terminal:
            g = wc.Game.from_state_dict(s.to_dict())
            acts = {}
            for p in s.pending.players:
                a = bots[p].act(s, p, legal_actions(s, p), rng)
                acts[p] = a
                ra, rnd = g.bot_act(p, names[p], seed)
                key = "tie" if rnd else "deterministic"
                stats[key] += 1
                stats[key + "_match"] += ra == action_index(a)
            s = step(s, acts)
    return stats


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--py-games", type=int, default=1200)
    ap.add_argument("--rust-games", type=int, default=12000)
    ap.add_argument("--match-games", type=int, default=150)
    args = ap.parse_args()
    print(f"| matchup | bot | Python 1st % | Rust 1st % | diff (SE) | Python mean | Rust mean | diff (SE) |")
    print("| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |")
    for specs in MATCHUPS:
        t = time.perf_counter()
        py = {r["bot"]: r for r in python_tournament(specs, args.py_games)}
        tp = time.perf_counter() - t
        t = time.perf_counter()
        rs = {r["bot"]: r for r in rust_tournament(specs, args.rust_games, seed0=10**7)}
        tr = time.perf_counter() - t
        sd = python_total_se(specs, args.py_games)
        for name in py:
            p, r = py[name], rs[name]
            fse = math.hypot(p["first_se"], r["first_se"])
            tse = math.hypot(sd[name] / math.sqrt(p["seats"]), r["total_se"])
            print(f"| {','.join(specs)} | {name} | {100 * p['first_rate']:.1f} | {100 * r['first_rate']:.1f} "
                  f"| {(r['first_rate'] - p['first_rate']) / fse:+.1f} | {p['total']:.2f} | {r['total']:.2f} "
                  f"| {(r['total'] - p['total']) / tse:+.1f} |")
        print(f"<!-- {specs}: python {p['seats']} seat-games {tp:.1f}s, rust {r['seats']} seat-games {tr:.1f}s -->")
    st = decision_match(args.match_games)
    det, tie = st["deterministic"], st["tie"]
    print(f"\ndecision match: deterministic {st['deterministic_match']}/{det} "
          f"({100 * st['deterministic_match'] / max(det, 1):.2f} %), "
          f"RNG-decided {st['tie_match']}/{tie} ({100 * st['tie_match'] / max(tie, 1):.1f} %)")


if __name__ == "__main__":
    main()
