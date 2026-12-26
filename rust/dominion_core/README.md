# dominion_core

Dominion, the base game (second edition) for two to four players, in Rust, as the Python module
`dominion_core` (PyO3, abi3 for Python >= 3.12). It is the only version of the rules: the site,
the trainer and the tests all use it. `src/state.rs` explains the rules and `src/cards.rs` has
the cards with our own words for them, which the site shows.

## Build and test

Needs the Rust stable toolchain. From the repository root:

```bash
maturin develop --release -m rust/dominion_core/Cargo.toml
cargo test --release --no-default-features --manifest-path rust/dominion_core/Cargo.toml     # the rules
python -m pytest -q tests/test_dominion.py
```

A change to the cards or to what a seat sees (`src/obs.rs`) makes the trained bots
(`models/dominion-*`) out of date, and one to the rules or the order of random draws also the
saved games.

The site installs the wheel in `rust/wheels`. After changing this crate, replace it with the one
that `.github/workflows/rust-wheel.yml` builds, or build it the same way:

```bash
maturin build --release --locked --zig --compatibility manylinux_2_28 -m rust/dominion_core/Cargo.toml --out rust/wheels
```

## Training

```bash
python -m tabletop_rl.rl.train --game dominion --run-dir runs/dominion --minutes 60 --config tabletop_rl/games/dominion/training.json
```

`training.json` has the settings of the site's bot for two players, `training_3p.json` and
`training_4p.json` those of the bots for three and four, which hear more and so are networks of
their own. Each has one set of weights that reads and scores every kind of card (`items` in
`env.py`), and most practice games start with a few more cards (`varied`), so that the bot gets
to know all of them.
