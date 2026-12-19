# Phase 4 plan: Rust engine + batched env (owner decision 2026-12-19)

Why: profiling (docs/perf.md, run v1) shows ~80% of training wall time is simulation. Inside the workers, ~68% of that is the Python engine and ~32% is numpy inference. A Rust engine stepping many games per call removes the engine cost and most of the per-game Python overhead. It also shrinks worker memory, which is the binding constraint on this 16 GB machine. Spec §7 anticipated this step: "port the engine core to Rust behind the same API".

## Key decisions
1. **The Python engine stays the reference implementation.** It keeps serving the replay viewer, logs, tests and future play mode. Rust is a second implementation used for training and evaluation. Correctness is established by **differential testing** against Python, not by trust.
2. **One source of truth for game data.** The Rust crate embeds `wonders/engine/data/cards.json` and `wonders.json` at build time with `include_str!`. When the owner fixes a card, both engines change together.
3. **Rust has its own RNG.** It does not reproduce Python's Mersenne Twister. Games dealt by Rust are therefore described by their **initial deal**. Log v3 adds an optional `initial` block (wonders, sides, the hands and decks for all three Ages, removed guilds), which Python `replay()` uses when present. v2 logs still replay from the seed.
4. **A batched interface.** The Python extension exposes `VecEnv(game_count, seed, …)`, which holds N games and does the following:
   - `to_act()`: a flat list of (env, seat) pairs
   - `observe_into(buf)`: writes float32 observations straight into a numpy buffer
   - `masks_into(buf)`
   - `step(env_ids, seats, actions)`
   - `done` / `rewards` / `reset(env_id, seed)`
   - `export_initial(env_id)` / `action_history(env_id)`, for logs

   All of these are numpy-friendly, with no per-game Python objects in the hot loop.
5. **The generic layer stays generic.** `wonders/rl` gains an optional `VecGameEnv` protocol. The rollout and eval code use it when the game provides `VEC_ENV_FACTORY` and fall back to the per-env path otherwise. The toy game keeps using the per-env path, which proves both paths work. The AST boundary test still applies.
6. **Scripted bots are ported to Rust.** These are random, greedy and the weight presets science, military and mixed. They are opponents in 5% of training games and in every eval table, so calling back into Python bots would bring back the bottleneck. Parity is checked statistically, by tournament results, because tie-breaking RNG differs between the two.
7. **Build:** PyO3 + maturin, `abi3-py312`. The crate lives at `rust/wonders_core/`, and `maturin develop --release` installs it into `.venv`. The Python package imports `wonders_core` lazily, and a clear error explains how to build it if it is missing.

## Tasks
1. **Crate scaffold + data loading + state + deal + legal actions + payment options + step**, covering pick, pay, discard_build and seventh, plus scoring and powers.
   - Differential test: a Python harness builds random games, feeds Rust the same initial deal and the same action sequence, and compares the full state after every step. That covers coins, hands, cities, wonder cards, discard, military, pending decision, the legal mask for every seat, payment options and final scores. Run it on ≥ 2,000 games with random wonders, sides and actions, including build-heavy policies and every power.
2. **Observation encoder (1227 floats, same layout as `OBS_LAYOUT`) + card tracking + rewards in Rust.**
   - Parity test: `observe(p)` from Rust matches Python `SevenWondersEnv.observe(p)` bit for bit (float32) at every decision of ≥ 500 shared trajectories.
   - Rewards also match.
3. **`VecEnv` Python binding + Rust scripted bots.**
   - Measure throughput: random play and greedy bots, games per second per core, against Python.
   - Check that the Rust GreedyBot and MilitaryBot reproduce the Python tournament results within CI (e.g. greedy against 2× random, military against 2× greedy).
4. **Generic `VecGameEnv` path in `wonders/rl`** (rollout, quick eval and evaluate), plus log v3 export through Python replay.
   - The toy game stays on the per-env path.
   - Training resume must still be exact on the vec path. An eval of `runs/v1` checkpoints on the Rust path must match the Python-path numbers within CI.
5. **Profile and tune** (controller).
   - Update the sim vs learn split in docs/perf.md.
   - Decide the worker count and the envs per worker.
   - Consider moving inference into the learner on the GPU if inference becomes the bottleneck.
   - Continue training run v1 on the Rust path.
