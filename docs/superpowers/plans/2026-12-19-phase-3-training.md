# Phase 3 plan: game-agnostic env, PPO self-play trainer, evaluation ladder

Spec: `docs/superpowers/specs/2026-12-19-seven-wonders-rl-design.md` §5 (Training, incl. "Game-agnostic by design"), §6 (Evaluation), §7 (Performance plan). Phases 1–2 are done (engine, bots, logs, payment choice, tabletop replay viewer; main 0fbb0af).

## Constraints

- **Machine:** Windows; RTX 3060 12 GB; 20 threads; **16 GB RAM, often under heavy pressure** (Chrome alone can take 8 GB). Claude Code reaps background jobs under memory pressure.
- **Consequences for the design:**
  - Few worker processes (configurable, default 4).
  - Small per-worker footprint: workers must not import torch-CUDA. They run policy inference with **numpy** from exported weights.
  - Training runs in **resumable chunks** (`--minutes N --resume`), with checkpoints and metrics written every iteration.
- **Torch:** CUDA build in `.venv` (`rl` extra), used by the learner only.

## Architecture (game-agnostic boundary)

```
wonders/rl/                    # GENERIC — must not import wonders.engine / wonders.games.*
  env.py       GameEnv protocol + EnvSpec(obs_dim, action_dim, n_players, name)
  policy.py    MLP policy/value (torch) + numpy forward for workers (masked softmax)
  rollout.py   worker loop: N envs per worker, batched numpy inference, collects per-seat trajectories
  ppo.py       GAE, masked PPO loss, entropy bonus, value loss, minibatch SGD on GPU
  opponents.py opponent mix: current policy / frozen checkpoints / env-provided scripted bots
  train.py     CLI: --game seven_wonders|toy --minutes --resume --workers --run-dir runs/<name>
  evaluate.py  seeded eval tables vs named opponents, seat rotation, TrueSkill ladder, annotated logs
wonders/games/seven_wonders/
  env.py       SevenWondersEnv(GameEnv): observation encoder, mask (533), reward, scripted-bot adapters, log export
wonders/games/toy/
  env.py       tiny simultaneous-move game proving the boundary (e.g. 3-player sealed-bid drafting); has a known-good heuristic
```

**`GameEnv` protocol:**
- `reset(seed) -> None`
- `to_act() -> list[int]`: players who must decide now.
- `observe(p) -> np.ndarray[float32]`: only what p may know.
- `legal_mask(p) -> np.ndarray[bool]`
- `step({p: action_index}) -> None`
- `done -> bool`
- `rewards() -> np.ndarray` (per player, at the end)
- `scripted(name) -> callable(env, p, rng) -> action_index`
- `export_log(annotations) -> dict`: a JSON log the replay viewer can open.

Decisions where only some players act (pay, powers) are ordinary steps with fewer players in `to_act()`.

## Tasks

### Task 1 — GameEnv + 7 Wonders adapter + toy game
- **Observation for seat p** (fixed length, documented layout, values scaled):
  - age, turn, and decision kind.
  - For self and each neighbour, ordered as self, left, right: coins, shields, science counts, wildcards, built-card counts per name, colour counts, wonder id/side one-hot, stages built, production summary, trade prices, military tokens.
  - Own hand as counts per card name.
  - **Card tracking:** counts of the cards p has *seen* in each other hand and not yet seen played (recorded when hands pass); the public discard counts (cards discarded for coins are face down — only include what is publicly known: count, plus p's own discards).
  - Own held pick during `pay`, and payment options.
  - Nothing from other players' hands, held picks or decks beyond what p saw.
- **Reward:**
  - Terminal only: placing 1st = +1, 2nd = 0, 3rd = −1, with ties sharing the average.
  - Plus `margin_coef × clip(own − best_opponent, −20, 20)`, with `margin_coef` = 0.01 from config.
- **Scripted opponents:** the existing bots wrapped as `scripted(name)`.
- **Tests:**
  - Observation is deterministic and length stable.
  - **Hidden-info test:** shuffling others' hands and decks, and changing their held picks, leaves `observe(p)` unchanged; only cards p actually saw change.
  - Mask equals the engine `legal_mask`.
  - Random rollouts finish, rewards sum check, `export_log` replays in the viewer plugin.
  - Toy game: same protocol tests.
  - **Boundary test:** `wonders/rl/*` imports nothing game-specific, by AST check.

### Task 2 — Policy, rollout workers, PPO trainer
- **Network:** MLP (obs → 512 → 512 → policy logits over action_dim + value), masked logits.
  - The same weights export to numpy for workers (`policy.numpy_params()`). A test checks the torch forward matches the numpy forward.
- **Rollout:**
  - `workers` processes, each stepping `envs_per_worker` games in lockstep with batched numpy inference.
  - Each seat's decisions form its own trajectory. Terminal reward is assigned to the seat's last decision; γ = 1 and λ = 0.95 by default.
  - Only "learner" seats contribute data. Opponent seats are filled per game from the mix:
    - default 85% all-current self-play
    - 10% with 1–2 seats from frozen recent checkpoints
    - 5% with 1–2 scripted bots
  - Weights broadcast each iteration.
- **PPO:** clip 0.2, entropy 0.01 (configurable and annealable), value coef 0.5, Adam 3e-4, 4 epochs, minibatch 4096, gradient clip 0.5, advantage normalisation.
- **Checkpoints and metrics:**
  - `runs/<name>/` holds the config, `ckpt_XXXX.pt`, `latest.pt`, and `metrics.jsonl`. Metrics cover games/s, decisions/s, sim vs learn time split, policy/value loss, entropy, KL, clip fraction, and mean episode reward per seat type.
  - `--resume` continues exactly from where it stopped.
  - `--minutes` stops cleanly after the current iteration.
- **Tests:**
  - PPO on the toy game beats its random baseline within a small budget.
  - Resume equivalence: the iteration counter, optimiser state and RNG are restored.
  - Workers shut down cleanly.

### Task 3 — Evaluation + ladder + annotated logs
- **`PolicyBot`:** wraps a checkpoint as a bot with `act_annotated`, providing probabilities over legal actions and a value estimate, so replays show "Bot thinking".
- **`evaluate.py`:**
  - `--ckpt` against named opponents, at 2 × the same opponent per table, plus a mixed table.
  - Seeded deals with all 6 seat permutations.
  - Reports first-place rate, mean placing and score breakdown.
  - Saves N annotated logs to `logs/eval/<run>/`.
- **Ladder:**
  - TrueSkill over checkpoints and scripted bots, written to `runs/<name>/ladder.json`.
  - Updated by `evaluate.py --ladder` after each chunk.
- **Tests:** a tiny run on the toy game evaluates without errors; annotated logs replay.

### Task 4 — First real training run + profiling (controller)
- Short runs to check learning: rising win rate vs random, then vs greedy.
- Record the sim vs learn time split in `docs/perf.md` and make the Rust-or-not call (spec §7).
- Tune worker count to memory.
- Report learning curves and first eval tables, and open annotated games in the viewer.

**Success target (spec §1):** ≥ 55% first place vs 2 × the strongest heuristic (MilitaryBot) over 2,000 seeded games.
