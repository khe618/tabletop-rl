"""Speed of the Wingspan engine and of a rollout worker, on one core.

Engine: whole games in Rust, random and scripted. Environment: the batched one
driven from Python, without a network. Rollout: the trainer's own worker loop
(``Collector``) with an untrained network, and where its time goes; that share says
whether the engine or the network limits training. An untrained network plays
nearly at random, so its games are a little shorter than a good bot's.

    .venv/Scripts/python scripts/bench_wingspan.py [--games N] [--envs 64] [--hidden 512] [--blocks 3]

``--bots N`` instead prints N games of each pair of scripted bots: points by
category and share of wins.
"""

from __future__ import annotations

import os

for _k in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ.setdefault(_k, "1")       # before numpy: a worker has one thread

import argparse  # noqa: E402
import time  # noqa: E402

import numpy as np  # noqa: E402
import wingspan_core as wc  # noqa: E402

from tabletop_rl.rl.opponents import Mix  # noqa: E402
from tabletop_rl.rl.rollout import Collector, disable_power_throttling  # noqa: E402


def line(label: str, games: int, seconds: float, decisions: float) -> None:
    print(f"{label:<46} {games / seconds:>9,.0f} games/s {decisions / games:>7.0f} decisions a game "
          f"{decisions / seconds:>11,.0f} decisions/s", flush=True)


def random_net(obs_dim: int, action_dim: int, width: int, blocks: int, seed: int = 0) -> dict:
    """Weights in ``npolicy``'s format, of the size asked and near ``PolicyNet``'s start."""
    rng = np.random.default_rng(seed)

    def lin(a, b, scale=1.0):
        return (rng.normal(0, scale * (2 / a) ** 0.5, (a, b)).astype(np.float32), np.zeros(b, np.float32))

    def norm():
        return np.ones(width, np.float32), np.zeros(width, np.float32)

    return {"trunk": [lin(obs_dim, width)], "norm": norm(),
            "blocks": [(norm(), lin(width, width), lin(width, width, 0.1)) for _ in range(blocks)],
            "pi": lin(width, action_dim, 0.01), "v": lin(width, 1, 0.1)}


def engine(games: int) -> None:
    t = time.perf_counter()
    n = wc.simulate_random(games * 20, 0, True)[0]
    line("Rust: random games", games * 20, time.perf_counter() - t, n)
    for bot in ("greedy", "eggs"):
        t = time.perf_counter()
        n = wc.play_bot_games([bot, bot], list(range(games)))[2].sum()
        line(f"Rust: {bot} against itself", games, time.perf_counter() - t, n)


def vec_loop(games: int, envs: int) -> None:
    v = wc.VecEnv(envs, seed=0)
    obs, mask = np.empty((2 * envs, v.obs_dim), np.float32), np.empty((2 * envs, v.action_dim), bool)
    started, left, rows, it = envs, envs, 0, 0
    t_obs = 0.0
    t = time.perf_counter()
    while left:
        e, s = v.to_act()
        t0 = time.perf_counter()
        v.observe_into(obs, e, s)
        t_obs += time.perf_counter() - t0
        v.masks_into(mask, e, s)
        for d in v.step(e, s, v.bot_act(e, s, "random", it)).tolist():
            if started < games:
                v.reset(d, started)
                started += 1
            else:
                left -= 1
        rows += len(e)
        it += 1
    line(f"VecEnv x{envs}: observe, mask, step, no network", games, time.perf_counter() - t, rows)
    print(f"    one observation ({v.obs_dim} numbers): {1e6 * t_obs / rows:.2f} us")


def rollout(games: int, envs: int, width: int, blocks: int) -> None:
    c = Collector("wingspan", None, envs, vec=True, half=True)
    c.params = random_net(c.spec.obs_dim, c.spec.action_dim, width, blocks)
    for label, mix in (("self-play", Mix(1.0, 0.0, 0.0, ())),
                       ("5% of games against bots", Mix(0.95, 0.0, 0.05, ("random", "greedy", "eggs")))):
        _, st = c.collect(range(games), [0], mix)
        line(f"rollout worker, {width}x{blocks} blocks, {label}", games, st["t_collect"], st["decisions"])
        total = st["t_collect"]
        print(f"    network {100 * st['t_infer'] / total:.0f}%, environment {100 * st['t_env'] / total:.0f}%, "
              f"scripted bots {100 * st['t_bot'] / total:.0f}%, rest {100 * (total - st['t_infer'] - st['t_env'] - st['t_bot']) / total:.0f}%")


def bots(games: int) -> None:
    keys = [*wc.CATEGORIES, "total"]
    print(f"{'bot':<9}{'against':<9}" + "".join(f"{k:>14}" for k in keys) + f"{'wins':>9}")
    names = wc.BOT_NAMES
    for i, a in enumerate(names):
        for b in names[i:]:
            # each deal from both seats
            half = list(range(games // 2))
            p, w, _ = wc.play_bot_games([a, b], half)
            q, x, _ = wc.play_bot_games([b, a], half)
            mine, theirs = np.concatenate([p[:, 0], q[:, 1]]), np.concatenate([p[:, 1], q[:, 0]])
            wins = np.concatenate([w[:, 0], x[:, 1]])
            for n, m, pts, share in ((a, b, mine, wins.mean()), (b, a, theirs, 1 - wins.mean())):
                print(f"{n:<9}{m:<9}" + "".join(f"{k:>14.1f}" for k in pts.mean(0)) + f"{100 * share:>8.1f}%", flush=True)
                if a == b:
                    break


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--games", type=int, default=512)
    ap.add_argument("--envs", type=int, default=64, help="games side by side")
    ap.add_argument("--hidden", type=int, default=512)
    ap.add_argument("--blocks", type=int, default=3)
    ap.add_argument("--bots", type=int, metavar="N", help="only the bots' table, N games a pair")
    a = ap.parse_args()
    disable_power_throttling()      # else Windows may move this process to efficiency cores
    if a.bots:
        return bots(a.bots)
    engine(a.games)
    vec_loop(a.games * 4, a.envs)
    rollout(a.games, a.envs, a.hidden, a.blocks)


if __name__ == "__main__":
    main()
