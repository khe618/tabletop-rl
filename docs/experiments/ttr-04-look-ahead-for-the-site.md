---
title: "Thinking ahead lifts ttr3 from 33% to 44%"
status: confirmed
folder: Ticket to Ride bot
metrics:
  win_vs_parent: 44.1
provenance:
  codeRef: {path: tabletop_rl/rl/search.py}
  params: {bot: ttr3, top: 5, eta: 40}
  tags: [ticket_to_ride, search]
---

## Result
ttr3 with look-ahead against two copies of itself without it. Milliseconds are per searched move on one core.

| Deals per move | Own moves played | First places | ms |
|---|---|---|---|
| 8 | 3 | 43.8% +/- 4.0 | 21 |
| 8 | 6 | 44.5% +/- 4.0 | 31 |
| 8 | 12 | 42.5% +/- 4.0 | 58 |
| 16 | 3 | 44.1% +/- 2.6 (1,440 games) | 43 |
| 64 | 3 | 46.0% +/- 3.6 (720 games) | 160 |

With 16 deals and 3 moves it was first in 95.1% +/- 2.5 of 288 games against two builders.

## Interpretation
The settings hardly differ. The site uses 16 deals and 3 own moves, as in Splendor.
