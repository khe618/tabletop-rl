---
title: "Bots for two and four players, started from the one for three"
status: confirmed
folder: Splendor bot
metrics:
  win_vs_planner_2p: 98.4
  win_vs_planner_4p: 94.8
provenance:
  codeRef: {path: scripts/splendor_seats.py}
  params: {start: splendor-v2, hidden: [512, 512], games_per_iter: 4096, minibatch: 8192, epochs: 3}
  tags: [splendor, player-counts]
---

## Setup
`scripts/splendor_seats.py` carries splendor-v2's weights over: a card means the same at every table, and only what
is about the other seats has to be spread over one or three of them. Then ordinary self-play, with the learning rate
falling from 2e-4 to 1.5e-5: 631,000 games for two, 442,000 for four (raised again to 1e-4 halfway).

## Result
How often one seat of the bot comes first with everyone else another player (even is 50% for two, 25% for four).
"Ahead" is with look-ahead at the site's settings (16 deals, 3 own moves, eta 40, 10 moves of at least 0.3%).

| Bot | Against | First places | Games |
|---|---|---|---|
| 2 players, just carried over | planner / shopper | 78.3% / 86.6% | 3,000 each |
| 2 players, trained | planner / shopper | 91.2% / 93.8% | 6,000 each |
| 2 players, trained | itself just carried over | 71.3% +/- 0.8 | 12,000 |
| 2 players, ahead | planner / shopper | 98.4% / 98.6% (+/- 0.7) | 1,200 each |
| 2 players, ahead | itself without | 86.6% +/- 2.7 | 600 |
| 4 players, just carried over | 3 planners / 3 shoppers | 62.3% / 54.6% | 3,000 each |
| 4 players, trained | 3 planners / 3 shoppers | 87.3% / 88.1% | 6,000 each |
| 4 players, trained | 3 of itself just carried over | 42.8% +/- 0.9 | 12,000 |
| 4 players, second hour | 3 of itself after the first | 31.1% +/- 0.8 | 12,000 |
| 4 players, ahead | 3 planners / 3 shoppers | 94.8% / 94.8% (+/- 1.3) | 1,200 each |
| 4 players, ahead | 3 of itself without | 51.7% +/- 4.0 | 600 |

## Interpretation
Carrying the weights over saves the slow start: the bots already beat the scripted ones before any training. Both were
still improving at the end, the one for four most, so longer runs should help.
