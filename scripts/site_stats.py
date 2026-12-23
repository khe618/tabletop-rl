"""Numbers behind the site's figures, from real games of a trained run.

    python scripts/site_stats.py --run runs/v1 --agent models/v2/latest.npz

writes ``seven_wonders_training.json`` and ``seven_wonders_strategy.json`` next to
the game's renderer (``--out DIR`` for elsewhere); about three minutes.

- ``progress``: every checkpoint's share of games won at tables with two other
  checkpoints of the same run, drawn at random (each deal is played with the
  seats rotated, so no seat advantage). An even share is 1 / 3.
- ``boards``: how the shipped bot plays each 7 Wonders board when all three
  seats are that bot: results, points by category, buildings by colour and
  the cards it builds more on that board than on the others.
"""

from __future__ import annotations

import argparse
import json
import multiprocessing as mp
from collections import Counter
from pathlib import Path

import numpy as np

GAME = "seven_wonders"
STATIC = Path(__file__).resolve().parents[1] / "tabletop_rl" / "ui" / "static" / "games"
# the strategy figure's parts, in drawing order, in the game's own card colours
PARTS = [("Science", "#23854a", ("science",)), ("Guilds", "#8a5bb5", ("guilds",)),
         ("Military", "#c0392f", ("military",)), ("Civilian", "#3279bd", ("civilian",)),
         ("Coins and trade", "#bb8408", ("treasury", "commercial")), ("Wonder", "#96491c", ("wonder",))]


def progress(run: Path, until: int, deals: int, workers: int, seed: int = 0) -> dict:
    from tabletop_rl.rl.evaluate import find_checkpoints, load_params, run_jobs, win_shares
    nets, games = {}, {}
    for p in find_checkpoints(run):
        params, meta = load_params(p)
        if meta["iteration"] <= until:
            nets[p.stem], games[p.stem] = params, meta["total_games"]
    names = sorted(nets, key=games.get)
    rng = np.random.default_rng(seed)
    jobs, who = [], []
    for name in names:
        others = [n for n in names if n != name]
        for _ in range(deals):
            table = [name, *(others[int(i)] for i in rng.choice(len(others), 2, replace=False))]
            deal = int(rng.integers(0, 2 ** 31 - 1))
            for k in range(3):
                jobs.append({"id": len(jobs), "seed": deal, "rng": len(jobs),
                             "seats": [["net", x] for x in table[k:] + table[:k]]})
                who.append((name, (3 - k) % 3))
    won: Counter = Counter()
    for (name, seat), r in zip(who, run_jobs(GAME, None, nets, jobs, workers)):
        won[name] += win_shares(np.asarray(r["rewards"]))[seat]
    return {"games": [games[n] for n in names], "won": [round(won[n] / (3 * deals), 4) for n in names],
            "tests": 3 * deals}


def _self_play(args: tuple[str, int, int]) -> list[dict]:
    path, first, count = args
    from tabletop_rl.games.seven_wonders.engine.cards import COLORS
    from tabletop_rl.games.seven_wonders.engine.state import CARDS
    from tabletop_rl.rl.env import make_env
    from tabletop_rl.rl.evaluate import Runner, load_params, win_shares
    env = make_env(GAME)
    runner = Runner(env, {"a": load_params(path)[0]})
    out = []
    for seed in range(first, first + count):
        r = runner.play({"id": seed, "seed": seed, "rng": seed, "seats": [["net", "a"]] * 3})
        s, won = env.state, win_shares(np.asarray(r["rewards"]))
        for p in range(3):
            colors = Counter(CARDS[c].color for c in s.cities[p])
            out.append({"board": f"{s.wonders[p]}/{s.sides[p]}", "won": float(won[p]),
                        "points": r["breakdown"][p], "stages": len(s.wonder_cards[p]),
                        "colors": {c: colors.get(c, 0) for c in COLORS}, "cards": list(s.cities[p])})
    return out


def boards(agent: str, games: int, workers: int) -> dict:
    size = -(-games // (workers * 2))
    with mp.Pool(workers) as pool:
        rows = [r for part in pool.imap_unordered(_self_play, [(agent, 10_000 + i * size, size) for i in range(workers * 2)]) for r in part]
    mean = lambda rs, k: {c: round(float(np.mean([r[k][c] for r in rs])), 2) for c in rs[0][k]}  # noqa: E731
    rate = lambda rs: Counter(c for r in rs for c in r["cards"])  # noqa: E731
    every, total = rate(rows), len(rows)
    out = {}
    for b in sorted({r["board"] for r in rows}):
        rs = [r for r in rows if r["board"] == b]
        here = rate(rs)
        lift = sorted(((here[c] / len(rs) - (every[c] - here[c]) / (total - len(rs)), c) for c in every), reverse=True)
        out[b] = {"n": len(rs), "won": round(float(np.mean([r["won"] for r in rs])), 3),
                  "points": mean(rs, "points"), "colors": mean(rs, "colors"),
                  "stages": round(float(np.mean([r["stages"] for r in rs])), 2),
                  "favourites": [{"card": c, "here": round(here[c] / len(rs), 3),
                                  "elsewhere": round((every[c] - here[c]) / (total - len(rs)), 3)} for _, c in lift[:8]]}
    return {"games": total // 3, "average": {"points": mean(rows, "points"), "colors": mean(rows, "colors")}, "boards": out}


def training_file(p: dict) -> dict:
    """The site's training record (``about.training``)."""
    return {"seats": 3, "tests": p["tests"], "games": p["games"], "series": [{"name": "This version", "rate": p["won"]}]}


def strategy_file(b: dict) -> dict:
    """The site's strategy figure (``about.strategy``): one row per board."""
    from tabletop_rl.games.seven_wonders.engine.state import CARDS, WONDERS
    parts = lambda pts: [round(sum(pts[k] for k in keys), 1) for _, _, keys in PARTS]  # noqa: E731
    rows = []
    for key, v in b["boards"].items():
        wonder, side = key.split("/")
        rows.append({"name": f"{WONDERS[wonder].name}, {side}", "won": v["won"], "parts": parts(v["points"]),
                     "more": [{"name": CARDS[f["card"]].name, "here": f["here"], "elsewhere": f["elsewhere"]}
                              for f in v["favourites"][:4]]})
    rows.sort(key=lambda r: -r["won"])
    return {"title": "It plays each wonder differently",
            "note": "Highest win rate first. The bars show average points per game, by where they came from.",
            "more": "Builds more often than on other boards", "seats": 3, "games": b["games"],
            "parts": [{"name": n, "color": c} for n, c, _ in PARTS], "average": parts(b["average"]["points"]), "rows": rows}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--run", type=Path, default=Path("runs/v1"))
    ap.add_argument("--agent", default="models/v2/latest.npz")
    ap.add_argument("--until", type=int, default=1700, help="last iteration to include (the shipped bot's)")
    ap.add_argument("--deals", type=int, default=500, help="deals per checkpoint (three games each)")
    ap.add_argument("--games", type=int, default=6000, help="self-play games for the board breakdown")
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--only", choices=("progress", "boards"))
    ap.add_argument("--out", type=Path, default=STATIC)
    a = ap.parse_args()
    save = lambda name, doc: (a.out / name).write_text(json.dumps(doc, separators=(",", ":")), encoding="utf-8")  # noqa: E731
    if a.only != "boards":
        save(f"{GAME}_training.json", training_file(progress(a.run, a.until, a.deals, a.workers)))
    if a.only != "progress":
        save(f"{GAME}_strategy.json", strategy_file(boards(a.agent, a.games, a.workers)))


if __name__ == "__main__":
    main()
