# tabletop-rl

Self-play reinforcement learning for multiplayer tabletop games. 7 Wonders (2nd edition, 3 players) is the first game.

- `tabletop_rl/rl`: game-agnostic PPO self-play trainer, evaluation and a TrueSkill ladder. It works with any game that implements the `GameEnv` interface, or the batched `VecGameEnv` one.
- `tabletop_rl/ui`: game-agnostic replay viewer and hot-seat play mode, served by FastAPI. Game-specific rendering comes from plugins.
- `tabletop_rl/games/seven_wonders`: the 7 Wonders rules engine, scripted bots and UI plugin.
- `rust/wonders_core`: the Rust version of the 7 Wonders engine (built with PyO3 and maturin), used for training.
- `tabletop_rl/games/toy`: a tiny test game that proves the pipeline is game-agnostic.

## Common commands (from the repo root, with `.venv`)

| What | Command |
|---|---|
| Tests | `.venv/Scripts/python -m pytest -q` |
| Train / resume | `python -m tabletop_rl.rl.train --game seven_wonders --run-dir runs/v1 --resume --minutes 60 --workers 8 --envs-per-worker 64 --games-per-iter 1024` |
| Evaluate | `python -m tabletop_rl.rl.evaluate --agent runs/v1/latest.npz --games 1200` |
| Ladder | `python -m tabletop_rl.rl.evaluate --agent runs/v1/latest.npz --ladder runs/v1` |
| Training curves | `python -m tabletop_rl.rl.curves runs/v1` writes `runs/v1/curves.html` |
| Viewer + play | `python -m tabletop_rl.ui --port 8077`, then open http://127.0.0.1:8077/ |

The Rust engine is built with `maturin develop --release -m rust/wonders_core/Cargo.toml`; see `rust/wonders_core/README.md`.

## Hosted play site

`render.yaml` deploys the play site to Render's free tier (https://tabletop-rl.onrender.com). It runs only numpy, FastAPI and uvicorn, plus the bundled agent in `models/v1/latest.npz`. The site is public and indexable, as the owner decided on 2026-12-20. Card and wonder names and the rules belong to the 7 Wonders publisher, so if they object, the fallback is to reskin the game with original names.
