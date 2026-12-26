# terraforming_mars_core

The base game of Terraforming Mars for one to five players, with the published cards, corporations and
Tharsis map, in Rust, as the Python module `terraforming_mars_core` (PyO3, abi3 for Python >= 3.12). It is the only version of the rules: the
site, the trainer and the tests all use it. `src/state.rs` explains the rules. `src/cards.rs` has
the cards as data, and writes the words the site shows from that data (they are ours, not the published ones).

## Build and test

Needs the Rust stable toolchain. From the repository root:

```bash
maturin develop --release -m rust/terraforming_mars_core/Cargo.toml
cargo test --release --no-default-features --manifest-path rust/terraforming_mars_core/Cargo.toml     # the rules
python -m pytest -q tests/test_terraforming_mars.py
```

A change to the cards or to what a seat sees (`src/obs.rs`) makes the trained bot
(`models/terraforming-mars-v1`) out of date, and one to the rules or the order of random draws also the
saved games.

The site installs the wheel in `rust/wheels`. After changing this crate, replace it with the one
that `.github/workflows/rust-wheel.yml` builds, or build it the same way:

```bash
maturin build --release --locked --zig --compatibility manylinux_2_28 -m rust/terraforming_mars_core/Cargo.toml --out rust/wheels
```

## Training and balance

```bash
python -m tabletop_rl.rl.train --game terraforming_mars --run-dir runs/terraforming_mars --minutes 60 --config tabletop_rl/games/terraforming_mars/training.json
python -m tabletop_rl.games.terraforming_mars.balance runs/terraforming_mars/latest.npz
```

`training.json` has the settings of the site's bot: one set of weights that reads and scores
every card, and one for every cell of the map (`ITEMS` in `env.py`). Small minibatches (1,024) learn twice as fast on a CPU as 4,096.
`balance.py` says how much each card adds to a player's chance to win.
