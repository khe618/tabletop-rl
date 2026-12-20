"""Simulation harness: play games between bots and run tournaments.

``play_game(seed, bots, record=True) -> GameLog``
``tournament(bot_specs, games, seed0=0, rotate_seats=True, workers=1) -> list[dict]``

CLI::

    python -m tabletop_rl.games.seven_wonders.sim --bots greedy,random,random --games 1000 [--workers 8]
                          [--seed 0] [--save-logs DIR] [--no-rotate]

Seat rotation: with ``rotate_seats`` the games cycle through every seat
permutation of the bots on the *same* deal (seed), so seat, wonder and
neighbour effects cancel out. ``games`` is rounded up to a multiple of the
number of permutations (6 for 3 players).
"""

from __future__ import annotations

import argparse
import itertools
import random
import time
from pathlib import Path
from typing import Sequence

from tabletop_rl.games.seven_wonders.bots import Bot, make_bot
from tabletop_rl.games.seven_wonders.engine.cards import load_wonders
from tabletop_rl.games.seven_wonders.engine.game import action_index, legal_actions, new_game, step
from tabletop_rl.games.seven_wonders.engine.log import GameLog, save
from tabletop_rl.games.seven_wonders.engine.scoring import CATEGORIES, ranks, score
from tabletop_rl.games.seven_wonders.engine.state import State


def choose_wonders(seed: int, n_players: int = 3) -> tuple[list[str], list[str]]:
    """The wonders/sides dealt for ``seed`` (separate stream from the deck)."""
    rng = random.Random(f"wonders:{seed}")
    ids = [w.id for w in load_wonders()]
    wonders = rng.sample(ids, n_players)
    sides = [rng.choice(("day", "night")) for _ in range(n_players)]
    return wonders, sides


def run_game(seed: int, bots: Sequence[Bot], record: bool = True,
             wonders: Sequence[str] | None = None,
             sides: Sequence[str] | None = None) -> tuple[GameLog, State]:
    """Play one game; returns (log, final state). Without ``record`` the log
    has no actions/annotations, only the setup and the final result."""
    n = len(bots)
    if wonders is None or sides is None:
        w, sd = choose_wonders(seed, n)
        wonders = wonders or w
        sides = sides or sd
    s = new_game(seed, n_players=n, wonders=wonders, sides=sides)
    rngs = [random.Random(seed * 1_000_003 + 7919 * seat + 1) for seat in range(n)]
    log = GameLog.start(s, [getattr(b, "name", type(b).__name__) for b in bots])
    while not s.is_terminal:
        acts = {}
        for p in s.pending.players:
            legal = legal_actions(s, p)
            bot = bots[p]
            if record and hasattr(bot, "act_annotated"):
                a, ann = bot.act_annotated(s, p, legal, rngs[p])
                if ann:
                    log.annotations.setdefault(len(log.actions), {})[p] = ann
            else:
                a = bot.act(s, p, legal, rngs[p])
            acts[p] = a
        if record:
            log.record(acts)
        s = step(s, acts)
    log.finish(s)
    return log, s


def play_game(seed: int, bots: Sequence[Bot], record: bool = True) -> GameLog:
    return run_game(seed, bots, record=record)[0]


# --------------------------------------------------------------------------- #
# Tournaments
# --------------------------------------------------------------------------- #
def _schedule(n_specs: int, games: int, seed0: int, rotate: bool):
    perms = list(itertools.permutations(range(n_specs))) if rotate else [tuple(range(n_specs))]
    k = len(perms)
    total = -(-games // k) * k
    return [(g, seed0 + g // k, perms[g % k]) for g in range(total)]


def _play_scheduled(args) -> list[tuple[int, int, dict[str, int]]]:
    g, seed, perm, specs, log_dir = args
    bots = [make_bot(specs[i]) for i in perm]           # seat -> bot
    log, final = run_game(seed, bots, record=log_dir is not None)
    if log_dir is not None:
        save(log, Path(log_dir) / f"game_{g:05d}_seed{seed}.json")
    sc = score(final)
    rk = ranks(final)
    return [(perm[seat], rk[seat], sc[seat].to_dict()) for seat in range(len(perm))]


def tournament(bot_specs: Sequence[str], games: int, seed0: int = 0,
               rotate_seats: bool = True, workers: int = 1,
               save_logs: str | Path | None = None) -> list[dict]:
    """Play ``games`` games and return one summary row per distinct bot name:
    ``{bot, seats (seat-games played), first_rate, mean_placing, mean_score: {cat: x}}``.
    A shared first place counts as first for every tied seat."""
    specs = list(bot_specs)
    jobs = [(g, seed, perm, specs, str(save_logs) if save_logs else None)
            for g, seed, perm in _schedule(len(specs), games, seed0, rotate_seats)]
    if workers > 1:
        import multiprocessing as mp
        with mp.get_context("spawn").Pool(workers) as pool:
            results = pool.map(_play_scheduled, jobs, chunksize=max(1, len(jobs) // (workers * 8)))
    else:
        results = [_play_scheduled(j) for j in jobs]

    keys = list(CATEGORIES) + ["total"]
    agg: dict[str, dict] = {}
    for game in results:
        for idx, rank, sc in game:
            name = specs[idx]
            a = agg.setdefault(name, {"bot": name, "seats": 0, "firsts": 0, "placing": 0,
                                      "sum": dict.fromkeys(keys, 0)})
            a["seats"] += 1
            a["firsts"] += rank == 1
            a["placing"] += rank
            for k in keys:
                a["sum"][k] += sc[k]
    rows = []
    for name in dict.fromkeys(specs):
        a = agg[name]
        n = a["seats"]
        rows.append({"bot": name, "seats": n, "games": len(results),
                     "first_rate": a["firsts"] / n, "mean_placing": a["placing"] / n,
                     "mean_score": {k: a["sum"][k] / n for k in keys}})
    return rows


def format_table(rows: list[dict]) -> str:
    cats = list(CATEGORIES)
    short = {"military": "mil", "treasury": "coin", "wonder": "wond", "civilian": "civ",
             "science": "sci", "commercial": "comm", "guilds": "guild"}
    head = f"{'bot':<10}{'seats':>6}{'1st%':>7}{'place':>7}{'total':>7}" + "".join(
        f"{short[c]:>7}" for c in cats)
    lines = [head, "-" * len(head)]
    for r in rows:
        m = r["mean_score"]
        lines.append(f"{r['bot']:<10}{r['seats']:>6}{100 * r['first_rate']:>6.1f}%"
                     f"{r['mean_placing']:>7.2f}{m['total']:>7.1f}"
                     + "".join(f"{m[c]:>7.1f}" for c in cats))
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="python -m tabletop_rl.games.seven_wonders.sim", description=__doc__.split("\n")[0])
    ap.add_argument("--bots", default="greedy,random,random",
                    help="comma-separated bot per seat (random, greedy, science, military, mixed)")
    ap.add_argument("--games", type=int, default=600)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--workers", type=int, default=1)
    ap.add_argument("--save-logs", default=None, metavar="DIR")
    ap.add_argument("--no-rotate", action="store_true")
    args = ap.parse_args(argv)
    specs = [b.strip() for b in args.bots.split(",") if b.strip()]
    for b in specs:
        try:
            make_bot(b)  # validate early
        except ValueError as e:
            ap.error(str(e))
    t = time.perf_counter()
    rows = tournament(specs, args.games, args.seed, rotate_seats=not args.no_rotate,
                      workers=args.workers, save_logs=args.save_logs)
    dt = time.perf_counter() - t
    print(f"{rows[0]['games']} games, bots {','.join(specs)}, seed0 {args.seed}, "
          f"{dt:.1f}s ({rows[0]['games'] / dt:.1f} games/s, {args.workers} worker(s))")
    print(format_table(rows))


if __name__ == "__main__":
    main()
