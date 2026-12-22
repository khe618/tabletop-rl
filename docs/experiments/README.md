# Training experiments

One file per experiment, in the format of the Lode research log. Upload with
`lode write docs/experiments/NAME.md` (add `--page ID` to update a page).

How each one is judged: the new bot plays one seat against two copies of an
older bot. 33.3% first places means equal strength; 36,000 games give about
±0.5 points.

Metrics: `win_vs_v1` (first places against v1 iteration 1700, the bot on the
site), `win_vs_parent` (against the bot it started from), `games_trained`,
`train_minutes`.
