---
title: "Shorter credit horizon: lambda 0.8 ties, 0.6 is worse"
status: rejected
folder: Splendor bot
metrics:
  win_vs_parent: 33.7
  games_trained: 102400
provenance:
  params: {start: splendor-v2, lam: [0.95, 0.8, 0.6], rounds: 25, games_per_iter: 4096, lr: 5e-5}
  tags: [splendor, ppo, gae]
---

## Result
25 rounds of ordinary training each, then 36,000 games against two copies of splendor-v2, +/- 0.5.

| Lambda | First places |
|---|---|
| 0.95 (as before, 24 rounds when scored) | 33.8% |
| 0.8 | 33.7% |
| 0.6 | 32.3% |

## Interpretation
A likely reason: at play time, short playouts average many deals. Here a move is credited from a single game, and more
of the credit is the network's own opinion, mistakes included.
Keep 0.95. Together with experiments 7 and 10: neither settings nor size, nor the way of learning, makes the plain
network improve quickly any more.
