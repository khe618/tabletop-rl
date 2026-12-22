---
title: "Playing moves out to the end before choosing: 54% first places against the same bot without it"
status: confirmed
folder: 7 Wonders bot
metrics:
  win_vs_v1: 52.7
  win_vs_parent: 54.1
provenance:
  params: {sims: 32, horizon: "end of game", eta: 15, top: 5, network: "v2a iteration 2000"}
  tags: [7-wonders, search, mirror-descent]
---

## Hypothesis
The network's instinct leaves strength unused that a little calculation at play time can recover.

## Method
For each card choice, take up to 5 moves the network gives at least 2%. Redeal everything the player can't
see, play each move out with the network in all seats, on the same deals for every move, and shift the
probabilities towards better averages (one mirror-descent step, after arXiv 2304.13138). One searching seat
against two copies without search; 33.3% is equal.

Fairness: tests check that copies look identical to the player. Redealt hands match the true ones no more
often than hands redealt repeatedly (Age 3 turn 1, 2,500 games: difference -0.0035 +/- 0.0071).

## Result
| Samples | Play on until | eta | First places | Games |
| --- | --- | --- | --- | --- |
| none | - | - | 33.1% +/- 1.7 | 3,000 |
| 32 | next own move, then value network | 15 | 34.6% +/- 1.7 | 3,000 |
| 16 | 2 more own moves | 8 | 42.1% +/- 1.8 | 3,000 |
| 32 | 2 more own moves | 15 | 44.8% +/- 1.8 | 3,000 |
| 64 | 2 more own moves | 15 | 44.7% +/- 1.8 | 3,000 |
| 32 | end of game | 15 | 54.1% +/- 1.8 | 3,000 |
| 32 | end of game | 40 | 55.2% +/- 3.2 | 900 |
| 96 | end of game | 30 | 57.1% +/- 3.2 | 900 |

Against v1 iteration 1700 (the bot on the site), 1,500 games each: 37.1% without search, 47.3% with 8
samples to the end, 52.7% with 32.

## Interpretation
By far the largest gain so far, and not just from knowing the opponent: it carries over to v1. Stopping early
and asking the value network throws much of it away, so the value network is the weak part.

## Next
Measure time per move on an ordinary processor before proposing it for the site. Not tested against people.
