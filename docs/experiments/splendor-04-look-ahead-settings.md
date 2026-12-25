---
title: "Fewer deals per move learn faster: 6 beat 16"
status: promising
folder: Splendor bot
metrics:
  win_vs_splendor_v1: 39.6
  win_vs_parent: 37.1
  train_minutes: 10
provenance:
  params: {start: "ordinary training, iteration 2191", base: "sims 16, horizon 2, eta 10"}
  tags: [splendor, expert-iteration, search]
---

## Result
Four runs of 10 minutes from the start of experiment 3, scored on 36,000 games each, +/- 0.5.

| Change | Rounds in 10 min | Against the start | Against splendor-v1 |
|---|---|---|---|
| 6 deals per move instead of 16 | 70 | 37.1% | 39.6% |
| Eta 30 instead of 10 | 33 | 36.0% | 38.4% |
| None (new seed) | 27 | 35.9% | 38.3% |
| Stop at the next own move | 73 | 35.9% | 38.9% |

## Interpretation
More positions with noisier measurements beat fewer with better ones. Stopping early gives as many rounds but
learns less from each. One run per setting; only the first differs clearly from the unchanged settings.
