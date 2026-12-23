# Wingspan stage 2: rules engine

Spec: `2026-12-23-wingspan-design.md`. Stage 1 (CI runs the tests, scoped styles) is a separate branch.
Result: two-player games that can be played by scripted bots and trained on, not yet shown on the site.

Order matters: 1 and 2 first; then 3 and 4 in turn; 5 to 7 once the engine's decision list is fixed.

## 1. Card data
- `tabletop_rl/games/wingspan/data/{birds,bonus_cards,goals}.json`, compiled into the crate with `include_str!`, so that there is one copy.
- Bird: `id, name, habitats, food (cost or alternatives), points, nest, eggs, wingspan, tags, power`. Power: `{color, effect, ...params}`. No printed power text.
- The four optional birds carry the tag `optional`; the current edition's ten carry `new`.
- `scripts/wingspan_checklist.py` writes a readable checklist of every card, with the power in our words, for a person to compare with the real cards.
- Tests: counts (180, 26, 16), every effect name known to the engine, ids unique, ranges sane.
- Done when: every fact has a source, and each card two sources disagree on is listed for the owner.

## 2. Rulings
- `docs/wingspan-rulings.md`: each open case, the ruling and the test that holds it. Start with: order of pink powers, rerolls during a power, an empty deck, laying with no room, "all players" powers, repeated powers that repeat, tucking from an empty hand, tied goals.

## 3. Engine core (`rust/wingspan_core`)
- `data.rs`, `state.rs`, `decision.rs` (the queue), `turn.rs` (four actions), `goals.rs`, `score.rs`, `rng.rs` (as in `wonders_core`).
- One decision at a time: `current() -> (seat, Decision)`, `legal() -> mask`, `apply(action)`. A decision with one legal answer is applied by the engine and never asked.
- First playable without powers: set-up, four actions, dice, food substitution, egg costs, rounds, goals, scoring.
- Tests: hand-worked turns, 26 turns each, and random games that keep cards, eggs, food and cubes conserved.

## 4. Powers
- `power.rs`: one function per effect; each reads its parameters and pushes decisions on the queue. Groups, each its own commit with tests: gain food; draw cards; lay eggs; cache and tuck; hunt and roll dice; all players; play another bird; repeat a power; move; pink; end of round, if the set has any.
- A test for every effect pattern and for the combinations in the spec's section 6.

## 5. Actions, observations, batched environment
- Fixed action list by meaning (turn action, bird by id, habitat, food, die face, board slot, tray slot, yes / no / done). Its size and layout are written at the top of `actions.rs`.
- Observation layout exported by name to Python, as `OBS_LAYOUT` is for 7 Wonders. Includes which deck is in play.
- `VecEnv` with the same methods as `wonders_core`'s, so the trainer needs no change. `fork` (redealing what a seat can't see) goes in now: look-ahead and move EVs were the largest gains in 7 Wonders, and adding it later means changing the state.
- Test: change the opponent's hand, bonus cards and the deck order; the view, observation and mask stay the same.

## 6. Python wrappers, bots, logs
- `env.py`, `vec_env.py`, `ENV_FACTORY`, `VEC_ENV_FACTORY`. A missing module leaves the game out and breaks nothing else.
- Scripted: random, greedy, egg-heavy, in Rust. Log: seed, deck option and actions; a replay gives the same state.
- Tests: the trainer runs a few iterations; greedy beats random clearly.

## 7. Build and speed
- CI builds the Linux module, runs the tests against it, and fails if the committed build doesn't match the source.
- Benchmark: games a second, decisions a game, and share of time in the network. This decides the network's size in stage 4.
