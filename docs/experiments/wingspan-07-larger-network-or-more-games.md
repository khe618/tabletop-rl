---
title: "Does a larger two-player network learn more from the same games?"
status: confirmed
folder: Wingspan bot
metrics:
  win_vs_parent: 54.6
provenance:
  codeRef: {path: tabletop_rl/games/wingspan/search.py}
  params: {start: round 1715 of Wingspan 3, plain_games: 606000, rows_per_game: 18, lr: 0.0001, deals: 16, turns_ahead: 4, eta: 100}
  tags: [wingspan, network size, value]
---

## Hypothesis
Wingspan 3 is levelling off because its network (512 wide, 3 blocks) is too small.

## Method
Round 1715 was grown without changing what it computes: twice as wide, or twice as many blocks. All sizes trained on the same rows in the same order and were scored on unseen games by the squared error of the value (who will win). Two sets of games: 6,300 with look-ahead (learning moves and values), and 108,000 plain self-play games, which are some 100 times cheaper to make (learning values, with the moves held in place). The same size then trained on 606,000 plain games and played the live wingspan-v1 with both sides thinking ahead as on the site. Rule set before that match: it replaces the live bot if the 95% range is clear of 50%.

## Result
Change in the value's squared error on unseen games, lower is better:

| Network | 6,300 games | 108,000 games | 606,000 games |
|---|---:|---:|---:|
| Same size | -0.0039 +/- 0.0046 | -0.0145 +/- 0.0022 | -0.0183 +/- 0.0016 |
| Twice as wide | -0.0034 +/- 0.0049 | -0.0148 +/- 0.0022 | |
| Twice as many blocks | -0.0038 +/- 0.0046 | stopped early | |

The error starts at 0.41 on the first set (whose targets are partly averaged) and at 0.58 to 0.59 on the others, on different test games. The moves learned from the 6,300 games got slightly worse on unseen ones at every size, and the more so the larger the network. A twice as wide network takes about 2.5 times as long to train.

| Against wingspan-v1, both thinking ahead | Games won | Points ahead | Games |
|---|---:|---:|---:|
| Round 1715 | 51.9% +/- 1.9 | 0.70 +/- 0.43 | 1,912 |
| Round 1715 and 606,000 plain games | **54.6% +/- 1.9** | 1.34 +/- 0.45 | 1,760 |

Without thinking ahead the new network wins 89.3% against greedy (86.3% before) and 91.3% against eggs (90.3%), 10,000 games each.

## Interpretation
Size isn't the limit; the number of finished games to learn from is. Look-ahead training makes few games, and thinking ahead at the table leans on the value. The match against round 1715 itself wasn't played, so how much of the 54.6% comes from the plain games is only known roughly. One run each. Much longer training of a larger network wasn't tried.

These matches ran the networks in 16-bit arithmetic on both sides to save time.

## Next
The same step for the 3, 4 and 5 player bots, and repeating it after more look-ahead training.
