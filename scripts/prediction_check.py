"""How well does a bot know who is winning, early, midway and late in a game?

    python scripts/prediction_check.py models/splendor-v2/latest.npz --games 400

A bot's network also says how the game will go for the seat to move. This plays games of the
network against itself and picks one decision from each fifth of each game. From there the game
is played on many times, with everything the player can't know dealt anew (``VecEnv.fork``). The
average result is what the network should have said; luck is all that is left between it and the
one real result.

Per fifth:

- ``real``: correlation of the network's guess with the real result. It can't be near 1 early in a
  game, because much is still luck.
- ``with``: the same if the average result of the play-outs is known too. The gap between the two is
  what the network could have known and didn't.
- ``knows``: correlation of the guess with the average result if the game were played on forever.
- ``slope``: how much that average moves when the guess moves by 1. Below 1 it exaggerates.
- ``trust``: how much the real result moves when the play-outs differ from the guess by 1. 1 if they
  are right about it; near 0 the difference is only in how hidden cards were dealt anew, and ``knows``
  makes the network look worse than it is.

``+/-`` is twice the standard error, over games. The games need their Rust engines; Patchwork and
Carcassonne have networks of their own kind, and are compared with who won, not with points.
"""

from __future__ import annotations

import argparse
import json
import multiprocessing as mp
import os
import time
from pathlib import Path

import numpy as np

PARTS = 5


def bot(path: str) -> tuple[str, int]:
    """(game, players) of a model file."""
    from tabletop_rl.rl.env import make_env
    with np.load(path, allow_pickle=False) as z:
        meta = json.loads(str(z["meta"]))
    if meta["game"] == "carcassonne":
        return "carcassonne", int(meta.get("players") or (meta.get("env_kwargs") or {}).get("n_players") or 3)
    return meta["game"], make_env(meta["game"], **meta.get("env_kwargs") or {}).spec.n_players


def picks(sizes: np.ndarray, rng) -> list[np.ndarray]:
    """For each game with so many decisions, one from each fifth."""
    return [np.array([rng.integers(k * n // PARTS, max((k + 1) * n // PARTS, k * n // PARTS + 1)) for k in range(PARTS)])
            for n in sizes]


def shared(path: str, game: str, n: int, games: int, copies: int, seed: int) -> np.ndarray:
    """Rows (part, guess, real result, average of half the copies, of the other half), game by
    game, for a game with a batched engine that can redeal."""
    from tabletop_rl.rl.agents import load_npz
    from tabletop_rl.rl.env import make_env
    from tabletop_rl.rl.npolicy import forward, sample
    from tabletop_rl.rl.vecenv import make_vec_env
    params, rng = load_npz(path)[0], np.random.default_rng(seed)
    src = make_vec_env(game, games, seed=seed * 1_000_003, n_players=n)
    slots = 32 * copies
    v = make_vec_env(game, slots, n_players=n)
    if game == "ticket_to_ride":
        from tabletop_rl.games.ticket_to_ride.search import HINT
        v._v.hint = HINT
    pick = make_env(game, n_players=n).obs_layout["decision"].start if game == "seven_wonders" else 0
    dims = src.spec.obs_dim, src.spec.action_dim

    def ask(env, e, s):
        o, m = np.empty((len(e), dims[0]), np.float32), np.empty((len(e), dims[1]), bool)
        env.observe_into(o, e, s)
        env.masks_into(m, e, s)
        return (*forward(params, o, m), o)

    # the games themselves, then once more, with stops to copy
    plies, guess, where = [], [], []
    while True:
        e, s = src.to_act()
        if not len(e):
            break
        logits, value, o = ask(src, e, s)
        a = sample(logits, rng)[0]
        plies.append((e, s, a))
        guess.append(value)
        whole = np.ones(len(e), bool)
        if game == "seven_wonders":        # how to pay comes up while others' picks lie face down, which can't be dealt anew
            whole = np.bincount(e, o[:, pick] > 0, games)[e] == n
        where += [(int(e[j]), len(plies) - 1, int(j)) for j in np.flatnonzero(whole)]
        src.step(e, s, a)
    real = np.stack([src.rewards(i) for i in range(games)])
    of = [[] for _ in range(games)]
    for i, t, j in where:
        of[i].append((t, j))
    at: dict[int, list] = {}
    for i, x in enumerate(picks(np.array([len(q) for q in of]), rng)):
        for k, d in enumerate(x):
            t, j = of[i][d]
            at.setdefault(t, []).append((i, k, j))
    for i in range(games):
        src.reset(i, seed * 1_000_003 + i)
    out, todo = np.zeros((games, PARTS, 5)), []

    def play_on():
        used, total = len(todo) * copies, np.zeros((len(todo), copies))
        while True:
            e, s = v.to_act()
            keep = e < used
            e, s = e[keep], s[keep]
            if not len(e):
                break
            for d in v.step(e, s, sample(ask(v, e, s)[0], rng)[0]).tolist():
                i, k, p, _ = todo[d // copies]
                total[d // copies, d % copies] = v.rewards(d)[p]
        for (i, k, p, g), x in zip(todo, total):
            out[i, k] = k, g, real[i, p], x[::2].mean(), x[1::2].mean()
        todo.clear()

    for t, (e, s, a) in enumerate(plies):
        for i, k, j in at.get(t, ()):
            first = len(todo) * copies
            v._v.fork(src._v, i, int(s[j]), np.arange(first, first + copies), rng.integers(0, 2 ** 62, copies))
            todo.append((i, k, int(s[j]), float(guess[t][j])))
            if len(todo) * copies == slots:
                play_on()
        src.step(e, s, a)
    if todo:
        play_on()
    return out


def patchwork(path: str, game: str, n: int, games: int, copies: int, seed: int) -> np.ndarray:
    """As ``shared``. The results are only who won, 1 or -1, without the small part for points."""
    from tabletop_rl.games.patchwork.agent import rust_net
    from tabletop_rl.rl.agents import load_npz
    from tabletop_rl.rl.env import make_env
    net, rng, out = rust_net(load_npz(path)[0]), np.random.default_rng(seed), np.zeros((games, PARTS, 5))
    for i in range(games):
        env, moves = make_env(game), []
        env.reset(seed * 1_000_003 + i)
        while not env.done:
            p, = env.to_act()
            found = net.eval(env.game)[1]
            z = np.array([x for _, x in found]) + rng.gumbel(size=len(found))
            moves.append((p, found[int(z.argmax())][0]))
            env.step(dict(moves[-1:]))
        won = int(env.rewards()[0] > 0)
        x, = picks(np.array([len(moves)]), rng)
        env.reset(seed * 1_000_003 + i)
        for t, (p, a) in enumerate(moves):
            for k in np.flatnonzero(x == t):
                first = np.asarray(net.playouts(env.game, [-1], copies, int(rng.integers(2 ** 62)))).ravel()
                sign = 1 - 2 * p
                h = sign * (2 * first - 1)
                out[i, k] = k, net.eval(env.game)[0], sign * (2 * won - 1), h[::2].mean(), h[1::2].mean()
            env.step({p: a})
    return out


def carcassonne(path: str, game: str, n: int, games: int, copies: int, seed: int) -> np.ndarray:
    """As ``shared``. The network judges the position a seat leaves, before the next tile is drawn. Its guess is the win chance that
    reviews show (``analysis.FIT``), and the result a share of first place."""
    from tabletop_rl.games.carcassonne.analysis import FIT, features
    from tabletop_rl.games.carcassonne.agent import load
    from tabletop_rl.rl.env import make_env
    net, rng, out = load(path), np.random.default_rng(seed), np.zeros((games, PARTS, 5))
    for i in range(games):
        env, moves, starts = make_env(game, n_players=n), [], []
        env.reset(seed * 1_000_003 + i)
        while not env.done:
            p, = env.to_act()
            if not moves or moves[-1][0] != p:
                starts.append(len(moves))
            moves.append((p, max(net.think(env.game), key=lambda m: m[1])[0]))
            env.step(dict(moves[-1:]))
        end = np.array([q["total"] for q in env.game.scores()])
        real = (end == end.max()) / (end == end.max()).sum()
        x = np.array(starts[:-1])[picks(np.array([len(starts) - 1]), rng)[0]]        # nothing to judge after the last turn
        env.reset(seed * 1_000_003 + i)
        for t, (p, a) in enumerate(moves):
            for k in np.flatnonzero(x == t):
                # both from the position that the seat's turn ends in
                stand = np.asarray(net.outlook(env.game, [-1], 0, 1, 0))[0, 0, p].astype(np.float64)
                ends = np.asarray(net.outlook(env.game, [-1], 80, copies, int(rng.integers(2 ** 62))))[0]
                assert (ends[..., 2] < 0).all()                  # played to the end
                h = ends[:, p, 0]
                guess = 1 / (1 + np.exp(-features(*stand) @ np.array(FIT[n])))
                out[i, k] = k, guess, real[p], h[::2].mean(), h[1::2].mean()
            env.step({p: a})
    return out


def one(job):
    try:
        from threadpoolctl import threadpool_limits
        threadpool_limits(1)
    except ImportError:
        pass
    return {"patchwork": patchwork, "carcassonne": carcassonne}.get(job[1], shared)(*job)


def measure(rows: np.ndarray) -> dict[str, float]:
    """``rows``: (positions, 5) of one part of the game."""
    v, z, a, b = (x - x.mean() for x in rows.T[1:].astype(np.float64))
    h, vv, zz = (a + b) / 2, max(v @ v, 1e-9), max(z @ z, 1e-9)
    slope, fit = v @ h / vv, z @ v / vv
    miss = (a - slope * v) @ (b - slope * v)          # the noise of the two halves is independent
    both = np.stack([v, h], 1)
    left = z - both @ np.linalg.lstsq(both, z, rcond=None)[0]
    return {"real": v @ z / (vv * zz) ** 0.5, "with": max(0.0, 1 - left @ left / zz) ** 0.5,
            "knows": v @ h / (vv * max(a @ b, 1e-9)) ** 0.5, "slope": slope,
            "trust": (z - fit * v) @ (h - slope * v) / miss if miss > 1e-3 * len(v) else np.nan}


def summary(x: np.ndarray) -> list[dict[str, float]]:
    """``measure`` for each part, with twice the standard errors. ``x``: (games, parts, 5)."""
    rng, table = np.random.default_rng(0), []
    again = [rng.integers(0, len(x), len(x)) for _ in range(200)]
    for k in range(PARTS):
        m, spread = measure(x[:, k]), [measure(x[i, k]) for i in again]
        table.append(m | {f"{q}+-": 2 * float(np.nanstd([s[q] for s in spread])) for q in m})
    return table


def check(path: str, games: int, copies: int, seed: int, workers: int, pool) -> np.ndarray:
    game, n = bot(path)
    each = max(1, min(games // workers, 100))
    return np.concatenate(pool.map(one, [(path, game, n, each, copies, seed + 1000 * w) for w in range(max(1, games // each))], 1))


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("models", nargs="+", type=Path, help=".npz files, or the .npy files that --out wrote")
    ap.add_argument("--games", type=int, default=400)
    ap.add_argument("--copies", type=int, default=16, help="times each position is played on, an even number")
    ap.add_argument("--workers", type=int, default=os.cpu_count())
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--out", type=Path, help="a folder to keep every position's numbers in")
    a = ap.parse_args(argv)
    with mp.get_context("spawn").Pool(a.workers) as pool:
        for path in a.models:
            t, name = time.time(), path.stem if path.suffix == ".npy" else path.parent.name
            x = np.load(path) if path.suffix == ".npy" else check(str(path), a.games, a.copies, a.seed, a.workers, pool)
            print(f"{name}: {len(x)} games, {time.time() - t:.0f}s")
            for k, m in enumerate(summary(x)):
                print(f"  {k + 1}/{PARTS} " + "  ".join(f"{q} {m[q]:5.2f} +/- {m[q + '+-']:.2f}" for q in m if "+" not in q), flush=True)
            if a.out and path.suffix != ".npy":
                a.out.mkdir(parents=True, exist_ok=True)
                np.save(a.out / f"{name}.npy", x.astype(np.float32))


if __name__ == "__main__":
    main()
