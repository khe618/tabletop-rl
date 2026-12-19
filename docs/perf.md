# Performance (phase 1 engine + baseline bots)

Measured 2026-12-19. Feeds the phase-3 "stay in Python or port to Rust" decision (spec §7).

**Hardware:** Intel i7-12700 (12th gen, 20 threads), 16 GB RAM, RTX 3060 (unused here).
**Software:** CPython 3.12.2 on Windows 11, no JIT, no numba.
All numbers are **one core, one process**, full 3-player games (setup → final score), median of 3 runs.

## Throughput

| Workload | games/s | ms/game |
| --- | ---: | ---: |
| Engine, uniform random play (`scripts/perf.py`, many discards) | ~440 | 2.3 |
| Engine, build-heavy random play (90 % non-discard) | ~130 | 7.6 |
| 3 × GreedyBot (`wonders.sim.run_game`, no logging) | ~110 | 9.0 |
| GreedyBot + 2 × RandomBot | ~100 | 10.0 |

Parallel: `python -m wonders.sim --workers 12` reaches ~1,500 greedy games/s on this
machine, including the process start-up cost.

Self-play training games look like the "build-heavy" and "greedy" rows (cities grow), so
expect **~100–130 games/s per core for the engine alone** before any network inference,
or ~1,500–2,000 games/s across 16 worker processes. That is ~5–7 M games/hour of pure
simulation: enough for phase 3 to start in Python, as the spec planned.

## Where the time goes (cProfile, 300 games of 3 × greedy)

| Function | share of wall time | notes |
| --- | ---: | --- |
| `engine.game.legal_actions` | ~45 % | mostly `build_cost` → `cheapest_payment` per hand card |
| `payment.cheapest_payment` (all callers) | ~40 % | per-call overhead (info lookups, cost tuple); `_solve` is memoised and is only ~11 % |
| `GreedyBot.act` | ~39 % | about a third of it is calling `build_cost` again for the cards `legal_actions` already priced |
| `state.PlayerInfo.compute` | ~13 % | recomputed after every step (cache is per state) |
| `engine.game.step` | ~12 % | `State.copy` is only ~1.5 % |

(Shares overlap because they are cumulative.)

## Cheap wins if we need them (not done)

1. **Return payments from `legal_actions`** (or cache them on the state per seat). Bots and
   the RL action mask both price every card twice today. Likely ~20–25 % on greedy games.
2. **Incremental `PlayerInfo`.** A step changes one card per city; updating the counts
   instead of recomputing the whole city would cut most of `compute`.
3. **A cheaper `cheapest_payment` front.** Skip the solver call when own fixed production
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
