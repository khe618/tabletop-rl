# wingspan_core

Wingspan for two to five players (base game, current edition) as a rules engine in Rust, with
a small Python module (PyO3, abi3 for Python >= 3.12). It is the only engine:
there is no Python version of the rules.

- Card data is compiled in from `tabletop_rl/games/wingspan/data/*.json`, so
  **rebuild after editing it**. The README there says what each effect means; an
  effect or field the engine doesn't know is an error.
- `docs/wingspan-rulings.md` numbers the cases the cards leave open. Code and tests
  name them by number.

## How it works

A game is its seed, the `strong_birds` option and the answers given. The engine
asks one small question at a time and never one with a single legal answer.

| File | |
|---|---|
| `answer.rs` | The fixed list of answers, the same for every question, with its layout at the top: 249 for two players and one more for each further player. `Mask` is a set of them. |
| `state.rs` | `State`, about 1 kB of plain numbers, so a copy is cheap; who may see which cards. |
| `turn.rs` | Setup, turns, rounds, the four actions, paying; `current`, `pending`, `legal`, `apply`. |
| `power.rs` | The 26 effects, and when they are asked about. |
| `score.rs` | Goals, bonus cards, final score, training rewards. |
| `obs.rs` | What a seat sees, as numbers for a network: 2,476 that mean the same at every table, and with more than two players the further opponents after them. |
| `redeal.rs` | Copies in which everything a seat can't see is dealt again, for thinking ahead. |
| `bots.rs` | The scripted bots: random, greedy, eggs. `facts.rs` has rough values of the powers for them and the observation. |
| `vecenv.rs` | `VecEnv`: many games at once, with the methods of `wonders_core`'s. |
| `json.rs` | The state as JSON with card names, and positions to set up from it. |
| `python.rs` | The Python module. |

Work waits on a small stack in the state: a turn puts its parts there, a power
puts its questions on top, and `advance` runs down to the next real question.

In setup every seat has a question at the same time. `pending(seat)`,
`legal_for(seat)` and `apply_for(seat, answer)` take them in any order, and
`current()` takes seat 0 first. Nothing one seat is asked depends on the other's
choices, but `State` holds them all: see the table in `state.rs` before showing any of
it to a player.

## Python

```python
import json, wingspan_core as wc
g = wc.Game(seed=1, strong_birds=False)
while not g.done:
    g.current()          # {"seat", "kind", "bird", "place", "owner", "n"}
    g.apply(g.legal()[0])  # answers by name: "gain_food", "food:fish", "bird:mallard"...
g.scores(), g.winners(), json.loads(g.state())
wc.Game.from_state(json.dumps({"players": [{"hand": ["mallard"], "food": {"seed": 1}}]}))
```

Training uses `VecEnv` through `tabletop_rl/games/wingspan/vec_env.py`; `env.py` beside
it describes the observation, reward and options. `scripts/bench_wingspan.py`
measures speed, and with `--bots 2000` how the scripted bots do.

## Build and test

```bash
cd rust/wingspan_core
cargo test --release --no-default-features   # needs no Python
WINGSPAN_GAMES=50000 cargo test --release --no-default-features random_games
```

The random games check after every answer that each card is in one place, eggs,
food and dice are in range and turns are right, and that every bird and every
power gets used. `hidden_tests.rs` changes everything a seat can't see, for every kind
of question, and checks that its observation stays the same. The hand-worked positions are in `tests/test_wingspan_engine.py`,
which skips if the module isn't built (in CI a skip fails the run). To build it:

```bash
.venv/Scripts/maturin develop --release -m rust/wingspan_core/Cargo.toml
```

or, without installing anything, `cargo build --release` and copy
`target/release/wingspan_core.dll` to a folder on `PYTHONPATH` as `wingspan_core.pyd`.

## The site

The site installs the wheel in `rust/wheels`. After changing this crate or the card data, replace it with the one that
`.github/workflows/rust-wheel.yml` builds, or build it the same way:

```bash
maturin build --release --locked --zig --compatibility manylinux_2_28 -m rust/wingspan_core/Cargo.toml --out rust/wheels
```
