---
title: "What the bot's play says about 7 Wonders: replaying deals with one choice changed"
status: confirmed
folder: 7 Wonders bot
provenance:
  params: {agent: models/v2/latest.npz, play: "likeliest move, no look-ahead", script: scripts/wonders_study.py}
  tags: [7-wonders, self-play, analysis]
---

## Method
The site's network in all three seats, always its likeliest move, so a deal replays identically until one
choice is forced. About 1.3 million games. Numbers are points of win rate, with 95% margins.

## Result: experiments (same deals, one change)
| Change | Effect |
|---|---|
| First card Timber Yard, against an average card of the hand | +16.8 +/- 0.6 |
| First card Clay Pit | +12.3 +/- 0.6 |
| First card of Age II Caravansery | +18.5 +/- 1.3 |
| Burying a science card, not another, when the next player has 4+ science symbols | +6.1 +/- 1.4 (2,066 deals) |
| Science card at the start of Age III with none / 5 or more already | -13.6 +/- 0.6 / +11.8 +/- 1.6 |
| Never building wonder stages / brown / red / blue | -21.6 / -16.4 / -16.3 / -15.4 (+/- 0.8) |
| Never building yellow / purple / green / grey | -11.7 / -10.9 / -8.8 / -5.1 (+/- 0.7) |

## Result: one seat changed on 18,000 deals (`scripts/wonders_probe.py`)
| Change | Effect |
|---|---|
| First wonder stage as soon as affordable / not before Age II / not before Age III | -10.9 / -1.2 / -17.2 (+/- 0.7) |
| No red cards in Age I / II / III | -7.5 / -9.4 / -5.2 (+/- 0.7) |
| Rivals can't see the seat's science / army | +9.0 / +8.1 (+/- 0.7) |
| Rivals see 3 science cards / 4 shields that aren't there | -2.4 / +2.8 (+/- 0.7) |
| Its view scrambled: both cities / card memory / rivals' scores / rivals' coins | -20.8 / -3.4 / -0.3 / +0.3 (+/- 0.8 or less) |
| Extra at the start: 1 coin / Timber Yard, in victory points | 0.8 / 5.7 |

Burying science (2,066 deals) moves the scientist by -13.8, the player who buries by +6.1 and the third player by +7.7.

## Result: patterns in 60,000 finished games (not causal)
- Babylon on your left: you win 26.0%. On your right: 37.9%. Hands go left in Ages I and III.
- Exactly one player builds six or more science cards in 80% of games. The same cards split at random: 9%.
- Wonders win from 53% (Halikarnassos, night) to 22% (Olympia, night).

## Result: inside the network (`scripts/wonders_next.py`, `scripts/wonders_concepts.py`)
- Science shown on the right raises the chance of dumping science from 37% to 70% in Age II, and on the left from 47% to 50%. In Age III the left matters more (32% to 53%, against 41% to 52%).
- The inner change this causes is alike across Ages for the same side (cosine 0.81 to 1.0), not for the same place in passing order (0.37 at most).
- Adding the "right" change from Age III in Age II moves dumping by +22.7 points, "left" by +4.3, the largest of 200 random changes by 9.2. In Age III the effects are weaker and less clear (+7.5 and +8.7, random up to 8).
- Negative: linear probes for "the next player will be a scientist" do no better on the inner numbers than on the input, and steering along them does no more than a random direction.
- Negative: over 72,000 first picks, no card is regularly undervalued by the bot.
- The build weights of 72% of cards are closest to a card of the same colour; chance is 14%.

## Limits
One bot against itself, not tested against strong people. The bans are sudden: it never trained with them.
On one opening hand (seed 503) it is 92% sure of Scriptorium, which wins 9.9% against Timber Yard's 23.0%.
With the site's look-ahead (8 samples, eta 15) it takes Timber Yard in 73 of 110 tries. Over 24 replayed opening hands
(1,000 games a card) the network alone clearly missed the best card twice, by 12.2 +/- 3.1 and 5.2 +/- 3.1 points.

## Next
Train on opening hands the network misjudges. Check whether Olympia is weak or only badly played.
