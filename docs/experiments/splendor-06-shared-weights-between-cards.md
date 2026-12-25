---
title: "A network that can't judge a card by its place on the table"
status: confirmed
folder: Splendor bot
metrics:
  win_vs_splendor_v1: 49.6
  win_vs_parent: 39.2
  train_minutes: 37
provenance:
  codeRef: {path: tabletop_rl/rl/policy.py}
  params: {parent: "bot of PR 22, 3.49M games", copy: "scripts/splendor_items.py, 1.5M positions, 5 passes",
           item_width: 64, training: "search_train, sims 6, horizon 2, eta 10, lr 2e-4, 30 minutes"}
  tags: [splendor, architecture, symmetry, expert-iteration]
---

## Hypothesis
The network has separate weights for each place on the board, so it learns every card's value 12 times over and its
judgement depends on where a card happens to lie. Sharing the weights between places removes that by design.

## Result
Shuffling the rows, which means nothing in the game, changes the PR 22 bot's favourite move on 26% of its turns.
Averaging it over 8 orders wins 36.6% +/- 1.0 against two copies of itself.

First places against two copies of the PR 22 bot, without look-ahead (24,000 games for the copies, 36,000 for the rest,
about +/- 0.5):

| | Copy of the PR 22 bot | After 30 minutes of look-ahead training |
|---|---|---|
| Shared weights (`items`) | 36.5% | 39.2% |
| Old design | 28.6% | 34.4% (from the PR 22 bot itself, not the copy) |

The new network wins 80.6% against two planner bots, the PR 22 bot 77.7%.

## Interpretation
The new design did it in 68 rounds against 187: it takes about twice as long per position. The copy beats its teacher
because it can't copy the part that depends on layout. One run per design. Both used learning rate 2e-4, while the old
network had last been trained at 3e-5, so its 34.4% may be a little low.
