"""Games/sec for uniformly random legal play, single thread: the Python engine
against the Rust engine (``wonders_core``) driven from Python one decision at a
time, one whole game per call, and entirely in Rust.

    .venv/Scripts/python scripts/bench_rust.py [--games N]
"""

from __future__ import annotations

import argparse
import random
import time

import wonders_core as wc

from wonders.engine.game import legal_actions, new_game, step


def bench(label: str, fn, games: int) -> float:
    t = time.perf_counter()
    decisions = fn(games)
    dt = time.perf_counter() - t
    print(f"{label:<44} {games:>7} games  {games / dt:>10,.0f} games/s  "
          f"{decisions / dt:>12,.0f} decisions/s")
    return games / dt


def python_engine(games: int) -> int:
    rng = random.Random(0)
    k = 0
    for seed in range(games):
        s = new_game(seed)
        while not s.is_terminal:
            s = step(s, {p: rng.choice(legal_actions(s, p)) for p in s.pending.players})
            k += 1
    return k


def rust_stepped(games: int) -> int:
    rng = random.Random(0)
    k = 0
    for seed in range(games):
        g = wc.Game.new(seed)
        while not g.is_terminal:
            _, players = g.pending()
            g.step({p: rng.choice(g.legal_actions(p)) for p in players})
            k += 1
    return k


def rust_play_random(games: int) -> int:
    k = 0
    for seed in range(games):
        k += wc.Game.new(seed).play_random(seed)
    return k


def rust_simulate(games: int) -> int:
    return wc.simulate_random(games, 0)[1]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--games", type=int, default=300, help="games for the Python engine")
    a = ap.parse_args()
    py = bench("Python engine", python_engine, a.games)
    r1 = bench("Rust, Game API stepped from Python", rust_stepped, a.games * 10)
    r2 = bench("Rust, Game.play_random (one call per game)", rust_play_random, a.games * 50)
    r3 = bench("Rust, simulate_random (pure Rust loop)", rust_simulate, a.games * 50)
    print(f"speed-up vs Python: stepped x{r1 / py:.0f}, play_random x{r2 / py:.0f}, "
          f"simulate_random x{r3 / py:.0f}")


if __name__ == "__main__":
    main()
