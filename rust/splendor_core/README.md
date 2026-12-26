# splendor_core

Splendor for 2 to 4 players in Rust, as the Python module `splendor_core` (PyO3,
abi3 for Python >= 3.12). It is for training; the site runs the Python engine.

The Python engine in `tabletop_rl/games/splendor` is the reference. The same seed and
actions give the same game here, down to the deal (`rng.rs` is Python's own random
generator), so logs from training replay in Python. After changing the rules, the
observation or a scripted bot in Python, change it here too: `tests/test_rust_splendor.py`
compares every step. The cards are compiled in from `data/cards.json`, so rebuild after
editing them.

## Build and test

Needs the Rust stable toolchain (on Windows also the VS 2022 C++ build tools). From the
repository root:

```bash
.venv/Scripts/maturin develop --release -m rust/splendor_core/Cargo.toml
.venv/Scripts/python -m pytest -q tests/test_rust_splendor.py                          # 90 games
SPLENDOR_RUST_FULL=1 .venv/Scripts/python -m pytest -q tests/test_rust_splendor.py     # 1,800 games
```

The trainer uses the module when it is built (`vec_env: "auto"`) and otherwise says so and
plays in Python.

## Speed

Measured 2026-12-24 on a 4-core cloud machine without a GPU.

| | Python | Rust |
|---|---:|---:|
| Random play with observations and masks, one core | 4,300 steps/s | 487,000 steps/s |
| Self-play in training, 4 workers, 2 x 512 network | 150 games/s | 1,000 games/s |

In training the network now takes most of the time.

## Linux wheel for the site

As for `rust/wonders_core`: after changing this crate or the game's data, replace the file in
`rust/wheels` with the one from the "Rust wheel" workflow.
