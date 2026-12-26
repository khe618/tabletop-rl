---
title: "Splendor for four: a better judge of positions"
status: inconclusive
folder: Splendor bot
metrics:
  win_vs_parent: 26.4
provenance:
  codeRef: {path: tabletop_rl/rl/value_train.py}
  params: {start: splendor-4p-v1, lr: 1e-3, minibatch: 2048, steps: 16000, hold: 1.0, minutes: 38, keep: 0.015}
  tags: [splendor, value]
---

## Hypothesis
Training only the value, with the moves held in place, made the bot for two stronger
([splendor-14](splendor-14-better-judgment-for-two.md)). The bot for four should gain too.

## Method
1.5 million games of splendor-4p-v1 against itself, 2.9 million positions kept, and a twentieth of the games held back.

## Result
The squared error on games it never saw fell from 0.406 to 0.398, about 2%. For two players the gain was larger.

| Thinking, both sides | First places (even is 25%) | Games |
|---|---|---|
| none | 24.8% +/- 0.6 | 20,100 |
| 16 deals, 3 own moves (the site) | 26.4% +/- 1.6 | 3,024 |

## Interpretation
Perhaps a small gain, but not a clear one, so the live bot stays. The guess for two players had the most room, as the
[prediction check](bots-know-who-is-winning.md) said. The bot for three misses less still, so it wasn't tried.
