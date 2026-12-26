---
title: "Training on short look-ahead beats ordinary training in the same time"
status: confirmed
folder: Splendor bot
metrics:
  win_vs_splendor_v1: 40.7
  win_vs_parent: 38.7
  train_minutes: 30
provenance:
  params: {sims: 16, top: 5, horizon: 2, eta: 10, lr: 2.0e-4, epochs: 5, games_per_round: 192, buffer: 6, start: "ordinary training, iteration 2191"}
  tags: [splendor, expert-iteration, search]
---

## Method
Both start from the same network (2.24M games of ordinary training) on 4-core cloud machines. Look-ahead training
got 30 minutes (18,400 games, 800,000 searched moves); ordinary training went on for 36 (440,000 games).
Scored without look-ahead, 36,000 games each, +/- 0.5. 33.3% is equal.

## Result
| | Look-ahead training | Ordinary training |
|---|---|---|
| Against two copies of the start | 38.7% | 35.8% |
| Against two of splendor-v1 | 40.7% | 37.9% |
| Against two of the other one | 35.0% | 30.6% |
| Against two planner bots | 75.9% | 73.6% |

## Interpretation
About twice the gain in slightly less time, and it carries over to a scripted opponent. One run per method, and the
two machines weren't checked for equal speed.
