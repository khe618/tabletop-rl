# Wingspan card data

Two-player base game, current edition: 180 birds, 26 bonus cards, 16 goals.
Facts only. Printed power text and flavour text are not in this repo, and the
descriptions below are our own words.

- `docs/wingspan-card-checklist.md`: every card in readable form (written by `scripts/wingspan_checklist.py`).
- `docs/wingspan-card-discrepancies.md`: where sources disagree or are thin.
- `docs/wingspan-rulings.md`: how open cases are played.

## `birds.json`

| Field | Meaning |
|---|---|
| `id` | Snake-case name without apostrophes. |
| `name` | English name as on the card. |
| `habitats` | Where it can be played, in the order forest, grassland, wetland. |
| `food` | `{"all": {food: count}}`: pay all of it; `wild` is one food of any type; `{}` is free. `{"any": [foods]}`: pay one of these. |
| `points` | Printed points. |
| `nest` | `platform`, `bowl`, `cavity`, `ground`, `star` (counts as all four), or `none`. |
| `eggs` | Most eggs it can hold. |
| `wingspan` | Centimetres. No base-game bird is flightless; `null` is kept for one. |
| `tags` | See below. |
| `power` | `null`, or `{"color", "effect", ...parameters}`. |

Foods: `invertebrate`, `seed`, `fish`, `fruit`, `rodent`.
Colours: `brown` is used each time its row is used, `white` once when the bird is
played, `pink` once between your turns, set off by the opponent.

Tags:

| Tag | Meaning |
|---|---|
| `predator` | Has the predator symbol. |
| `flocking` | Has the flocking symbol. |
| `body_part` | The name has a body part on Anatomist's official list. |
| `color` | The name has a colour on Photographer's official list. |
| `geography` | The name has a place word on Cartographer's official list. |
| `optional` | One of four strong birds a game may leave out (Common Raven, Chihuahuan Raven, Franklin's Gull, Killdeer). |
| `new` | One of the ten birds added to the original 170. |

The name tags are stored because matching substrings gives wrong answers
("Burrowing" contains "wing", "Barred" contains "red").

## Effects

"You" is the bird's owner and "here" is on this bird's card. Using a power is
optional. "Any type" means all five foods are listed.

| Effect | Birds | What it does | Parameters |
|---|---|---|---|
| `gain_food_from_birdfeeder` | 13 | Take dice from the birdfeeder and gain that food; nothing if no die fits. The two-food die can be used as either of its foods. | `food`: foods allowed; `count`: 1 or `"all"` (every die that fits); `may_cache`: you may put the food here instead of in your supply |
| `gain_food_from_supply` | 13 | Gain food from the supply, no dice. | `food`; `count`; `who`: `you` or `all` (each player) |
| `each_player_gains_die` | 2 | Each player takes one die of their choice from the birdfeeder. You pick who goes first, then clockwise. | none |
| `fewest_birds_gain` | 3 | The player with the fewest birds in the habitat gains; all who tie gain. | `habitat`; `gain`: `die` (one from the birdfeeder) or `card` (one, tray or deck) |
| `trade_food` | 1 | Give up food from your supply and gain as much of a different type. | `count` |
| `cache_from_supply` | 5 | Put food from the supply here. | `food`; `count` |
| `roll_dice_cache` | 13 | Predator. Roll the dice outside the birdfeeder; they stay outside. With at least one match, put exactly 1 of the food here from the supply. | `food` |
| `hunt_deck` | 10 | Predator. Reveal the top card of the deck. Under the limit it is tucked here, otherwise discarded. | `wingspan_below`: limit in cm, not included |
| `tuck_from_hand` | 21 | Tuck one card from your hand here. Only if you did, the follow-up happens. | `then`: `draw_card` (one, tray or deck), `lay_egg_on_this` (optional), `lay_egg_on_any` (any bird of yours), `gain_food` (one from the supply); `food`: choices, only with `gain_food` |
| `discard_food_tuck_from_deck` | 5 | Pay 1 of the food from your supply, then tuck cards from the deck here. | `food`; `count`: cards |
| `discard_egg` | 7 | Remove 1 egg from a bird of yours, then gain. | `source`: `other_birds` (not this one) or `any_bird`; `gain`: `food` (any types, from the supply) or `cards` (tray or deck); `count`: amount gained |
| `draw_cards` | 11 | Draw cards from the tray or deck. | `count`; `discard_at_end_of_turn`: cards to discard from your hand when your turn ends |
| `all_players_draw` | 5 | Each player draws from the deck, you first. | `count` |
| `draft_cards` | 1 | Draw one card per player plus `extra`. Starting with you, each player sees what is left and takes one; you also get the rest. | `extra` |
| `draw_tray` | 1 | Take every card now in the face-up tray. | none |
| `draw_bonus_cards` | 15 | Draw bonus cards, keep some, discard the others. | `draw`; `keep` |
| `lay_egg` | 8 | Lay eggs on one bird of yours. | `on`: `any` or `this`; `count` |
| `lay_egg_on_each` | 4 | Lay eggs on every bird of yours with the nest, this one included if it fits. | `nest`; `count`: eggs for each |
| `all_players_lay_egg` | 3 | Each player lays 1 egg on a bird of theirs with the nest. You may lay more, each on another such bird. | `nest`; `extra_for_you` |
| `play_another_bird` | 10 | Play one more bird from your hand in the habitat, paying its food and eggs as usual. | `habitat`: a habitat, or `same` as this bird |
| `move_if_rightmost` | 8 | If no bird is to its right in its row, move it, with everything on it, to the first free space of another habitat. | none |
| `repeat_power` | 3 | Another bird in the same row uses its power again. Anything tucked or cached goes on that bird. | `kind`: `brown` (any brown power) or `predator` |
| `pink_predator_success` | 3 | When an opponent's predator power succeeds, take a die from the birdfeeder. | `gain`: `die`; `count` |
| `pink_lay_eggs` | 5 | When an opponent takes the lay-eggs action, lay eggs on a bird of yours with the nest, but not this one. | `nest`; `count` |
| `pink_gain_food` | 1 | When an opponent's gain-food action itself gives them the food, put some here from the supply. | `food`; `count` |
| `pink_bird_played` | 3 | When an opponent plays a bird in the habitat, do the follow-up. | `habitat`; `then`: `gain_food` (one from the supply) or `tuck_from_hand` (one card, here); `food`: only with `gain_food` |

Every `nest` parameter also accepts birds with a star nest.

## `bonus_cards.json`

| Field | Meaning |
|---|---|
| `id`, `name` | As for birds. |
| `condition` | `{"type", ...parameters}`, see below. |
| `scoring` | `{"type": "per_bird", "points"}`, or `{"type": "tiers", "tiers"}`: the highest tier reached counts, once. |
| `qualifying_birds` | How many of the 180 birds can count. `null` if it depends only on play. |
| `qualifying_birds_original` | The same among the original 170. |
| `printed_percent` | The share of the deck printed on the card, out of 170. |

| Condition | A bird counts if |
|---|---|
| `tag` | it has the `tag` |
| `name_contains` | its name contains `text` |
| `food_includes` | its cost shows `food` (`wild`: the any-food symbol; a wild symbol does not count as other foods) |
| `food_only` | its cost shows `food` and nothing else |
| `habitat_only` | `habitat` is the only place it can live |
| `nest` | it has the `nest`, or a star |
| `points_below` | its printed points are under `points` |
| `wingspan_above` | its wingspan is over `wingspan` cm |
| `wingspan_at_most` | its wingspan is `wingspan` cm or less |
| `eggs_at_least` | it holds `eggs` or more eggs at the end; `qualifying_birds` counts the birds with room for them |
| `fewest_birds_habitat` | it is in your habitat with the fewest birds (one habitat only, may be empty) |
| `cards_in_hand` | not a bird on the mat: counts the cards in your hand at the end |

## `goals.json`

`goals`: `id`, `count` (what is counted) and `tile_with` (the goal on the other side
of the same tile, so the two are never in one game).

| Count | Counts |
|---|---|
| `birds` | your birds, in `habitat` if given |
| `eggs` | your eggs, in `habitat` or on birds with `nest` |
| `birds_with_eggs` | your birds with `nest` and at least one egg |
| `egg_sets` | sets of one egg in each habitat: the smallest of the three egg totals |

`scores`: points for first, second and third place in each round on the
competitive side of the goal board; fourth and fifth get none. Players who tie add
up the points of the places they take and share them, rounded down. A player with
a count of 0 scores nothing.

## Sources

Compared field by field by script; none of their files are in this repo.

- **Stonemaier Games**: rulebook (r24, 2023), appendix (r17, 2021), swift-start guides (r9), the 2019 update pack, the
  [rules and FAQ page](https://stonemaiergames.com/games/wingspan/rules/) and the designers' answers in its comments.
- **TawnyFrogmouth's spreadsheet**, the community's main card list. [Wingsearch](https://github.com/navarog/wingsearch)
  (GPL-3.0) and most other public datasets come from it, so all of them count as one source.
- **A second fan list** (English, Dutch, German) with its own numbering and wording; the original 170 birds.
- **[MargotHTeunisse/Wingspan-Data-Project](https://github.com/MargotHTeunisse/Wingspan-Data-Project)**, a database its author says they built themselves; 180 birds.
- **[Cheryl-Jean Leo's bonus card list](https://cjleo.com/blog/wingspan-bonus-cards-reference-list-with-applicable-birds/)**: scoring, percentages and the birds that count for each card.
- **linguistician's goal tile list** on GitHub, for the goal pairs.
