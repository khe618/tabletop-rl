# Seven Wonders RL — design

Date: 2026-12-19
Status: draft, awaiting owner approval

## 1. Goal

Train a self-play reinforcement-learning agent that plays **3-player 7 Wonders (2nd edition, 2020, base game)** well, and build a small local web UI to **replay** its games and **play against it**.

This is a personal learning project. It should stay cheap: everything runs on the owner's PC (RTX 3060 12 GB, 20 threads, 16 GB RAM, Windows, no WSL).

### Success criteria

1. **Engine:** a rules engine that plays complete 3-player games that pass a rules test suite, and that replays any game from seed + actions.
2. **Agent:** at a table of *agent + 2 copies of the strongest heuristic bot*, the agent finishes 1st in **≥ 55 %** of 2,000 seeded games, where chance is 33 %. It must also beat the earlier checkpoints on the rating ladder.
3. **UI:** the owner can step through any logged game, seeing every hand and the agent's move probabilities, and can play a hot-seat game with 1–2 humans plus bots in one browser.

## 2. Scope

**In**
- Base game, 2nd edition: 3 Ages, all base cards for 3 players, all 7 wonders on both sides (day/night), military, science, commerce, guilds.
- Exactly 3 players for training and evaluation. The engine is written for 3–7 players, but only 3 are tested.
- Heuristic baseline bots, a PPO self-play training pipeline, an evaluation harness, and a local web UI (replay + hot-seat play).

**Out (later phases or never)**
- Expansions (Leaders, Cities, Armada, Edifice), and 2-player or 4–7-player training.
- Online multiplayer and hosting. This is the next phase, once the bot is worth playing.
- Any Board Game Arena integration.
- A Rust port, unless profiling shows that simulation is the bottleneck (see §7).
- Card art. The UI shows text cards with names, colour, cost and effect.

## 3. Prior work this design draws on

- **DouZero** (3-player DouDizhu, hidden hands): learns a score for each move from game outcomes ("Deep Monte Carlo"). It was the top AI after a few days on one server. It is the closest match in player count and hidden information, and its method is the optional comparison baseline here.
- **Big 2 self-play study (2026, 4-player)**: PPO beat Q-learning, SARSA and Monte Carlo Q. Self-play against the *current* policy beat pools of old checkpoints at a fixed budget, and an entropy bonus mattered. This study drives the training choices in §5.
- **ZeusAI** (7 Wonders Duel): AlphaZero with a Transformer network. Its search does not fit 3 players picking at the same time with hidden hands, so tree search is out of scope here.
- **Pgx**: game simulators on the GPU, 10–100× faster than ordinary Python. JAX has no GPU support on native Windows, which is why the engine is plain Python first (§7).

## 4. Game engine

- **Pure Python package** (`engine/`) with no ML dependencies. A game is a `State` built from a seed. `legal_actions(state, player)` and `step(state, joint_action)` apply all three players' simultaneous picks at once. Cards and wonders are **data files** (JSON) with structured effects, not code for each card.
- **Determinism:** seed + list of joint actions reproduces the game exactly. A game log is that list plus per-turn snapshots for the UI. The same log format serves training, debugging and replays.
- **Actions:** for each card in hand there are three actions: *build*, *build next wonder stage*, *discard for coins*. That is about 150 actions, with a mask for illegal ones. (As implemented: 4 kinds × 77 card names = 308 card actions, plus 225 `pay` actions; see below.)
- **Players choose how to pay** (owner decision 2026-12-19; this replaced the earlier "trading is automatic, cheapest purchase, ties to the left" rule). When a chosen build or wonder stage can be paid in more than one way, that player gets a follow-up `pay` decision before the turn resolves. They choose any legal split of coins between the left and right neighbours, including splits that cost more than the minimum. A split is legal if it buys exactly the units the player's own production can't cover (own production is used as fully as possible, but different ways of assigning own "one of" producers can leave different units missing), from the neighbours' tradable production, at each direction's price, within the coins held at the start of the turn. Picks stay simultaneous and hidden: the held pick is visible only to its owner. Builds with a single option (including free chain/Olympia/Halikarnassos builds) skip the extra decision. Pay actions get their own indices after the card actions (`PAY_BASE + left × 15 + right`, max 14 coins per side, from the largest cost in the data: 7 units × 2 coins). Bots value builds at their cheapest payment. The greedy baseline pays the minimum and, on a tie, pays the neighbour with the lower public score.
- **Extra decisions:** wonder powers that need a choice become extra decision steps for that player only, with the others waiting. Examples are building a card from the discard pile, a free build once per age, and playing the 7th card. Which powers exist depends on the 2nd-edition wonder list.
- **Rules test suite:** scoring for each category (science sets, military tokens, guilds, coins, wonders), chaining and free builds, resource payment, the end-of-age 7th-card rule, and full random games that never reach an illegal state.
- **Card data source:** transcribed from the 2nd-edition rulebook and card lists. Errors here would silently teach the bot the wrong game, so the owner spot-checks the data file against their own box (see §9).

## 5. Training

- **Game-agnostic by design** (owner decision 2026-12-19; the long-term idea is a general "submit a game, get an RL strategy" platform, see `IDEAS.md`). The trainer, evaluation harness and replay viewer must never import 7 Wonders code.
  - They talk to a small `GameEnv` interface: number of players, which players must act now, a legal-action mask over a fixed action space, each player's observation as a numeric vector (hiding hidden information), step with a joint action, terminal flag and per-player final reward, and a JSON-able log.
  - The UI asks the game for a render-ready view of each state.
  - 7 Wonders is one implementation of that interface (`wonders/games/seven_wonders/` adapter over the engine).
  - The test is that a second, toy game (e.g. a tiny simultaneous-move card game) plugs in and trains with no changes to the trainer.
- **Algorithm:** PPO with action masking, one **shared policy and value network for all 3 seats**, and an entropy bonus. Every seat's experience is training data.
- **Opponents:** mostly the current policy (self-play). About 15 % of games put the learner against a heuristic bot or a recent checkpoint, to avoid drifting into a strategy that only works against itself. The share is a config value.
- **Observation (from one player's view):**
  - Own hand, own built cards, coins, wonder side and stages.
  - Both neighbours' built cards, coins and wonder progress, which are public.
  - Age, turn, and the public discard knowledge.
  - **Card tracking:** the cards this player knows are in each other hand, because it saw those hands earlier as they were passed. Card memory is a big part of 7 Wonders skill, so it is an explicit input.
  - Encoded as a fixed-length vector of card counts and scalars. The network is a small MLP, with a set/Transformer encoder only if the MLP plateaus.
- **Reward (owner's choice: "win, with score tiebreak"):** at game end, by placing, 1st = +1, 2nd = 0, 3rd = −1. Add a small margin term, `0.01 × (own score − best opponent score)`, clipped, so the agent still plays well when it can't win. No mid-game reward shaping. Both coefficients are in config.
- **Throughput:** games run in parallel CPU worker processes, each running many games. Observations are batched for GPU inference and the update runs on the GPU. Runs are chunked with checkpoint and resume, because the 16 GB machine kills large background jobs (an Arenabots lesson). Expected: millions of games in hours. If not, see §7.
- **Optional comparison:** a DouZero-style learner on the same engine and features. It is built only if PPO stalls, or as a later experiment.

## 6. Evaluation

- **Baseline bots:** random; *greedy-points* (builds the card worth the most points now); *strategy bots* that lean into science or military, plus a mixed bot. The heuristics are rough first-pass bots, a bar to beat rather than strong play.
- **Fixed evaluation tables** with seeded deals: agent vs 2 × each heuristic, and agent vs 2 × earlier checkpoints. Report first-place rate, mean placing and mean score breakdown by category, which shows the strategies it learned.
- **Rating ladder:** TrueSkill or Elo across saved checkpoints and the heuristics, updated after each training chunk.
- Every evaluation game is logged, so the UI can replay any of them.

## 7. Performance plan (Python first)

Build the engine in Python for correctness and quick changes to the rules. After the first training run, profile one thing: **simulated games per second vs GPU-update time**. If the simulator is less than 30 % of wall time, stay in Python. If it dominates, port the engine core to Rust behind the same API (PyO3). The rules test suite then checks that the port behaves identically.

## 8. UI (local)

- **Backend:** FastAPI on localhost. It loads the engine, game logs and a checkpoint, and runs inference on the CPU.
- **Frontend:** a plain HTML/TS page, with no build-heavy framework.
- **Replay mode:** pick a log and step forward or back through picks. Show all three hands and boards, and for the agent's seats the probability of each legal move and the value estimate. This is how we will *read* what the bot learned.
- **Play mode:** a hot-seat game in one browser. Each seat is human or bot. A "pass the device" screen hides the previous human's hand. Every finished game is logged and appears in replay mode.
- Real card names are fine, because the app is private and local. Online play for friends is the next phase, and would revisit the IP question before anything goes public.

## 9. Risks / open questions

- **Card data accuracy** is the main correctness risk. Mitigation: a single data file, rules tests, and an owner spot-check against the physical cards.
- **Python simulation speed:** §7 is the plan if it is too slow.
- **Self-play collapse or cycling:** mitigated by mixing in opponents and by the rating ladder over checkpoints. The Big 2 result suggests a pool of old checkpoints is not needed at first.
- **Automatic trading** removes a small strategic choice. Revisit if replays show it matters.
- **The 55 % target is a guess.** It may be easy or out of reach, and we adjust it after the first runs.

## 10. Phases

1. **Engine:** card data, rules, tests, heuristic bots, game logs.
2. **Replay viewer:** comes early because it is the main tool for finding engine bugs.
3. **Training:** PPO, evaluation harness, rating ladder, profiling.
4. **Play mode:** hot-seat human vs bot.
5. *(Later)* Online play for friends, Rust port if needed, more players, expansions.
