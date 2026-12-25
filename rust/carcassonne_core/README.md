# carcassonne_core

The rules of Carcassonne for 2 to 5 players, its scripted bots, the trained bot's network and self-play, in Rust with Python bindings (PyO3). There is no second copy of the rules: the site and the trainer both use this module.

Build it into the current environment:

    pip install "maturin>=1.5,<2"
    maturin develop --release -m rust/carcassonne_core/Cargo.toml

For training on one machine, `RUSTFLAGS="-C target-cpu=native"` in front makes the network faster. The site installs the wheel in `rust/wheels`, so rebuild that too when anything here changes:

    pip install "maturin[zig]>=1.5,<2"
    maturin build --release --locked --zig --compatibility manylinux_2_28 -m rust/carcassonne_core/Cargo.toml --out rust/wheels

| File | What is in it |
|---|---|
| `tiles.rs` | The 24 kinds of tile, how many there are of each, and what fits where |
| `state.rs` | The rules: laying, settling, scoring, the end |
| `obs.rs` | What the network sees of a position |
| `net.rs` | The network's forward pass |
| `players.rs` | Every way to play a turn, the scripted bots, and the network's choice |
| `search.rs` | Thinking ahead: following the best moves through possible futures |
| `selfplay.rs` | Many games at once, for training and for measuring strength |
| `view.rs`, `python.rs` | A position as JSON, and the Python module |
| `tests.rs` | Hand-made positions, and random games checked by a slow second scorer |

Run the tests with `cargo test --release --no-default-features`.
