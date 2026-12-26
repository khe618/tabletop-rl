---
title: "Shared weights between routes learn no more than ttr3's network"
status: rejected
folder: Ticket to Ride bot
provenance:
  codeRef: {path: tabletop_rl/rl/search_train.py}
  params: {start: ttr3, lr: 2e-4, minibatch: 2048, eta: 10, sims: 8, horizon: 3}
  tags: [ticket_to_ride, network]
---

## Result
Layers shared by all routes, with information passed between routes that meet in a city, were added to ttr3's network so
that they change nothing at first. Both designs learned from the same self-play games with every likely move measured by
8 play-outs. On 1,152 other games, the gain of the network's likeliest move in reward per decision:

| Network | Games learned from | Gain |
|---|---|---|
| ttr3 | 0 | 0.00133 +/- 0.0003 |
| Its design | 384 | 0.00245 +/- 0.0003 |
| Its design | 768 | 0.00282 +/- 0.0003 |
| Its design | 2,688 | 0.00275 +/- 0.0004 |
| With shared route layers | 2,688 | 0.00274 +/- 0.0004 |

## Interpretation
Neither the design nor the number of games holds it back here. What a network can learn from look-ahead is worth about
one point of first places; thinking ahead during play is worth ten, so most of that depends on the exact position.
