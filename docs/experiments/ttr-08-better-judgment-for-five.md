---
title: "Ticket to Ride 8: a better judge of positions for five players"
status: inconclusive
folder: Ticket to Ride bot
metrics:
  win_vs_parent: 20.5
provenance:
  codeRef: {path: tabletop_rl/rl/value_train.py}
  params: {start: ttr3-5p, lr: 5e-4, minibatch: 2048, steps: 10000, hold: 1.0, minutes: 45, keep: 0.019}
  tags: [ticket_to_ride, value]
---

## Hypothesis
Training only the value, with the moves held in place, made the Splendor bot for two stronger
([splendor-14](splendor-14-better-judgment-for-two.md)). Among the bots that use the network's guess while thinking
ahead, the one for Ticket to Ride with five players misses the most late in the game, so it should gain too.

## Method
486,400 games of ttr3-5p against itself, with 2.5 million positions kept. A twentieth of the games is held back, and
the weights that judge those best are kept.

## Result
The squared error on games it never saw fell from 0.446 to 0.435, about 3%.

| Thinking, both sides | First places (even is 20%) | Games |
|---|---|---|
| none | 19.0% +/- 0.8 | 9,900 |
| 16 deals, 3 own moves (the site) | 20.5% +/- 1.6 | 2,400 |

## Interpretation
No clear gain. The guess improved only a little, and holding the moves cost some strength without thinking ahead. This
bot has learned from only 74,000 games, so its moves probably have more to gain than its guess. The live bot stays.

## Next
Longer ordinary training for five players.
