# saltroad_core

Saltroad, an original two-player deck-building game, in Rust, as the Python module
`saltroad_core` (PyO3, abi3 for Python >= 3.12). It is the only version of the rules: the site,
the trainer and the tests all use it. `src/state.rs` explains the rules and `src/cards.rs` has
the cards with their words, which the site shows.

## Build and test

Needs the Rust stable toolchain. From the repository root:

```bash
maturin develop --release -m rust/saltroad_core/Cargo.toml
cargo test --release --no-default-features --manifest-path rust/saltroad_core/Cargo.toml     # the rules
python -m pytest -q tests/test_saltroad.py
```

A change to the cards or to what a seat sees (`src/obs.rs`) makes the trained bot
(`models/saltroad-v1`) out of date, and one to the rules or the order of random draws also the
saved games.

The site installs the wheel in `rust/wheels`. After changing this crate, replace it with the one
that `.github/workflows/rust-wheel.yml` builds, or build it the same way:

```bash
maturin build --release --locked --zig --compatibility manylinux_2_28 -m rust/saltroad_core/Cargo.toml --out rust/wheels
```

## Training

```bash
python -m tabletop_rl.rl.train --game saltroad --run-dir runs/saltroad --minutes 60 --config tabletop_rl/games/saltroad/training.json
```

`training.json` has the settings of the site's bot: one set of weights that reads and scores
every kind of card (`ITEMS` in `env.py`), and half of the games starting with a few more cards
(`varied`), without which self-play settled on two or three kinds of company.
