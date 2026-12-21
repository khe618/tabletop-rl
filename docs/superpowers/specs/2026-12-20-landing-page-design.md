# Landing page, per-game hubs and agent docs: design

Date: 2026-12-20. Status: draft, awaiting the owner's approval.

## Why

Today `/` opens straight into the replay viewer: a mostly empty board with a log list on the side. A first-time visitor can't tell what the site is, there's nowhere for a second game to go, and nothing says that the site can be driven by someone's own agent. The owner wants a general landing page that explains the project, lets people jump into a game (play or watch), and makes it easy for people's agents to play, train against the site, or add a new game. It must not look templated or "vibe coded".

## Owner decisions (2026-12-20)

- **Agent scope:** documentation and agent-readable files only. No new backend features; the existing HTTP play API is documented as it is.
- **Repo:** the GitHub repo becomes public, so the landing page can link to the code and an "add a game" guide. (Flipping visibility is a separate, confirmed step; see Risks.)
- **Hero concept:** a real bot-vs-bot game playing itself out in miniature, annotated with the bot's move probabilities like a game record.
- **Routes:** per-game hub pages; the viewer keeps working at a new path; old links keep working.

## Pages and routes

| Path | What it is |
|---|---|
| `/` | Landing page (new). |
| `/games/{name}` | Game hub (new): what the game is, Play vs the bot, Create online room, Watch replays (recent logs list), Rules link, bot stats. |
| `/play` | Today's app (viewer, hot-seat play, rooms), moved from `/` unchanged. Its hash routes (`#log=`, `#play=`, `#room=`) stay exactly as they are. |
| `/rules/{name}` | Unchanged. |
| `/developers` | Developer page (new): play API quickstart, how a game plugs in, how to train. |
| `/llms.txt` | Plain-text map of the site and API for agents (new). |
| `/docs`, `/openapi.json` | FastAPI's built-in API docs, already served; titled properly and linked. |

**Old links:** a room link today is `/#room=…`, and replays are `/#log=…`. The hash never reaches the server, so the landing page's first script checks for `#log=`, `#play=` or `#room=` and does `location.replace('/play' + location.hash)` before rendering. Shared room links and bookmarked replays keep working.

## Landing page

### What it has to do, in order

1. Say what this is in one line: self-play reinforcement-learning bots for multiplayer tabletop games, which you can play against, watch, or train against.
2. Show it, not tell it: the live annotated game (hero).
3. Let people pick a game and act: one entry per game with Play and Watch.
4. Tell builders how in: the three agent paths (play via API, train your own, add a game), each with a short real snippet.
5. Footer: repo link, rules credit (7 Wonders belongs to its publisher; link to the official rules, don't host them), API docs.

### Design direction: "the annotated game record"

The organising idea is the printed game record, the way chess annotation books present a game: moves in a numbered column, with marginal notes, evaluations and alternatives beside each. Here the notes are the bot's real thinking. This is specific to the project (the bot *is* a probability distribution over moves) and avoids the generic SaaS hero.

- **Hero:** a replay from `samples/` plays itself, one pick per beat. On the left, the three cities grow as compact coloured card strips (the real card colours, a miniature of the table). On the right, the record: each turn as a numbered line ("Age I, turn 3"), the card each seat chose, and a small marginal bar showing the probability the bot gave its pick and the runner-up it considered ("Temple 0.91, Baths 0.06"). A surprising pick (low probability, or a big value swing) gets an annotation mark, like `!?` in a chess book. The value estimate traces a thin line per seat down the margin as the game goes, ending at the final scores. Pausing on hover; a "watch this game in full" link opens it in `/play`.
- **Type:** one expressive serif for headings and the record (old-style figures, true italics for annotations), paired with a plain sans for UI controls. Chosen at build time from screenshots; not a stock default.
- **Colour:** the paper of a printed record for the page, the game's own card colours as the only saturated colour, and a single ink for text and rules. Explicitly not the cream-plus-terracotta or dark-plus-acid-green defaults: the paper is cool and the accents come from the game.
- **Layout:** asymmetric, record-book proportions (a wide main column and a narrow margin column for notes), left-aligned. Game entries and the builder section use the same main-plus-margin grid instead of cards in a row.
- **Motion:** only the hero moves, and it respects `prefers-reduced-motion` (then it shows the final position with the full record).
- **Responsive:** on phones the margin notes fold under each line; the cities shrink to three rows.

The hero is game-agnostic in structure: it reads the same replay log and annotations format any game exports. A game plugin may supply a miniature renderer for its cities; 7 Wonders is the only one now.

### Game entries

One entry per registered game (`/api/games`), drawn from data rather than hard-coded: name, player count, a one-line description, the bundled bot's rating against the scripted bots (from the eval results shipped with the model), and actions: Play vs bot, Online room, Watch replays, Rules. The toy test game is hidden from the public list.

### Builder section ("bring your agent")

Three short paths, each with one real, copyable snippet and a link to `/developers`:

1. **Play through the API:** `POST /api/play/new`, read `/view`, `POST /act`, in a 10-line Python loop.
2. **Train your own bot:** clone the repo, the `train` command, then evaluate against the bundled bot.
3. **Add a game:** implement the `GameEnv` protocol (reset, to_act, observe, legal_mask, step, done, rewards) and a UI plugin; link to the guide in the repo.

## Developer page and agent files

- **`/developers`:** quickstart for the play API (endpoints, the action format, a full Python example that plays a game against the bot), the `GameEnv` interface with the toy game as the worked example, how to train and evaluate, the API's limits (rooms in memory, per-IP limits, free-tier server sleeps after 15 minutes idle).
- **`/llms.txt`:** a short markdown map following the llms.txt convention: what the site is, links to `/developers`, `/openapi.json`, the repo, and the add-a-game guide.
- **`docs/adding-a-game.md`** in the repo: the guide that "add a game" links to.
- **OpenAPI:** give the app a real title and short endpoint descriptions so `/docs` reads well; hide internal routes.

## Game hub pages

`/games/seven_wonders` replaces the empty-board first impression for a single game: a short intro, the Play / Online room / Watch / Rules actions, the recent public logs list (the same data as today's sidebar), and the bot's stats. It reuses the landing page's type and grid so it feels like the same publication.

## SEO

The landing page and hubs get real titles, descriptions and canonical links. The sitemap and robots rules include `/`, `/games/…`, `/rules/…`, `/developers`. `/play` keeps its current indexing behaviour.

## Testing

- Server tests: every new route returns 200 with the right content type; `/llms.txt` is plain text; unknown games 404; the toy game is hidden from the public list.
- Old-link redirect: tested in Chrome with a real `/#room=` and `/#log=` link.
- Chrome pass of the landing page, a hub and `/developers` at desktop and phone widths, including reduced motion.
- The play-API example in the docs is run for real against a local server as part of the tests, so the documented snippet can't rot.

## Out of scope

- New agent-facing backend features (bot-vs-bot over the network, uploading a bot, submitting a game through the site).
- Accounts, leaderboards of user bots.
- A second game.
- Reskinning 7 Wonders.

## Risks and open points

- **Making the repo public** publishes the engine and the card data code, which widens the IP exposure the owner already accepted for the site. Before flipping visibility: scan the full git history for secrets, add a licence (the owner picks one), and get an explicit yes for the visibility change itself.
- **The hero depends on annotated logs.** Only logs played by the RL agent carry probabilities; the bundled sample does. If more games are added, each needs an annotated sample for its hero.
- **Free-tier cold starts:** the first visit after 15 idle minutes takes several seconds. The landing page is static HTML, so it renders before the server-backed parts load.
