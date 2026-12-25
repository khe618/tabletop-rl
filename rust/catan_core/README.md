# catan_core

Catan, the base game for four, with our own drawings and words, in Rust, as the Python module
`catan_core` (PyO3, abi3 for Python >= 3.12). It is the only version of the rules: the site,
the trainer and the tests all use it. `src/state.rs` explains the rules, and `src/board.rs` has the
island: its places, terrain, numbers and harbors.

## Build and test

Needs the Rust stable toolchain. From the repository root:

```bash
maturin develop --release -m rust/catan_core/Cargo.toml
cargo test --release --no-default-features --manifest-path rust/catan_core/Cargo.toml     # the rules
python -m pytest -q tests/test_catan.py
```

A change to what a seat sees (`src/obs.rs`) makes the trained bot
(`models/catan-v1`) out of date, and one to the rules or the order of random draws also the
saved games. `OBS_SETS` must match `items` in `training.json`.

The site installs the wheel in `rust/wheels`. After changing this crate, replace it with the one
that `.github/workflows/rust-wheel.yml` builds, or build it the same way:

```bash
maturin build --release --locked --zig --compatibility manylinux_2_28 -m rust/catan_core/Cargo.toml --out rust/wheels
```

## Training

```bash
python -m tabletop_rl.games.catan.teach --out runs/catan/init.pt     # a minute
python -m tabletop_rl.rl.train --game catan --run-dir runs/catan --minutes 60 \
    --config tabletop_rl/games/catan/training.json --set init_from=runs/catan/init.pt
```

The first step is a head start from the scripted `trader`; from random play, the first updates
take many times as long and teach little. One set of weights reads all corners, one all sides, and so on
(`ITEMS` in `env.py`).
