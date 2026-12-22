---
title: "Deeper residual network vs continuing the current one"
status: inconclusive
folder: 7 Wonders bot
metrics:
  win_vs_v1: 37.7
  win_vs_parent: 32.5
  train_minutes: 40
provenance:
  params: {hidden: 512, blocks: 3, lr: 1.0e-4, games_per_iter: 4096, start: "copy of v2a iteration 2000 (distilled)"}
  tags: [7-wonders, architecture, resnet]
---

## Setup
The deeper network was first taught to copy v2a iteration 2000, then both networks trained for 40 minutes.

## Result
| 36,000 games each, +/- 0.5 | vs v1 | vs v2a 2000 |
|---|---|---|
| Current network, 40 more minutes (iteration 2375) | 40.4% | 35.5% |
| Deeper network before training | - | 33.4% |
| Deeper network after 40 minutes (231 iterations) | 37.7% | 32.5% |

The current network is the new best. The deeper one did not improve. It is not a fair test of the design:
its policy changed about 5x more per iteration (KL 0.013 against 0.0026) and its moves became more random
throughout (entropy 0.33 to 0.40), which points to a learning rate that is too high for it. It also plays
about 40% fewer training games per second.

## Next
Repeat with a learning rate of 3e-5, and test that rate on the current network too.
