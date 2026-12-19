# wonders_core

The 7 Wonders rules engine in Rust, exposed to Python as the `wonders_core`
module (PyO3, abi3 for Python >= 3.12). The Python engine in `wonders/engine`
stays the reference implementation; this crate is a second implementation for
fast simulation, checked against it by `tests/test_rust_engine.py`.

Card and wonder data are embedded at build time from
`wonders/engine/data/cards.json` and `wonders.json`, so **rebuild after editing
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

## Test and benchmark

```bash
.venv/Scripts/python -m pytest -q tests/test_rust_engine.py          # quick (300 games)
WONDERS_RUST_FULL=1 .venv/Scripts/python -m pytest -q tests/test_rust_engine.py  # 3,000 games
.venv/Scripts/python scripts/bench_rust.py
```

The tests skip with a message when the module is not built.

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
- Constants `ACTION_SIZE`, `PAY_BASE`, `PAY_K`, `N_NAMES`, `CARD_NAMES` (same
  action encoding as `wonders.engine.game`).
