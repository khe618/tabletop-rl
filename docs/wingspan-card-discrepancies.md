# Wingspan card data: disagreements and thin spots

How sure we are of each card fact, and where to look first with a real copy.
The data is in `tabletop_rl/games/wingspan/data`.

## Sources

| Key | Source | Independent? |
|---|---|---|
| O | Stonemaier Games' own files: rulebook r24, appendix r17, swift-start guides r9, 2019 update pack, FAQ page and comments | Publisher. Cards are pictured for 40 birds. The appendix names the birds of every kind of power |
| A | TawnyFrogmouth's spreadsheet (current and 2020 versions); also Wingsearch and at least eight other GitHub datasets | One source: the others share its columns, wording or stated origin |
| B | English/Dutch/German fan list, original 170 birds | Its own numbering, wording and mistakes. Its origin is not stated, so independence is likely, not proven |
| C | MargotHTeunisse's database, 180 birds | Its README says it was built by its author. Dutch names and its own slips suggest it was typed from Dutch cards |
| L | Cheryl-Jean Leo's bonus card list | Its author says they made it. Uses the official card names where A doesn't |

BoardGameGeek files need a login and were not opened. The pictures in O were read by eye and then compared by script.

## Result

For each of the 180 birds ten facts were compared: habitats, food, points, nest,
eggs, wingspan, symbols, power colour, kind of power, and the power's parameters.
A supplies the value and the other sources test it.

| | Facts |
|---|---|
| Two or more sources, all agree | 1789 |
| Sources disagree | 9 |
| One source only | 2 |
| **Total** | **1800** |

- Points, nests, wingspans and colours have no disagreement. Kinds of power agree with the official appendix for all 180 birds.
- The 40 birds pictured in official files match on every fact visible in the picture.
- L's lists never contain a bird that ours lack. They omit 1 to 2 birds on 12 of the cards
  (Clark's Grebe five times), which look like slips: A, B and C agree on each fact behind them.

## Birds where sources disagree

| Bird | Fact | Values | Chosen | Why | Confidence |
|---|---|---|---|---|---|
| Mourning Dove | Where the egg goes | A: this bird. B: any bird | This bird | Appendix r17 p. 8 lists it with the "this bird" group | High |
| White-Breasted Nuthatch | Where the seed comes from | A: supply. B: birdfeeder | Supply | Appendix r17 p. 7 lists it with the supply group | High |
| Yellow-Bellied Sapsucker | Food | A, B: invertebrate + fruit. C: fruit | Invertebrate + fruit | Pictured in rulebook r24 | High |
| Ash-Throated Flycatcher | Food | A, B: 2 invertebrate + fruit. C: 2 invertebrate | With the fruit | C drops a food on four birds, and is shown wrong on one of them | High |
| Mallard | Food | A, B: invertebrate or seed. C: seed | Either | C still marks it as a choice, so a food is missing there | High |
| Song Sparrow | Food | A, B: invertebrate, seed or fruit. C: no seed | All three | As above | High |
| Pygmy Nuthatch | Eggs | A, B: 4. C: 2 | 4 | Two against one; L counts it for "4 or more eggs" | High |
| White-Crowned Sparrow | Eggs | A, B: 5. C: 2 | 5 | Two against one; L counts it for "4 or more eggs" | High |
| Wood Duck | Habitats | A, B: forest, wetland. C: forest, grassland | Forest, wetland | Two against one | Medium-high |

Also:

- **American Redstart, eggs.** A's 2020 version says 4; its current version, C and the official picture say 2. Chosen: 2, high confidence.
- **House Wren, extra bird.** A: this bird's habitat. B: grassland or forest. Chosen: the habitat it was played in; the designer confirmed it (rules page, comment 30838).

## Facts that rest on one source

- **Scaled Quail** is the only new bird not pictured in an official file. A and C agree on its habitats, food, points,
  nest, eggs, wingspan, colour and kind of power, and the appendix on its power. That it has no predator or flocking
  symbol rests on A, though the symbols only appear with powers it doesn't have.
- **Goal pairs** (which two goals share a tile) rest on A and the linguistician list, which agree. The rulebook shows one side of each tile.
  The two lists may share an origin. Medium-high.

## Changes between printings

| Card | Earlier | Used here | Source |
|---|---|---|---|
| Spotted Sandpiper | 4 points | 5 points | FAQ, update pack |
| Photographer | Lower tier at 2-3 birds | 4-5 birds | FAQ, update pack |
| Omnivore Expert | 10% | 16% | FAQ |
| Rodentologist | Worded as "only" rodent | Any bird showing a rodent | Update pack |
| Eastern Kingbird, Belted Kingfisher, Horned Lark | Set off by a "[habitat] bird" | Set off by a bird played in that habitat | Update pack against appendix r17 |
| Brown-Headed and Bronzed Cowbird, Yellow-Billed Cuckoo | "Another bird" | "Another bird" (A's current text has "a bird") | Appendix r17. No effect in play: none of the three could take its own egg |
| Anatomist | List without "back" | With "back", which adds Canvasback | Appendix r17, comment 42572 |
| Cartographer | List without "prairie" | With it, which adds Greater Prairie-Chicken | FAQ, appendix r17 |
| Photographer | List with "rufous", without "violet" | r17's list; no base bird changes either way | Appendix r17 |

A later reprint of Anatomist in the Asia set gives 6 points instead of 7 for the top tier. The publisher
calls the change unintentional but the newest card official (Asia page, comment 58045). That card is outside
the base game, so 7 stays. If your copy says 6, change it.

## Bonus cards

**Scoring.** All 26 match between A and L. Five are also shown on official cards: Anatomist, Oologist, Photographer,
Rodentologist, Ecologist. For Cartographer (comment 43330) and Visionary Leader (58253) the comments on the rules page agree too.

| Card | Values | Chosen | Confidence |
|---|---|---|---|
| Fishery Manager | A, L: 3 points at 2 birds, 8 at 4. One forum player says the first tier needs 3 birds; another gives 7 at the top | 2: 3, 4: 8 | High |
| Backyard Birder | A's text runs the lower tier "5 to 6" and the top from "6"; L has the top from 7 | 5: 3, 7: 6 | High |

A web calculator (Table Games Hub) gives other scores for Fishery Manager, Photographer and Rodentologist. It contradicts the official cards, so it was not used.

**Anatomist and Tufted Titmouse.** A's current version counts it. Its 2020 version and L don't, and no
official list has "tuft". Chosen: it doesn't count. Medium-high.

**Printed percentages.** The publisher says they are shares of the original 170 cards (comment 49779). Of 23 cards with a percentage, 15 round to exactly the printed number. The other eight are off by less than 1.5 points:

| Card | We count | That is | Printed | Explanation |
|---|---|---|---|---|
| Anatomist | 39 | 22.9% | 22% | One bird too many, or rounded down. The name list is official and L has the same birds |
| Cartographer | 37 | 21.8% | 21% | Without "prairie", as first printed, it is 36: 21.2% |
| Enclosure, Nest Box, Platform Builder, Wildlife Gardener | 54 each | 31.8% | 31% | Each nest has 38 birds and there are 16 stars. 53 would fit, or rounding down |
| Large Bird Specialist | 57 | 33.5% | 35% | Unexplained: 59 or 60 would fit. A, B and C agree on every wingspan, and L has the same birds |
| Prairie Manager | 31 | 18.2% | 19% | Unexplained: 32 would fit. A, B and C agree on every grassland-only bird |

The last two may come from an earlier draft of the deck. If a real copy is at hand, check the wingspans of
birds between 60 and 70 cm first: American Coot, Black Tern, Clark's Grebe, Clark's Nutcracker, Hooded Merganser (all 61),
Black-Billed Magpie (64, official picture), Green Heron and Willet (66).

## Cards to check first

1. Wood Duck: habitats.
2. Scaled Quail: everything.
3. The eight birds near 65 cm above.
4. Pygmy Nuthatch and White-Crowned Sparrow: eggs.
5. Mallard, Song Sparrow, Ash-Throated Flycatcher: food.
