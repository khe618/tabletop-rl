"""One strength scale for all bots of a game: play them against each other, fit a rating to every result.

    python -m tabletop_rl.rl.ratings play ratings/wingspan-2p.json --games 2000 [--pair new:live] [--weights DIR]
    python -m tabletop_rl.rl.ratings show [ratings/wingspan-2p.json ...]

A file of ``ratings/`` holds one game at one number of players: its bots, which of them is the
fixed point (``anchor``, 1000 by definition), which is on the site (``live``), and what every pairing has brought so far. ``play``
adds games on deals not played before and saves as it goes, so it can be stopped and run again.

How a pairing is played: one seat of A, B in all the others, and every deal once from each
seat, which takes much of the luck out. With three or more players both take the single
seat. Bots think ahead with the settings of the live site (``"think": "site"``), and don't
look at the clock, so a slow machine doesn't make them weaker.

The rating is Elo: with two players, 400 points more is 10 to 1. With more, A's odds of
coming first against each other seat are ``10 ** (difference / 400)``. The margins are 95%
and are about the difference from the anchor. "Points" is the same fit to the scores: how far
ahead of the anchor the bot finishes. That often settles sooner who is better, but the
games are played to win, not for points, so the rating decides.

One scale fits all bots only if strength adds up (A beats B and B beats C, so A beats C by
more). ``show`` says where the results and the ratings disagree.

A bot in the file: ``{"weights": path, "sha": start of its SHA-256, "think": "site", a dict of search
settings, or null}`` or ``{"scripted": name}``. Weights that aren't in the repo are
looked for in ``--weights`` too, and must have the same SHA.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib
import json
import math
import os
import time
import zlib
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait
from pathlib import Path

import numpy as np

from .agents import game_attr, load_params
from .npolicy import forward

ROOT = Path(__file__).resolve().parents[2]
FOLDER = ROOT / "ratings"
BASE = 1000                     # the anchor's rating
ELO = 400 / math.log(10)        # rating points for one unit of log-odds
LOOSE = 800                     # how far from the anchor a bot nobody has met may well be
SAMPLES = 8                     # what the live site asks of ``LOOKAHEAD_FACTORY`` (ui/play.py)
PATIENT = 1e6                   # seconds per move: never the limit here
RUST = ("azul", "patchwork")    # their engines play whole matches themselves


# --------------------------------------------------------------------------- #
# Playing
# --------------------------------------------------------------------------- #
def site_settings(game: str, path: str | Path) -> dict:
    """How the live site's bot with these weights thinks ahead, in a player's browser."""
    if game in ("carcassonne", "patchwork"):
        with np.load(path, allow_pickle=False) as z:
            agent = importlib.import_module(f"tabletop_rl.games.{game}.agent").from_file(z, "")
        return {"sims": agent.ahead(SAMPLES, PATIENT).sims}
    look = game_attr(game, "LOOKAHEAD_FACTORY")(load_params(path)[0], SAMPLES, PATIENT)
    if hasattr(look, "in_page"):
        look.in_page()
    if game == "azul":
        return {"sims": look.sims}
    s = look._search
    return {"sims": s.sims * getattr(look, "times", 1), "top": s.top, "min_prob": s.min_prob, "eta": s.eta,
            "horizon": s.horizon}


def _searcher(game: str, params: dict, n: int, kw: dict | None, seed: list[int]):
    make = importlib.import_module(f"tabletop_rl.games.{game}.search").Searcher
    more = {} if game in ("catan", "dominion") else {"n_players": n}
    return make(params, seed=seed, **more, **(kw or {}))


def _engine_games(game: str, n: int, a: dict, b: dict, seed: int, deals: int) -> np.ndarray:
    """The games with search from ``rl/search.py``: A's share of first place and points ahead."""
    sides = [(x["scripted"], None) if "scripted" in x else (load_params(x["path"])[0], x["think"]) for x in (a, b)]
    who = [None if isinstance(p, str) else _searcher(game, p, n, kw, [seed, k]) for k, (p, kw) in enumerate(sides)]
    size = next(x for x in who if x is not None)
    games = deals * n
    v = size.make(games, n) if game == "catan" else size.make(games)      # a Catan network reads any table
    for i in range(games):
        v.reset(i, seed + i // n)
    out, step = np.zeros((games, 2)), 0
    while True:
        e, s = v.to_act()
        if not len(e):
            return out
        step += 1
        o, m = np.empty((len(e), size.obs_dim), np.float32), np.empty((len(e), size.n_actions), bool)
        v.observe_into(o, e, s)
        v.masks_into(m, e, s)
        act = np.zeros(len(e), np.int64)
        for k, ((p, kw), searcher) in enumerate(zip(sides, who)):
            mine = (s != e % n) == bool(k)
            if not mine.any():
                continue
            if searcher is None:
                act[mine] = v.bot_act(e[mine], s[mine], p, seed + step)
                continue
            lg = forward(p, o[mine], m[mine])[0]
            if kw:
                lg = searcher.improve(v, e[mine], s[mine], o[mine], lg)[0]
            act[mine] = lg.argmax(1)
        for i in v.step(e, s, act).tolist():
            r, t = np.asarray(v.rewards(i)), np.array([x["total"] for x in v.scores(i)], float)
            top = np.isclose(r, r.max())
            out[i] = top[i % n] / top.sum(), _ahead(t, i % n)


def _ahead(points: np.ndarray, me: int) -> float:
    """Own points less the others' average, so that equal players come to 0 at any table."""
    return float(points[me] - np.delete(points, me).mean())


def _whole_games(game: str, n: int, a: dict, b: dict, seed: int, deals: int) -> np.ndarray:
    """Azul, Patchwork and Carcassonne: the engine plays the match by itself."""
    if game == "carcassonne":
        import carcassonne_core as core

        from tabletop_rl.games.carcassonne.agent import load as net
    else:
        make = importlib.import_module("tabletop_rl.games.azul.lookahead" if game == "azul"
                                       else "tabletop_rl.games.patchwork.train").rust_net
        net = lambda path: make(load_params(path)[0])  # noqa: E731
    swap = "scripted" in a and game in RUST       # a scripted bot can't ask for a match there
    if swap and n > 2:
        raise ValueError(f"{game} can't seat one scripted bot among trained ones")
    x, y = (b, a) if swap else (a, b)
    p, q = (z["scripted"] if "scripted" in z else net(z["path"]) for z in (x, y))
    sims = [(z.get("think") or {}).get("sims", 0) for z in (x, y)]
    games = deals * n
    if game == "carcassonne":
        out = np.zeros((games, 2))
        for i, (me, t) in enumerate(core.arena(p, q, games, seed, n, a_sims=sims[0], b_sims=sims[1], threads=1)):
            t = np.array(t, float)
            top = t == t.max()
            out[i] = top[me] / top.sum(), _ahead(t, me)
        return out
    r = np.asarray(p.matches(q, games, sims[0], sims[1], seed, 1), float)
    out = np.stack([r[:, 0], r[:, 1] - r[:, 2]], 1)
    return np.stack([1 - out[:, 0], -out[:, 1]], 1) if swap else out


def play_deals(game: str, n: int, a: dict, b: dict, seed: int, deals: int) -> list[float]:
    """Sums over the deals of A's averages ``w`` (share of first place) and ``p`` (points ahead):
    ``[deals, w, w * w, p, p * p]``. A deal counts as one result, as its games aren't independent."""
    f = _whole_games if game in (*RUST, "carcassonne") else _engine_games
    w, p = f(game, n, a, b, seed, deals).reshape(deals, n, 2).mean(1).T
    return [deals, w.sum(), (w * w).sum(), p.sum(), (p * p).sum()]


# --------------------------------------------------------------------------- #
# The file
# --------------------------------------------------------------------------- #
def sha(path: str | Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()[:12]


def pairs_of(doc: dict) -> list[str]:
    """Who can meet whom, as ``a:b`` with A in the single seat. With two players a pair is played one way."""
    names = list(doc["bots"])
    both = doc["players"] > 2
    plain = {x for x, bot in doc["bots"].items() if "scripted" in bot}      # these never meet each other

    def ok(a, b):
        return not (a in plain and (b in plain or both and doc["game"] in RUST))
    return [f"{a}:{b}" for i, a in enumerate(names) for j, b in enumerate(names)
            if (i < j or both and i != j) and ok(a, b)]


def ready(doc: dict, folders: list[Path]) -> dict[str, dict]:
    """The bots with their files found and checked, and "site" spelled out. The first time, what "site"
    means is written into ``doc`` ("settings"), so that a later change of the site is a new bot and not mixed in."""
    out = {}
    for name, bot in doc["bots"].items():
        if "scripted" in bot:
            out[name] = dict(bot)
            continue
        found = [f / bot["weights"] for f in folders if (f / bot["weights"]).exists()]
        if not found:
            raise SystemExit(f"{name}: no {bot['weights']} in {', '.join(map(str, folders))}")
        path = found[0]
        if bot.setdefault("sha", sha(path)) != sha(path):
            raise SystemExit(f"{name}: {path} isn't the file that was rated; give the new one a name of its own")
        think = bot.get("think")
        if think == "site":
            now = site_settings(doc["game"], path)
            if bot.setdefault("settings", now) != now:
                raise SystemExit(f"{name}: the site now thinks with {now}, and was rated with {bot['settings']}; "
                                 "put the old settings under \"think\" and add the new ones as another bot")
            think = now
        out[name] = {"path": str(path), "think": think}
    return out


def save(path: Path, doc: dict) -> None:
    text = json.dumps(doc, indent=1)
    for pair, r in doc["results"].items():      # a line each
        text = text.replace(json.dumps(r, indent=1).replace("\n", "\n  "), json.dumps(r))
    tmp = path.with_suffix(".tmp")
    tmp.write_text(text + "\n")
    os.replace(tmp, path)


def next_pair(doc: dict, pairs: list[str], planned: dict[str, int], lot: int) -> str:
    """The pairing whose next lot of deals narrows the trained bots' margins most. First, every pairing
    gets a lot, as only that can show that one scale doesn't fit."""
    got = lambda k: doc["results"].get(k, [0])[0] + planned.get(k, 0)  # noqa: E731
    new = [k for k in pairs if not got(k)]
    if new:
        return new[0]
    f = _fit({**doc, "results": {k: r for k, r in doc["results"].items() if r[0]}})
    info = np.linalg.inv(f["cov"])

    def more(pair: str, deals: float) -> np.ndarray:
        row = _row(pair, f["at"])
        p = 1 / (1 + (doc["players"] - 1) * math.exp(-row @ f["x"]))
        return f["worth"] * deals * p * (1 - p) * np.outer(row, row)
    for k, d in planned.items():
        info = info + more(k, d)
    care = np.array([1e-4 if "scripted" in doc["bots"][k] else 1.0 for k in f["at"]])
    return min(pairs, key=lambda k: float(care @ np.diag(np.linalg.inv(info + more(k, lot)))))


def play(path: Path, games: int, only: list[str] = (), folders: list[Path] = (ROOT,), workers: int = 4,
         deals: int = 10, minutes: float | None = None, fast: bool = False) -> dict:
    """Add ``games`` games to the file, ``deals`` deals at a time, and save after each lot."""
    doc = json.loads(path.read_text())
    doc.setdefault("results", {})
    bots, n = ready(doc, list(folders)), doc["players"]
    pairs = list(only) or pairs_of(doc)
    wrong = [p for p in pairs if p not in pairs_of(doc)]
    if wrong:
        raise SystemExit(f"no such pairing: {', '.join(wrong)}; there are {', '.join(pairs_of(doc))}")
    end = None if minutes is None else time.time() + 60 * minutes
    left, planned, running = max(1, round(games / n / deals)), {}, {}
    for k in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
        os.environ[k] = "1"             # the workers' numpy: more threads only get in each other's way
    import multiprocessing as mp
    with ProcessPoolExecutor(workers, mp.get_context("spawn"), initializer=_start, initargs=(fast,)) as pool:
        while left or running:
            while left and len(running) < workers and (end is None or time.time() < end):
                pair = next_pair(doc, pairs, planned, deals)
                a, b = pair.split(":")
                # deals nobody has played: every pairing has its own, and they go on where they stopped
                at = doc.setdefault("next", {}).get(pair, 0)
                doc["next"][pair] = at + deals
                seed = (zlib.crc32(pair.encode()) << 24) + at
                running[pool.submit(play_deals, doc["game"], n, bots[a], bots[b], seed, deals)] = pair
                planned[pair] = planned.get(pair, 0) + deals
                left -= 1
            if not running:
                break
            for f in wait(running, return_when=FIRST_COMPLETED).done:
                pair = running.pop(f)
                planned[pair] -= deals
                was = doc["results"].get(pair, [0] * 5)
                doc["results"][pair] = [round(float(x + y), 6) for x, y in zip(was, f.result())]
            save(path, doc)
    return doc


def _start(fast: bool) -> None:
    if fast:
        from .fastnet import use
        use()


# --------------------------------------------------------------------------- #
# The fit
# --------------------------------------------------------------------------- #
def chance(diff: float, n: int) -> float:
    """How often a bot comes first against ``n - 1`` seats of one rated ``diff`` lower."""
    return 1 / (1 + (n - 1) * 10 ** (-diff / 400))


def summary(r: list[float]) -> dict:
    """A pairing's averages per deal and their standard errors."""
    d = r[0]
    err = lambda s, q: math.sqrt(max(q / d - (s / d) ** 2, 0) / max(d - 1, 1))  # noqa: E731
    return {"deals": d, "first": r[1] / d, "first_se": err(r[1], r[2]), "points": r[3] / d, "points_se": err(r[3], r[4])}


def _row(pair: str, at: dict[str, int]) -> np.ndarray:
    """A pairing as a line of the fit: +1 for A, -1 for B; the anchor has no column."""
    x = np.zeros(len(at))
    for name, sign in zip(pair.split(":"), (1, -1)):
        if name in at:
            x[at[name]] = sign
    return x


def _fit(doc: dict) -> dict:
    """Weighted least squares on what each pairing brought: ``x`` (log-odds above the anchor) and its
    covariance ``cov``, the same for points (``points``, ``points_cov``), and ``worth`` of a deal."""
    n = doc["players"]
    got = {k: summary(r) for k, r in doc.get("results", {}).items() if r[0]}
    at = {x: i for i, x in enumerate(k for k in doc["bots"] if k != doc["anchor"])}
    X = np.array([_row(k, at) for k in got]).reshape(len(got), len(at))
    obs, deals, ahead = (np.array([s[k] for s in got.values()], float) for k in ("first", "deals", "points"))
    # What a deal tells, in units of one game decided by a coin with the same odds. Taken over all
    # pairings: a single one with few games, or that is nearly always won, can't show it.
    spread = (np.array([s["first_se"] for s in got.values()]) ** 2 * deals ** 2).sum()
    worth = float((obs * (1 - obs) * deals).sum() / spread) if spread > 0 else 1.0
    x, keep = np.zeros(len(at)), np.eye(len(at)) * (ELO / LOOSE) ** 2
    for _ in range(100):
        p = 1 / (1 + (n - 1) * np.exp(-X @ x))
        info = X.T @ ((worth * deals * p * (1 - p))[:, None] * X) + keep
        move = np.linalg.solve(info, X.T @ (worth * deals * (obs - p)) - keep @ x)
        x = x + np.clip(move, -1, 1)
        if np.abs(move).max(initial=0) < 1e-9:
            break
    # points: a straight line, with the same spread for every pairing
    var = np.array([s["points_se"] for s in got.values()]) ** 2 * deals
    var = max(float((var * deals).sum() / deals.sum()), 1e-9) if got else 1.0
    pcov = np.linalg.inv(X.T @ (deals[:, None] * X) / var + np.eye(len(at)) * 1e-6)
    return {"at": at, "x": x, "cov": np.linalg.inv(info), "points": pcov @ (X.T @ (deals * ahead)) / var,
            "points_cov": pcov, "worth": worth}


def ratings(doc: dict) -> dict[str, dict]:
    """``{bot: {elo, elo_margin, points, points_margin, games}}``. The margins allow for the games of a
    deal not being independent, and are of the difference from the anchor."""
    f, out = _fit(doc), {}
    played = {k: int(r[0] * doc["players"]) for k, r in doc.get("results", {}).items()}
    for name in doc["bots"]:
        i, r = f["at"].get(name), {"elo": BASE, "elo_margin": 0.0, "points": 0.0, "points_margin": 0.0}
        if i is not None:
            r = {"elo": BASE + ELO * float(f["x"][i]), "elo_margin": 1.96 * ELO * math.sqrt(f["cov"][i, i]),
                 "points": float(f["points"][i]), "points_margin": 1.96 * math.sqrt(f["points_cov"][i, i])}
        out[name] = {**r, "games": sum(k for pair, k in played.items() if name in pair.split(":"))}
    return out


def misfits(doc: dict) -> list[dict]:
    """Every pairing: what it brought, what the ratings say, and how many standard errors lie between."""
    fit, worth, out = ratings(doc), _fit(doc)["worth"], []
    for pair, r in doc.get("results", {}).items():
        if not r[0]:
            continue
        a, b = pair.split(":")
        s, p = summary(r), chance(fit[a]["elo"] - fit[b]["elo"], doc["players"])
        se = math.sqrt(p * (1 - p) / (worth * r[0]))        # not its own: that is 0 if A won them all
        out.append({"pair": pair, "games": int(r[0] * doc["players"]), "first": s["first"], "margin": 1.96 * s["first_se"],
                    "expected": p, "off": (s["first"] - p) / se, "points": s["points"],
                    "points_margin": 1.96 * s["points_se"]})
    return sorted(out, key=lambda x: -abs(x["off"]))


def table(doc: dict) -> str:
    fit = ratings(doc)
    out = [f"### {doc['title']}", "", "| Bot | Rating | Points ahead of the fixed point | Games |", "|---|---:|---:|---:|"]
    for name, r in sorted(fit.items(), key=lambda x: -x[1]["elo"]):
        fixed, name = name == doc["anchor"], name + (" (live)" if name == doc.get("live") else "")
        if not r["games"] and not fixed:
            out.append(f"| {name} | not played yet | | 0 |")
            continue
        out.append(f"| {name} | {r['elo']:.0f}"
                   + ("" if fixed else f" ± {r['elo_margin']:.0f}") + " | "
                   + ("0" if fixed else f"{r['points']:+.1f} ± {r['points_margin']:.1f}") + f" | {r['games']:,} |")
    rows = misfits(doc)
    if len(rows) >= len(fit):           # fewer pairings than that always fit
        r, free = rows[0], len(rows) - len(fit) + 1
        off = sum(x["off"] ** 2 for x in rows) / free
        a, b = r["pair"].split(":")
        out += ["", f"Results against ratings: spread {off:.1f} (about 1 if one scale fits all). Furthest off: {a} came first in "
                f"{100 * r['first']:.1f}% ± {100 * r['margin']:.1f} against {b}, and the ratings say {100 * r['expected']:.1f}%."]
    return "\n".join(out)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="do", required=True)
    p = sub.add_parser("play", help="add games")
    p.add_argument("file", type=Path)
    p.add_argument("--games", type=int, default=1000)
    p.add_argument("--minutes", type=float, help="start nothing new after so long")
    p.add_argument("--pair", action="append", default=[], help="a:b, only this pairing (can be repeated)")
    p.add_argument("--weights", action="append", type=Path, default=[], help="folder for weights that aren't in the repo")
    p.add_argument("--workers", type=int, default=os.cpu_count())
    p.add_argument("--deals", type=int, default=10, help="deals at once in a worker")
    p.add_argument("--fast", action="store_true", help="networks in torch with 16-bit numbers (rl/fastnet.py)")
    s = sub.add_parser("show", help="print the ratings")
    s.add_argument("file", type=Path, nargs="*")
    s.add_argument("--pairs", action="store_true", help="every pairing too")
    a = ap.parse_args(argv)
    if a.do == "play":
        play(a.file, a.games, a.pair, [ROOT, *a.weights], a.workers, a.deals, a.minutes, a.fast)
        a.file, a.pairs = [a.file], True
    for path in a.file or sorted(FOLDER.glob("*.json")):
        doc = json.loads(path.read_text())
        print(table(doc) + "\n", flush=True)
        for r in misfits(doc) if a.pairs else ():
            print(f"{r['pair']:<40}{r['games']:>7} games  first {100 * r['first']:5.1f}% ± {100 * r['margin']:.1f}"
                  f" (ratings {100 * r['expected']:.1f}%)  points {r['points']:+.2f} ± {r['points_margin']:.2f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
