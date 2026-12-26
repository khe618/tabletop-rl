//! What a seat sees. First facts about the table (`REST`), then one block of the same facts
//! for every card and one for every cell of the map, so that a network can read each set with
//! the same weights (`ITEMS` in `tabletop_rl/games/terraforming_mars/env.py`). What a card does isn't
//! in it: the network keeps numbers of its own for every card and cell (`item_ids`).

use crate::cards::*;
use crate::map::{map, near, CELLS};
use crate::state::*;

const SEAT: usize = 36;
const PHASES: usize = 29;
pub const REST: usize = 1 + PHASES + 6 + 5 + 2 * SEAT + 8 + 5 * 4 + 1 + 5 * 3 + 1 + 6 + N + 2 + 3 * (SEAT + 2) + 5 * 3 * 3;
pub const ITEM: usize = 22 + 3 * 2;
pub const CELL: usize = 26 + 3 * 5 + 1;
pub const OBS_DIM: usize = REST + KINDS * ITEM + CELLS * CELL;

struct Out<'a> {
    row: &'a mut [f32],
    at: usize,
}

impl Out<'_> {
    fn put(&mut self, x: f32) {
        self.row[self.at] = x;
        self.at += 1;
    }
    fn flag(&mut self, x: bool) {
        self.put(f32::from(u8::from(x)));
    }
    fn n(&mut self, x: usize, scale: f32) {
        self.put(x as f32 / scale);
    }
    fn i(&mut self, x: i16, scale: f32) {
        self.put(f32::from(x) / scale);
    }
}

fn seat(o: &mut Out, s: &State, i: usize) {
    let x = &s.seats[i];
    o.flag(x.passed);
    (0..6).for_each(|g| o.i(x.goods[g], if g == MC { 50.0 } else { 12.0 }));
    (0..6).for_each(|g| o.i(x.production[g], if g == MC { 20.0 } else { 6.0 }));
    o.i(x.rating, 40.0);
    (0..TAGS.len()).for_each(|t| o.n(s.tagged(i, t), 6.0));
    o.n(s.count(Place::Hand(i as u8)), 12.0);
    o.n(s.count(Place::Built(i as u8)), 20.0);
    o.n(s.tiles_of(i, Tile::Greenery), 8.0);
    o.n(s.tiles_of(i, Tile::City), 5.0);
    o.n(s.tiles_of(i, Tile::Special), 4.0);
    o.flag(x.goods[PLANTS] >= s.planting(i));
    o.flag(x.goods[HEAT] >= HEATING);
    o.i(x.next_off, 8.0);
    o.n(s.flex(i) as usize, 4.0);
    o.flag(x.raised);
    o.flag(s.protected(i));
    o.put(s.score(i) as f32 / 60.0);
}

/// Every phase has a number, and a tile phase one for each tile.
fn phase(x: Phase) -> usize {
    match x {
        Phase::Corporation => 0,
        Phase::Research => 1,
        Phase::Work => 2,
        Phase::Pay(_) => 3,
        Phase::Sale => 4,
        Phase::Tile(t, _) => 5 + t as usize,
        Phase::Which => 9,
        Phase::Choice(_) => 10,
        Phase::Gift(..) => 11,
        Phase::Favorite => 12,
        Phase::Prey => 13,
        Phase::Cut(..) => 14,
        Phase::Hit(..) => 15,
        Phase::Rob(..) => 16,
        Phase::Virus => 17,
        Phase::Inspect => 18,
        Phase::Pick(_) => 19,
        Phase::Claim => 20,
        Phase::Copy => 21,
        Phase::Insulate => 22,
        Phase::SellPower => 23,
        Phase::Flood => 24,
        Phase::Swap => 25,
        Phase::Enhance(_) => 26,
        Phase::Confer => 27,
        Phase::Last => 28,
    }
}

pub fn observe(s: &State, p: usize, row: &mut [f32]) {
    let mut o = Out { row, at: 0 };
    // the next player, and those after; with fewer players the last are empty, and all 0
    let q = (p + 1) % N.min(s.n.max(2));
    let more: [usize; 3] = std::array::from_fn(|i| if i + 2 < s.n { (p + 2 + i) % s.n } else { N });
    let turn = s.turn == p && !s.over;
    let mine = Place::Built(p as u8);

    o.flag(turn);
    (0..PHASES).for_each(|i| o.flag(turn && phase(s.phase) == i));
    (0..6).for_each(|i| o.flag(turn && matches!(s.phase, Phase::Cut(g, _) | Phase::Hit(g, ..) if g as usize == i)));
    o.n(s.generation as usize, 12.0);
    o.flag(s.first == p);
    o.flag(p == 1);
    o.flag(turn && s.acted > 0);
    o.n(s.cities(), 8.0);
    [p, q].iter().for_each(|&i| seat(&mut o, s, i));
    o.put(((s.score(p) - s.score(q)) as f32 / 15.0).clamp(-3.0, 3.0));
    for (n, top) in [(s.temperature, TEMPERATURE), (s.oxygen, OXYGEN), (s.oceans, OCEANS)] {
        o.n(n as usize, f32::from(top));
        o.flag(n == top);
    }
    o.n((TEMPERATURE + OXYGEN + OCEANS - s.temperature - s.oxygen - s.oceans) as usize, 42.0);
    for h in 0..MILESTONES {
        o.flag(s.milestones[h] == Some(p as u8));
        o.flag(s.milestones[h] == Some(q as u8));
        [p, q].iter().for_each(|&i| o.put((f32::from(s.reached(i, h)) / f32::from(MILESTONE_NEEDS[h])).min(1.0)));
    }
    o.n(s.milestones.iter().flatten().count(), 3.0);
    for c in 0..AWARDS {
        let (a, b) = (s.rating_in(p, c), s.rating_in(q, c));
        o.flag(s.awards[c].is_some());
        o.flag(a >= b);
        o.put((f32::from(a - b) / 5.0).clamp(-3.0, 3.0));
    }
    o.i(s.award_price().unwrap_or(40), 20.0);
    let paying = if let Phase::Pay(x) = s.phase { turn.then_some(x) } else { None };
    o.flag(paying.is_some_and(|x| x.of as usize == TITANIUM));
    o.flag(paying.is_some_and(|x| x.of as usize == STEEL));
    o.i(paying.map_or(0, |x| x.titanium), 6.0);
    o.i(paying.map_or(0, |x| x.steel), 6.0);
    o.i(paying.map_or(0, |x| x.heat), 12.0);
    o.i(paying.map_or(0, |x| s.money_for(p, &x)), 20.0);
    // what more than two players add
    (1..=N).for_each(|n| o.flag(s.n == n));
    (0..2).for_each(|i| o.flag(s.off[i].is_some()));
    for i in more {
        if i == N {
            (0..SEAT + 2).for_each(|_| o.put(0.0));
        } else {
            seat(&mut o, s, i);
            o.flag(s.first == i);
            o.put(((s.score(p) - s.score(i)) as f32 / 15.0).clamp(-3.0, 3.0));
        }
    }
    for i in more {
        for h in 0..MILESTONES {
            o.flag(i < N && s.milestones[h] == Some(i as u8));
            o.put(if i < N { (f32::from(s.reached(i, h)) / f32::from(MILESTONE_NEEDS[h])).min(1.0) } else { 0.0 });
            o.put(if i < N { (f32::from(s.rating_in(p, h) - s.rating_in(i, h)) / 5.0).clamp(-3.0, 3.0) } else { 0.0 });
        }
    }
    debug_assert_eq!(o.at, REST);

    for k in 0..KINDS {
        let (c, at) = (&CARDS[k], s.place[k]);
        // all 0 for a card that the seat can't see, so that a network can leave it out
        let known = !matches!(at, Place::Deck | Place::Discard | Place::Out) && !matches!(at, Place::Hand(i) | Place::Look(i) if i as usize != p);
        if !known {
            (0..ITEM).for_each(|_| o.put(0.0));
            continue;
        }
        let theirs = at == Place::Built(q as u8);
        [Place::Hand(p as u8), Place::Look(p as u8), mine].iter().for_each(|&x| o.flag(at == x));
        o.flag(theirs);
        o.flag(matches!(at, Place::Done(_)));
        // the rest only matters, and is only known, for some
        if matches!(at, Place::Hand(i) | Place::Look(i) if i as usize == p) {
            let (cost, met) = (s.cost(p, k), s.needs_met(p, k));
            o.i(cost, 20.0);
            o.flag(s.payment(p, k).is_some());
            o.put((f32::from(cost - s.seats[p].goods[MC]) / 20.0).clamp(0.0, 1.0));
            o.flag(met);
            // how much is missing, and how soon it will be too late
            let flex = i16::from(s.flex(p));
            let short = c.need.iter().map(|x| match *x {
                Need::AtLeast(w, n) => i16::from(n) - flex - i16::from(s.gauge(w)),
                Need::Tags(t, n) => i16::from(n) - s.tagged(p, t) as i16,
                Need::CitiesInPlay(n) => n as i16 - s.cities() as i16,
                _ => 0,
            }).max().unwrap_or(0);
            o.i(short.max(0), 8.0);
            o.i(c.need.iter().map(|x| if let Need::AtMost(w, n) = *x { i16::from(n) + flex + 1 - i16::from(s.gauge(w)) } else { 0 }).max().unwrap_or(0), 4.0);
            o.flag(turn && s.can_play(p, k));
        } else {
            (0..7).for_each(|_| o.put(0.0));
        }
        let ability = !c.abilities.is_empty() && !s.used[k];
        o.flag(at == mine && ability);
        o.flag(turn && s.usable(p, k));
        o.flag(theirs && ability);
        o.n(if at == mine { s.markers[k] as usize } else { 0 }, 5.0);
        o.n(if theirs { s.markers[k] as usize } else { 0 }, 5.0);
        o.flag(c.holds.is_some());
        o.put(if k < PROJECTS { s.card_points(p, k) as f32 / 4.0 } else { 0.0 });
        o.put(if theirs { s.card_points(q, k) as f32 / 4.0 } else { 0.0 });
        let asks = match s.phase {
            Phase::Pay(Pay { bill: Bill::Card(b) | Bill::Use(b, _) | Bill::Buy(b, _), .. }) => b as usize == k,
            Phase::Enhance(b) => b as usize == k,
            _ => s.by as usize == k,
        };
        o.flag(turn && asks);
        o.flag(turn && s.is_legal(TAKE + k));
        for i in more {
            let his = at == Place::Built(i as u8);
            o.flag(his);
            o.n(if his { s.markers[k] as usize } else { 0 }, 5.0);
        }
    }
    for c in 0..CELLS {
        let (b, on) = (&map().bonus[c], s.tiles[c]);
        // all 0 for a free cell with nothing beside it, unless a tile can go there now: a network can leave it out
        let far = on.is_none() && s.claims[c].is_none() && near(c).all(|x| s.tiles[x].is_none());
        if far && !(turn && s.is_legal(PLACE + c)) {
            (0..CELL).for_each(|_| o.put(0.0));
            continue;
        }
        o.flag(map().reserved[c]);
        for (n, scale) in [(b.steel, 2.0), (b.titanium, 2.0), (b.plant, 2.0), (b.card, 2.0)] {
            o.n(n as usize, scale);
        }
        o.flag(on.is_none());
        o.flag(matches!(on, Some((Tile::Ocean, _))));
        for t in [Tile::Greenery, Tile::City] {
            [p, q].iter().for_each(|&i| o.flag(on == Some((t, i as u8))));
        }
        [p, q].iter().for_each(|&i| o.flag(on == Some((Tile::Special, i as u8))));
        o.flag(s.claims[c] == Some(p as u8));
        o.flag(s.claims[c].is_some_and(|i| i as usize != p));
        let beside = |f: &dyn Fn(usize) -> bool| near(c).filter(|&x| f(x)).count();
        o.n(beside(&|x| matches!(s.tiles[x], Some((Tile::Ocean, _)))), 3.0);
        for t in [Tile::Greenery, Tile::City] {
            [p, q].iter().for_each(|&i| o.n(beside(&|x| s.tiles[x] == Some((t, i as u8))), 3.0));
        }
        o.n(beside(&|x| s.tiles[x] == Some((Tile::Special, p as u8))), 3.0);
        o.n(beside(&|x| s.tiles[x].is_none() && !map().reserved[x]), 6.0);
        o.n(beside(&|x| s.tiles[x].is_none() && map().reserved[x]), 3.0);
        o.flag(s.can_place(p, Tile::City, Spot::Free, c));
        o.flag(s.can_place(p, Tile::Greenery, Spot::Free, c));
        o.flag(turn && s.is_legal(PLACE + c));
        for i in more {
            for t in [Tile::Greenery, Tile::City] {
                o.flag(i < N && on == Some((t, i as u8)));
                o.n(if i < N { beside(&|x| s.tiles[x] == Some((t, i as u8))) } else { 0 }, 3.0);
            }
            o.flag(i < N && on == Some((Tile::Special, i as u8)));
        }
        o.flag(matches!(on, Some((_, NOBODY))));
    }
    debug_assert_eq!(o.at, OBS_DIM);
}
