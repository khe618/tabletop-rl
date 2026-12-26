---
title: "Bots for 2, 4 and 5 players, starting from the 3-player network"
status: promising
folder: Ticket to Ride bot
metrics:
  win_vs_parent: 69.1
provenance:
  codeRef: {path: tabletop_rl/games/ticket_to_ride/convert.py}
  params: {lr: 0.0002, epochs: 1, ent_coef: 0.003, games_per_iter: 2048, minutes: 25, cpu_cores: 4}
  tags: [ticket_to_ride, player-counts]
---

## Why
ttr3 only plays three-player games. Moved to another table size, with zero weights for the inputs it has never seen, it
should be a usable start, and self-play at each size should make it clearly stronger there.

## Method
One run per size, 25 minutes on a 4-core cloud machine, from the converted ttr3. Matches: one seat of the bot against
the others, without looking ahead unless it says so.

## Result

| Players | Even | Against converted ttr3 | Against builders | Against sprinters | Thinking ahead, against itself without | Training games |
|---|---|---|---|---|---|---|
| 2 | 50% | **69.1% +/- 0.8** | 97.4% +/- 0.7 | 99.5% +/- 0.3 | 65.0% +/- 3.8 | 155,648 |
| 4 | 25% | **26.6% +/- 0.7** | 83.5% +/- 1.6 | 96.6% +/- 0.8 | 41.5% +/- 5.7 | 133,120 |
| 5 | 20% | **24.4% +/- 0.7** | 74.0% +/- 1.9 | 94.4% +/- 1.0 | 32.9% +/- 5.9 | 73,728 |

14,100 games against converted ttr3, 2,100 against each scripted bot, and 600, 288 and 240 for thinking ahead.

Before any training, converted ttr3 won 93.3%, 84.0% and 69.3% of 900 games against the builders.

## Interpretation
Two players gain most, perhaps because one opponent differs most from the two that ttr3 knew. At four, the converted network was nearly as good,
and the gain is small. Thinking ahead, with the settings chosen for three players, helps at every size. One run per size,
so this doesn't say how much more training would give.
