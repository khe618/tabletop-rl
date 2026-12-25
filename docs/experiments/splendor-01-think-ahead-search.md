---
title: "Thinking ahead in Splendor: 64% first places against the same bot without it"
status: confirmed
folder: Splendor bot
metrics:
  win_vs_v1: 63.9
  train_minutes: 0
provenance:
  params: {sims: 32, top: 5, horizon: "end of game", eta: 40, network: "splendor-v1"}
  tags: [splendor, search, mirror-descent]
---

## Hypothesis
Looking ahead gave the 7 Wonders bot its largest gain, so it should help Splendor too.

## Method
On each turn, up to 5 moves the network gives at least 2% are played out with the network in every seat, on the
same random redeals of what the player can't see (the decks, and cards others reserved blind). One seat thinks
ahead, two copies of splendor-v1 don't; 33.3% is equal. Time is per searched move on one core.

## Result
| Samples | Play on until | eta | First places | Games | Time |
|---|---|---|---|---|---|
| 8 | end of game | 15 | 54.6% +/- 3.1 | 960 | 21 ms |
| 32 | end of game | 15 | 59.6% +/- 4.4 | 480 | 63 ms |
| 32 | end of game | 40 | 63.9% +/- 4.3 | 480 | 66 ms |
| 32 | 2 more own moves, then value network | 15 | 55.1% +/- 4.4 | 480 | 12 ms |
| 32 | next own move, then value network | 15 | 45.8% +/- 4.4 | 480 | 5 ms |

Against two planner bots, 8 samples to the end win 80.0% +/- 2.5; the network alone wins 70.9% +/- 1.1.

## Interpretation
As large a gain as in 7 Wonders. Stopping early costs much less than it did there (32 samples and 2 own moves
gave 44.8% in 7 Wonders), so Splendor's value network is good enough to save five sixths of the time.

## Limits
480 games can't rank the 32-sample rows closely. The search assumes that others play like this network. It
runs on the Rust engine, which the site doesn't use for Splendor yet. Not tested against people.
