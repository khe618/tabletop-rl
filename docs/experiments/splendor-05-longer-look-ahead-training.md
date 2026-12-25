---
title: "A longer run of look-ahead training: gains slow"
status: inconclusive
folder: Splendor bot
metrics:
  win_vs_splendor_v1: 42.9
  win_vs_parent: 35.0
  train_minutes: 40
provenance:
  params: {start: "bot of experiment 3", sims: 6, horizon: 2, eta: 10, lr: 2e-4}
  tags: [splendor, expert-iteration]
---

## Result
Planned for 150 minutes, stopped after 40. Against its start (12,000 games a point, +/- 0.9):

| Minutes | 4 | 11 | 17 | 23 | 30 | 36 |
|---|---|---|---|---|---|---|
| First places | 34.1% | 34.2% | 34.3% | 35.4% | 35.1% | 35.0% |

Ordinary training with 4 times as many games per update had meanwhile reached 3.49M games. The two are level: look-ahead
training wins 32.1% +/- 0.6 against two copies of that bot, which wins 33.8% +/- 0.6 the other way round.

## Interpretation
From their shared start that took ordinary training 107 minutes and look-ahead training about 70. Look-ahead training is
still faster, but large updates make ordinary training a stronger rival than the control of experiment 3. Stopped for
the flaw in the network of experiment 6.
