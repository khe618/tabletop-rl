# patchwork_core

Patchwork, Uwe Rosenberg's two-player game, in Rust, as the Python module `patchwork_core`
(PyO3, abi3 for Python >= 3.12). It is the only version of the rules: the site, the trainer and
the tests all use it. `src/state.rs` explains the rules and `src/patches.rs` has the 33 patches.

It also has a tree search (`src/search.rs`) that runs the trained network itself
(`src/net.rs`), so the site's bot can look at thousands of positions per move and a processor
without a graphics card can train on that search (`src/selfplay.rs`, `src/learn.rs`,
`tabletop_rl/games/patchwork/train.py`).

The patches (prices, times, buttons and shapes) and the marked spaces of the time board were
compared on 2026-12-25 with two open-source versions of the game, danzel/PatchworkSim and
CACppuccino/PatchworkGame, which has pictures of the printed patches. All three agree on
everything: income at 5, 11, 17, 23, 29, 35, 41, 47 and 53, and leather patches at 20, 26, 32,
44 and 50.

## Build and test

Needs the Rust stable toolchain. From the repository root:

```bash
maturin develop --release -m rust/patchwork_core/Cargo.toml
cargo test --release --no-default-features --manifest-path rust/patchwork_core/Cargo.toml     # the rules
python -m pytest -q tests/test_patchwork.py
```

After changing the rules, the network's input or the search, also build the bot's engine for the
player's browser (`src/page.rs`, `rust/browser`); a test compares it with this crate:

```bash
rustup target add wasm32-unknown-unknown
rust/browser/build.sh patchwork
```

The site installs the wheel in `rust/wheels`. After changing this crate, replace it with the one
that `.github/workflows/rust-wheel.yml` builds, or build it the same way:

```bash
maturin build --release --locked --zig --compatibility manylinux_2_28 -m rust/patchwork_core/Cargo.toml --out rust/wheels
```
