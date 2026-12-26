---
title: "Dominion: training only on card sets made for combos finds no combo deck"
status: rejected
folder: Dominion bot
metrics:
  win_vs_parent: 50.1
provenance:
  codeRef: {path: tabletop_rl/rl/train.py}
  params: {ent_coef: 0.1, ent_coef_final: 0.004, minutes: 45, players: 2, kingdoms: combo}
  tags: [dominion, ppo, kingdoms]
---

## Why
dominion-v1 hardly buys Chapel or Village. Is that because such decks are weak against it, or because they are hard to learn?

## Method
Combo card sets: always Chapel, then one of Village and Festival, two of Smithy, Laboratory, Council Room and Library, one of
Market, Festival, Militia and Merchant, and five others at random. A two-player network was trained only on those from nothing,
with the time and settings of the high-entropy run in dominion-entropy.md (45 minutes, seed 1, 478,720 games). All matches here
play every deal from both seats, with the likeliest move and no look-ahead.

Then a direct test of Chapel: a bot made to buy one in its first turns, against the same bot left alone, on the same card sets.

## Result
| Trained on combo card sets, against | Card sets | Wins (16,000 games) |
|---|---|---|
| the same training on all card sets | combo | 50.1% +/- 0.7 |
| dominion-v1 (longer training) | combo | 47.8% +/- 0.7 |
| the same training on all card sets | any | 48.8% +/- 0.7 |

It plays another style, but not a combo one. Share of players who bought the card when they could, against the network trained on
all card sets: Militia 24% (91%), Poacher 16% (83%), Sentry 12% (70%), Smithy 67% (29%), Library 51% (22%), Festival 49% (30%),
Chapel 1% (2%), Village 0% (2%).

| Made to buy an early Chapel | It decides what to trash | Trashing by hand-written rules |
|---|---|---|
| bigmoney | - | 37.1% to 45.6% (7 versions) |
| dominion-v1 | 42.2% +/- 1.1 | 34.6% to 41.0% (10 versions) |
| trained on combo card sets | 39.3% +/- 1.1 | 32.7% to 36.2% (4 versions) |

4,000 games each (+/- 1.5) in the last column.

## Interpretation
Practice on the right card sets isn't what was missing, and simply adding a Chapel to these ways of playing loses. This doesn't
show that Chapel decks are weak: a strong one changes every later purchase too, and nothing here played such a deck well. Finding
one would need good examples of the whole plan to learn from. One seed.
