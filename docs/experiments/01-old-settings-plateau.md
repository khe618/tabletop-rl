---
title: "Old training settings stopped helping after about iteration 1400"
status: confirmed
folder: 7 Wonders bot
metrics:
  win_vs_v1: 33.5
  games_trained: 1730000
  train_minutes: 67
provenance:
  params: {hidden: [512, 512], lr: 3.0e-4, games_per_iter: 1024, minibatch: 4096, ent_coef: 0.01}
  tags: [7-wonders, ppo, baseline]
---

## Hypothesis
More training with the same settings still makes the bot stronger.

## Method
v1 at iteration 1820 played 9,000 games against two copies of each older version. 33.3% is equal.

## Result
| Opponent | First places |
| --- | --- |
| iteration 1800 | 32.9% |
| iteration 1700 (live on the site) | 33.5% |
| iteration 1400 | 33.5% |
| iteration 1000 | 35.0% |
| iteration 600 | 37.9% |
| military bot | 77.4% |

## Interpretation
Flat since about iteration 1400. This shows a plateau for these settings, not the bot's limit.

## Next
Smaller steps on larger batches (02).
