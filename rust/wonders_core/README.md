# wonders_core

The 7 Wonders rules engine in Rust, exposed to Python as the `wonders_core`
module (PyO3, abi3 for Python >= 3.12). The Python engine in `tabletop_rl/games/seven_wonders/engine`
stays the reference implementation; this crate is a second implementation for
fast simulation, checked against it by `tests/test_rust_engine.py`.

Card and wonder data are embedded at build time from
`tabletop_rl/games/seven_wonders/engine/data/cards.json` and `wonders.json`, so **rebuild after editing
the data** (the Python and Rust engines then change together).

## Build

Needs the Rust stable toolchain (MSVC on Windows, with the VS 2022 C++ build
tools). From the repository root, in Git Bash:

```bash
export PATH="$HOME/.cargo/bin:$PATH"          # if cargo is not on PATH
.venv/Scripts/maturin develop --release -m rust/wonders_core/Cargo.toml
```

This compiles the crate and installs it into `.venv`. On a memory-tight machine
add `-j 4` via `CARGO_BUILD_JOBS=4`.

## Linux wheel for the site

The site installs `rust/wheels/*.whl`. After changing this crate or the card
data, run the "Rust wheel" workflow on GitHub (it also runs on pull requests),
download its `wheel` artifact and replace the file.

## Test and benchmark

```bash
.venv/Scripts/python -m pytest -q tests/test_rust_engine.py          # quick (300 games)
WONDERS_RUST_FULL=1 .venv/Scripts/python -m pytest -q tests/test_rust_engine.py  # 3,000 games
.venv/Scripts/python -m pytest -q tests/test_rust_obs.py tests/test_rust_bots.py
WONDERS_RUST_FULL=1 .venv/Scripts/python -m pytest -q tests/test_rust_obs.py     # 2,000 trajectories
.venv/Scripts/python scripts/bench_rust.py --env      # engine + env loops + bots
.venv/Scripts/python scripts/rust_bot_parity.py       # bot tournaments vs Python (~1 min)
```

- `tests/test_rust_engine.py`: full state, legal actions/masks and payment
  options after every step, against the Python engine.
- `tests/test_rust_obs.py`: `VecEnv` observations equal `SevenWondersEnv.observe`
  bit for bit (float32) for every seat at every decision, masks equal, rewards
  equal at the end (500 trajectories; random and build-heavy play, forced
  Babylon / Halikarnassos / Olympia, Python and Rust deals, three reward
  settings); the hidden-information rule; the `VecEnv` stepping contract and
  that `action_history` replays through the Python engine.
- `tests/test_rust_bots.py`: Rust bots pick the same action as the Python bots
  on every decision where no RNG is involved; short seat-rotated tournaments
  agree with Python; bots stay legal in every decision kind.

The tests skip with a message when the module is not built (in CI, a skip fails the run).

## Python API (summary)

- `Game.new(seed, n_players=3, wonders=None, sides=None)`: a game dealt by the
  Rust RNG (xoshiro256**, not Python's Mersenne Twister). Its `seed` field is
  `None`; the deal is described by `initial_deal()`.
- `Game.from_state_dict(d)` / `to_state_dict()`: Python `State.to_dict()` schema.
- `legal_actions(p)`, `legal_mask(p)` (ACTION_SIZE bytes), `pending()`,
  `step({seat: action_index})` (ValueError and no change if illegal),
  `payment_options(p, card_id)`, `stage_options(p)`, `payment_choices(p, action=None)`,
  `score()`, `placing()`, `ranks()`, `is_terminal`, `copy()`, `play_random(seed)`.
- `initial_deal()`: wonders, sides, the full Age decks in deal order (seat p
  gets cards `7p..7p+7`), the resulting hands per Age, and removed cards.
- `simulate_random(n_games, seed=0, n_players=3)`: random games entirely in Rust.
- `Game.bot_act(p, bot, seed)`: (action index, whether the RNG decided it).
- `play_bot_games(bots, seeds, wonders=None, sides=None)`: one Rust-dealt game
  per seed with `bots[seat]`, entirely in Rust; returns scores int32 (games, n,
  8: categories then total), ranks (games, n) and decisions per game.
- Constants `ACTION_SIZE`, `PAY_BASE`, `PAY_K`, `N_NAMES`, `CARD_NAMES` (same
  action encoding as `tabletop_rl.games.seven_wonders.engine.game`), `OBS_DIM`, `BOT_NAMES`, and
  `obs_layout(n_players=3)` (Python `env.obs_layout` as (name, start, stop)
  triples; `OBS_DIM` is the size for 3 players, and more players add to it).

### `VecEnv` (batched `SevenWondersEnv`)

`VecEnv(n_envs, seed=0, n_players=3, wonders=None, sides=None,
margin_coef=0.01, margin_clip=20.0)` holds `n_envs` games; slot `i` starts
from seed `seed + i`. Same kwargs and semantics as `SevenWondersEnv`
(3 to 7 players). Wonders and sides are drawn from the seed with the Rust
RNG (the same distribution as `tabletop_rl.games.seven_wonders.sim.choose_wonders`, not the same
draw); `wonders` / `sides` fix them for every game.

Hot loop (all arrays numpy; the GIL is released inside each call):

```python
env_ids, seats = venv.to_act()                 # int64 arrays: every seat to act
venv.observe_into(obs[:k], env_ids, seats)     # float32 (k, venv.obs_dim), C-contiguous
venv.masks_into(mask[:k], env_ids, seats)      # bool or uint8 (k, ACTION_SIZE)
acts = venv.bot_act(env_ids, seats, "greedy", seed)   # optional: scripted seats in Rust
finished = venv.step(env_ids, seats, actions)  # int64 ids of envs that just ended
```

- `step` stages one action per (env, seat) and applies an env's joint action
  once every seat in its `to_act()` has one (one `SevenWondersEnv.step` call).
  Staged seats leave `to_act()`. Rows of one call may cover any envs, and an
  env's seats may be split over several calls. An illegal joint action raises
  ValueError; that env's staged actions are dropped and it does not step
  (envs earlier in the same call have stepped).
- `done(env_ids=None)` bool array; `rewards(env_id)` float32 per seat (equal
  to `SevenWondersEnv.rewards()`); `scores(env_id)` breakdown dicts;
  `reset(env_id, seed)`; `seed(env_id)`.
- Logs: `initial_deal(env_id)` (log v3 `initial` block) and
  `action_history(env_id)` (one `{seat: action_index}` per decision, the
  same joint actions `SevenWondersEnv` records).
- Tools / tests: `observe(env_id, seat)`, `legal_mask(env_id, seat)`,
  `game(env_id)` (a `Game` copy), `set_state(env_id, state_dict,
  keep_tracking=False)`.
- The card-tracking memory (`track_left` / `track_right` / `gone` /
  `own_discards`) is updated on every step exactly as `SevenWondersEnv._track`.

### Bots

`random`, `greedy`, `science`, `military`, `mixed` (`src/bots.rs`, a line-by-
line port of `tabletop_rl/games/seven_wonders/bots`). Float details matter for exact agreement:
Python 3.12's `sum()` of floats is Neumaier-compensated, and the port mirrors
it (`py_sum`). Tie-breaks and the mixed preset's noise use the Rust RNG.

## Benchmarks (2026-12-19, i7-12700, one thread, `scripts/bench_rust.py --env`)

| Loop | Python games/s | Rust games/s | speed-up |
| --- | ---: | ---: | ---: |
| Engine, uniform random play (whole game in Rust) | 375 | 19,900 | x53 |
| Env, random actions: step only (`VecEnv` x64, Rust random bot) | 214 * | 14,900 | x70 |
| Env, observe + mask + step (`VecEnv` x64, Rust random bot) | 214 | 9,300 | x43 |
| same, actions sampled from the masks in numpy | 214 | 3,400 | x16 |
| 3 x greedy (`VecEnv` x64 + `bot_act` from Python) | 207 | 9,700 | x47 |
| 3 x greedy, `play_bot_games` (pure Rust) | 207 | 11,400 | x55 |

\* the Python env row always observes and masks. Numbers vary ±15 % run to
run on this machine. In the numpy-sampling row most of the time is numpy
drawing a (k, 533) random matrix, not the env.

## Use in training and evaluation

`tabletop_rl/games/seven_wonders/vec_env.py` wraps `VecEnv` as the generic
`tabletop_rl.rl.vecenv.VecGameEnv` (`VEC_ENV_FACTORY`). Rollout workers, quick
evals, `tabletop_rl.rl.evaluate` and the ladder use it by default
(`vec_env: "auto"` / `--vec-env auto`); without a build they fall back to the
Python env with a one-line warning. Logs exported from it are log v3 (the
deal from `initial_deal` in an `initial` block). Numbers: `docs/perf.md`.
