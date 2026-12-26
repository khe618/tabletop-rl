---
title: "The long run's newer two-player network with the same extra practice"
status: confirmed
folder: Wingspan bot
metrics:
  win_vs_parent: 52.6
provenance:
  codeRef: {path: tabletop_rl/games/wingspan/search.py}
  params: {start: round 2362 of Wingspan 3, plain_games: 606000, lr: 0.0001, deals: 16, turns_ahead: 4, eta: 100}
  tags: [wingspan, value]
---

## Hypothesis
Round 2362 of Wingspan 3, given the step of Wingspan 7 (606,000 plain games to learn from), beats the bot live since PR 69, which is round 1715 with that step.

## Method
Same recipe with new games played by round 2362. Then 1,760 games against the live bot, every deal from each seat, both thinking ahead with the site's settings. Rule set before the match: it replaces the live bot if the 95% range is clear of 50%.

## Result
The value's squared error on unseen games fell from 0.588 to 0.569, as much as the first time. Against the live bot it won **52.6% +/- 2.0** of 1,760 games, by 0.43 +/- 0.44 points on average. Without thinking ahead it wins 90.0% against greedy (89.3% for the live bot) and 92.4% against eggs (91.3%), 10,000 games each.

## Interpretation
A small gain that meets the rule. The lead in points is on the edge of chance. It took about 650 more rounds, or 11 hours, of look-ahead training, so more of the same is worth about two or three wins in a hundred each time at most.
