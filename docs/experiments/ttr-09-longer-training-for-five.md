---
title: "Ticket to Ride 9: longer training for five players"
status: confirmed
folder: Ticket to Ride bot
metrics:
  win_vs_parent: 31.9
  games_trained: 561152
  train_minutes: 165
provenance:
  codeRef: {path: tabletop_rl/rl/train.py}
  params: {start: ttr3-5p, games_per_iter: 4096, epochs: 1, ent_coef: 0.003, lr: "2e-4 for 110 minutes, 6e-5 for 55", cpu_cores: 4}
  tags: [ticket_to_ride, player-counts]
---

## Why
ttr3-5p had learned from 74,000 games, the fewest of all the bots on the site. Better judgment alone
([ttr-08](ttr-08-better-judgment-for-five.md)) gave no clear gain, so its moves had more to learn.

## Method
The same self-play training goes on from ttr3-5p, with twice the games per update, and a match against ttr3-5p after
every 55 minutes. One seat of the new bot plays against four of the old one, so even is 20%.

## Result

| Trained for | Learning rate | First places against ttr3-5p | Games |
|---|---|---|---|
| 55 minutes | 2e-4 | 25.9% +/- 0.7 | 14,100 |
| 110 minutes | 2e-4 | 29.1% +/- 0.7 | 14,100 |
| **165 minutes** (ttr3-5p-v2) | 6e-5 | **31.9% +/- 0.8** | 14,100 |

Thinking ahead as on the site, on both sides: **30.3% +/- 2.6** of 1,200 games.

Against scripted bots, without thinking ahead: 80.0% +/- 1.7 against four builders (ttr3-5p: 74.0%) and 96.7% +/- 0.8
against four sprinters (94.4%), 2,100 games each.

## Interpretation
Plain training was what this bot lacked, and it hadn't stopped improving: after the last 55 minutes it beat the version
before them in 23.0% +/- 0.7 of 14,100 games.

## Next
The bots for two (156,000 games) and four players (133,000) are nearly as young. The same training should help them.
