---
title: "Thinking ahead with the best network: 55% against the site's bot"
status: confirmed
folder: 7 Wonders bot
metrics:
  win_vs_v1: 55.3
  win_vs_parent: 53.9
  train_minutes: 0
provenance:
  params: {sims: 32, top: 5, horizon: "end of game", eta: 30, network: "experiment 12"}
  tags: [7-wonders, search]
---

## Result
| 3,000 games each, +/- 1.8 | vs v1 | vs itself without search | time per searched move |
|---|---|---|---|
| no search | 43.2% | 33.3% | - |
| 8 samples (eta 15) | 52.2% | 48.8% | 44 ms |
| 32 samples (eta 30) | 55.3% | 53.9% | 139 ms |

Time is the mean on one core of this PC, over about 30 moves from 4 games; the slowest took 319 ms.

## Limits
Not timed on the site's server, and not tested against people. The search assumes the others play like this
network, which is less true of people.

## Correction
Code review found that these copies of the game kept earlier Ages' face-down cards where they really were, a
small leak that could matter only when someone builds from the discard pile. After fixing it, and what the
simulated opponents remember, 8 samples won 51.6% +/- 1.5 against v1 (4,500 games), so the leak had not mattered measurably. The other rows, and
experiments 4, 5, 12 and 14, used the old copies.
