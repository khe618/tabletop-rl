//! What a seat sees: first facts about the table (`REST`), then sets of like things, each
//! described by the same facts, so that a network can read a set with the same weights
//! (`ITEMS` in `tabletop_rl/games/fairweather/env.py`): islands, lanes, orders, pairs of goods to
//! swap, and goods. Other seats come in turn order after the one that looks.

use crate::chart::*;
use crate::state::*;

const SEAT: usize = 7 + 2 * GOODS;
pub const REST: usize = PHASES + 3 + 3 + 7 + 3 * SEAT + 2 * SIGNS + 1 + 2 * GOODS + 4 + 3;
pub const ISLE_ITEM: usize = GOODS + SIGNS + 3 + 3 + 3 + 3 + 3 + GOODS + 2 + 3;
const LANE_END: usize = GOODS + 6;
pub const LANE_ITEM: usize = 4 + 2 * LANE_END + 1;
pub const ORDER_ITEM: usize = 2 + GOODS + GOODS + 3 + 1;
pub const PAIR_ITEM: usize = 2 * GOODS + 4 + 4 + 2 + 4;
pub const GOOD_ITEM: usize = GOODS + 3 + 3 + 1 + 1;

/// (first column, things, numbers for each, where the actions on them start)
pub const SETS: [(usize, usize, usize, &[usize]); 5] = [
    (REST, ISLES, ISLE_ITEM, &[SETTLE, LIGHT]),
    (REST + ISLES * ISLE_ITEM, LANES, LANE_ITEM, &[FERRY]),
    (REST + ISLES * ISLE_ITEM + LANES * LANE_ITEM, SHOWN, ORDER_ITEM, &[FILL]),
    (REST + ISLES * ISLE_ITEM + LANES * LANE_ITEM + SHOWN * ORDER_ITEM, PAIRS, PAIR_ITEM,
     &[BANK, OFFER, OFFER + PAIRS, OFFER + 2 * PAIRS]),
    (REST + ISLES * ISLE_ITEM + LANES * LANE_ITEM + SHOWN * ORDER_ITEM + PAIRS * PAIR_ITEM, GOODS, GOOD_ITEM, &[GOOD]),
];
pub const OBS_DIM: usize = SETS[4].0 + GOODS * GOOD_ITEM;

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
    fn n(&mut self, x: u8, scale: f32) {
        self.put(f32::from(x) / scale);
    }
    fn one_of(&mut self, k: usize, n: usize) {
        (0..n).for_each(|i| self.flag(i == k));
    }
}

/// How many of `cost` are missing.
fn missing(have: &Goods, cost: &Goods) -> u8 {
    have.iter().zip(cost).map(|(h, c)| c.saturating_sub(*h)).sum()
}

pub fn observe(s: &State, p: usize, row: &mut [f32]) {
    let mut o = Out { row, at: 0 };
    let seats: [usize; N] = std::array::from_fn(|k| (p + k) % N);
    let mine = s.actor == p && !s.over;
    let legal = |a: usize| mine && s.is_legal(a);
    let whose = |x: u8| if x == NONE { N } else { (x as usize + N - p) % N };
    let have = &s.goods[p];

    // cards still in the deck by sign, and what a house yields on the next day, on average
    let left = count_signs(&s.deck) as f32;
    let soon = |i: usize| 2.0 * s.signs[i].iter().map(|&x| f32::from(s.deck[x as usize])).sum::<f32>() / left;
    let mut income = [[0f32; GOODS]; N];
    for i in 0..ISLES {
        for q in 0..N {
            income[q][s.good[i] as usize] += f32::from(s.pips(i) * s.harvest(q, i)) / 10.0;
        }
    }

    // ---- the table
    o.one_of(s.phase as usize, PHASES);
    o.one_of(whose(s.turn as u8), N);
    // which seat it is only matters while setting out. Known all along, self-play turned it into a
    // habit: the first and third players dealt with each other, and the second hardly ever won.
    o.one_of(if s.phase == Phase::Place { p } else { N }, N);
    o.flag(mine);
    o.n(s.round(), 25.0);
    o.n(s.offers, 2.0);
    o.flag(s.mailed);
    let lead = (0..N).map(|q| s.score(q)).max().unwrap();
    o.flag(lead >= TARGET);
    o.put((TARGET as f32 - lead as f32).max(0.0) / 22.0);
    o.n(s.placed as u8, 6.0);
    for q in seats {
        let score = s.score(q);
        o.put(score as f32 / 22.0);
        o.put((score as f32 - s.score(p) as f32) / 8.0);
        o.n(count(&s.goods[q]), 8.0);
        o.n(s.houses.iter().filter(|h| h.contains(&(q as u8))).count() as u8, 6.0);
        o.n(s.light.iter().filter(|&&x| x == q as u8).count() as u8, 3.0);
        o.flag(s.range[q]);
        o.n(s.ferry.iter().filter(|&&x| x == q as u8).count() as u8, 5.0);
        (0..GOODS).for_each(|g| o.n(s.goods[q][g], 4.0));
        (0..GOODS).for_each(|g| o.put(income[q][g]));
    }
    (0..SIGNS).for_each(|k| o.put(f32::from(s.deck[k]) / left * 4.0));
    (0..SIGNS).for_each(|k| o.n(s.weather.iter().filter(|&&w| w as usize == k).count() as u8, 1.0));
    o.put(left / 20.0);
    // the offer on the table, from the side of whoever looks
    let deal = s.offer.map(|x| if p == s.turn { (x.give, x.gives, x.get, x.gets) } else { (x.get, x.gets, x.give, x.gives) });
    let (give, gives, get, gets) = deal.unwrap_or((GOODS, 0, GOODS, 0));
    o.one_of(give, GOODS);
    o.one_of(get, GOODS);
    o.n(gives, 2.0);
    o.n(gets, 2.0);
    o.n(if give < GOODS { have[give] } else { 0 }, 4.0);
    o.n(if get < GOODS { have[get] } else { 0 }, 4.0);
    o.flag(s.yes[seats[1]]);
    o.flag(s.yes[seats[2]]);
    o.flag(s.toll != NONE);
    debug_assert_eq!(o.at, REST);

    let kinds: [bool; GOODS] = std::array::from_fn(|g| (0..ISLES).any(|i| s.good[i] as usize == g && s.has_house(p, i)));

    // ---- islands
    for i in 0..ISLES {
        let g = s.good[i] as usize;
        o.one_of(g, GOODS);
        (0..SIGNS).for_each(|k| o.flag(s.signs[i].contains(&(k as u8))));
        o.n(s.pips(i), 9.0);
        o.put(soon(i));
        o.flag(!kinds[g]);
        seats.iter().for_each(|&q| o.flag(s.has_house(q, i)));
        seats.iter().for_each(|&q| o.flag(s.light[i] == q as u8));
        o.n(s.room(i) as u8, 2.0);
        let way = s.way(p, i);
        o.flag(way == Some(NONE));
        o.flag(way.is_some_and(|q| q != NONE));
        o.flag(s.way(seats[1], i).is_some());
        o.flag(s.way(seats[2], i).is_some());
        o.put(income[p][g]);
        let mut near = [0f32; GOODS];
        lanes_of(i).filter(|&(_, j)| s.room(j) > 0 && !s.has_house(p, j)).for_each(|(_, j)| near[s.good[j] as usize] += f32::from(s.pips(j)) / 9.0);
        near.iter().for_each(|&x| o.put(x));
        o.n(lanes_of(i).filter(|&(_, j)| s.has_house(p, j)).count() as u8, 3.0);
        o.n(lanes_of(i).filter(|&(l, _)| s.ferry[l] == NONE).count() as u8, 5.0);
        o.flag(legal(SETTLE + i));
        o.flag(legal(LIGHT + i));
        o.n(lanes_of(i).filter(|&(_, j)| s.room(j) == ROOM).count() as u8, 5.0);
    }
    debug_assert_eq!(o.at, SETS[1].0);

    // ---- lanes, the end nearer to the seat first
    for (l, &(a, b)) in LANE.iter().enumerate() {
        o.flag(s.ferry[l] == NONE);
        seats.iter().for_each(|&q| o.flag(s.ferry[l] == q as u8));
        let ends = if s.has_house(p, b) && !s.has_house(p, a) { [b, a] } else { [a, b] };
        for i in ends {
            let g = s.good[i] as usize;
            o.one_of(g, GOODS);
            o.n(s.pips(i), 9.0);
            o.flag(s.has_house(p, i));
            o.flag(s.has_house(seats[1], i) || s.has_house(seats[2], i));
            o.n(s.room(i) as u8, 2.0);
            o.flag(s.way(p, i).is_some());
            o.flag(!kinds[g]);
        }
        o.flag(legal(FERRY + l));
    }
    debug_assert_eq!(o.at, SETS[2].0);

    // ---- orders
    let nothing = Order { name: "", needs: [0; GOODS], worth: 0 };
    for (k, &x) in s.orders.iter().enumerate() {
        let r = if x == NONE { &nothing } else { &ORDER[x as usize] };
        o.flag(x != NONE);
        o.n(r.worth, 4.0);
        r.needs.iter().for_each(|&n| o.n(n, 3.0));
        (0..GOODS).for_each(|g| o.n(r.needs[g].saturating_sub(have[g]), 3.0));
        seats.iter().for_each(|&q| o.n(missing(&s.goods[q], &r.needs), 4.0));
        o.flag(legal(FILL + k));
    }
    debug_assert_eq!(o.at, SETS[3].0);

    // ---- pairs of goods: what giving one and getting the other would mean
    let house = |g: &Goods| missing(g, &HOUSE_COST);
    let light = |g: &Goods| missing(g, &LIGHT_COST);
    for k in 0..PAIRS {
        let (give, get) = pair(k);
        o.one_of(give, GOODS);
        o.one_of(get, GOODS);
        o.n(have[give], 4.0);
        o.n(have[get], 4.0);
        o.n(s.rate(p, give), 3.0);
        o.put(income[p][give] - income[p][get]);
        for q in [seats[1], seats[2]] {
            o.n(s.goods[q][give], 4.0);
            o.n(s.goods[q][get], 4.0);
        }
        let mut then = *have;
        then[give] = then[give].saturating_sub(1);
        then[get] += 1;
        o.put(f32::from(house(have)) - f32::from(house(&then)));
        o.put(f32::from(light(have)) - f32::from(light(&then)));
        o.flag(legal(BANK + k));
        (0..3).for_each(|d| o.flag(legal(OFFER + d * PAIRS + k)));
    }
    debug_assert_eq!(o.at, SETS[4].0);

    // ---- goods
    for g in 0..GOODS {
        o.one_of(g, GOODS);
        seats.iter().for_each(|&q| o.n(s.goods[q][g], 4.0));
        seats.iter().for_each(|&q| o.put(income[q][g]));
        o.n(s.rate(p, g), 3.0);
        o.flag(legal(GOOD + g));
    }
    debug_assert_eq!(o.at, OBS_DIM);
}
