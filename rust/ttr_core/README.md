# ttr_core

Ticket to Ride for 2 to 5 players in Rust, as the Python module `ttr_core` (PyO3,
abi3 for Python >= 3.12). It is for training and for the bots' thinking ahead;
the rest of the site runs the Python engine.

The Python engine in `tabletop_rl/games/ticket_to_ride` is the reference. The same seed and
actions give the same game here, down to the deal (`rng.rs` is Python's own random
generator), so logs from training replay in Python. After changing the rules, the
observation or a scripted bot in Python, change it here too: `tests/test_rust_ttr.py`
compares every step. The board is compiled in from `data/map.json`, so rebuild after
editing it.

## Build and test

Needs the Rust stable toolchain (on Windows also the VS 2022 C++ build tools). From the
repository root:

```bash
.venv/Scripts/maturin develop --release -m rust/ttr_core/Cargo.toml
.venv/Scripts/python -m pytest -q tests/test_rust_ttr.py                          # 32 games
TTR_RUST_FULL=1 .venv/Scripts/python -m pytest -q tests/test_rust_ttr.py     # 640 games
```

The trainer uses the module when it is built (`vec_env: "auto"`) and otherwise says so and
plays in Python.

## Speed

About 138,000 steps/s of random play with observations and masks on a 4-core cloud machine
(2026-12-25). In training the network takes most of the time.

## Linux wheel for the site

As for `rust/wonders_core`: after changing this crate or the game's data, replace the file in
`rust/wheels` with the one from the "Rust wheel" workflow.
