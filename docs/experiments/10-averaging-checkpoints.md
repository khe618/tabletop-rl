---
title: "Averaging recent checkpoints: no measurable gain"
status: rejected
folder: 7 Wonders bot
metrics:
  win_vs_v1: 41.3
  win_vs_parent: 33.5
  train_minutes: 0
provenance:
  params: {current_network: "iterations 2400 to 2622", deeper_network: "iterations 100 to 200"}
  tags: [7-wonders, weight-averaging]
---

## Result
Average against the newest checkpoint of the same run, 36,000 games each: 33.5% +/- 0.5 for the current
network and 33.7% +/- 0.5 for the deeper one, where 33.3% is equal.
