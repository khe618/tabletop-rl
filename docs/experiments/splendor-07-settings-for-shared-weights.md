---
title: "Training settings for the network with shared weights"
status: inconclusive
folder: Splendor bot
metrics:
  win_vs_parent: 34.3
provenance:
  params: {start: "bot of experiment 6", look_ahead: "sims 6, horizon 2, 12 minutes",
           ordinary: "4,096 games per update, minibatch 8,192, epochs 3, lr 5e-5"}
  tags: [splendor, ppo, expert-iteration, learning-rate]
---

## Result
First places against two copies of the start, 36,000 games each, +/- 0.5, one run each.

| Training | Against the start |
|---|---|
| Ordinary, 9 rounds | 34.3% |
| Look-ahead, unchanged (eta 10, lr 2e-4) | 34.1% |
| Look-ahead, lr 5e-5 | 34.1% |
| Look-ahead, lr 5e-4 | 34.0% |
| Look-ahead, eta 30 | 33.6% |

## Interpretation
No setting stands out. The ordinary run's learner used one core by mistake; on four, its 9 rounds take about 7 minutes,
so ordinary training is at least as fast here. Never start `rl.train` with `OMP_NUM_THREADS=1`.
