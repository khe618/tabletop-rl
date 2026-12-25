---
title: "Trying out unlikely moves too makes thinking ahead stronger"
status: confirmed
folder: Splendor bot
metrics:
  win_vs_parent: 38.7
provenance:
  codeRef: {path: tabletop_rl/rl/search.py}
  params: {bot: splendor-v2, sims: 16, horizon: 3, eta: 40}
  tags: [splendor, search]
---

## Result
One seat against two; all three are splendor-v2 with look-ahead (33.3% is even). Until now it tried at most 5 moves
that the network gives at least 2%.

| New setting | Against | First places | Games |
|---|---|---|---|
| 10 moves, at least 0.3% | 5 moves, 2% | 38.0% +/- 2.7 | 1,200 |
| the same, new games | 5 moves, 2% | 38.7% +/- 2.4 | 1,608 |
| 20 moves, at least 0.03% | 10 moves, 0.3% | 35.9% +/- 3.1 | 912 |
| 10 moves, 0.3%, 48 deals each | the same, 16 deals | 34.4% +/- 3.4 | 720 |

Against scripted bots it hardly shows: 92.0% +/- 1.3 against two planners (was 91.4%) and 93.6% +/- 1.1 against two
shoppers (93.4%), 1,800 games each.

In Ticket to Ride the first change gives nothing: 32.8% +/- 4.2 in 480 games.

## Interpretation
The network sometimes underrates a good move so much that it was never tried. The site now uses 10 moves and 0.3%, at
about 30 ms a move instead of 22.
