---
title: "Two-player Splendor: a better judge of positions wins more"
status: confirmed
folder: Splendor bot
metrics:
  win_vs_parent: 55.8
  win_vs_planner_2p: 98.8
provenance:
  codeRef: {path: tabletop_rl/rl/value_train.py}
  params: {start: splendor-2p-v1, lr: 1e-3, minibatch: 2048, steps: 28000, hold: 1.0}
  tags: [splendor, value]
---

## Hypothesis
The site's bot looks some of its own moves ahead and then asks the network who is ahead. For two players that guess
missed more than in any other game where the bot depends on it
([how well does each bot know who is winning?](bots-know-who-is-winning.md)). Teaching only the guess should make the
bot stronger, even with the same moves in mind.

## Method
The network of splendor-2p-v1 plays itself without learning. The value then learns what happened, and the moves are
held in place. Two kinds of lessons, each from 12 minutes of play on 4 cores (for this comparison, 3,000 steps without holding the moves):

- 188,000 positions, each played on 16 times with hidden cards dealt anew, and the average result
- 2.1 million positions from 880,000 ordinary games, each with that game's one result

"Agreement" is the correlation of the guess with what the average result would be if a position were played on forever,
on 16,742 positions from other games (32 play-outs each).

## Result

| Value | Agreement |
|---|---|
| splendor-2p-v1 | 0.815 |
| averages of 16 play-outs | 0.824 |
| single results, same time | 0.839 |
| single results, moves held, 8,000 steps | 0.841 |
| the same, then 20,000 steps on 3.5 million games (**splendor-2p-v2**) | 0.863 |

Matches against splendor-2p-v1 with the same thinking on both sides, on new seeds (even is 50%):

| Bot | Thinking | First places | Games |
|---|---|---|---|
| after 8,000 steps | none | 49.6% +/- 0.5 | 39,900 |
| after 8,000 steps | 16 deals, 3 own moves (the site) | 53.1% +/- 2.2 | 2,016 |
| after 8,000 steps | 64 deals, 6 own moves | 52.1% +/- 2.9 | 1,152 |
| **splendor-2p-v2** | 16 deals, 3 own moves (the site) | **55.8% +/- 2.2** | 2,016 |
| **splendor-2p-v2** | 64 deals, 6 own moves | **54.1% +/- 2.2** | 1,920 |

A first look at the bot after 8,000 steps gave 56.8% +/- 3.5 in 768 games, which flattered it. Against the scripted
planner, splendor-2p-v2 comes first in 98.8% +/- 0.6 of 1,200 games.

## Interpretation
The bot's first ideas didn't get better (49.6% without thinking ahead), so the gain comes from judging what it sees when
it thinks ahead. Playing positions out many times isn't worth its time: many different games teach more than a few
positions known well. The gain is smaller with deeper thinking, which leans less on the guess.

The guess was still improving when training ended, so more of the same should give more.

## Next
The same training gave no clear gain for Splendor with four (splendor-15) or Ticket to Ride with five (ttr-08).
