"""Games/sec, single thread, the Python engine / env against the Rust engine
(``wonders_core``).

Engine: uniformly random legal play driven from Python one decision at a
time, one whole game per call, and entirely in Rust.

Env (``--env``): the rollout-shaped loops of ``SevenWondersEnv`` vs
``wonders_core.VecEnv`` (64 games in lockstep): random actions from the
masks, observe + mask + step with random actions, and 3 x greedy bots
(Python ``run_game`` vs ``VecEnv.bot_act`` vs ``play_bot_games``).

    .venv/Scripts/python scripts/bench_rust.py [--games N] [--env] [--envs 64]
"""

from __future__ import annotations

import argparse
import random
import time

import numpy as np
import wonders_core as wc

from tabletop_rl.games.seven_wonders.bots import make_bot
from tabletop_rl.games.seven_wonders.engine.game import legal_actions, new_game, step
from tabletop_rl.games.seven_wonders.env import SevenWondersEnv
from tabletop_rl.rl.rollout import disable_power_throttling
from tabletop_rl.games.seven_wonders.sim import run_game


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


# ------------------------------------------------------------------ env loops
def py_env_obs(games: int) -> int:
    """SevenWondersEnv, random legal actions, observe + mask every acting seat."""
    env = SevenWondersEnv()
    rng = np.random.default_rng(0)
    k = 0
    for seed in range(games):
        env.reset(seed)
        while not env.done:
            acts = {}
            for p in env.to_act():
                env.observe(p)
                legal = np.flatnonzero(env.legal_mask(p))
                acts[p] = int(legal[rng.integers(len(legal))])
            env.step(acts)
            k += 1
    return k


def py_greedy(games: int) -> int:
    bots = [make_bot("greedy") for _ in range(3)]
    k = 0
    for seed in range(games):
        _, s = run_game(seed, bots, record=False)
        k += s.decisions
    return k


def vec_loop(n_envs: int, observe: bool, bot: str | None = None, numpy_sample: bool = False):
    """``games`` games through a VecEnv of ``n_envs`` slots, driven like a
    rollout worker: to_act -> (observe_into + masks_into) -> actions -> step.
    Actions come from ``bot_act(bot)`` in Rust, or with ``numpy_sample`` are
    drawn uniformly from the masks in numpy (as a policy's sampling would)."""
    def run(games: int) -> int:
        v = wc.VecEnv(n_envs, seed=0)
        obs = np.zeros((3 * n_envs, v.obs_dim), np.float32)
        mask = np.zeros((3 * n_envs, v.action_dim), bool)
        rng = np.random.default_rng(0)
        started, done, k, it = n_envs, 0, 0, 0
        active = n_envs
        while active:
            e, s = v.to_act()
            n = len(e)
            if observe:
                v.observe_into(obs, e, s)
                v.masks_into(mask, e, s)
            if numpy_sample:
                # uniform legal action per row: argmax of noise on the legal entries
                acts = np.argmax(rng.random((n, v.action_dim)) * mask[:n], axis=1)
            else:
                acts = v.bot_act(e, s, bot, it)
            fin = v.step(e, s, acts)
            k += 1
            it += 1
            for env_id in fin:
                done += 1
                if started < games:
                    v.reset(int(env_id), started)
                    started += 1
                else:
                    active -= 1
        return k * 1   # lockstep iterations (not per-game decisions)
    return run


def rust_bot_games(games: int) -> int:
    return int(wc.play_bot_games(["greedy"] * 3, list(range(games)))[2].sum())


def env_benchmarks(games: int, n_envs: int) -> None:
    print(f"\n-- env loops (decisions/s column: Python env steps or VecEnv lockstep iterations) --")
    a = bench("Python env: observe + mask + step, random", py_env_obs, games)
    b = bench(f"VecEnv x{n_envs}: step, Rust random bot", vec_loop(n_envs, False, "random"), games * 50)
    c = bench(f"VecEnv x{n_envs}: observe + mask + step, Rust random",
              vec_loop(n_envs, True, "random"), games * 50)
    c2 = bench(f"VecEnv x{n_envs}: observe + mask + step, numpy sampling",
               vec_loop(n_envs, True, numpy_sample=True), games * 10)
    d = bench("Python: 3 x greedy (run_game)", py_greedy, games)
    e = bench(f"VecEnv x{n_envs}: 3 x greedy via bot_act", vec_loop(n_envs, False, "greedy"), games * 20)
    f = bench("Rust: 3 x greedy, play_bot_games", rust_bot_games, games * 20)
    print(f"speed-up vs Python: random step x{b / a:.0f}, obs loop x{c / a:.0f} "
          f"(x{c2 / a:.0f} with numpy sampling), greedy via VecEnv x{e / d:.0f}, greedy in Rust x{f / d:.0f}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--games", type=int, default=300, help="games for the Python engine")
    ap.add_argument("--env", action="store_true", help="also run the env / bot loops")
    ap.add_argument("--env-only", action="store_true", help="only the env / bot loops")
    ap.add_argument("--envs", type=int, default=64, help="VecEnv slots")
    a = ap.parse_args()
    disable_power_throttling()   # else Windows may move this process to efficiency cores
    if a.env_only:
        env_benchmarks(a.games, a.envs)
        return
    py = bench("Python engine", python_engine, a.games)
    r1 = bench("Rust, Game API stepped from Python", rust_stepped, a.games * 10)
    r2 = bench("Rust, Game.play_random (one call per game)", rust_play_random, a.games * 50)
    r3 = bench("Rust, simulate_random (pure Rust loop)", rust_simulate, a.games * 50)
    print(f"speed-up vs Python: stepped x{r1 / py:.0f}, play_random x{r2 / py:.0f}, "
          f"simulate_random x{r3 / py:.0f}")
    if a.env:
        env_benchmarks(a.games, a.envs)


if __name__ == "__main__":
    main()
