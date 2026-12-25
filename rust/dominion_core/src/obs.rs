//! What a seat sees. First facts about the table (`REST`), then one block of the same facts
//! for every kind of card, so that a network can read them all with the same weights
//! (`ITEMS` in `tabletop_rl/games/dominion/env.py`).

use crate::cards::*;
use crate::state::*;

pub const REST: usize = PHASES + 29;
/// Numbers for a kind of card: what it is, the supply, the seat's own cards, the other's.
pub const ITEM: usize = KINDS + 12 + 7 + 14 + 5;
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
    let (asked, mine) = (s.asked == p && !s.over, s.turn == p && !s.over);
    let (own, theirs, hidden) = (s.owned(p), s.owned(1 - p), s.hidden(1 - p));
    let treasure = s.treasure(p);
    let if_asked = |x: u8| if asked { x as usize } else { 0 };

    (0..PHASES).for_each(|i| o.flag(asked && s.phase as usize == i));
    o.flag(mine);
    // open to both: whoever's turn it is
    o.n(s.actions as usize, 3.0);
    o.flag(s.actions > 0);
    o.n(s.buys as usize, 2.0);
    o.n(s.coins as usize, 8.0);
    o.n(s.merchants as usize, 2.0);
    o.n(treasure as usize, 8.0);
    o.n(if_asked(s.left), 4.0);
    o.n(if_asked(s.limit), 8.0);
    o.n(if mine { s.todo.iter().filter(|t| matches!(t, Task::Play(_))).count() } else { 0 }, 2.0);
    o.n(me.turns as usize, 20.0);
    o.flag(me.turns > other.turns);
    o.flag(me.turns < other.turns);
    o.n(size(&me.hand), 5.0);
    o.n(size(&other.hand), 5.0);
    o.n(me.deck_size(), 10.0);
    o.n(other.deck_size(), 10.0);
    o.n(size(&me.discard), 10.0);
    o.n(size(&own), 20.0);
    o.n(size(&theirs), 20.0);
    let (a, b) = (s.score(p) as f32, s.score(1 - p) as f32);
    o.put(a / 30.0);
    o.put(b / 30.0);
    o.put((a - b).clamp(-20.0, 20.0) / 10.0);
    o.n(s.supply[PROVINCE] as usize, 8.0);
    o.flag(s.supply[PROVINCE] <= 2);
    let empty = s.empty_piles();
    o.flag(empty >= 1);
    o.flag(empty >= 2);
    // money per card, all in all
    let worth = |all: &Pile| (0..KINDS).filter(|&k| is(k, Type::Treasure)).map(|k| usize::from(all[k] * CARDS[k].coins)).sum::<usize>();
    o.put(worth(&own) as f32 / size(&own).max(1) as f32);
    o.put(worth(&theirs) as f32 / size(&theirs).max(1) as f32);
    debug_assert_eq!(o.at, REST);

    let purse = if s.phase == Phase::Buy && mine { s.coins } else { treasure + if mine { s.coins } else { 0 } };
    let limit = if asked { s.limit } else { 0 };
    for (k, c) in CARDS.iter().enumerate() {
        (0..KINDS).for_each(|i| o.flag(i == k));
        [Type::Treasure, Type::Victory, Type::Action].iter().for_each(|&t| o.flag(c.typ == t));
        o.flag(c.attack);
        o.flag(k == MOAT);
        o.n(c.cost as usize, 8.0);
        o.put(f32::from(c.vp) / 6.0);
        o.n(if c.typ == Type::Treasure { c.coins as usize } else { 0 }, 3.0);
        o.n(c.cards as usize, 3.0);
        o.n(c.actions as usize, 2.0);
        o.n(c.buys as usize, 1.0);
        o.n(if c.typ == Type::Action { c.coins as usize } else { 0 }, 2.0);

        o.flag(s.kinds[k]);
        o.n(s.supply[k] as usize, 10.0);
        o.flag(s.kinds[k] && s.supply[k] == 0);
        o.flag(s.supply[k] == 1);
        o.flag(s.supply[k] > 0 && c.cost <= purse);
        o.flag(s.supply[k] > 0 && limit > 0 && c.cost <= limit);
        o.n(s.trash[k] as usize, 4.0);

        let look = s.looked_at() != Some(1 - p) || s.phase == Phase::Bandit;
        o.n(own[k] as usize, 4.0);
        o.put(own[k] as f32 * 5.0 / size(&own).max(1) as f32);
        o.flag(me.hand[k] > 0);
        o.n(me.hand[k] as usize, 3.0);
        o.n(me.deck[k] as usize, 3.0);
        o.n(me.top.iter().filter(|t| t.0 as usize == k).count(), 1.0);
        o.flag(me.top.last().is_some_and(|t| t.0 as usize == k));
        o.n(me.discard[k] as usize, 3.0);
        o.n(me.played[k] as usize, 3.0);
        o.n(me.aside[k] as usize, 1.0);
        o.n(if look { s.look[k] as usize } else { 0 }, 1.0);
        // still to be played, or the attack to answer
        o.n(s.todo.iter().filter(|t| matches!(t, Task::Play(b) | Task::Effect(b) if *b as usize == k)).count(), 1.0);
        o.flag(asked && s.is_legal(CHOOSE + k));
        o.flag(asked && s.is_legal(PLAY + k));

        o.n(theirs[k] as usize, 4.0);
        o.n(hidden[k] as usize, 3.0);
        o.n((other.discard[k] - other.unseen[k]) as usize, 3.0);
        o.n(other.played[k] as usize, 3.0);
        o.n(other.top.iter().filter(|t| t.1 && t.0 as usize == k).count(), 1.0);
    }
    debug_assert_eq!(o.at, OBS_DIM);
}
