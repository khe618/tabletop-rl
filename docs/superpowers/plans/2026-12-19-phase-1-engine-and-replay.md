# Phase 1–2 plan: rules engine, baseline bots, replay viewer

Spec: `docs/superpowers/specs/2026-12-19-seven-wonders-rl-design.md` (approved 2026-12-19).
Scope of this plan: spec §10 phases 1 (engine) and 2 (replay viewer). Training (phase 3) gets its own plan once the engine's speed is measured.

Environment: Windows, Git Bash. Venv at `.venv/` (run `.venv/Scripts/python -m pytest`). Python 3.12. The package is `wonders/`, installed editable with `[dev,ui]`.

`references/` is gitignored and holds the official 2nd-edition material from Repos Production:
- `chart-age{1,2,3}-{top,bottom}.png`, `chart-chains-*.png`, `sev-en02-cha-p2.png`: card list with effects, player-count tags and chains. **Authoritative** for those three things.
- `sev-en02-eff-p*.png`: description of effects. **Authoritative** for effect semantics.
- `sev-en02-rul-p*.png` / `*.txt`: the rulebook.
- `community-cards-unverified.yaml`: an unlicensed community transcription with costs and wonder stages. It contains known errors. Use it **only as a cross-check**, never copy it blindly.

---

## Task 1 — Card & wonder data (`wonders/engine/data/`)

Produce `cards.json` and `wonders.json`, plus a loader `wonders/engine/cards.py` with frozen dataclasses and schema validation.

**Card schema** (one entry per *physical copy group*):
`{id, name, age, color, min_players: [3,4,...] (one per copy), cost: {coin?, wood?, stone?, clay?, ore?, glass?, loom?, papyrus?}, chain_in: [symbol...], chain_out: [symbol...], effects: [...]}`

**Effect vocabulary** (closed set; the engine implements exactly these):
- `produce` `{resources:[...], tradable: bool}`. A list of length > 1 means "one of".
- `vp` `{n}`
- `coins` `{n}`, gained immediately
- `shields` `{n}`
- `science` `{symbol: compass|gear|tablet}`; `science_choice` (any one, at end of game)
- `trade_discount` `{kinds: common|rare, directions: [left,right]}`
- `coins_per` / `vp_per` `{color|wonder_stages, scope: self|neighbors|self_and_neighbors, n}`
- `decorators` (7 VP if the wonder is complete)
- Wonder-only effects: `play_seventh_card`, `build_from_discard`, `free_first_of_each_color`, `free_first_of_age`, `free_last_of_age`

**Rules for filling the data:**
- Names, colours, effects, player tags and chains come from the official chart. Read the PNGs.
- Costs: use the official 1st-edition costs for cards that also existed in the 1st edition, then compare against the community YAML. For 2nd-edition-only cards (Well, Ludus, Castrum, Decorators Guild, etc.), use the YAML.
- Every card and wonder stage gets `"verified": false` and a `"source"` note. Every disagreement between sources is listed.
- Wonders: 7 wonders × {day, night}, with starting resource and stages (`cost`, `effects`). Source: the community YAML cross-checked with knowledge. Flag every stage as unverified.
- Also generate `docs/verification/card-checklist.md`: a human-readable table, one row per card or stage, with what to check, and the disagreements first. The owner ticks it off against the physical box.

**Tests:**
- Deck sizes at 3 players: each Age has 21 cards, with Age III being 16 non-guild cards plus 5 guilds drawn from 10.
- Every chain symbol in `chain_in` has a matching `chain_out` in an earlier age.
- Every effect type is in the vocabulary.
- 49 / 49 / 50 total cards across all player counts.

## Task 2 — Core state machine (`wonders/engine/game.py`, `state.py`)

- `new_game(seed, n_players=3, wonders=None, sides=None) -> State`: deal wonders and sides randomly from the seed (or fixed), give 3 coins each, build the decks per spec, deal 7 cards.
- The state is a plain-data object (dataclasses) that can be deep-copied and serialised to JSON.
- **Decision model:** `state.pending` lists which players must act and the decision kind: `pick` (all players simultaneously), `discard_build` (Halicarnassus), `seventh` (Babylon night), or `pay` (added 2026-12-19). `pay` follows a `pick`/`seventh` when a player's chosen build or stage has more than one legal payment. Their picks are held hidden in `state.held` until all payers choose `Action("pay", (left, right))`.
- `legal_actions(state, p) -> list[Action]`.
- `step(state, actions: dict[player, Action]) -> State` (pure, returns a new state).
- **Action** = `(kind, card_id)`, with kind ∈ {`build`, `build_free` (uses an Olympia free-build power), `wonder`, `discard`}, or `("pay", (left, right))`. A flat index encoding exists: `action_index(a)` / `index_action(i)` over (kinds × distinct card names), then pay splits at `PAY_BASE + left*PAY_K + right` (PAY_K = 15), plus `legal_mask(state, p)`. `priced_actions(state, p)` returns the legal actions with their cheapest payment, cached on the state.
- **Turn resolution** follows the rulebook:
  - Payments use coins held at the *start* of the turn.
  - Trade income is credited after everyone has acted.
  - "Coins immediately" effects count the neighbours' cards built this same turn.
  - Hands pass left in Ages I and III and right in Age II.
  - On turn 6 the remaining card is discarded with no coins.
  - Military is resolved at the end of each age: +1/+3/+5 for a win, −1 for a loss.
- **Game end:** after Age III, compute the score breakdown. Placing ties are broken by coins.
- **Tests:**
  - 1,000 random-legal-action games finish without exceptions.
  - Card conservation: every card is somewhere exactly once.
  - Hand passing direction is correct per age.
  - Military tokens are correct on constructed boards.
  - Discarding gives +3 coins.
  - Duplicate card names can't be built.

## Task 3 — Payment & legality (`wonders/engine/payment.py`)

- `cheapest_payment(state, p, cost) -> Payment | None`:
  1. Own production first, including "one of" producers. Non-tradable producers are usable only by their owner.
  2. Then buy from neighbours' **tradable** production: wonder starting resource, brown and grey cards.
  3. Prices: 2 coins each, or 1 with the matching discount in that direction.
  4. Minimise total coins. Ties go to the left neighbour.
  5. Return None if unaffordable.
- `payment_options(state, p, cost) -> list[Payment]` (added 2026-12-19, owner decision): every distinct legal (left, right) split, cheapest first. Own production is used as fully as possible, and only the missing units are bought. Different assignments of own "one of" producers may leave different units missing. Non-minimal splits are included, and so is the coin budget check. `cheapest_payment` is its first element. Legality is unchanged: an action is legal when at least one option exists. The choice between options is the `pay` decision (Task 2).
- **Free builds:** a chain match (`chain_in` ∩ the player's `chain_out`) costs nothing. Coin-only costs are paid to the bank.
- `build` legality: not a duplicate, and (free via chain, or payable). `wonder`: the next stage exists and its cost is payable. `discard`: always legal.
- `build_free` legality: an Olympia power is available and unused (first of each colour / first of age / last of age).
- **Tests:** hand-built scenarios covering one-of producers, discounts per direction, both-neighbour purchases, non-tradable resources not for sale, insufficient coins, chain freebies, and coin costs.

## Task 4 — Scoring (`wonders/engine/scoring.py`)

- `score(state) -> dict[player, Breakdown]` with fields military, treasury (coins // 3), wonder, civilian, science, commercial, guilds, total.
- Science = Σ count² + 7 × min(counts). Wildcards (science_choice) are assigned by brute force for the maximum.
- `placing(state)` orders players by total, then coins.
- **Tests:**
  - Science examples from the rulebook, including wildcards.
  - Every guild with a constructed board.
  - Yellow age-III end-game points.

## Task 5 — Wonder powers (`wonders/engine/powers.py`, wired into `game.py`)

- **Babylon night "seventh card":** on turn 6 that player plays the second card too, as an extra `seventh` decision after the others, instead of discarding it.
- **Halicarnassus "build_from_discard":** at the end of the turn the stage is built, that player gets a `discard_build` decision over the discard pile (free, no duplicates). The pile includes cards discarded that same turn. If the pile is empty, the decision is skipped.
- **Olympia free-build powers:** tracked per age and per colour, and applied only via `build_free`.
- **Tests:** one scenario per power, including the end-of-age interactions.

## Task 6 — Baseline bots + simulation harness (`wonders/bots/`, `wonders/sim.py`)

- Bot interface: `act(observation_or_state, legal_actions, rng) -> Action`.
- Bots:
  - `RandomBot`.
  - `GreedyBot`: maximises immediate VP gain. Score difference if built now, plus resource-value heuristics.
  - `ScienceBot`, `MilitaryBot`, `MixedBot`: GreedyBot with weights.
- `sim.play_game(seed, bots) -> GameLog`.
- `sim.tournament(...)`: placings, mean scores by category.
- CLI: `python -m wonders.sim --bots greedy,random,science --games 1000`.
- **Measure:** games/sec of random self-play on one core. Record it in `docs/perf.md`. This feeds the phase-3 Python-vs-Rust decision.

## Task 7 — Game log format (`wonders/engine/log.py`)

`GameLog = {version (2 since the pay decision, 2026-12-19), seed, wonders, sides, actions: [per decision: {player: Action}, pay decisions as ["pay", [left, right]]], snapshots?: [...], final_scores, annotations?: {decision_index: {player: {probs, value}}}}`

- `replay(log) -> list[State]` rebuilds every state from the seed and actions, and is checked against the stored final scores.
- **Tests:** a round trip of 100 games.

## Task 8 — Replay viewer (`wonders/ui/`)

- FastAPI app with these endpoints:
  - `GET /api/logs` lists logs in `logs/`.
  - `GET /api/logs/{id}` returns replayed states, as public and full views.
- Static `index.html` + `app.js` (no build step).
- **Layout:** the three cities around the table (wonder, stages, built cards grouped by colour, coins, shields, science), each player's current hand (all visible in replay), the discard pile, and the age/turn.
- **Controls:** step forward/back by decision, jump to age, keyboard arrows.
- If annotations exist, show the move probabilities next to each card and the value estimate.
- A final score table broken down by category.
- CLI: `python -m wonders.ui` serves it on localhost:8077.
- Verify in Chrome: load a greedy-vs-random log and step through a full game.

---

**Order & review:** Tasks 1→7 are sequential. Tasks 6 and 7 can run in parallel after 5. Task 8 runs after 7. After each task the controller reviews the diff against this plan and the spec and runs the full test suite. A whole-branch review runs at the end of phase 2.
