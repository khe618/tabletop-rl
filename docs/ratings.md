# How strong is a bot?

`ratings/` holds one file per game and number of players, with every bot we compare and what each pairing
has brought. `python -m tabletop_rl.rl.ratings show` prints the tables; `play` adds games. This is
the standard for saying that a bot is stronger, instead of a win rate against one opponent.

## Why a rating

- **A win rate runs out.** Against a weak bot it nears 100% and shows no more gains; against the last version it
  is always near 50%. Ratings from many pairings add up along one scale.
- **Luck squeezes win rates, not the order.** In a lucky game two bots of quite different skill are
  close in rating, too. So compare ratings within a game, never between games.
- **Beating only yourself shows.** The pool has bots that learned in other ways and scripted ones. If a bot
  beats its forerunner and not the others, results and ratings disagree, and `show` says so
  ("spread", about 1 when one scale fits all).

## How it is measured

- Each deal is played once from every seat, and counts as one result.
- All bots think ahead with the live site's settings, without its time limit. "First thought" is the same network without look-ahead.
- One bot is the fixed point at 1000. It should stay the same when the site gets a new bot, so ratings from different months compare.
- "Points ahead" fits the final scores the same way. It is often the sharper of the two, but winning is what counts.

## Adding a bot

1. Put its weights in `models/` or, if they aren't for the site, in the project's `ratings/` folder, and add it
   to the file under a name of its own (`"think": "site"`). Weights and settings are written down the first
   time, and `play` refuses if they change later.
2. `python -m tabletop_rl.rl.ratings play ratings/GAME.json --weights FOLDER --minutes 60`. It picks the pairings that
   say most. `--pair "new:live"` plays only one. On a machine with matrix units (AMX) `--fast` is quicker for large networks; it needs torch.
3. Commit the file. Results add up, so nobody has to play them again.

A bot replaces the live one when its margin is clear of the live bot's rating on deals that weren't used to pick it.

## How many games

