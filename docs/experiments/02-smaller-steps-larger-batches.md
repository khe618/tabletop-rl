---
title: "Smaller steps on 4x larger batches: 38.6% first places against v1, still climbing"
status: confirmed
folder: 7 Wonders bot
metrics:
  win_vs_v1: 38.6
  games_trained: 2470000
  train_minutes: 26
provenance:
  params: {lr: 1.0e-4, games_per_iter: 4096, minibatch: 8192, start: "v1 iteration 1820", end_iteration: 2000}
  tags: [7-wonders, ppo, batch-size, learning-rate]
---

## Hypothesis
The plateau came from noisy updates (KL per update had crept up to 0.013), not from the network's size.

## Method
Continue v1 with a third of the learning rate and four times the games per update. 12,000 games per
opponent, one seat against two copies. 33.3% is equal.

## Result
| Iteration | Against v1 iteration 1700 |
| --- | --- |
| 1820 (start) | 33.5% |
| 1850 | 35.9% ± 0.9 |
| 2000 | 38.6% ± 0.9 |

Iteration 2000 also takes 34.6% against iteration 1900, and 81.6% against the military bot (77.4% before).

## Interpretation
Same network, about 740,000 more games: most of the plateau was update noise. It had not flattened when the
run stopped (Windows ran low on memory after 26 of the planned 45 minutes; nothing was lost).

## Next
Branch from iteration 2000: a value network that sees every hand (03), against simply continuing.
