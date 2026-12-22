---
title: "Learning rate 3e-5 instead of 1e-4 on the current network: no clear difference"
status: inconclusive
folder: 7 Wonders bot
metrics:
  win_vs_v1: 41.2
  win_vs_parent: 33.8
  train_minutes: 30
provenance:
  params: {lr: 3.0e-5, games_per_iter: 4096, start: "control iteration 2375", end_iteration: 2623}
  tags: [7-wonders, ppo, learning-rate]
---

## Result
| 36,000 games each, +/- 0.5 | vs v1 | vs v2a 2000 | vs start (2375) |
|---|---|---|---|
| 3e-5 (iteration 2623) | 41.2% | 36.3% | 33.8% |
| 1e-4, the control (iteration 2622) | 41.0% | 35.8% | 33.9% |

Both improved only slightly in half an hour, by the same amount. The current network is close to its limit
with this kind of training.
