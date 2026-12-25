---
title: "Three hours of ordinary training for the network with shared weights"
status: confirmed
folder: Splendor bot
metrics:
  win_vs_parent: 42.8
  games_trained: 868352
  train_minutes: 170
provenance:
  codeRef: {path: tabletop_rl/rl/train.py}
  params: {start: "bot of experiment 6", games_per_iter: 4096, minibatch: 8192, epochs: 3,
           lr: "5e-5 for 132 rounds, then 1.5e-5 for 80", parent: "bot of PR 22, 3.49M games"}
  tags: [splendor, ppo, architecture]
---

## Result
First places against two copies of the PR 22 bot, no look-ahead.

| Rounds | Learning rate | Games scored | First places |
|---|---|---|---|
| 0 | | 36,000 | 39.2% +/- 0.5 |
| 51 | 5e-5 | 18,000 | 40.4% +/- 0.7 |
| 95 | 5e-5 | 18,000 | 41.0% +/- 0.7 |
| 132 | 5e-5 | 36,000 | 41.7% +/- 0.5 |
| 162 | 1.5e-5 | 36,000 | 41.8% +/- 0.5 |
| 212 | 1.5e-5 | 36,000 | 42.8% +/- 0.5 |

At round 95 the average of the last four checkpoints scored 41.4% +/- 0.5. With look-ahead on both sides (8 deals, 2 own
moves) the bot of round 95 wins 41.6% +/- 1.8, so the gain carries over. This bot is splendor-v2.

It also plays differently (250 games against itself): the winner has a noble in 9% of games, against 17% for the PR 22
bot and 22% for the 1.63M-game bot, and buys 8.8 cards instead of 9.5 and 10.4. The stronger the bot, the more it buys
expensive cards directly and the less it collects for nobles.

## Interpretation
Steady but slow: 3.6 points in 170 minutes. Look-ahead still adds far more than that (experiment 9), so
the network has a lot left to learn. A larger one is the next thing to try.

Don't score bots while training runs: with the cores shared, one round took nine minutes instead of one.
