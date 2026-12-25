---
title: "Where the Splendor bot errs: which card to buy, and rounds 17 to 24"
status: confirmed
folder: Splendor bot
provenance:
  params: {agent: "splendor-v1", script: scripts/splendor_mistakes.py, sims: 64, games: 300, decisions: 1613}
  tags: [splendor, analysis]
---

## Method
Self-play of the bot's likeliest moves. On 1,613 sampled turns every likely move was played out 64 times; the
better move is chosen on half of the play-outs and its gain measured on the other half, so luck doesn't count
as a mistake. Gains are in reward, where 1 is one place up. "Per game" is per player.

## Result
Better moves would add 0.044 +/- 0.008 each, about 0.65 a game if the gains added up (they need not).

| | Per game | Gain each | Share of the total |
|---|---|---|---|
| Rounds 1-8 | 5.1 | 0.026 +/- 0.013 | 20% |
| Rounds 9-16 | 4.3 | 0.036 +/- 0.013 | 23% |
| Rounds 17-24 | 4.3 | 0.061 +/- 0.014 | 40% |
| Round 25 on | 1.2 | 0.089 +/- 0.035 | 16% |

| Bot's move, and the better one | Per game | Gain each |
|---|---|---|
| Buys a card, should buy another | 1.5 | 0.131 +/- 0.023 |
| Takes gems, should take others | 2.0 | 0.061 +/- 0.014 |
| Takes gems, should buy | 0.5 | 0.131 +/- 0.033 |
| Reserves a card, should reserve another | 0.75 | 0.089 +/- 0.027 |
| Takes gems, should reserve blind | 0.2 | 0.230 +/- 0.083 |

Being sure doesn't help much: where it gives its move 80% or more, a better one still adds 0.036 +/- 0.010.

## Limits
"Better" assumes everyone plays on like this network. Moves it gives under 2% were not tried, so
mistakes it doesn't even consider are missing.
