# Performance (phase 1 engine + baseline bots)

Measured 2026-12-19. Feeds the phase-3 "stay in Python or port to Rust" decision (spec §7).

**Hardware:** Intel i7-12700 (12th gen, 20 threads), 16 GB RAM, RTX 3060 (unused here).
**Software:** CPython 3.12.2 on Windows 11, no JIT, no numba.
All numbers are **one core, one process**, full 3-player games (setup → final score), median of 3 runs.

## Throughput (original measurement, before the payment choice — current numbers in the next section)

| Workload | games/s | ms/game |
| --- | ---: | ---: |
| Engine, uniform random play (`scripts/perf.py`, many discards) | ~440 | 2.3 |
| Engine, build-heavy random play (90 % non-discard) | ~130 | 7.6 |
| 3 × GreedyBot (`tabletop_rl.games.seven_wonders.sim.run_game`, no logging) | ~110 | 9.0 |
| GreedyBot + 2 × RandomBot | ~100 | 10.0 |

Parallel: `python -m tabletop_rl.games.seven_wonders.sim --workers 12` reaches ~1,500 greedy games/s on this
machine, including the process start-up cost.

Self-play training games look like the "build-heavy" and "greedy" rows (cities grow), so
expect **~100–130 games/s per core for the engine alone** before any network inference,
or ~1,500–2,000 games/s across 16 worker processes. That is ~5–7 M games/hour of pure
simulation: enough for phase 3 to start in Python, as the spec planned.

## After the payment choice (2026-12-19)

The engine now offers a `pay` decision whenever a chosen build or wonder stage can be paid in
more than one way. See spec §4 and `payment.payment_options`. That adds steps:
3 × greedy games average **7.7 pay decisions per game**, about 1 in 3 decisions.
Same machine and scripts (`scripts/perf.py` for the two random rows, `run_game` with
`record=False` for greedy), single core, cold caches.
"After" is the median of 5 runs. "Before" is one run of the old engine the same day.
This machine is noisy: runs of the same code vary by ±15 %.

| Workload | before games/s | after games/s | after ms/game |
| --- | ---: | ---: | ---: |
| Engine, uniform random play | ~450 | ~350 | 2.9 |
| Engine, build-heavy random play | ~110 | ~105 | 9.6 |
| 3 × GreedyBot | ~240 | ~205 | 4.9 |
| GreedyBot + 2 × RandomBot (`tabletop_rl.games.seven_wonders.sim`, 600 games) | — | ~330 | 3.0 |

What changed in the hot path:

- **`priced_actions(state, p)`** returns each legal action with its cheapest payment.
  It is cached on the state, as is `legal_actions`, so GreedyBot no longer prices
  every card a second time. This was cheap win 1 below.
- **Cheap front for payment** (cheap win 3): if own fixed production covers the cost, no
  solver key is built at all.
- **Two-level memo** for `_solve` and the new `_options` enumerator. The first level is keyed
  on the exact production signatures, which are cheap to hash and hit most of the time. On
  a miss, the input is canonicalised before the second level: own fixed production is
  subtracted, producers are cut to the resources still missing, and neighbours' fixed
  counts are capped. So equivalent cities share the solver's work.
- A `pay` step keeps the per-seat `PlayerInfo` cache, because cities have not changed yet.

The remaining slowdown comes from the extra decisions themselves. Each one is a `step` +
`legal_actions` + a bot call. There is also the `payment_options` call `step` makes for each
build, to decide whether a `pay` decision is needed. Profile of 300 × 3-greedy games:
`legal_actions` ~47 % (of which `cheapest_payment` ~33 %, `_solver_key` ~15 %),
`GreedyBot.act` ~30 %, `step` ~20 % (`_step_pay` ~5 %), `PlayerInfo.compute` ~12 %,
`payment_options` ~7 %.

Pay options in 300 3 × greedy games:

- **Legal build/wonder actions** in pick/seventh decisions: 80 % have one payment,
  18 % have 2, 1.7 % have 3, 0.3 % have 4, and a handful have 5–9.
- **The 2,322 pay decisions:** 87 % have 2 options, 11 % have 3, 2 % have 4, and 3 have
  5–9. In 2,016 of them (87 %), two options tie on the minimum total, so the choice is only
  *which neighbour* gets the coins.

## Where the time goes before the payment choice (cProfile, 300 games of 3 × greedy)

| Function | share of wall time | notes |
| --- | ---: | --- |
| `engine.game.legal_actions` | ~45 % | mostly `build_cost` → `cheapest_payment` per hand card |
| `payment.cheapest_payment` (all callers) | ~40 % | per-call overhead (info lookups, cost tuple); `_solve` is memoised and is only ~11 % |
| `GreedyBot.act` | ~39 % | about a third of it is calling `build_cost` again for the cards `legal_actions` already priced |
| `state.PlayerInfo.compute` | ~13 % | recomputed after every step (cache is per state) |
| `engine.game.step` | ~12 % | `State.copy` is only ~1.5 % |

(Shares overlap because they are cumulative.)

## Cheap wins if we need them (1 and 3 done 2026-12-19, see above)

1. *(done)* **Return payments from `legal_actions`** (or cache them on the state per seat). Bots and
   the RL action mask both price every card twice today. Likely ~20–25 % on greedy games.
2. **Incremental `PlayerInfo`.** A step changes one card per city; updating the counts
   instead of recomputing the whole city would cut most of `compute`.
3. *(done)* **A cheaper `cheapest_payment` front.** Skip the solver call when own fixed production
   covers the cost (the common case), before building the memo key.
4. Only then consider the Rust port (spec §7). The rules test suite plus
   `tests/test_log.py` replays would check that the port behaves the same.

## Bot design note

GreedyBot used to rescore a hypothetical state for each candidate action
(`PlayerInfo.compute` + `player_score`): 62 games/s. It now computes the score change
directly from the card's effects and the city's existing "per-colour" scorers: ~110
games/s. `tests/test_bots.py::test_fast_points_match_engine_scoring` checks that the two
give the same result on every legal build in 40 bot games. An offline sweep over 77k
positions also found no mismatches.

## Weight tuning (GreedyBot defaults)

We played each variant in one seat against 2 × the current default, rotating seats, with
1,200 seat-games each. Under an even game the variant would place first ~33 % of the time.

| Step | Variant vs 2 × previous default | 1st % | mean pts |
| --- | --- | ---: | ---: |
| v0 default (resource 1.0, military 1.0, coin 1.0) | — | 33 | 51 |
| v1 | military 1.5, resource 1.3, coin 0.8 | 54 | 56 |
| v2 (vs v1) | military 2.0, resource 1.6–2.0, science 1.2 (proj 2.5), chain 1.5 | 44–45 | 54 |

Defaults are now military 2.0, resource 1.8, coin 0.8, science 1.2 (proj 2.5), chain 1.2.
The very first version valued resources so low that greedy mirrors built no brown cards
at all. They discarded ~75 % of turns and scored 27 points each.

## Training on the Rust batched env (phase 4, 2026-12-19)

Rollouts and evaluation now use `wonders_core.VecEnv` through the generic
`VecGameEnv` path (`tabletop_rl/rl/vecenv.py`, adapter
`tabletop_rl/games/seven_wonders/vec_env.py`). `TrainConfig.vec_env` / `--vec-env`:
`auto` (default) uses it when `wonders_core` is built and falls back to the
per-env path with a one-line warning otherwise. The toy game stays per-env.

**Run v1 resumed on the vec path** (copy of `runs/v1`, iterations 254–381,
`--minutes 3 --workers 3`, 32 envs/worker, 512 games/iter, learner on the RTX 3060):

| | Python path (it 221–253) | Rust vec path (it 254–381) |
| --- | ---: | ---: |
| games/s, wall clock (sim + learn + quick eval) | ~190 | **~430** |
| games/s, simulation only | ~250 | **~650** |
| sim / learn split | 78 % / 22 % | 67 % / 33 % |
| t_sim / t_learn per iteration (median) | 2.00 s / 0.56 s | 0.77 s / 0.37 s |
| worker time: env / inference / bots | 69 % / 31 % / (in env) | 11 % / 88 % / 1 % |
| worker RSS | 185–240 MB | ~126 MB |

(The learner RSS read ~1,260 MB on both paths in back-to-back runs that day;
it is not affected by the vec path.)

**Per worker, in process** (`Collector`, v1 weights, 85/10/5 mix):
Python env ~115 games/s, vec env 320 (16 envs) / 365 (32) / 385 (64) / 435
(128) games/s. Inside a vec worker ~88 % of the time is the numpy forward
pass: the [1227→512→512→533] MLP costs ~32 µs per row single-threaded at any
batch size ≥ 64 (compute bound, ~64 GFLOP/s), ~57 learner rows per game plus
frozen-opponent rows.

**Scaling** (`RolloutPool.collect`, 1,536 games, 64 envs/worker, sim only):

| workers | 3 | 6 | 8 | 10 | 12 |
| --- | ---: | ---: | ---: | ---: | ---: |
| games/s | 746 | 1,186 | 1,370 | 1,450 | 1,530 |
| RSS / worker | ~200 MB | ~120 MB | ~100 MB | ~90 MB | ~80 MB |

8 workers × 32 envs: 1,270 g/s; 8 × 128: 1,410 g/s. Beyond the 8 P-cores the
E-cores add little.

**Evaluation** (`runs/v1/latest.npz`, 3 tables × 1,200 greedy games, 3
workers): 12.1 s on the Python path, 1.6 s on the vec path (~2,250 games/s).
First-place rates agree within the 95 % intervals:

| vs 2× | Python path | Rust vec path |
| --- | --- | --- |
| military | 64.8 % [62.1, 67.5] | 64.3 % [61.6, 67.0] |
| greedy | 72.5 % [69.9, 74.9] | 73.7 % [71.1, 76.1] |
| science | 81.2 % [78.9, 83.4] | 79.8 % [77.5, 82.0] |

**Recommendation:** `workers 8, envs_per_worker 64` (~1,400 g/s simulation,
~0.8 GB of workers). With 512 games/iter the learner (~0.37 s/iter ≈ 1,400 g/s)
then costs as much as simulation, and the two run one after the other, so
expect ~650–700 g/s wall clock; raise `games_per_iter` to 1024 to cut the
per-iteration tail. Inference is now the worker bottleneck, but moving it to
the GPU learner (a central inference server, an IPC round trip per lockstep)
only pays once simulation clearly outruns learning; overlapping collection of
iteration k+1 with the PPO update of iteration k is the cheaper next step
(it changes the on-policy data by one iteration, so it needs a decision).
