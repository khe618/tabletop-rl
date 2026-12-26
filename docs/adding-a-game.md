# Adding a game

A game joins tabletop-rl in two layers, and you can stop after the first:

1. **An environment** (`GameEnv`). The trainer, evaluation and ladder need nothing else, so the game can be trained on at this point.
2. **A UI plugin** (`GamePlugin`, optional). This adds the replay viewer, play mode against the bots, online rooms and a page on the site.

The repo's toy game, `tabletop_rl/games/toy/`, is a complete first layer in under 200 lines. It's a three-player sealed-bid card game, and it exists to prove the trainer has no 7 Wonders code in it. Read it alongside this guide.

## 1. The environment

Make a package `tabletop_rl/games/<name>/` whose `__init__.py` exposes `ENV_FACTORY`: a callable that returns a fresh environment. `make_env("<name>")` finds it by the package name.

```python
# tabletop_rl/games/my_game/__init__.py
from .env import MyGame
ENV_FACTORY = MyGame
```

The environment implements the `GameEnv` protocol in `tabletop_rl/rl/env.py` (its docstring is the reference):

| Member | What it does |
|---|---|
| `spec: EnvSpec` | `EnvSpec(name, obs_dim, action_dim, n_players)`: the fixed sizes the network is built for. |
| `reset(seed)` | Start a new game. The seed must fully determine it, so games can be replayed. |
| `to_act()` | The seats that must decide now; empty when the game is over. Several seats deciding at once (simultaneous moves) is normal. |
| `observe(p)` | A `float32` vector of length `obs_dim` with only what seat `p` may know. |
| `legal_mask(p)` | A `bool` vector of length `action_dim`, all False when `p` isn't deciding. |
| `step({p: action})` | Apply one action for every seat in `to_act()`. |
| `player_counts` | Optional: every number of players the game is for, such as `(2, 3, 4)`. See [Several player counts](#3-several-player-counts). |
| `done` | Whether the game is over. |
| `rewards()` | Per-seat reward at the end. `placement_rewards` and `margin_rewards` in `env.py` give the +1 / 0 / −1 placing plus a small margin term that 7 Wonders uses. |
| `scripted_names`, `scripted(name)` | Built-in opponents: `scripted(name)` returns `policy(env, p, rng) -> action`. Training mixes them in, and evaluation measures against them. |
| `export_log(annotations=None, players=None)` | A JSON-able record of the game. With a UI plugin, the viewer opens it. |

Things that matter more than they look:

- **The action space is fixed.** Every possible action has an index below `action_dim`, and the legal mask picks the ones allowed now. Moves with parameters (a card *and* how to pay for it) are either separate indices or a follow-up decision. 7 Wonders does the second for paying neighbours.
- **Observations must not leak.** The trainer trusts `observe(p)`. If it contains another seat's hidden cards, the bot learns to cheat and falls apart against people.
- **Speed is training time.** The trainer runs thousands of games a second when the environment is fast. Profile `step` and `observe` before a long run. 7 Wonders and Splendor have Rust ports for this reason (`rust/splendor_core` is the small example), but a pure-Python environment trains fine for smaller games.

The trainer that comes with the repo is self-play PPO. It's a good start for games with hidden cards or more than two players, but not a rule: a game that suits another method or network can bring its own, as long as its bot can play through the same environment. Carcassonne does that: its bot values positions instead of choosing from a list of moves. So does Patchwork: with two players and no secrets, it learns from a tree search (`tabletop_rl/games/patchwork/train.py`), and its network has a head of its own for judging placements. Azul learns the same way (`tabletop_rl/games/azul/train.py`) but keeps the ordinary network, so it needs nothing more. A game with a player of its own names an `AGENT_FACTORY` (`"module:attr"`) in its package, a function `(arrays of the .npz, name)` that returns a player with `act` and `act_annotated` like `PolicyAgent`'s. If the player also has `ahead(samples, seconds)`, live games use what that returns: itself, thinking ahead.

When someone plays alone against bots, the bots think in that person's browser: a computer or phone is several times faster than the free server, and doesn't have to be shared. For a bot that thinks ahead this needs only the game's Rust module, named as `ENGINE` in the package and built with `rust/browser/python/build.sh <crate>`. The page then runs the same Python code as the server (`ui/browser.py`, `ui/in_page.py`), some 10 MB the first time. It is given the seed and the moves, so a person who goes looking can see every card, in a game that is only theirs. Online rooms, with other people in them, always think on the server.

A bot that is all Rust can do with much less, as Patchwork's does. That takes three things.

- In the game's Rust crate, a `Brain` (`rust/browser`): how to read the network, and the move at a position. `rust/browser/build.sh <game>` makes `ui/static/games/<game>.wasm` of it, which is committed; test that it plays like the engine in the wheel (`tests/test_patchwork.py`).
- On the player, `brain` (the module, and how many positions to look at), `network()` and `position(env, p)`, the last two as bytes (`rl/browser.py` writes a network).
- Nothing hidden in the position, because the person's page receives it. Don't do this for a game with secret hands or decks unless what is sent leaves them out and the bot searches without knowing them.

Everything else is shared (`ui/play.py`, `ui/static/thinker.js`, `python.js`). The server checks every move, and thinks itself for browsers that can't, for devices that are too slow, and in online rooms.

Then train and evaluate:

```bash
python -m tabletop_rl.rl.train --game my_game --run-dir runs/my_game --minutes 30
python -m tabletop_rl.rl.evaluate --agent runs/my_game/latest.npz
```

Add tests next to the others in `tests/`: `test_rl.py` shows how the toy game is checked end to end. A game with a trainer of its own also needs checks in `test_known_answers.py`: give the trainer made-up positions whose right answer you know and see that it learns exactly that, and ask the engine about positions one move from the end.

## 2. The UI plugin

Game reviews need no work of their own. (What a move cost takes an `ANALYSIS_FACTORY`, see `tabletop_rl/ui/analysis.py`. Name the game's Rust module as `ENGINE` in the package and run `rust/browser/python/build.sh <crate>`, and the browser of whoever opens a review works that out instead of the server, with the same Python code. It shares the steps among several workers, so an analyst must leave out every step that `known` has.) Once a game has play mode, `annotations(log)` and a trained agent, every person's finished game can be gone over with the bot (`tabletop_rl/ui/review.py`). A renderer that accepts `{seat}` opens the review from that player's place.

Nor do players' profiles (`/me`, `tabletop_rl/ui/profile.py`): places come from `final(log)["placing"]`, and points by category from the rows above its `total` row, if they add up to it.

To show the game in the viewer, export `PLUGIN` from the game package: an object implementing `GamePlugin` in `tabletop_rl/ui/plugins.py`. The module docstring there defines each contract precisely. In short:

- **Replays:** `matches(raw)`, `load_log(path)`, `meta(log)`, `views(log)` (one JSON view per decision), `final(log)` (the score table), `annotations(log)` (the bot's odds per move) and `context(log)` (static data for the renderer).
- **Renderer:** `renderer`, the path under `tabletop_rl/ui/static/` of an ES module exporting `render(container, view, context)`. It may also give a `stylesheet`.
- **Styles stay inside the game.** Pages load a game's stylesheet beside their own, so every selector in it starts with `:where(.game-<name>)`, where `<name>` is the plugin's `name` (`:where(.game-seven_wonders) .card`). The renderer puts that class on the element it adds to the container, not on the container itself, which the page may hand to another game. Anything it attaches elsewhere (a tooltip on `document.body`) needs the class too, and so does the `<body>` of a rules page that uses the stylesheet. Names that can't be scoped (`@keyframes`, element ids) get a short prefix, `sw-` for 7 Wonders. `:where()` adds no specificity, so scoping doesn't change which rule wins. `tests/test_ui.py` checks every plugin's stylesheet.
- **Play mode** (optional): `play_snapshot`, `play_context`, `play_view` and `play_events`, plus `renderPlay(container, view, context, {seat, onAct, locked})` in the renderer. A seat's view must contain only what that seat may know. With `play_past_view` too, the renderer gets the views in between and can show the bots' turns move by move.
- **Animations and sound** (optional): `ui/static/games/film.js` shows those views one at a time, `motion.js` moves things from place to place (names in `data-at`), and `sound.js` plays the recordings in `sounds/`. A renderer that exports `SOUNDS`, the names it uses, gets the page's sound button. `makeTable` in `film.js` puts `render`, `renderPlay` and `whenIdle` together from a function that draws the table and one that animates a step. The view says what the step did in `happened`, a list of events from the plugin; what the viewer may not know is `None` there. The pieces in flight sit in a layer outside the table's root, so their CSS has to apply inside `.fly-layer` as well. Splendor is a short example (`splendor.js`, `splendor_motion.js`).
  A game of many small questions can send several answers at once (`onAct(first, then)`), and can let a player take a move back: give the environment `undo_point`, `can_undo` and `undo` (see `ui/play.py`). Wingspan does both.
- **Rules page** (optional): `rules_page`, a standalone HTML file under `ui/static/`, served at `/rules/<name>`.
- **Listing on the site** (optional): an `about` dict with at least a `tagline`. The game then appears on the home page and in `/games`, and gets a page at `/games/<name>`. See the 7 Wonders plugin for the other fields (`players`, `length`, `sample`, `bot`, `credit`, `official_rules`, `image`: a board picture for `/games`, `tile`: a 640×480 close-up of the board for picking the game on `/play`, which falls back to `image`, `training` and `strategy`: JSON files for the training curve and the strategy figure, which `scripts/site_stats.py` writes for 7 Wonders). `sample` is the replay the home page plays and the first blog post takes its example decision from. The home page joins that game about a third of the way in, at the first decision the bot in front finds open; `join` names another view to start from, so choose it again with a new `sample`. The game marked `featured` comes first. The home page's first screen shows only the games in `static/games/home_games.json`. Further down it has a slideshow with one finding for each of those games, and every game's own page shows its finding: `static/games/<name>_insight.json`, which `scripts/game_insights.py` writes from the bot's games against itself, is picked up without a field in `about`. `article` (`href`, `title`) links a blog post about the game from its page. `review` is a finished game with a review, for the home page's example (`scripts/make_review_sample.py` makes one). Every log in `samples/<name>/` is listed on `/watch`, titled by its optional `note` key. Links can start a game at once with `/play#new=<name>` or open the online-room form with `/play#friends=<name>`. To show the bot's odds on your game's own pieces there, support the renderer's demo mode (see `tabletop_rl/ui/plugins.py`).

## 3. Several player counts

A game that can be played by, say, two to four people offers all of them. Support every count in its real rules, each with its own setup.

1. **The environment** gets `player_counts = (2, 3, 4)` as a class attribute and takes `n_players=k` (without it: the game's usual count, which the site preselects). `spec` must be the one for `k`, so `obs_dim` and `action_dim` may differ between counts. `export_log` says how many played (`n_players`, or a list of players that `load_log` can count).
2. **The plugin** needs no declaration. Its hooks get the environment or log and must take the number of players from there, and the renderer from the view. Leave the count out of texts such as `about["length"]`; `about["players"]` is worded from `player_counts`.
3. **The bots.** A bot sits only at tables of a size it was trained for, and the site picks the right one. Train one per count with `--set env_kwargs='{"n_players": 4}'` (the shared trainer), or put `"env_kwargs": {"n_players": 4}` in the checkpoint's meta; one without it is for the usual count. Put each in its own folder in `models/`, such as `models/azul-4p-v1/latest.npz`. A bot that knows several counts lists them as `"players": [2, 3, 4]` in its meta instead. Counts without a trained bot offer the scripted ones, and have no reviews.
4. **Thinking ahead and move analysis** (`LOOKAHEAD_FACTORY`, `ANALYSIS_FACTORY`) get the bot for the right count and must handle games of that size.

The site does the rest: the choice in the lobby (`/play`), which a room's host can still change before the start, the right bots, saved games, replays and profiles. Over the API, the number of seats in `POST /api/play/new` sets the count, a room takes `{"options": {"n_players": 4}}`, `GET /api/play/games` lists `player_counts` and `GET /api/play/bots?game=azul&players=4` the bots for one.

The web app itself never imports a game. Everything game-specific goes through the plugin, and `tests/test_ui.py` checks that.
