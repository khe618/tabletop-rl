---
title: "lambda 0.8 instead of 0.95: no difference"
status: rejected
folder: 7 Wonders bot
metrics:
  win_vs_v1: 39.0
  win_vs_parent: 33.9
  train_minutes: 15
provenance:
  params: {lam: 0.8, lr: 1.0e-4, games_per_iter: 4096, start: "v2a iteration 2000", end_iteration: 2108}
  tags: [7-wonders, ppo, gae]
---

## Result
33.9% +/- 0.5 against its starting point and 39.0% +/- 0.5 against v1 (36,000 games each).

The control (0.95, same start) scored 34.2% and 38.5% at iteration 2100. Playing the two against each other,
lambda 0.8 won 33.2% +/- 0.5, where 33.3% is equal. The small gain was ordinary training progress.

## Next
Keep 0.95.
