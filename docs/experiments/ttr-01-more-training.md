---
title: "Training ttr3 on, with a rules engine in Rust: no clear gain"
status: rejected
folder: Ticket to Ride bot
metrics:
  win_vs_parent: 33.9
provenance:
  codeRef: {path: tabletop_rl/rl/search_train.py}
  params: {start: ttr3, lr_ordinary: 1.5e-4, lr_lookahead: 2e-4}
  tags: [ticket_to_ride, ppo, search]
---

## Result
First places against two copies of ttr3, 24,000 games each, +/- 0.6.

| Training | First places |
|---|---|
| Ordinary, 19 updates of 2,048 games | 33.9% |
| Learning from look-ahead, 20 rounds of 96 games | 34.0% |
| Learning from look-ahead, 40 minutes | 33.4% |

## Interpretation
The ordinary run was short, so it does not rule out a slow gain.
