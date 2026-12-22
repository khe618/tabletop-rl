---
title: "Deeper network, one more hour: ties the best plain network"
status: inconclusive
folder: 7 Wonders bot
metrics:
  win_vs_v1: 41.7
  win_vs_parent: 34.6
  train_minutes: 100
provenance:
  params: {hidden: 512, blocks: 3, lr: 3.0e-5, games_per_iter: 4096, start: "experiment 9, iteration 200", end_iteration: 366}
  tags: [7-wonders, architecture, resnet]
---

## Result
| Deeper network against | First places (36,000 games, +/- 0.5) |
|---|---|
| v1 (the site's bot) | 41.7% |
| v2a 2000 | 36.6% |
| Current network, iteration 2375 (win_vs_parent above) | 34.6% |
| Current network, experiment 8 at 1e-4 | 34.1% |
| Current network, experiment 8 at 3e-5 | 33.5% (equal is 33.3%) |

## Interpretation
Level with the best plain network, after more training (about 100 minutes from v2a 2000, against 70) and at
about twice the running cost. Depth is not what limits the bot.

## Notes
- Two restarts before this run used the wrong learning rate (1e-4). They were thrown away and the run was
  started again from iteration 200, with a fresh optimiser and opponent pool.
- Each round is now collected in four parts that go straight to the graphics card. Free memory during
  training rose from about 1.9 to 3 GB.
