---
title: "Better guesses of the tickets don't make deeper look-ahead pay"
status: rejected
folder: Ticket to Ride bot
metrics:
  win_vs_parent: 31.9
provenance:
  codeRef: {path: tabletop_rl/rl/search.py}
  params: {bot: ttr3, hint: 8, sims: 48, horizon: 3, eta: 40}
  tags: [ticket_to_ride, search]
---

## Why
More deals, longer play-outs and more trust in them gave little while the others' tickets were random (ttr-04).
With tickets that fit the routes (ttr-05) they might.

## Result
One seat with the changed setting against two with the site's (16 deals, 3 own moves, eta 40). 33.3% is even.

| Change | First places | ms |
|---|---|---|
| 8 own moves | 32.5% +/- 8.4 (120 games) | 56 |
| 8 own moves, eta 80 | 35.0% +/- 4.2 (480 games) | 78 |
| eta 100 | 34.4% +/- 4.2 (480 games) | 26 |
| eta 15 | 31.9% +/- 4.2 (480 games) | 36 |
| 48 deals | 38.4% +/- 4.3 (480 games) | 105 |
| 48 deals, new games | **31.9% +/- 2.4** (1,440 games) | 103 |

48 deals was the best of five, so it was played again on new games, where the gain was gone.

## Interpretation
The site's settings stay. Averaging over more deals isn't what limits the look-ahead. That leaves the moves it considers
and the network that judges the positions, which this didn't test.
