---
title: "A value network that sees all hands barely predicts better: 0.3% lower error"
status: rejected
folder: 7 Wonders bot
metrics:
  value_mse: 0.5155
provenance:
  params: {games: 163840, start: "v2a iteration 2000", idea: "PerfectDou, arXiv 2203.16406"}
  tags: [7-wonders, asymmetric-critic]
---

## Hypothesis
A training-only value network that sees every hand gives much less noisy feedback, as in PerfectDou.

## Method
1. In training: a fresh residual value network (768 wide, 2 blocks), 4 passes over each batch.
2. Offline: 163,840 self-play games of v2a iteration 2000, one pass, error always measured on games not
   yet trained on. Networks started from the bot's own value network, or from nothing.

## Result
| Value network (mean of games 143,000 to 164,000) | Squared error on new games |
| --- | --- |
| The bot's own, unchanged | 0.5171 |
| Trained further, own view only | 0.5166 |
| Trained further, all hands | 0.5155 |
| From nothing, all hands | 0.5725 |

In training, the fresh network memorised its batch (0.06 on seen games, 0.63 on new ones), so that run was
stopped after 22 iterations.

## Interpretation
The other hands explain almost none of the remaining uncertainty; future deals and the others' play do. By
turn 4 every hand has passed through the bot's own hands anyway. Also: value networks here overfit quickly.

## Next
Reduce noise in other ways: compare moves on identical deals (search), shorter credit horizon (lambda).
