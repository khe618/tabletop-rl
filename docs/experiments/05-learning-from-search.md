---
title: "Teaching the network its own search results: no gain in 15 minutes"
status: rejected
folder: 7 Wonders bot
metrics:
  win_vs_v1: 38.5
  win_vs_parent: 33.6
  train_minutes: 15
provenance:
  params: {sims: 16, horizon: 2, eta: 8, lr: 1.0e-4, games_per_round: 1024, start: "v2a iteration 2000"}
  tags: [7-wonders, expert-iteration]
---

## Hypothesis
As in AlphaZero, the network can absorb what search finds, so it plays better without searching.

## Method
25 rounds of 1,024 self-play games; about 580,000 searched moves; loss towards the searched probabilities.

## Result
33.6% +/- 0.5 against its starting point (36,000 games). The disagreement with search did not shrink
(0.085 at the start, 0.087 at the end).

## Interpretation
Probably too few and too noisy examples: ordinary training sees around 230,000 moves every 8 seconds. The
search used here was also the weaker, shortened kind. This rejects this setup, not the idea.

## Next
Retry only with full-length search, a loss that is linear in the measured results, and far more computing.
