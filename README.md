# tabletop-rl

Self-play reinforcement learning for multiplayer tabletop games. 7 Wonders (2nd edition, 3 to 7 players) is the first game.

- `tabletop_rl/rl`: game-agnostic PPO self-play trainer, evaluation and a TrueSkill ladder. It works with any game that implements the `GameEnv` interface, or the batched `VecGameEnv` one.
- `tabletop_rl/ui`: game-agnostic replay viewer, play mode against bots and online rooms, served by FastAPI. Game-specific rendering comes from plugins.
- `tabletop_rl/games/seven_wonders`: the 7 Wonders rules engine, scripted bots and UI plugin.
- `rust/wonders_core`: the Rust version of the 7 Wonders engine (built with PyO3 and maturin), used for training and for the bots' thinking ahead.
- `tabletop_rl/games/ticket_to_ride`: Ticket to Ride (base game, USA map), with its rules, environment, scripted bots and UI plugin in Python.
- `rust/ttr_core`: the Ticket to Ride rules in Rust, for the same two uses.
- `tabletop_rl/games/splendor`: Splendor (base game), for 2 to 4 players: its rules, environment, scripted bots and UI plugin in Python.
- `rust/splendor_core`: the same Splendor rules in Rust, for training and for the bots' thinking ahead.
- `tabletop_rl/games/carcassonne`: Carcassonne, the base game with its original rules and our own artwork, for two to five players: its environment, bot, trainer and UI plugin. The rules are only in Rust, in `rust/carcassonne_core`.
- `tabletop_rl/games/patchwork`: Patchwork, for two players: its environment, bot, trainer (on tree search) and UI plugin. The rules are only in Rust, in `rust/patchwork_core`.
- `tabletop_rl/games/azul`: Azul (base game) for 2 to 4 players; its environment, UI plugin and a trainer that learns from tree search (`train.py`).
- `tabletop_rl/games/catan`: Catan, the base game, for three or four players, with our own artwork: its environment, bot and UI plugin. The rules are only in Rust, in `rust/catan_core`.
- `rust/azul_core`: the Azul rules for 2 to 4 players, scripted bots and tree search in Rust. There is no Python version.
- `tabletop_rl/games/dominion`: Dominion (the base game, second edition) for two to four players, with our own artwork: its environment, bot and UI plugin. The rules are only in Rust, in `rust/dominion_core`.
- `tabletop_rl/games/wingspan`: Wingspan (base game) for two to five: its environment, UI plugin and our own bird paintings. The rules are only in Rust, in `rust/wingspan_core`.
- `tabletop_rl/games/terraforming_mars`: Terraforming Mars, an engine-building card game for two to five players with the published cards, corporations and Tharsis map and our own art: its environment, bot and UI plugin. The rules are only in Rust, in `rust/terraforming_mars_core`.
- `tabletop_rl/games/toy`: a tiny test game that proves the pipeline is game-agnostic.

## Common commands (from the repo root, with `.venv`)

| What | Command |
|---|---|
| Tests | `.venv/Scripts/python -m pytest -q` (every pull request runs them all: `.github/workflows/tests.yml`) |
| Train / resume | `python -m tabletop_rl.rl.train --game seven_wonders --run-dir runs/v1 --resume --minutes 60 --workers 8 --envs-per-worker 64 --games-per-iter 1024` |
| Train Ticket to Ride | `python -m tabletop_rl.games.ticket_to_ride.clone --out runs/ttr_clone.pt`, then `python -m tabletop_rl.rl.train --game ticket_to_ride --run-dir runs/ttr3 --minutes 112 --workers 4 --envs-per-worker 64 --games-per-iter 1024 --set init_from='"runs/ttr_clone.pt"' --set epochs=3 --set minibatch=8192 --set ent_coef=0.006 --set ent_coef_final=0.002 --set ent_anneal_iters=300 --set eval_every=10` (add `--resume` to go on; ttr3 ran six such stretches, with `--set lr=0.0002` from the third and `0.0001` from the fifth) |
| Train Ticket to Ride for 2, 4 or 5 players from the 3-player bot | `python -m tabletop_rl.games.ticket_to_ride.convert models/ttr3/latest.npz 4 runs/ttr4.pt`, then `python -m tabletop_rl.rl.train --game ticket_to_ride --run-dir runs/ttr3-4p --minutes 25 --workers 4 --envs-per-worker 64 --games-per-iter 2048 --set env_kwargs='{"n_players": 4}' --set init_from='"runs/ttr4.pt"' --set epochs=1 --set lr=0.0002 --set ent_coef=0.003 --set max_opp_seats=3` |
| Head start from a scripted bot | `python -m tabletop_rl.rl.clone --game splendor --bot planner --out runs/splendor_clone.pt`, then train with `--set init_from='"runs/splendor_clone.pt"'` |
| Train Carcassonne's bot, which has its own trainer | `python -m tabletop_rl.games.carcassonne.train --run-dir runs/carcassonne --minutes 60 [--resume]`; for 4 players, add `--set players=4 --start models/carcassonne-v1/latest.npz` |
| Train Patchwork's bot, which has its own trainer | `python -m tabletop_rl.games.patchwork.train --run-dir runs/patchwork --minutes 60` (run it again to go on) |
| Train Azul on its look-ahead | `python -m tabletop_rl.games.azul.train --run-dir runs/azul --minutes 60` (run it again to go on) |
| Start another table size of 7 Wonders from a trained bot | `python -m tabletop_rl.games.seven_wonders.convert models/v2/latest.npz 4 runs/w4/start.pt`, then `rl.train` with `--set 'env_kwargs={"n_players":4}'` and `--set 'init_from="runs/w4/start.pt"'` (and the same `hidden` and `blocks`) |
| Evaluate | `python -m tabletop_rl.rl.evaluate --agent runs/v1/latest.npz --games 1200` |
| Ladder | `python -m tabletop_rl.rl.evaluate --agent runs/v1/latest.npz --ladder runs/v1` |
| Training curves | `python -m tabletop_rl.rl.curves runs/v1` writes `runs/v1/curves.html` |
| Site, viewer + play | `python -m tabletop_rl.ui --port 8077`, then open http://127.0.0.1:8077/ (games are played at `/play`, replays open from `/watch`) |

The Rust engine is built with `maturin develop --release -m rust/wonders_core/Cargo.toml`; see `rust/wonders_core/README.md`. For Splendor it is `-m rust/splendor_core/Cargo.toml`, for Ticket to Ride `-m rust/ttr_core/Cargo.toml`. Carcassonne, Patchwork, Azul, Catan, Dominion, Wingspan and Terraforming Mars need their own, `rust/carcassonne_core`, `rust/patchwork_core`, `rust/azul_core`, `rust/catan_core`, `rust/dominion_core`, `rust/wingspan_core` and `rust/terraforming_mars_core`, to be there at all.

## Playing from code, adding a game

- `examples/play_vs_bot.py` plays a full game against the bot over the HTTP API; the developers page (`/developers`) and `/llms.txt` describe the API.
- `docs/adding-a-game.md` explains how a new game plugs into the trainer and the site.

## Hosted play site

The site is moving to https://tabletoprl.com, on another server: see `docs/deploy.md`.

`render.yaml` deploys the play site to Render's free tier (https://tabletop-rl.onrender.com). It runs only numpy, FastAPI and uvicorn, plus the bundled agents in `models/` and the Rust engines from `rust/wheels` (built and tested by `.github/workflows/rust-wheel.yml`), which lets the bots think ahead. `LOOKAHEAD_SAMPLES` (default 8, 0 turns it off) and `LOOKAHEAD_SECONDS` (default 1.5 per move, after which the bot plays its plain choice) set how much. When someone plays alone against bots, the bots think in that person's browser instead where it can (`docs/adding-a-game.md`), so `LOOKAHEAD_SECONDS` is only for online rooms, for browsers that can't, and until the page has loaded what it needs. `GET /api/thinking` shows how long it takes. What each move cost and everyone's chance to win is worked out in the browser of the person who played, once the game is over, or of whoever opens it first (`tabletop_rl/ui/browser.py`; they load Python and the engine for it, some 10 MB, once). For browsers that can't, the server does it in the background (`tabletop_rl/ui/analysis.py`), while the game is played or when someone opens it, giving way to the bots' own thinking; that takes minutes on the free tier, and `LIVE_ANALYSIS=0` leaves every game until it is opened. Finished games are kept in Postgres (Neon) when `DATABASE_URL` is set, and only on the server's disk, which Render wipes on every deploy, when it isn't. Unfinished games and open rooms are kept there too, in `live_games`, one row of up to about 20 KB each and at most 1,000 of them, so that they survive a deploy or the free server going to sleep; a row goes when its game ends, or a week (rooms: a day, lobbies: half an hour) after the last change. A deploy that changes a game's rules or action numbering ends the games of it that can't be played again to the same point. `GET /api/storage` says which and whether it works. Games being played are listed on the Games page for anyone to watch, without hidden cards (`tabletop_rl/ui/live.py`). The newest finished games are listed on the Watch page with their players' names; to take one off, set its `shared` to false in the `saved_games` table and restart the server. With `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` and `SITE_URL` set as well, people can sign in with Google to keep their games together and see how they are doing on a profile page, which is public at `/players/<id>` (`tabletop_rl/ui/accounts.py`, `profile.py`); the OAuth client's redirect address is `<SITE_URL>/auth/google/callback`. The site is public and indexable, as the owner decided on 2026-12-20. Card and wonder names and the rules belong to the 7 Wonders publisher, so if they object, the fallback is to reskin the game with original names.

## Licence

MIT (see `LICENSE`). 7 Wonders is a game by Antoine Bauza, published by Repos Production; this is an unofficial fan project, and card names and rules belong to their owners.
