# Card & wonder checklist (7 Wonders 2nd edition)

Tick each row against the physical box. Wrong data silently teaches the bot the wrong game.
When a row is wrong, fix `tabletop_rl/games/seven_wonders/engine/data/cards.json` / `wonders.json` and set that entry's
`"verified": true` once it matches. Confidence: **high** = chart effect + 1st-ed cost + community
YAML cost all agree; **medium** = single source (2nd-ed-only card, or wonder stage from YAML);
**low** = sources disagree or the source is internally inconsistent.

Costs are the weakest data: the official chart shows names, effects, player tags and chains,
but not costs. Wonder costs come only from the unverified community YAML.

Format: colour · cost · effect · player tags (one copy per tag) · chains.

## 1. Disagreements and low-confidence items (check these first)

| Item | What we have | Confidence | OK |
|---|---|---|---|
| Gardens (Age III) | blue · cost 1 wood + 2 clay · 5 vp · 3+ 4+ · in: mask — **CONFLICT cost: 1st-ed says 1 wood + 2 clay, yaml says 2 clay + 1 papyrus; chose 1st-ed (no sign of deliberate 2nd-ed change)** | low | [ ] |
| Fortifications (Age III) | red · cost 1 stone + 3 ore · 3 shields · 3+ 7+ · in: tower — **CONFLICT cost: 1st-ed says 1 stone + 3 ore, yaml says 1 clay + 3 ore; chose 1st-ed (no sign of deliberate 2nd-ed change)** | low | [ ] |
| Spies Guild (Age III) | purple · cost 3 clay + 1 glass · 1 vp per red (neighbors) · 3+ — **CONFLICT cost: 1st-ed says 3 clay + 1 glass, yaml says 2 clay + 1 glass; chose 1st-ed (no sign of deliberate 2nd-ed change)** | low | [ ] |
| Builders Guild (Age III) | purple · cost 2 stone + 2 clay + 1 glass · 1 vp per wonder_stages (self_and_neighbors) · 3+ — **CONFLICT cost: 1st-ed says 2 stone + 2 clay + 1 glass, yaml says 3 stone + 2 clay + 1 glass; chose 1st-ed (no sign of deliberate 2nd-ed change)** | low | [ ] |
| Well (Age I) | blue · cost free · 3 vp · 4+ 7+ · out: hammer — **cost: yaml only (2nd-ed-only card); 2nd-ed-only card (replaces 1st-ed Pawnshop)** | medium | [ ] |
| Bazar (Age II) | yellow · cost free · 2 coins per grey (self_and_neighbors) · 4+ 7+ — **EFFECT CONFLICT: yaml says 1 coin per grey card; chart shows 2 coins -> chose 2 (chart is authoritative, matches 1st-ed)** | medium | [ ] |
| Ludus (Age III) | yellow · cost 1 stone + 1 ore · 3 coins per red (self); 1 vp per red (self) · 5+ 7+ — **cost: yaml only (2nd-ed-only card); 2nd-ed-only card; yaml itself flags cost 'verify'** | medium | [ ] |
| Castrum (Age III) | red · cost 1 wood + 2 clay + 1 papyrus · 3 shields · 4+ 7+ — **cost: yaml only (2nd-ed-only card); 2nd-ed-only card; yaml itself flags cost 'verify'** | medium | [ ] |
| Decorators Guild (Age III) | purple · cost 1 stone + 2 ore + 1 loom · decorators · 3+ — **cost: yaml only (2nd-ed-only card); 2nd-ed-only card (replaces Strategists Guild); yaml cost equals 1st-ed Strategists cost** | medium | [ ] |
| Alexandria day stage 3 | start glass · stage 3/3 · cost 1 loom + 1 papyrus · 7 vp — **yaml only (2nd-ed board costs not printed on chart); plausibility-checked vs effects sheet; 1st-ed A was 2 glass** | low | [ ] |
| Babylon day stage 1 | start wood · stage 1/3 · cost 2 clay · 3 vp — **CONFLICT: yaml effect says 3 VP but its medallion lists wood/stone/clay/ore; chose 3 VP (every other 2nd-ed Day side is 3 VP / power / 7 VP); cost yaml only** | low | [ ] |
| Ephesos day stage 2 | start papyrus · stage 2/3 · cost 2 wood · 9 coins — **CONFLICT: yaml effect says 9 coins but its medallion says 5 coins; chose 9 (1st-ed A value); cost yaml only** | low | [ ] |

Other notes for the owner:

- Starting resources: Babylon = wood and Olympia = clay per the YAML (1st edition had Babylon clay, Olympia wood). Check both boards.
- Glassworks / Press / Loom exist in Age I and Age II under the same name; the engine treats same-name cards as identical (cannot build both).
- Wonder stage costs below are YAML-only; every stage row needs a look.

## 2.1 Age I cards

| Item | What we have | Confidence | OK |
|---|---|---|---|
| Lumber Yard (Age I) | brown · cost free · produce wood · 3+ 4+ | high | [ ] |
| Stone Pit (Age I) | brown · cost free · produce stone · 3+ 5+ | high | [ ] |
| Clay Pool (Age I) | brown · cost free · produce clay · 3+ 5+ | high | [ ] |
| Ore Vein (Age I) | brown · cost free · produce ore · 3+ 4+ | high | [ ] |
| Tree Farm (Age I) | brown · cost 1 coin · produce wood/clay · 6+ | high | [ ] |
| Excavation (Age I) | brown · cost 1 coin · produce stone/clay · 4+ | high | [ ] |
| Clay Pit (Age I) | brown · cost 1 coin · produce clay/ore · 3+ | high | [ ] |
| Timber Yard (Age I) | brown · cost 1 coin · produce wood/stone · 3+ | high | [ ] |
| Forest Cave (Age I) | brown · cost 1 coin · produce wood/ore · 5+ | high | [ ] |
| Mine (Age I) | brown · cost 1 coin · produce stone/ore · 6+ | high | [ ] |
| Glassworks (Age I) | grey · cost free · produce glass · 3+ 6+ | high | [ ] |
| Press (Age I) | grey · cost free · produce papyrus · 3+ 6+ | high | [ ] |
| Loom (Age I) | grey · cost free · produce loom · 3+ 6+ | high | [ ] |
| Well (Age I) | blue · cost free · 3 vp · 4+ 7+ · out: hammer | medium | [ ] |
| Baths (Age I) | blue · cost 1 stone · 3 vp · 3+ 7+ · out: water_drop | high | [ ] |
| Altar (Age I) | blue · cost free · 3 vp · 3+ 5+ · out: star | high | [ ] |
| Theater (Age I) | blue · cost free · 3 vp · 3+ 6+ · out: mask | high | [ ] |
| Tavern (Age I) | yellow · cost free · 5 coins · 4+ 5+ 7+ | high | [ ] |
| Marketplace (Age I) | yellow · cost free · 1-coin rare trade left+right · 3+ 6+ · out: camel | high | [ ] |
| West Trading Post (Age I) | yellow · cost free · 1-coin common trade left · 3+ 7+ · out: market_stall | high | [ ] |
| East Trading Post (Age I) | yellow · cost free · 1-coin common trade right · 3+ 7+ · out: market_stall | high | [ ] |
| Stockade (Age I) | red · cost 1 wood · 1 shields · 3+ 7+ | high | [ ] |
| Barracks (Age I) | red · cost 1 ore · 1 shields · 3+ 5+ | high | [ ] |
| Guard Tower (Age I) | red · cost 1 clay · 1 shields · 3+ 4+ | high | [ ] |
| Apothecary (Age I) | green · cost 1 loom · science compass · 3+ 5+ · out: horseshoe,mortar | high | [ ] |
| Workshop (Age I) | green · cost 1 glass · science gear · 3+ 7+ · out: target,lamp | high | [ ] |
| Scriptorium (Age I) | green · cost 1 papyrus · science tablet · 3+ 4+ · out: scales,book | high | [ ] |

## 2.2 Age II cards

| Item | What we have | Confidence | OK |
|---|---|---|---|
| Sawmill (Age II) | brown · cost 1 coin · 2x produce wood · 3+ 4+ | high | [ ] |
| Quarry (Age II) | brown · cost 1 coin · 2x produce stone · 3+ 4+ | high | [ ] |
| Brickyard (Age II) | brown · cost 1 coin · 2x produce clay · 3+ 4+ | high | [ ] |
| Foundry (Age II) | brown · cost 1 coin · 2x produce ore · 3+ 4+ | high | [ ] |
| Glassworks (Age II) | grey · cost free · produce glass · 3+ 5+ | high | [ ] |
| Press (Age II) | grey · cost free · produce papyrus · 3+ 5+ | high | [ ] |
| Loom (Age II) | grey · cost free · produce loom · 3+ 5+ | high | [ ] |
| Statue (Age II) | blue · cost 1 wood + 2 ore · 4 vp · 3+ 7+ · in: hammer | high | [ ] |
| Aqueduct (Age II) | blue · cost 3 stone · 5 vp · 3+ 7+ · in: water_drop | high | [ ] |
| Temple (Age II) | blue · cost 1 wood + 1 clay + 1 glass · 4 vp · 3+ 6+ | high | [ ] |
| Courthouse (Age II) | blue · cost 2 clay + 1 loom · 4 vp · 3+ 5+ · in: scales | high | [ ] |
| Caravansery (Age II) | yellow · cost 2 wood · produce wood/stone/ore/clay (not tradable) · 3+ 5+ 6+ · in: camel / out: lighthouse | high | [ ] |
| Forum (Age II) | yellow · cost 2 clay · produce glass/papyrus/loom (not tradable) · 3+ 6+ 7+ · in: market_stall / out: barrel | high | [ ] |
| Vineyard (Age II) | yellow · cost free · 1 coins per brown (self_and_neighbors) · 3+ 6+ | high | [ ] |
| Bazar (Age II) | yellow · cost free · 2 coins per grey (self_and_neighbors) · 4+ 7+ | medium | [ ] |
| Stables (Age II) | red · cost 1 wood + 1 clay + 1 ore · 2 shields · 3+ 5+ · in: horseshoe | high | [ ] |
| Archery Range (Age II) | red · cost 2 wood + 1 ore · 2 shields · 3+ 6+ · in: target | high | [ ] |
| Walls (Age II) | red · cost 3 stone · 2 shields · 3+ 7+ · out: tower | high | [ ] |
| Training Ground (Age II) | red · cost 1 wood + 2 ore · 2 shields · 4+ 6+ 7+ · out: helmet | high | [ ] |
| Dispensary (Age II) | green · cost 2 ore + 1 glass · science compass · 3+ 4+ · in: mortar / out: lightning,torch | high | [ ] |
| Laboratory (Age II) | green · cost 2 clay + 1 papyrus · science gear · 3+ 5+ · in: lamp / out: saw,planet | high | [ ] |
| Library (Age II) | green · cost 2 stone + 1 loom · science tablet · 3+ 6+ · in: book / out: pillars,scroll | high | [ ] |
| School (Age II) | green · cost 1 wood + 1 papyrus · science tablet · 3+ 7+ · out: lyre,feather | high | [ ] |

## 2.3 Age III cards

| Item | What we have | Confidence | OK |
|---|---|---|---|
| Pantheon (Age III) | blue · cost 2 clay + 1 ore + 1 glass + 1 loom + 1 papyrus · 7 vp · 3+ 6+ · in: star | high | [ ] |
| Gardens (Age III) | blue · cost 1 wood + 2 clay · 5 vp · 3+ 4+ · in: mask | low | [ ] |
| Town Hall (Age III) | blue · cost 2 stone + 1 ore + 1 glass · 6 vp · 3+ 6+ | high | [ ] |
| Palace (Age III) | blue · cost 1 wood + 1 stone + 1 clay + 1 ore + 1 glass + 1 loom + 1 papyrus · 8 vp · 3+ 7+ | high | [ ] |
| Senate (Age III) | blue · cost 2 wood + 1 stone + 1 ore · 6 vp · 3+ 5+ · in: pillars | high | [ ] |
| Lighthouse (Age III) | yellow · cost 1 stone + 1 glass · 1 coins per yellow (self); 1 vp per yellow (self) · 3+ 6+ · in: lighthouse | high | [ ] |
| Haven (Age III) | yellow · cost 1 wood + 1 ore + 1 loom · 1 coins per brown (self); 1 vp per brown (self) · 3+ 4+ · in: barrel | high | [ ] |
| Chamber of Commerce (Age III) | yellow · cost 2 clay + 1 papyrus · 2 coins per grey (self); 2 vp per grey (self) · 4+ 6+ | high | [ ] |
| Ludus (Age III) | yellow · cost 1 stone + 1 ore · 3 coins per red (self); 1 vp per red (self) · 5+ 7+ | medium | [ ] |
| Arena (Age III) | yellow · cost 2 stone + 1 ore · 3 coins per wonder_stages (self); 1 vp per wonder_stages (self) · 3+ 5+ · in: lightning | high | [ ] |
| Castrum (Age III) | red · cost 1 wood + 2 clay + 1 papyrus · 3 shields · 4+ 7+ | medium | [ ] |
| Fortifications (Age III) | red · cost 1 stone + 3 ore · 3 shields · 3+ 7+ · in: tower | low | [ ] |
| Circus (Age III) | red · cost 3 stone + 1 ore · 3 shields · 4+ 6+ · in: helmet | high | [ ] |
| Arsenal (Age III) | red · cost 2 wood + 1 ore + 1 loom · 3 shields · 3+ 5+ | high | [ ] |
| Siege Workshop (Age III) | red · cost 1 wood + 3 clay · 3 shields · 3+ 5+ · in: saw | high | [ ] |
| Lodge (Age III) | green · cost 2 clay + 1 loom + 1 papyrus · science compass · 3+ 6+ · in: torch | high | [ ] |
| Academy (Age III) | green · cost 3 stone + 1 glass · science compass · 3+ 7+ · in: lyre | high | [ ] |
| Observatory (Age III) | green · cost 2 ore + 1 glass + 1 loom · science gear · 3+ 7+ · in: planet | high | [ ] |
| Study (Age III) | green · cost 1 wood + 1 loom + 1 papyrus · science gear · 3+ 5+ · in: feather | high | [ ] |
| University (Age III) | green · cost 2 wood + 1 glass + 1 papyrus · science tablet · 3+ 4+ · in: scroll | high | [ ] |
| Workers Guild (Age III) | purple · cost 1 wood + 1 stone + 1 clay + 2 ore · 1 vp per brown (neighbors) · 3+ | high | [ ] |
| Craftsmens Guild (Age III) | purple · cost 2 stone + 2 ore · 2 vp per grey (neighbors) · 3+ | high | [ ] |
| Magistrates Guild (Age III) | purple · cost 3 wood + 1 stone + 1 loom · 1 vp per blue (neighbors) · 3+ | high | [ ] |
| Traders Guild (Age III) | purple · cost 1 glass + 1 loom + 1 papyrus · 1 vp per yellow (neighbors) · 3+ | high | [ ] |
| Spies Guild (Age III) | purple · cost 3 clay + 1 glass · 1 vp per red (neighbors) · 3+ | low | [ ] |
| Philosophers Guild (Age III) | purple · cost 3 clay + 1 loom + 1 papyrus · 1 vp per green (neighbors) · 3+ | high | [ ] |
| Scientists Guild (Age III) | purple · cost 2 wood + 2 ore + 1 papyrus · science_choice · 3+ | high | [ ] |
| Shipowners Guild (Age III) | purple · cost 3 wood + 1 glass + 1 papyrus · 1 vp per brown (self); 1 vp per grey (self); 1 vp per purple (self) · 3+ | high | [ ] |
| Builders Guild (Age III) | purple · cost 2 stone + 2 clay + 1 glass · 1 vp per wonder_stages (self_and_neighbors) · 3+ | low | [ ] |
| Decorators Guild (Age III) | purple · cost 1 stone + 2 ore + 1 loom · decorators · 3+ | medium | [ ] |

## 3. Wonder stages

| Item | What we have | Confidence | OK |
|---|---|---|---|
| Alexandria day stage 1 | start glass · stage 1/3 · cost 2 stone · 3 vp | medium | [ ] |
| Alexandria day stage 2 | start glass · stage 2/3 · cost 2 ore · produce wood/stone/clay/ore (not tradable) | medium | [ ] |
| Alexandria day stage 3 | start glass · stage 3/3 · cost 1 loom + 1 papyrus · 7 vp | low | [ ] |
| Alexandria night stage 1 | start glass · stage 1/3 · cost 2 clay · produce wood/stone/clay/ore (not tradable) | medium | [ ] |
| Alexandria night stage 2 | start glass · stage 2/3 · cost 3 ore · produce glass/papyrus/loom (not tradable) | medium | [ ] |
| Alexandria night stage 3 | start glass · stage 3/3 · cost 4 wood · 7 vp | medium | [ ] |
| Babylon day stage 1 | start wood · stage 1/3 · cost 2 clay · 3 vp | low | [ ] |
| Babylon day stage 2 | start wood · stage 2/3 · cost 2 ore + 1 loom · science_choice | medium | [ ] |
| Babylon day stage 3 | start wood · stage 3/3 · cost 4 wood · 7 vp | medium | [ ] |
| Babylon night stage 1 | start wood · stage 1/2 · cost 2 stone · play_seventh_card | medium | [ ] |
| Babylon night stage 2 | start wood · stage 2/2 · cost 3 clay + 1 glass · science_choice | medium | [ ] |
| Olympia day stage 1 | start clay · stage 1/3 · cost 2 stone · 3 vp | medium | [ ] |
| Olympia day stage 2 | start clay · stage 2/3 · cost 2 wood · free_first_of_each_color | medium | [ ] |
| Olympia day stage 3 | start clay · stage 3/3 · cost 3 clay · 7 vp | medium | [ ] |
| Olympia night stage 1 | start clay · stage 1/3 · cost 2 ore · free_first_of_age; 2 vp | medium | [ ] |
| Olympia night stage 2 | start clay · stage 2/3 · cost 3 clay · free_last_of_age; 3 vp | medium | [ ] |
| Olympia night stage 3 | start clay · stage 3/3 · cost 1 glass + 1 loom + 1 papyrus · 5 vp | medium | [ ] |
| Halikarnassos day stage 1 | start loom · stage 1/3 · cost 2 ore · 3 vp | medium | [ ] |
| Halikarnassos day stage 2 | start loom · stage 2/3 · cost 1 glass + 1 papyrus · build_from_discard | medium | [ ] |
| Halikarnassos day stage 3 | start loom · stage 3/3 · cost 3 stone · 7 vp | medium | [ ] |
| Halikarnassos night stage 1 | start loom · stage 1/3 · cost 2 clay · build_from_discard; 2 vp | medium | [ ] |
| Halikarnassos night stage 2 | start loom · stage 2/3 · cost 1 glass + 1 papyrus · build_from_discard; 1 vp | medium | [ ] |
| Halikarnassos night stage 3 | start loom · stage 3/3 · cost 3 wood · build_from_discard | medium | [ ] |
| Gizah day stage 1 | start stone · stage 1/3 · cost 2 wood · 3 vp | medium | [ ] |
| Gizah day stage 2 | start stone · stage 2/3 · cost 2 clay + 1 loom · 5 vp | medium | [ ] |
| Gizah day stage 3 | start stone · stage 3/3 · cost 4 stone · 7 vp | medium | [ ] |
| Gizah night stage 1 | start stone · stage 1/4 · cost 2 wood · 3 vp | medium | [ ] |
| Gizah night stage 2 | start stone · stage 2/4 · cost 3 stone · 5 vp | medium | [ ] |
| Gizah night stage 3 | start stone · stage 3/4 · cost 3 clay · 5 vp | medium | [ ] |
| Gizah night stage 4 | start stone · stage 4/4 · cost 4 stone + 1 papyrus · 7 vp | medium | [ ] |
| Ephesos day stage 1 | start papyrus · stage 1/3 · cost 2 clay · 3 vp | medium | [ ] |
| Ephesos day stage 2 | start papyrus · stage 2/3 · cost 2 wood · 9 coins | low | [ ] |
| Ephesos day stage 3 | start papyrus · stage 3/3 · cost 2 ore + 1 glass · 7 vp | medium | [ ] |
| Ephesos night stage 1 | start papyrus · stage 1/3 · cost 2 stone · 4 coins; 2 vp | medium | [ ] |
| Ephesos night stage 2 | start papyrus · stage 2/3 · cost 2 wood · 4 coins; 3 vp | medium | [ ] |
| Ephesos night stage 3 | start papyrus · stage 3/3 · cost 2 ore + 1 loom · 4 coins; 5 vp | medium | [ ] |
| Rhodes day stage 1 | start ore · stage 1/3 · cost 2 wood · 3 vp | medium | [ ] |
| Rhodes day stage 2 | start ore · stage 2/3 · cost 3 clay · 2 shields | medium | [ ] |
| Rhodes day stage 3 | start ore · stage 3/3 · cost 4 ore · 7 vp | medium | [ ] |
| Rhodes night stage 1 | start ore · stage 1/2 · cost 3 stone · 1 shields; 3 coins; 3 vp | medium | [ ] |
| Rhodes night stage 2 | start ore · stage 2/2 · cost 4 ore · 1 shields; 4 coins; 4 vp | medium | [ ] |
