---
title: "Dominion: three times the entropy coefficient ends at the same strength"
status: rejected
folder: Dominion bot
metrics:
  win_vs_parent: 50.0
provenance:
  codeRef: {path: tabletop_rl/rl/train.py}
  params: {ent_coef: 0.1, ent_coef_final: 0.004, minutes: 45, players: 2}
  tags: [dominion, ppo, entropy]
---

## Why
dominion-v1 hardly buys Chapel or Village. A paper on policy gradient methods in imperfect-information games
(arXiv:2502.08938) found entropy coefficients of 0.05 to 0.2 best on average, on five small two-player games; ours start
at 0.03 or lower. More randomness might keep such plans in play until the network has learned to use them.

## Method
Two-player Dominion from an untrained network with dominion-v1's settings, seed 1, the same four cores, one run after the
other: 25 minutes with the coefficient falling to 0.006 by update 350, then 20 minutes at 0.006 to 0.004 with a learning rate
of 4e-4. Only the start differs: 0.03 or 0.1. Players take their likeliest move.

## Result
| | Start 0.03 | Start 0.1 |
|---|---|---|
| Games trained, 25 min / 45 min | 256,512 / 465,920 | 185,856 / 386,560 |
| Against the other, 25 min | 49.3% | 50.7% +/- 0.8 |
| Against the other, 45 min | 50.0% | **50.0% +/- 0.4** (48,000 games) |

Share of players who bought the card at least once when they could, in 1,500 games of each network against itself:

| Card | 0.03, 25 min | 0.1, 25 min | 0.03, 45 min | 0.1, 45 min |
|---|---|---|---|---|
| Chapel | 0% | 3% | 2% | 1% |
| Village | 0% | 2% | 0% | 2% |
| Harbinger | 0% | 16% | 0% | 9% |
| Throne Room | 0% | 8% | 0% | 2% |
| Witch | 100% | 100% | 100% | 100% |

## Interpretation
The higher coefficient did keep more cards in play, but they faded again as it fell, and nothing was gained. The usual
setting stays for Dominion. This is one seed and one game. It doesn't show whether decks built on Chapel or Village are
weak or only hard to learn; a network trained just to beat this one, in kingdoms made for them, would.
