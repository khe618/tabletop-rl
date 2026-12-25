# leadlight_core

Leadlight, a two-player game built on Patchwork's rules, in Rust, as the Python module
`leadlight_core` (PyO3, abi3 for Python >= 3.12). It is the only version of the rules: the site,
the trainer and the tests all use it. `src/state.rs` explains the rules and `src/glass.rs` has
the 33 panes.

It also has a tree search (`src/search.rs`) that runs the trained network itself
(`src/net.rs`), so the site's bot can look at hundreds of positions per move and a processor
without a graphics card can train on that search (`src/selfplay.rs`, `src/learn.rs`,
`tabletop_rl/games/leadlight/train.py`).

The panes' prices, hours, suns and shapes, and the hours of the bells and jewels, are those of an
open-source simulator of the game (danzel/PatchworkSim, read on 2026-12-25). A list of prices,
hours, suns and sizes on another site agrees on all panes but one: it gives the bar of five no
sun, where the simulator has one.

## Build and test

Needs the Rust stable toolchain. From the repository root:

```bash
maturin develop --release -m rust/leadlight_core/Cargo.toml
cargo test --release --no-default-features --manifest-path rust/leadlight_core/Cargo.toml     # the rules
python -m pytest -q tests/test_leadlight.py
```

The site installs the wheel in `rust/wheels`. After changing this crate, replace it with the one
that `.github/workflows/rust-wheel.yml` builds, or build it the same way:

```bash
maturin build --release --locked --zig --compatibility manylinux_2_28 -m rust/leadlight_core/Cargo.toml --out rust/wheels
```
