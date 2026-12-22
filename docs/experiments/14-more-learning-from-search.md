---
title: "30 more minutes of learning from search: no clear gain"
status: inconclusive
folder: 7 Wonders bot
metrics:
  win_vs_v1: 43.1
  win_vs_parent: 33.6
  train_minutes: 31
provenance:
  params: {sims: 4, top: 4, horizon: "end of game", eta: 10, lr: 3.0e-5, seed: 2, start: "experiment 12"}
  tags: [7-wonders, expert-iteration, search]
---

## Result
33.6% +/- 0.5 against its starting point (33.3% is equal) and 43.1% +/- 0.5 against v1, 36,000 games each.

Stopped at 31 of 45 minutes because the computer ran low on memory. The matching run of ordinary training
never started, so which method is faster per minute is still unknown.
