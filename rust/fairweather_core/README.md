# fairweather_core

Fairweather, an original trading and settling game for three, in Rust, as the Python module
`fairweather_core` (PyO3, abi3 for Python >= 3.12). It is the only version of the rules: the site,
the trainer and the tests all use it. `src/state.rs` explains the rules, and `src/chart.rs` has the
map, the costs and the orders, which the site shows.

## Build and test

Needs the Rust stable toolchain. From the repository root:

```bash
maturin develop --release -m rust/fairweather_core/Cargo.toml
cargo test --release --no-default-features --manifest-path rust/fairweather_core/Cargo.toml     # the rules
python -m pytest -q tests/test_fairweather.py
```

A change to the map, the orders or what a seat sees (`src/obs.rs`) makes the trained bot
(`models/fairweather-v1`) out of date, and one to the rules or the order of random draws also the
saved games. `OBS_SETS` must match `items` in `training.json`.

The site installs the wheel in `rust/wheels`. After changing this crate, replace it with the one
that `.github/workflows/rust-wheel.yml` builds, or build it the same way:

```bash
maturin build --release --locked --zig --compatibility manylinux_2_28 -m rust/fairweather_core/Cargo.toml --out rust/wheels
```

## Training

```bash
python -m tabletop_rl.games.fairweather.teach --out runs/fairweather/init.pt     # a minute
python -m tabletop_rl.rl.train --game fairweather --run-dir runs/fairweather --minutes 60 \
    --config tabletop_rl/games/fairweather/training.json --set init_from=runs/fairweather/init.pt
```

The first step is a head start from the scripted `merchant`; from random play, the first updates
take four times as long and teach little. One set of weights reads all islands, one all lanes, and so on
(`ITEMS` in `env.py`).
