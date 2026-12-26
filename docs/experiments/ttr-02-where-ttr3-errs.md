---
title: "ttr3 errs most in which route to build, and is right never to draw tickets"
status: rejected
folder: Ticket to Ride bot
metrics:
  win_vs_parent: 33.5
  games_trained: 30720
provenance:
  codeRef: {path: scripts/ttr_mistakes.py}
  params: {start: ttr3, lr: 1.5e-4, forced_draw_share: 0.01}
  tags: [ticket_to_ride, analysis]
---

## Result
495 decisions, every likely move played out 48 times (`scripts/ttr_mistakes.py`): the better moves are worth +0.32 reward
per player and game (2 = from last to first), +0.20 of it on turns where the bot builds, mostly by building another route.

ttr3 never draws tickets after the start (0 times in 600 games). What one draw is worth against its own move, before and
after 15 updates of training in which 1% of turns could only draw tickets:

| Trains used, open tickets | ttr3 | After |
|---|---|---|
| 0-4, two | -0.72 +/- 0.03 | -0.69 +/- 0.03 |
| 5-14, two | -0.86 +/- 0.05 | -0.82 +/- 0.06 |
| 25-34, none | -0.51 +/- 0.10 | -0.39 +/- 0.07 |
| 35-45, none | -0.27 +/- 0.06 | -0.20 +/- 0.05 |

The trained bot was first in 33.5% +/- 0.6 of 24,000 games against two of ttr3.

## Interpretation
Drawing tickets costs this bot at every stage. The run was stopped early, so much longer training could still find a
style where it pays. The forced draws are not in the code any more.
