# How well does each bot know who is winning?

## Hypothesis

A bot's network also says how the game will go. Comparing that guess with real results by stage of the game should show which bot has the most left to learn, and where.

## Method

`scripts/prediction_check.py` plays games of each live network against itself and picks one decision from each fifth of each game. From there the game is played on 16 times (Carcassonne 8) with everything the player can't know dealt anew. Carcassonne's network judges the position a turn ends in, before the next tile is drawn, so there the play-outs start from that position. The average says how good the position really was, so luck and mistakes can be told apart. The first number in the table is the guess's correlation with the real result. The second is the same with the play-outs' average known too. The gap is what the network could have known and didn't.

Games: Azul, Dominion and Splendor 1,600; Ticket to Ride and 7 Wonders 1,200; Wingspan and Catan 600; Patchwork 400; Carcassonne 280. With only 8 play-outs, Carcassonne's gaps are a little understated. Twice the standard error of a correlation is about 0.03 to 0.05 (0.1 for Carcassonne and Catan early on).

## Result

| Game, players | first fifth | second | third | fourth | last fifth |
|---|---|---|---|---|---|
| 7 Wonders, 3 | 0.33 to 0.38 | 0.44 to 0.49 | 0.51 to 0.62 | 0.66 to 0.77 | 0.77 to 0.93 |
| 7 Wonders, 4 | 0.40 to 0.45 | 0.49 to 0.56 | 0.57 to 0.68 | 0.70 to 0.78 | 0.78 to 0.92 |
| 7 Wonders, 5 | 0.52 to 0.56 | 0.65 to 0.68 | 0.72 to 0.78 | 0.76 to 0.82 | 0.83 to 0.94 |
| 7 Wonders, 6 | 0.47 to 0.51 | 0.60 to 0.63 | 0.68 to 0.73 | 0.76 to 0.81 | 0.83 to 0.93 |
| 7 Wonders, 7 | 0.44 to 0.50 | 0.58 to 0.62 | 0.65 to 0.73 | 0.72 to 0.79 | 0.83 to 0.91 |
| Splendor, 2 | 0.06 to 0.11 | 0.22 to 0.32 | 0.38 to 0.47 | 0.57 to 0.65 | 0.72 to 0.84 |
| Splendor, 3 | 0.15 to 0.17 | 0.38 to 0.43 | 0.51 to 0.57 | 0.62 to 0.68 | 0.76 to 0.86 |
| Splendor, 4 | 0.17 to 0.24 | 0.39 to 0.46 | 0.54 to 0.59 | 0.64 to 0.72 | 0.78 to 0.89 |
| Azul, 2 | 0.09 to 0.10 | 0.22 to 0.25 | 0.38 to 0.41 | 0.54 to 0.62 | 0.76 to 0.86 |
| Azul, 3 | 0.20 to 0.21 | 0.30 to 0.34 | 0.45 to 0.50 | 0.60 to 0.66 | 0.74 to 0.87 |
| Azul, 4 | 0.19 to 0.21 | 0.34 to 0.36 | 0.48 to 0.52 | 0.62 to 0.69 | 0.74 to 0.88 |
| Ticket to Ride, 2 | 0.34 to 0.34 | 0.37 to 0.37 | 0.39 to 0.40 | 0.45 to 0.48 | 0.58 to 0.65 |
| Ticket to Ride, 3 | 0.36 to 0.36 | 0.39 to 0.39 | 0.42 to 0.42 | 0.47 to 0.50 | 0.66 to 0.73 |
| Ticket to Ride, 4 | 0.36 to 0.38 | 0.42 to 0.42 | 0.41 to 0.43 | 0.50 to 0.57 | 0.70 to 0.78 |
| Ticket to Ride, 5 | 0.38 to 0.38 | 0.36 to 0.36 | 0.39 to 0.43 | 0.51 to 0.63 | 0.74 to 0.84 |
| Catan, 3 | 0.21 to 0.32 | 0.44 to 0.50 | 0.58 to 0.62 | 0.68 to 0.71 | 0.81 to 0.85 |
| Catan, 4 | 0.24 to 0.33 | 0.47 to 0.52 | 0.55 to 0.60 | 0.65 to 0.70 | 0.76 to 0.84 |
| Wingspan, 2 | 0.49 to 0.52 | 0.67 to 0.70 | 0.75 to 0.79 | 0.79 to 0.85 | 0.86 to 0.90 |
| Wingspan, 3 | 0.44 to 0.48 | 0.61 to 0.67 | 0.71 to 0.76 | 0.76 to 0.83 | 0.81 to 0.89 |
| Wingspan, 4 | 0.49 to 0.54 | 0.68 to 0.75 | 0.74 to 0.82 | 0.78 to 0.86 | 0.85 to 0.92 |
| Wingspan, 5 | 0.42 to 0.48 | 0.68 to 0.74 | 0.75 to 0.83 | 0.81 to 0.88 | 0.88 to 0.94 |
| Carcassonne, 2 | 0.24 to 0.26 | 0.38 to 0.38 | 0.54 to 0.54 | 0.67 to 0.67 | 0.82 to 0.84 |
| Carcassonne, 3 | 0.13 to 0.13 | 0.38 to 0.38 | 0.53 to 0.53 | 0.62 to 0.63 | 0.81 to 0.86 |
| Carcassonne, 4 | 0.27 to 0.27 | 0.34 to 0.34 | 0.36 to 0.39 | 0.56 to 0.56 | 0.76 to 0.80 |
| Carcassonne, 5 | 0.23 to 0.24 | 0.19 to 0.20 | 0.39 to 0.40 | 0.48 to 0.50 | 0.77 to 0.84 |
| Dominion, 2 | 0.30 to 0.32 | 0.44 to 0.45 | 0.55 to 0.56 | 0.67 to 0.68 | 0.78 to 0.80 |
| Dominion, 3 | 0.32 to 0.33 | 0.49 to 0.52 | 0.58 to 0.60 | 0.66 to 0.68 | 0.78 to 0.82 |
| Dominion, 4 | 0.23 to 0.25 | 0.38 to 0.42 | 0.50 to 0.55 | 0.61 to 0.64 | 0.74 to 0.80 |
| Patchwork, 2 | 0.30 to 0.37 | 0.45 to 0.47 | 0.58 to 0.63 | 0.69 to 0.73 | 0.85 to 0.90 |

- No bot is broken: every guess is at its best at the end of the game, and none is badly exaggerated late in the game.
- **7 Wonders, 3 and 4 players:** the largest gaps in the second half (0.77 against 0.93 in the last fifth with three). The site's bot plays games out to the end when it thinks ahead, so it doesn't use this guess for its moves.
- **Splendor, 2 players:** the largest gap early on and midway among the bots whose moves do depend on the guess (they look 3 own turns ahead and then ask the network). In the second fifth it has 0.22 where 0.32 was possible.
- **Ticket to Ride, 5 players:** 0.51 against 0.63 in the fourth fifth. This bot asks its network too. With 2 and 3 players the play-outs disagree with the network as much, but part of that is only how hidden tickets were dealt, not knowledge.
- **Azul:** a gap of 0.10 to 0.14 in the last fifth. Its search sees to the end of the round, which covers much of that.
- **Dominion** and **Carcassonne** for two have the least left to learn (at most 0.02), then Patchwork and Wingspan for two.

## Interpretation

The play-outs are right where they differ from the guess: a difference of 1 moves the real result by about 1 in every game but Ticket to Ride with 2 and 3 players (0.5 to 0.8). So the gaps are real knowledge.

A better guess is not yet a stronger bot. It should help most where thinking ahead stops early and asks the network: Splendor, Ticket to Ride, Wingspan, Azul, Patchwork and Carcassonne. Azul's and Patchwork's networks learned from games in which both sides search, and the play-outs here don't, which makes them look slightly worse than they are.

## Next

Two-player Splendor's network got a better guess and wins more with it: [splendor-14](splendor-14-better-judgment-for-two.md).
Ticket to Ride with 5 players [gained nothing clear](ttr-08-better-judgment-for-five.md) from the same training.

The table is of the bots that were live on the morning of 2026-12-26.

Run it again: `python scripts/prediction_check.py models/splendor-2p-v2/latest.npz --games 1600`.
