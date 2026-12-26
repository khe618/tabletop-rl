---
title: "Tickets that fit the others' routes: truer chances to win, and a stronger bot"
status: confirmed
folder: Ticket to Ride bot
metrics:
  win_vs_parent: 48.8
provenance:
  codeRef: {path: tabletop_rl/games/ticket_to_ride/search.py}
  params: {bot: ttr3, hint: 8, sims: 16, horizon: 3, eta: 40}
  tags: [ticket_to_ride, search, review]
---

## Why
Copies of a game used to give the others any tickets that could be left. Late in a game most of those can't be finished,
so everyone else seemed to be failing theirs. Now the odds of a ticket are exp(hint * the share of its way built).

## Chances to win for the review
96 games of ttr3 against itself, five moments each, 96 copies played to the end, a third from each seat's view.
"Said" is the average predicted chance in a group, "won" how often those seats really won.

| Hint | Said -> won | Error 90% into the game |
|---|---|---|
| 0 | 0.05 -> 0.00, 0.19 -> 0.12, 0.32 -> 0.29, 0.46 -> 0.56, 0.65 -> 0.92 | 0.527 |
| 4 | 0.05 -> 0.01, 0.18 -> 0.13, 0.32 -> 0.30, 0.47 -> 0.54, 0.68 -> 0.86 | 0.393 |
| **8** | 0.05 -> 0.04, 0.18 -> 0.15, 0.32 -> 0.31, 0.48 -> 0.51, 0.68 -> 0.76, 0.89 -> 0.93 | 0.381 |
| 16 | 0.04 -> 0.04, 0.18 -> 0.22, 0.32 -> 0.31, 0.48 -> 0.47, 0.68 -> 0.69, 0.89 -> 0.88 | 0.400 |

The error is the squared difference summed over the seats (0.667 for always saying a third). A seat's chance from its own
view alone is still too high (said 0.90, won 0.80), so the average over the three views is what the review shows.

## Thinking ahead during play
16 deals, three own moves.

| Bot | Against two | First places |
|---|---|---|
| Hint 8 | the same with hint 0 | 35.3% +/- 3.5 (720 games), 37.8% +/- 2.7 (1,200 new games) |
| Hint 0 | ttr3 without look-ahead | 44.1% +/- 2.6 (1,440 games) |
| Hint 8 | ttr3 without look-ahead | 48.8% +/- 2.6 (the same deals) |
| Hint 8 | builder bots | 97.4% +/- 1.0 |

It takes no more time.
