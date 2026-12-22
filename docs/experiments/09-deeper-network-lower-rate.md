---
title: "Deeper network at 3e-5: matches the current one with fewer games"
status: promising
folder: 7 Wonders bot
metrics:
  win_vs_v1: 40.4
  win_vs_parent: 35.5
  train_minutes: 40
provenance:
  params: {hidden: 512, blocks: 3, lr: 3.0e-5, games_per_iter: 4096, start: "copy of v2a iteration 2000 (distilled)", end_iteration: 201}
  tags: [7-wonders, architecture, resnet, learning-rate]
---

## Result
| 36,000 games each, +/- 0.5 | vs v1 | vs v2a 2000 | training rounds from v2a 2000 |
|---|---|---|---|
| Deeper network, 3e-5 | 40.4% | 35.5% | 201 |
| Deeper network, 1e-4 (experiment 7) | 37.7% | 32.5% | 231 |
| Current network, 1e-4 (experiment 7) | 40.4% | 35.5% | 375 |

The learning rate was what held it back in experiment 7. Per minute it is level with the current network:
it needs fewer games, but each one is slower. The two networks used different rates and 4 instead of 6
workers, so "fewer games" is not purely the design.

## Next
60 more minutes, to see whether it goes past the current network's limit.
