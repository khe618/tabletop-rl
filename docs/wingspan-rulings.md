# Wingspan rulings

How the engine (`rust/wingspan_core`) plays cases the cards leave open. Two to five
players, base game. "The opponent" is each of the others, unless a ruling says more. The test that holds ruling 12 has `r12` in its name, in
`tests/test_wingspan_engine.py`; 45 and 59 leave the engine nothing to do.

Sources: **R** rulebook r24 and **A** appendix r17 (Stonemaier Games); **F** the
[rules and FAQ page](https://stonemaiergames.com/games/wingspan/rules/); **C** plus a number, a comment by the publisher's team on
that page (`#comment-<number>`); **P** [Rulepop](https://wingspan.rulepop.com), which calls itself the official rules
reference; **W** a ruling known only through Wingsearch's summary of a BoardGameGeek or Facebook post, not read at the source.
**Our choice** means no published answer was found.

## Using powers

| # | Case | Ruling | Source |
|---|---|---|---|
| 1 | Must a power be used? | No, any power may be skipped. | R, F |
| 2 | Using part of a power | A cost can't be skipped once the power is used; a benefit can always be declined, except as in 66. | F |
| 3 | A power that also helps the opponent | You may skip it, but if you use it all of it happens. The opponent may decline their own gain, and gets no second chance. | C56868, C38101 |
| 4 | A power that can only partly happen | Do what is possible. A full nest doesn't stop a tuck; only the egg is lost. | C38313, C40427 |
| 5 | Order in a row | Right to left. Each power is finished, pink reactions included, before the next. | R, C36551 |
| 6 | Tucking from an empty hand | Nothing happens, and there is no follow-up. | A (the follow-up needs a tuck) |

## Birdfeeder

| # | Case | Ruling | Source |
|---|---|---|---|
| 7 | Taking several dice | One at a time, with a chance to reroll before each. | F, C30444 |
| 8 | When a reroll is allowed | Whenever you are about to take food from it and all dice left show the same face; one die is enough. The two-food face is a face of its own. It may be repeated. | R, F |
| 9 | Rerolls during powers | The same rule, also for "if available" powers and for the opponent's gains during your turn. | A, C30546 |
| 10 | The last die is taken | All five dice are rolled at once, before anything else. So at most four dice are ever outside. | R, A |
| 11 | "Gain all" (Bald Eagle, Northern Flicker) | One reroll check first, then take every matching die now there. If that empties the feeder it refills, but the power is over. | Reroll: A. Ending there: our choice |
| 12 | Rolling the dice outside | They are rolled on the table and stay outside. If none are outside, the power fails. At most one food is cached. | A; no dice: our choice |
| 13 | The two-food die for "gain any one food" | The player taking it picks which of the two foods. | R |

## Cards

| # | Case | Ruling | Source |
|---|---|---|---|
| 14 | "Draw" without a place | Tray or deck, chosen for each card. | A, C56989 |
| 15 | Drawing several | One at a time: a card from the deck is seen before the next choice. | Our choice |
| 16 | Refilling the tray | Only at the end of the turn. Brant takes just what is there. | R, A |
| 17 | The deck runs out | Shuffle the discards into a new deck at once. The same for bonus cards. | R, A |
| 18 | Deck and discards both empty | Nothing is drawn or tucked. | C63508 |
| 19 | Hunting with both empty | The hunt fails: nothing tucked, no pink reaction. | Our choice, from 18 |
| 20 | Paying food to tuck two with fewer left | Allowed if at least one card is left; tuck what there is. | Our choice |
| 21 | Discarding at the end of the turn | From the whole hand, including cards just drawn. With an empty hand nothing is discarded. Several such powers add up. | C56989, C38466; adding up: our choice |
| 22 | Discard or refill first | Discard, then refill the tray. | Our choice |
| 23 | American Oystercatcher | Its cards may come from tray or deck, and are seen before choosing. You draw one more than there are players. You take 1, then each other player clockwise, and you get the last. With two players: draw 3, you take 1, the opponent takes 1, you get the last. | A, C56989, C125665 |

## Eggs

| # | Case | Ruling | Source |
|---|---|---|---|
| 24 | No room | No bird goes over its limit. Eggs that don't fit are lost. | R, A |
| 25 | Star nests | Count as every nest, for powers, goals and bonus cards. | A |
| 26 | "All players lay" (Lazuli Bunting and two others) | Every opponent lays 1. Your second egg must go on a different bird. | A, C42354 |
| 27 | "On each of your birds" | Includes the bird just played. | A |
| 28 | Which egg can be discarded | "Other birds" excludes the bird itself (crows, ravens, night-heron). Franklin's Gull and Killdeer may use their own. | Card facts; A has no exception |

## Both players act

| # | Case | Ruling | Source |
|---|---|---|---|
| 29 | Hummingbirds | You pick who takes the first die, yourself included; the rest follow clockwise. | A, C37735 |
| 30 | Fewest birds | Having none counts. All who tie for fewest gain, but only if you are one of them. For dice you choose which of them starts, for cards you draw first; then clockwise. | A, C60160 |
| 31 | Everyone draws | You first, then clockwise. | A |
| 32 | Everyone gains from the supply, or lays | You first. The order changes nothing. | Our choice |

## Pink powers

| # | Case | Ruling | Source |
|---|---|---|---|
| 33 | How often | Once between two of your turns, never on your own turn, and still after your last turn. | A; last turn: W |
| 34 | Set off by an action | After the action's own gain from the mat, before any brown power. | W |
| 35 | Set off by a power | Right after that power, before the next bird in the row. | C36551 |
| 36 | Two of one player's pink powers at once | The owner picks the order. In the base game the order never changes the result, so the engine uses a fixed one. | C64902; fixed order: our choice |
| 37 | Several players' at once | In turn order from the active player's left. Each finishes theirs before the next. | A (vultures, magpie); the others: our choice |
| 38 | "Lay eggs" and "gain food" | Only the action on the mat, not a power that lays or gains. The extra food bought with a card counts as part of the action. | C37907, C35953; the extra: our choice |
| 39 | "Plays a bird in a habitat" | Also a bird played through a power; not one that moves in. | A, C40047; through a power: W |
| 40 | A predator "succeeds" | When it tucks or caches. The three scavengers all react to one success. | C43416, C51133 |

## Repeating, moving, playing more

| # | Case | Ruling | Source |
|---|---|---|---|
| 41 | Repeating | The other bird uses its own power again, whether or not it already did, left or right. Tucks and caches go on that bird. | A, F, C38297 |
| 42 | Repeating a repeat power | Not offered. Catbird to Mockingbird to X gives the same as Catbird to X, so no result is lost and there can be no endless loop. | Our choice |
| 43 | A repeated predator succeeds | It counts, so the opponent's pink power can react (if not used yet). | Our choice, from 40 and 41 |
| 44 | Moving | Only if nothing is to its right, being alone included. It keeps its eggs, food and cards, and takes the first free space. A full habitat can't be chosen. | A; full habitat: our choice |
| 45 | Moving to a habitat not on its card | Allowed. | W |
| 46 | After a move | The original row goes on. The bird is not used again in the new row. | A |
| 47 | Moving and repeating | A bird that has moved away can't be repeated. A repeated mover must itself be rightmost, and the repeating bird never moves. | C45011, C43417 |
| 48 | Another bird | Pays food and the egg cost of its column. Such birds can follow one another without limit. | A, C31474 |
| 49 | House Wren | The extra bird goes in the habitat the wren was played in. | C30838 |

## Food and scoring

| # | Case | Ruling | Source |
|---|---|---|---|
| 50 | Two foods for one | Only when paying for a bird, through a power included. Not for the cost of a power. | R; not for powers: W |
| 51 | Cached food | Can't be spent. | A |
| 52 | Green Heron | Must take a different type from the one given. | Card fact |
| 53 | Goal ties | Players who tie add up the points of the places they take, share them and round down, and those places are gone. Two tied for first: 2, 3, 4, 5 by round, and no second place. Fourth and fifth are worth 0. | R |
| 54 | A goal count of 0 | Scores nothing whatever the place, so nobody scores if all have 0. | P |
| 55 | Goals and star nests | A star bird can count for nest goals in several rounds. | W |
| 56 | Ecologist | Counts one habitat, also if several tie. An empty one gives 0. | Card, W |
| 57 | Final tie | Most unused food wins; then the win is shared. | R |
| 58 | First player | Picked at random after all players have chosen their cards. The token moves one to the left each round. | R |

## What players can see

| # | Case | Ruling | Source |
|---|---|---|---|
| 59 | Food | Public. | R |
| 60 | Discarded cards | Either player may look through them. | C42354 |
| 61 | Hands | Hidden. The appendix lets a table choose; the site needs one answer. | A; hidden: our choice |

## What the engine asks

Added with the engine. Each question costs training time, so it leaves out those
whose answer can't matter.

| # | Case | Ruling | Source |
|---|---|---|---|
| 62 | Powers used without asking | A power is used unasked if skipping it can't be better: a gain from the supply or in cards for its owner alone, eggs, caching, bonus cards. You are asked if it costs something, takes from the birdfeeder or helps the opponent, which for a predator means one of them has an unused scavenger. A power that would only help the opponent (fewest birds) is skipped, and so is one that can do nothing. | Our choice |
| 63 | "Plays a bird" and the new bird's own white power | The pink reaction comes first, as in 34. | Our choice, from 34 |
| 64 | A pink power declined | It isn't used up, so a second success in the same turn can set it off. Rerolling the birdfeeder for it does use it. | Our choice, from 33 |
| 65 | Wasteful payments | Not offered: a payment that spends everything another possible payment does, and more. So two foods never include the one they replace. | Our choice |
| 66 | Declining the mat's own gain | Not offered, though the FAQ allows it: you take all the food, eggs or cards your action on the mat gives, as far as there is any and room for it. A power you have chosen to repeat is also used. Hardly ever a loss, and it saves a question on most turns. Ruling 2 yields to this. | Against F: our simplification |
