//! What a seat sees. First facts about the table (`REST`), then one block of the same facts
//! for every card, so that a network can read them all with the same weights (`ITEMS` in
//! `tabletop_rl/games/chalkwater/env.py`).

use crate::cards::*;
use crate::state::*;

pub const REST: usize = 72;
pub const ITEM: usize = KINDS + 21;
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
    fn three(&mut self, x: &Three, scale: f32) {
        x.iter().for_each(|&n| self.n(n as usize, scale));
    }
}

pub fn observe(s: &State, p: usize, row: &mut [f32]) {
    let mut o = Out { row, at: 0 };
    let q = 1 - p;
    let (me, other) = (&s.seats[p], &s.seats[q]);
    let (mine, theirs) = (Place::Built(p as u8), Place::Built(q as u8));
    let turn = s.turn == p && !s.over;

    o.flag(turn);
    o.flag(s.keep > 0);
    o.n(if turn { s.keep as usize } else { 0 }, 3.0);
    o.n(s.season as usize, 10.0);
    (0..3).for_each(|n| o.flag(SEASONS - s.season == n));
    o.flag(s.first == p);
    o.flag(p == 1);
    o.flag(me.passed);
    o.flag(other.passed);
    for x in [me, other] {
        o.three(&x.goods, 15.0);
        o.three(&x.yields, 8.0);
        o.n(x.steps as usize, 12.0);
    }
    (0..3).for_each(|t| o.flag(me.goods[t] >= WORK_COST[t]));
    for t in 0..3 {
        o.n(s.tracks[t] as usize, 8.0);
        (1..=TOP).for_each(|n| o.flag(s.tracks[t] >= n));
    }
    let empty = 3 * TOP as usize - s.tracks.iter().map(|&n| n as usize).sum::<usize>();
    o.n(empty, 24.0);
    let (a, b) = (s.score(p) as f32, s.score(q) as f32);
    o.put(a / 40.0);
    o.put(b / 40.0);
    o.put((a - b).clamp(-20.0, 20.0) / 10.0);
    (0..4).for_each(|t| o.n(s.tagged(p, t), 6.0));
    (0..4).for_each(|t| o.n(s.tagged(q, t), 6.0));
    o.n(s.count(mine), 12.0);
    o.n(s.count(theirs), 12.0);
    o.n(s.count(Place::Hand(p as u8)), 6.0);
    o.n(s.count(Place::Hand(q as u8)), 6.0);
    o.n(s.count(Place::Deck), 40.0);
    debug_assert_eq!(o.at, REST);

    for (k, c) in CARDS.iter().enumerate() {
        let at = s.place[k];
        (0..KINDS).for_each(|i| o.flag(i == k));
        [Place::Hand(p as u8), Place::Board, Place::Look(p as u8), mine, theirs, Place::Discard].iter().for_each(|&x| o.flag(at == x));
        let cost = s.cost(p, k);
        o.three(&cost, 10.0);
        o.flag(s.can_pay(p, &cost));
        o.n((0..3).map(|i| cost[i].saturating_sub(me.goods[i]) as usize).sum(), 10.0);
        o.flag(s.needs_met(k));
        let short = match c.need {
            Need::AtLeast(t, n) => n.saturating_sub(s.tracks[t]),
            Need::AtMost(t, n) => (n + 1).saturating_sub(s.tracks[t]),
            Need::None => 0,
        };
        o.n(short as usize, 6.0);
        o.flag(s.can_build(p, k));
        o.flag(at == mine && c.ability.is_some() && !s.used[k]);
        o.flag(s.can_use(p, k));
        o.flag(at == theirs && c.ability.is_some() && !s.used[k]);
        o.n(if at == mine { s.markers[k] as usize } else { 0 }, 5.0);
        o.n(if at == theirs { s.markers[k] as usize } else { 0 }, 5.0);
        o.put(s.end_points(p, k) as f32 / 5.0);
        o.put(s.end_points(q, k) as f32 / 5.0);
    }
    debug_assert_eq!(o.at, OBS_DIM);
}
