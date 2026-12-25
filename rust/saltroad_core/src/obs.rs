//! What a seat sees. First facts about the table (`REST`), then one block of the same facts
//! for every kind of card, so that a network can read them all with the same weights
//! (`ITEMS` in `tabletop_rl/games/saltroad/env.py`).

use crate::cards::*;
use crate::state::*;

pub const REST: usize = PHASES + 27;
/// Numbers for a kind of card: what it is, the market, the seat's own cards, the other's.
pub const ITEM: usize = KINDS + 7 + 5 + 10 + 3;
pub const OBS_DIM: usize = REST + KINDS * ITEM;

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
}

pub fn observe(s: &State, p: usize, row: &mut [f32]) {
    let mut o = Out { row, at: 0 };
    let (me, other) = (&s.seats[p], &s.seats[1 - p]);
    let mine = s.turn == p && !s.over;
    let (own, theirs) = (s.owned(p), s.owned(1 - p));
    let goods = s.goods(p);
    let today = |x: u8| if mine { x as usize } else { 0 };

    (0..PHASES).for_each(|i| o.flag(mine && s.phase as usize == i));
    o.n(s.day as usize, 24.0);
    [1, 2, 4].iter().for_each(|&n| o.flag(s.day + n > DAYS));
    o.n(today(s.light), 3.0);
    o.flag(mine && s.light > 0);
    o.n(today(s.salt), 10.0);
    o.n(goods as usize, 10.0);
    o.n(today(s.count), 5.0);
    o.flag(mine && s.count == 0);
    o.flag(mine && s.cheaper);
    o.n(today(s.room), 1.0);
    o.n(today(s.sweeps), 2.0);
    o.n(size(&me.hand), 5.0);
    o.n(me.deck_size(), 10.0);
    o.n(size(&me.discard), 10.0);
    o.n(size(&own), 20.0);
    o.n(size(&theirs), 20.0);
    let (a, b) = (s.score(p) as f32, s.score(1 - p) as f32);
    o.put(a / 40.0);
    o.put(b / 40.0);
    o.put((a - b).clamp(-20.0, 20.0) / 10.0);
    o.n(s.supply[COLOSSUS] as usize, 8.0);
    o.flag(p == 1);
    o.flag(me.shaded);
    o.flag(other.shaded);
    o.flag(other.bag[WATCHDOG] > 0);
    o.n(own.iter().filter(|&&n| n > 0).count(), 12.0);
    debug_assert_eq!(o.at, REST);

    let purse = goods + if mine { s.salt } else { 0 };
    for (k, c) in CARDS.iter().enumerate() {
        (0..KINDS).for_each(|i| o.flag(i == k));
        [Type::Goods, Type::Relic, Type::Company].iter().for_each(|&t| o.flag(c.typ == t));
        o.n(c.salt as usize, 4.0);
        o.n(c.prestige as usize, 8.0);
        o.n(c.cost as usize, 10.0);
        o.flag(c.typ == Type::Burden);

        let cost = if mine { s.cost(k) } else { c.cost };
        o.flag(s.market[k]);
        o.n(cost as usize, 10.0);
        o.flag(s.market[k] && s.supply[k] > 0 && cost <= purse);
        o.n(s.supply[k] as usize, 8.0);
        o.flag(s.supply[k] == 0);

        let top = me.top.iter().filter(|&&x| x as usize == k).count();
        o.n(own[k] as usize, 4.0);
        o.flag(me.hand[k] > 0);
        o.n(me.hand[k] as usize, 3.0);
        o.n(me.deck[k] as usize, 3.0);
        o.n(top, 1.0);
        o.flag(me.top.last() == Some(&(k as u8)));
        o.n(me.discard[k] as usize, 3.0);
        o.n(me.played[k] as usize, 3.0);
        o.n(me.bag[k] as usize, 1.0);
        o.n(today(s.look[k]), 1.0);

        o.n((theirs[k] - other.discard[k] - other.bag[k]) as usize, 3.0);
        o.n(other.discard[k] as usize, 3.0);
        o.n(other.bag[k] as usize, 1.0);
    }
    debug_assert_eq!(o.at, OBS_DIM);
}
