# azul_core

Azul (the base game, 2 to 4 players) in Rust, as the Python module `azul_core` (PyO3, abi3 for
Python >= 3.12). It is the only version of the rules: the site, the trainer and the tests all
use it. `src/state.rs` explains the rules.

It also has a tree search (`src/search.rs`; with more than two players everyone in it plays for
their own result) that runs the trained
network itself (`src/net.rs`), so the site's bot can look at hundreds of positions per move
and a processor without a graphics card can train on that search (`src/selfplay.rs`,
`tabletop_rl/games/azul/train.py`).

The search can't see past the end of a round, so it asks a network how good the position is
there. A bot may carry a small second network for just that (`Between` in `src/net.rs`), trained by
`tabletop_rl/games/azul/between.py`.

## Build and test

Needs the Rust stable toolchain. From the repository root:

```bash
maturin develop --release -m rust/azul_core/Cargo.toml
cargo test --release --no-default-features --manifest-path rust/azul_core/Cargo.toml     # the rules
python -m pytest -q tests/test_azul.py
```

The site installs the wheel in `rust/wheels`. After changing this crate, replace it with the one
that `.github/workflows/rust-wheel.yml` builds, or build it the same way:

```bash
maturin build --release --locked --zig --compatibility manylinux_2_28 -m rust/azul_core/Cargo.toml --out rust/wheels
```

## Speed

Measured 2026-12-25 on a 4-core cloud machine without a graphics card, 2 x 512 network: 17 µs
per position searched on one core, and about 75 games of self-play a second on all four with 64
or 16 positions per move.
