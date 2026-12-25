//! What a seat sees. First facts about the table (`REST`), then one block of the same facts
//! for every card and one for every cell of the map, so that a network can read each set with
//! the same weights (`ITEMS` in `tabletop_rl/games/chalkwater/env.py`). What a card does isn't
//! in it: the network keeps numbers of its own for every card and cell (`item_ids`).

use crate::cards::*;
use crate::map::{map, near, CELLS};
use crate::state::*;

pub const REST: usize = 122;
pub const ITEM: usize = 21;
pub const CELL: usize = 21;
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

pub fn observe(s: &State, p: usize, row: &mut [f32]) {
    let mut o = Out { row, at: 0 };
    let q = 1 - p;
    let turn = s.turn == p && !s.over;
    let mine = Place::Built(p as u8);

    o.flag(turn);
    for x in [Phase::Founder, Phase::Research, Phase::Work, Phase::Sale, Phase::Tile(Tile::Pool), Phase::Tile(Tile::Grove), Phase::Tile(Tile::Village), Phase::Last] {
        o.flag(turn && s.phase == x);
    }
    o.flag(turn && matches!(s.phase, Phase::Feed(_)));
    o.n(s.year as usize, 12.0);
    o.flag(s.first == p);
    o.flag(p == 1);
    o.flag(turn && s.acted > 0);
    for i in [p, q] {
        let x = &s.seats[i];
        o.flag(x.passed);
        (0..6).for_each(|g| o.i(x.goods[g], if g == COIN { 50.0 } else { 12.0 }));
        (0..6).for_each(|g| o.i(x.yields[g], if g == COIN { 20.0 } else { 6.0 }));
        o.i(x.standing, 40.0);
        (0..TAGS.len()).for_each(|t| o.n(s.tagged(i, t), 6.0));
        o.n(s.count(Place::Hand(i as u8)), 12.0);
        o.n(s.count(Place::Built(i as u8)), 20.0);
        o.n(s.tiles_of(i, Tile::Grove), 8.0);
        o.n(s.tiles_of(i, Tile::Village), 5.0);
        o.flag(x.goods[SEED] >= PLANTING);
        o.flag(x.goods[HEAT] >= HEATING);
        o.put(s.score(i) as f32 / 60.0);
    }
    o.put(((s.score(p) - s.score(q)) as f32 / 15.0).clamp(-3.0, 3.0));
    for (n, top) in [(s.warmth, WARMTH), (s.cover, COVER), (s.pools, POOLS)] {
        o.n(n as usize, f32::from(top));
        o.flag(n == top);
    }
    o.n((WARMTH + COVER + POOLS - s.warmth - s.cover - s.pools) as usize, 42.0);
    for h in 0..HONOURS {
        o.flag(s.honours[h] == Some(p as u8));
        o.flag(s.honours[h] == Some(q as u8));
        [p, q].iter().for_each(|&i| o.put((f32::from(s.reached(i, h)) / f32::from(HONOUR_NEEDS[h])).min(1.0)));
    }
    o.n(s.honours.iter().flatten().count(), 3.0);
    for c in 0..CONTESTS {
        let (a, b) = (s.standing_in(p, c), s.standing_in(q, c));
        o.flag(s.contests[c].is_some());
        o.flag(a >= b);
        o.put((f32::from(a - b) / 5.0).clamp(-3.0, 3.0));
    }
    o.i(s.contest_price().unwrap_or(40), 20.0);
    let paying = if let Phase::Pay(x) = s.phase { turn.then_some(x) } else { None };
    o.flag(paying.is_some());
    o.flag(paying.is_some_and(|x| x.of as usize == IRON));
    o.i(paying.map_or(0, |x| x.iron), 6.0);
    o.i(paying.map_or(0, |x| x.stone), 6.0);
    o.i(paying.map_or(0, |x| s.coins_for(&x)), 20.0);
    debug_assert_eq!(o.at, REST);

    for k in 0..KINDS {
        let (c, at) = (&CARDS[k], s.place[k]);
        // all 0 for a card that the seat can't see, so that a network can leave it out
        let known = !matches!(at, Place::Deck | Place::Discard | Place::Out) && !matches!(at, Place::Hand(i) | Place::Look(i) if i as usize == q);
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
            o.put((f32::from(cost - s.seats[p].goods[COIN]) / 20.0).clamp(0.0, 1.0));
            o.flag(met);
            let short = match c.need {
                Need::AtLeast(w, n) => i16::from(n) - i16::from(s.gauge(w)),
                Need::Tags(t, n) => i16::from(n) - s.tagged(p, t) as i16,
                Need::AtMost(..) | Need::None => 0,
            };
            o.i(short.max(0), 8.0);
            // how soon it will be too late
            o.i(if let Need::AtMost(w, n) = c.need { i16::from(n) + 1 - i16::from(s.gauge(w)) } else { 0 }, 4.0);
            o.flag(turn && s.can_play(p, k));
        } else {
            (0..7).for_each(|_| o.put(0.0));
        }
        let ability = c.ability.is_some() && !s.used[k];
        o.flag(at == mine && ability);
        o.flag(turn && s.can_use(p, k));
        o.flag(theirs && ability);
        o.n(if at == mine { s.markers[k] as usize } else { 0 }, 5.0);
        o.n(if theirs { s.markers[k] as usize } else { 0 }, 5.0);
        o.flag(c.holds());
        o.put(if k < PROJECTS { s.card_points(p, k) as f32 / 4.0 } else { 0.0 });
        o.put(if theirs { s.card_points(q, k) as f32 / 4.0 } else { 0.0 });
        o.flag(paying.is_some_and(|x| x.card as usize == k));
    }
    for c in 0..CELLS {
        let (b, on) = (&map().bonus[c], s.tiles[c]);
        o.flag(map().hollow[c]);
        for (n, scale) in [(b.stone, 2.0), (b.iron, 2.0), (b.seed, 2.0), (b.card, 2.0)] {
            o.n(n as usize, scale);
        }
        o.flag(on.is_none());
        o.flag(matches!(on, Some((Tile::Pool, _))));
        for t in [Tile::Grove, Tile::Village] {
            [p, q].iter().for_each(|&i| o.flag(on == Some((t, i as u8))));
        }
        let beside = |f: &dyn Fn(usize) -> bool| near(c).filter(|&x| f(x)).count();
        o.n(beside(&|x| matches!(s.tiles[x], Some((Tile::Pool, _)))), 3.0);
        for t in [Tile::Grove, Tile::Village] {
            [p, q].iter().for_each(|&i| o.n(beside(&|x| s.tiles[x] == Some((t, i as u8))), 3.0));
        }
        o.n(beside(&|x| s.tiles[x].is_none() && !map().hollow[x]), 6.0);
        o.n(beside(&|x| s.tiles[x].is_none() && map().hollow[x]), 3.0);
        o.flag(s.can_place(p, Tile::Village, c));
        o.flag(s.can_place(p, Tile::Grove, c));
        o.flag(turn && s.is_legal(PLACE + c));
    }
    debug_assert_eq!(o.at, OBS_DIM);
}
