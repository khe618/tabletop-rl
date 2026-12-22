---
title: "Learning from full-length search: the best plain network so far"
status: confirmed
folder: 7 Wonders bot
metrics:
  win_vs_v1: 42.9
  win_vs_parent: 34.3
  train_minutes: 45
provenance:
  params: {sims: 4, top: 4, horizon: "end of game", eta: 10, lr: 3.0e-5, games_per_round: 1024, rounds: 76, buffer: 14, start: "experiment 11, iteration 366"}
  tags: [7-wonders, expert-iteration, search]
---

## Method
What changed since experiment 5, which gained nothing: moves are played out to the end of the game; fewer
samples per position but more positions (about 2 million); and the loss uses the measured results directly,
sum(pi * result) - KL(pi || old pi) / eta, so errors average out instead of being learned as targets.

## Result
42.9% +/- 0.5 against v1 and 34.3% +/- 0.5 against its starting point (36,000 games each).

## Interpretation
A small, real gain. There is no control that spent the same 45 minutes on ordinary training; experiment 11
gained about 1.3 points against v1 in 60 minutes, so per minute this may be no faster. All three changes were
made at once, so which one mattered is unknown.
