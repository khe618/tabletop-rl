---
title: "Look-ahead for the site: stopping after three own moves beats playing to the end"
status: confirmed
folder: Splendor bot
metrics:
  win_vs_parent: 60.4
provenance:
  codeRef: {path: tabletop_rl/rl/search.py}
  params: {bot: splendor-v2, top: 5, eta: 40}
  tags: [splendor, search]
---

## Result
splendor-v2 with look-ahead against two copies of itself without it. Milliseconds are per searched move on one core.

| Deals per move | Own moves played | Games | First places | ms |
|---|---|---|---|---|
| 8 | to the end | 600 | 52.5% +/- 4.0 | 45 |
| 32 | 1 | 1,200 | 51.3% +/- 2.8 | 27 |
| 8 | 2 | 1,200 | 56.2% +/- 2.8 | 9 |
| 16 | 2 | 1,800 | 56.0% +/- 2.3 | 16 |
| 32 | 2 | 600 | 58.3% +/- 3.9 | 34 |
| 8 | 3 | 1,800 | 58.1% +/- 2.3 | 12 |
| 16 | 3 | 1,800 | 60.4% +/- 2.2 | 22 |
| 8 | 4 | 1,488 | 59.0% +/- 2.5 | 14 |
| 16 | 4 | 1,488 | 60.1% +/- 2.5 | 30 |

Eta 100 instead of 40, with 16 deals and 2 moves: 57.5% +/- 2.3, no clear difference.

With 16 deals and 3 moves it comes first in 91.4% +/- 1.3 of games against two planners (83.2% without look-ahead) and
93.4% +/- 1.1 against two shoppers (87.0%).

## Interpretation
The network knows who is ahead well enough that short playouts beat long, noisy ones, and they are cheaper. The site
uses 16 deals and 3 own moves: 28 ms a move in a live game on a cloud core.
