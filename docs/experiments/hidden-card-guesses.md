---
title: "Even perfect guesses at hidden cards would add little to the look-ahead"
status: rejected
folder: Inbox
metrics:
  win_vs_parent: 35.7
provenance:
  codeRef: {path: tabletop_rl/rl/search.py}
  params: {test: "one seat's look-ahead sees the others' real hidden cards"}
  tags: [search, hidden information]
---

## Why
Better guesses of the others' tickets made Ticket to Ride's bot stronger (ttr-05). Before doing the same elsewhere: how much
could perfect guesses give?

## Method
In a test-only build, one seat's look-ahead plays its copies with the others' real hidden cards. Cards still to be drawn are
shuffled as usual. The other seats think ahead as on the site, with the same network and settings.
Such a bot cheats, so it never goes on the site.

## Result
| Game | Wins of the seat that sees | Even | Games |
|---|---|---|---|
| Splendor, 3 players | 32.2% +/- 2.6 | 33.3% | 1,200 |
| Ticket to Ride, 3 players (guessing as in ttr-05) | 35.6% +/- 2.7 | 33.3% | 1,200 |
| 7 Wonders, 3 players | 36.3% +/- 2.2, then 35.2% +/- 1.9 on new games | 33.3% | 1,800 + 2,400 |
| Dominion, 2 players | 49.8% +/- 0.8 | 50% | 3,000 |
| Catan, 3 players | 33.6% +/- 3.0 | 33.3% | 720 |

## Interpretation
7 Wonders would gain about two points (35.7% over both runs) with perfect guesses, and real ones would give less. The others
show no clear gain, though Catan's and Ticket to Ride's margins leave room for a few points. Better guessing isn't the next
thing to work on. This measures the site's short look-ahead: a network that can use the hidden cards, or a deeper search, might
gain more. Wingspan wasn't tested, because its engine has no such look-ahead for matches.
