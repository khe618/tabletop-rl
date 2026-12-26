---
title: "Does thinking ahead while playing make the live two-player bot stronger?"
status: confirmed
folder: Wingspan bot
metrics:
  win_vs_parent: 74.1
provenance:
  codeRef: {path: tabletop_rl/games/wingspan/search.py}
  params: {bot: wingspan-v1, deals: 16, turns_ahead: 4, top: 5, min_prob: 0.02, eta: 100}
  tags: [wingspan, search]
---

## Hypothesis
Trying the likeliest answers out in copies of the game with the hidden cards redealt, before answering, beats the same network (wingspan-v1) answering at once.

## Method
One seat thinks ahead and the others play the same network as it is on the site. Every deal is played from each seat. Each of up to five answers that the network gives 2% or more is played on in the same redealt copies of the game, with the network in all seats, until the player's own turn some turns later. There the network's value says who is ahead. Every question is searched, not only the choice of the turn's action. The settings were compared on one set of deals and the chosen one replayed on new ones.

## Result
```lode-chart
{"type":"interval","title":"More deals and four turns ahead work best","caption":"Two players, 50% is even. 180 to 204 games a row, 168 with 16 deals at eta 40, 96 with eight answers and 108 with 16 or 32 deals at eta 100. Ranges are 95%. Settings are deals per answer, own turns ahead, eta.","y":{"label":"Games won (%)"},"lines":[{"y":50,"label":"Even"}],"highlight":["16 deals, 4 turns, eta 100"],"series":[{"name":"Won","data":[["8 deals, 1 turn, eta 15",61.8,56.3,67.3],["8 deals, 2 turns, eta 15",62.2,57.4,67.0],["8 deals, 2 turns, eta 15, not eggs or payments",60.9,55.1,66.7],["8 deals, 2 turns, eta 40",65.1,60.1,70.1],["8 deals, 4 turns, eta 15",66.4,60.5,72.3],["8 deals, 4 turns, eta 40",68.1,62.9,73.3],["8 deals, 4 turns, eta 40, ten answers",70.6,64.9,76.3],["8 deals, 4 turns, eta 100",70.6,64.9,76.3],["8 deals, 8 turns, eta 40",70.3,64.7,75.9],["16 deals, 4 turns, eta 40",74.7,69.1,80.3],["16 deals, 4 turns, eta 100, eight answers",72.9,65.4,80.4],["16 deals, 4 turns, eta 100",73.1,66.0,80.2],["32 deals, 4 turns, eta 100",76.4,69.8,83.0]]}]}
```

On new deals, 16 deals and 4 turns won **74.1% +/- 3.8** of 432 games, by 7.4 +/- 1.0 points on average. Doubling the deals again takes twice as long for a gain too small to see here.

Larger tables get less, because a person waits for every bot and every seat is played in every copy:

| Players | Even | Deals, turns ahead | First places | Games |
|---:|---:|---|---:|---:|
| 2 | 50% | 16, 4 | 74.1% +/- 3.8 | 432 |
| 3 | 33.3% | 8, 3 | 59.4% +/- 5.0 | 240 |
| 4 | 25% | 8, 2 | 47.9% +/- 5.9 | 192 |
| 5 | 20% | 8, 1 | 34.7% +/- 6.4 | 150 |
| 5 | 20% | 8, 2 | 33.8% +/- 7.5 | 120 |

A searched question takes 0.05 to 0.13 seconds of one core natively at these settings. In a real browser page on a busy 4-core machine, one bot's turn took 0.1 to 3 seconds, and the turns of four bots together 0.3 to 5.

## Interpretation
Thinking ahead gains far more than the training since wingspan-v1 has so far (52.6% against it after 17 hours). The differences between neighbouring settings are within the noise; that thinking ahead helps is not. All of this is against the network itself, not against people. Rooms with friends think on the server, with 8 deals at most (70.6% with two players, on the deals used to choose). Slowed to 15% of a core, like that server, a question took 0.5 to 0.8 seconds and at most 1.2, within its limit of 1.5.

The bots for 3, 4 and 5 players were trained further before this went live. Thinking ahead gains as much with them: 57.2% +/- 5.3, 46.7% +/- 6.7 and 32.9% +/- 7.2 first places against themselves without (180, 180 and 120 games).

## Next
Put a stronger network under the same search once "Wingspan 3" has one, and guess the opponents' bonus cards from what they have built, which helped in Ticket to Ride.
