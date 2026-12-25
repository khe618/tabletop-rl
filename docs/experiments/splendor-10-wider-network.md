---
title: "A network twice as wide: no better per game, three times slower"
status: rejected
folder: Splendor bot
metrics:
  win_vs_parent: 32.8
  games_trained: 110592
  train_minutes: 60
provenance:
  codeRef: {path: scripts/splendor_items.py}
  params: {hidden: [1024, 1024], item_width: 128, parent: "splendor-v2 (2 x 512, item width 64)", copy: "1.5M positions, 4 passes, 11 minutes",
           training: "ordinary, 4,096 games per update, lr 5e-5"}
  tags: [splendor, architecture, network-size]
---

## Result
Against two copies of splendor-v2, 36,000 games each, +/- 0.5.

| | First places |
|---|---|
| Copy of splendor-v2 into the wider network | 32.0% |
| After 60 minutes of ordinary training (27 rounds) | 32.8% |

A position takes 107 microseconds to learn from instead of 37, and moves take about 2.5 times as long.

## Interpretation
0.8 points in 27 rounds is what the present network gained per round at this stage too (experiment 8), so width isn't
what holds it back within reach of this machine. An hour is short: a much longer run could still turn out differently.
