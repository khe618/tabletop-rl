---
title: "Does deeper or longer thinking make the live bots stronger, game by game?"
status: confirmed
folder: Inbox
provenance:
  codeRef: {path: tabletop_rl/rl/search.py}
  tags: [search]
---

## Method
One seat with changed look-ahead settings against the site's settings in every other seat, same network. Each deal is
played from every seat where the game's match tool allows it. A first match picks a setting, and a second on new seeds
decides.

"Own moves" is how many of its own later decisions a play-out follows before the network judges the position.

## What wins more

| Game | New setting (now) | Players | Wins | Even | Games |
|---|---|---|---|---|---|
| Azul | 3,200 positions (800) | 2 | 58.6% +/- 2.1 | 50% | 2,000 |
| | | 3 | 45.7% +/- 3.1 | 33.3% | 900 |
| | | 4 | 40.6% +/- 3.2 | 25% | 800 |
| Splendor | 64 deals, 6 own moves (16, 3) | 2, splendor-2p-v1 | 60.3% +/- 3.2 | 50% | 896 |
| | | 2, splendor-2p-v2 | 59.7% +/- 3.2 | 50% | 896 |
| | | 3 | 38.9% +/- 2.5 | 33.3% | 1,500 |
| | | 4 | 29.9% +/- 3.0 | 25% | 896 |
| 7 Wonders | 32 deals (8), always to the end | 3 | 38.5% +/- 2.2 | 33.3% | 1,800 |

Going further adds nothing clear. Azul with 8,000 positions against 3,200: 49.8% +/- 2.9 (two players) and
33.9% +/- 3.1 (three). Splendor with 12 own moves against 6, both with 64 deals: 34.7% +/- 3.1.

In Splendor neither change is enough alone: 6 own moves with 16 deals won 33.8% +/- 3.1, and 64 deals with 3 own moves
35.8% +/- 3.1 (900 games each, three players). Longer play-outs are noisier, so they need more deals.

## Wins more, but too slow for one worker

| Game | Setting (now) | Players | Wins | Even | Games |
|---|---|---|---|---|---|
| Catan | 32 deals, 15 own moves, eta 30 (8, 6, 15) | 3 | 40.7% +/- 3.5 | 33.3% | 600 |
| | | 4 | 31.9% +/- 2.6 | 25% | 960 |
| | 16 deals, 15 own moves, eta 30 | 4 | 31.5% +/- 3.6 | 25% | 480 |
| Carcassonne | 32 futures a move (8), planning tile and meeple in one go | 3 | 41.0% +/- 4.3 | 33.3% | 480 |
| Patchwork, first look | 72,000 positions (24,000) | 2 | 59.0% +/- 5.3 | 50% | 200 |

In a browser's engine a Catan decision then takes 1.2 s instead of 0.17 s, with about three searched decisions a turn.
Spending the later deals on the best moves only lost most of the gain (27.6% +/- 2.6) and saved no time.

## Several workers for one move
So the page shares each decision between two workers on phones and four on computers: each makes its own deals, and all
of them draw the same conclusion from the averages (`in_page.Bot.play`, `static/python.js`). In Chromium on the 4-core
cloud machine, milliseconds for the bots' moves at five tables from the middle of a game:

| Game | One worker | Two | Four |
|---|---|---|---|
| Carcassonne (8 futures from each worker) | 826, 1,835, 2,112, 2,521, 1,293 | 918, 1,914, 2,413, 2,701, 1,292 | 1,151, 2,442, 2,532, 2,663, 1,565 |
| Catan (one: today's setting; else 8 deals each, 15 own moves) | 16, 762, 201, 1,374, 1,240 | 35, 2,031, 432, 2,670+, 2,802+ | 39, 2,262+, 444, 2,911+, 2,761+ |
| Splendor (64 deals in all) | 540, 945, 1,489, 7, 299 | 275, 496, 781, 11, 157 | 211, 320, 437, 16, 141 |
| 7 Wonders (32 deals in all) | 2,282, 7, 821, 437, 8 | 1,434, 11, 271, 220, 13 | 650, 20, 158, 188, 16 |

"+": handed over the moves it had after 2.5 s, with more to come (some Carcassonne ones too).

## What doesn't, first look only

| Game | Setting (now) | Players | Wins | Even | Games |
|---|---|---|---|---|---|
| Dominion | 10 own moves (5) | 2 | 50.9% +/- 1.3 | 50% | 1,600 |
| | 256 deals (64) | 2 | 50.7% +/- 1.0 | 50% | 1,600 |
| | 256 deals, 10 own moves, eta 20 (10) | 2 | 51.6% +/- 1.4 | 50% | 1,600 |
| Ticket to Ride | 6 own moves (3) | 3 | 34.2% +/- 3.1 | 33.3% | 900 |
| | 64 deals (16), 6 own moves | 3 | 35.6% +/- 3.1 | 33.3% | 900 |
| 7 Wonders | 32 deals (8) | 4 | 27.5% +/- 2.9 | 25% | 896 |
| | | 5 | 20.0% +/- 2.6 | 20% | 900 |

## Time
Milliseconds a move with the browser's engines in Node on one core of the cloud machine (no phone was tried):

| Game | Players | Before: mean, slowest | After: mean, slowest |
|---|---|---|---|
| Azul | 2 | 11, 30 | 23, 91 |
| Azul | 3 | 16, 47 | 41, 154 |
| Splendor | 3 | 106, 181 | 745, 1,459 |
| Splendor | 4 | 136, 259 | 964, 1,497 |
| 7 Wonders | 3 | 128, 190 | 587, 1,008 |

## What the site does
Azul uses 3,200 positions everywhere. Splendor, and 7 Wonders with three players, use the longer thinking in the player's browser only
(`Lookahead.in_page`), in four lots: a slow phone stops after the lots that fit into half of the time limit.
On the server they stay as they were. Catan and Carcassonne think longer only where several workers share it.
