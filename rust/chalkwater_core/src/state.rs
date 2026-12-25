//! The rules, for one to five players. They follow the well-known game about warming up a planet; the
//! setting, the map and the cards are this game's own.
//!
//! Players start with a standing of 20, a founder (one of two) and any of ten cards at 3
//! coins each. A year:
//!
//! 1. **Research** (not in the first year). Look at four cards and buy any at 3 coins each.
//! 2. **Work.** In turn, one or two actions, until all have passed. The next player starts the next year.
//! 3. **Yields.** Power left over turns into heat. Then everyone gets coins equal to their
//!    standing, and what their yields say.
//!
//! Actions: play a card; use a card in play, once a year each; a standing order (`Order`);
//! turn 8 seedlings into a grove, or 8 heat into a step of warmth; claim an honour for 8 coins;
//! open a contest for 8, 14, then 20.
//!
//! The valley has three gauges: warmth (19 steps), cover (14, one with every grove) and pools
//! (9). Raising one adds 1 to the player's standing. Once all three are full, the year is
//! finished, players may plant their last groves, and the points are counted: standing,
//! honours, contests, groves, villages and cards. Coins break a tie.
//!
//! Of a contest, the first gets 5 points and, with three or more players, the second 2.
//!
//! **Alone**, one starts with a standing of 14 and two villages and two groves that are nobody's.
//! There are no honours or contests. The game lasts 14 years, and is won if the gauges are full.
//!
//! Hands and cards looked at are secret. The deck is kept as a set, and a card is drawn at
//! random when it is needed.

use crate::cards::*;
use crate::map::{map, near, CELLS};
use crate::rng::Rng;

/// The most players there can be.
pub const N: usize = 5;
/// Owner of the tiles that lie there from the start when one plays alone.
pub const NOBODY: u8 = N as u8;
pub const WARMTH: u8 = 19;
pub const COVER: u8 = 14;
pub const POOLS: u8 = 9;
pub const START: i16 = 20;
pub const ALONE: i16 = 14;
pub const ALONE_YEARS: u8 = 14;
pub const CARD: i16 = 3;
pub const PLANTING: i16 = 8;
pub const HEATING: i16 = 8;
pub const WORTH_STONE: i16 = 2;
pub const WORTH_IRON: i16 = 3;
/// A game that nobody finishes is stopped after this year.
pub const YEARS: u8 = 40;

// Four actions for every card, founders too, so that a network can read them alike.
pub const PLAY: usize = 0;
pub const USES: usize = PLAY + KINDS;
/// Take a founder, buy a card, or choose the card that gets markers.
pub const TAKE: usize = USES + KINDS;
pub const SELL: usize = TAKE + KINDS;
pub const PLACE: usize = SELL + KINDS;
pub const ORDER: usize = PLACE + CELLS;
pub const ORDERS: usize = 4;
/// Prices of the standing orders: a power yield, warmth, a pool, a grove; and a village.
pub const PRICES: [i16; ORDERS + 1] = [11, 14, 18, 23, 25];
pub const PLANT_GROVE: usize = ORDER + ORDERS + 1;
pub const WARM_UP: usize = PLANT_GROVE + 1;
pub const HONOUR: usize = WARM_UP + 1;
pub const HONOURS: usize = 5;
pub const CONTEST: usize = HONOUR + HONOURS;
pub const CONTESTS: usize = 5;
/// Buy or sell no more, end the turn after one action, pass for the year, or plant no more.
pub const DONE: usize = CONTEST + CONTESTS;
/// While paying: one stone or iron less than proposed, or one more, though part of it is wasted.
pub const LESS: usize = DONE + 1;
pub const MORE: usize = DONE + 2;
/// Choose who loses goods: the next player, the one after, and so on.
pub const TARGET: usize = DONE + 3;
pub const N_ACTIONS: usize = TARGET + N - 1;
pub const HONOUR_PRICE: i16 = 8;
pub const CONTEST_PRICES: [i16; 3] = [8, 14, 20];
pub const PRIZE: i32 = 5;
pub const SECOND: i32 = 2;
pub const HONOUR_NAMES: [&str; HONOURS] = ["Steward", "Reeve", "Planter", "Mason", "Dreamer"];
pub const HONOUR_NEEDS: [u8; HONOURS] = [35, 3, 3, 8, 16];
pub const CONTEST_NAMES: [&str; CONTESTS] = ["Landholder", "Treasurer", "Scholar", "Stoker", "Smith"];

#[derive(Clone, Copy, Default, PartialEq, Eq, Debug)]
pub struct Bonus {
    pub stone: u8,
    pub iron: u8,
    pub seed: u8,
    pub card: u8,
}

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum Place {
    Deck,
    Discard,
    Hand(u8),
    Look(u8),
    Built(u8),
    /// A job that has been done.
    Done(u8),
    Out,
}

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum Phase {
    Founder,
    Research,
    Work,
    /// How to pay for a card in hand, when there is a choice.
    Pay(Pay),
    /// Selling cards from the hand: any number is one action.
    Sale,
    Tile(Tile),
    Feed(u8),
    /// Somebody loses up to this much of a good.
    Target(u8, u8),
    /// After the last year: groves for seedlings.
    Last,
}

/// A payment being made: first how much iron, then how much stone; coins make up the rest.
#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub struct Pay {
    pub card: u8,
    pub iron: i16,
    pub stone: i16,
    /// `IRON` or `STONE`: which is being chosen.
    pub of: u8,
    /// One more than makes sense has been chosen: that is final.
    pub more: bool,
}

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum What {
    Year,
    Founder,
    Buy,
    Reject,
    Play,
    Use,
    Sell,
    Order,
    Plant,
    WarmUp,
    Honour,
    Contest,
    Get,
    Lose,
    Yield,
    Less,
    Draw,
    Mark,
    Warmth,
    Cover,
    Tile,
    Standing,
    Pass,
    Shuffle,
}

#[derive(Clone, Copy, Debug)]
pub struct Event {
    pub what: What,
    pub p: u8,
    pub card: Option<u8>,
    /// Which good, cell, tile, honour or contest.
    pub x: u8,
    pub n: i16,
    /// The other player knows that it happened, but not which card.
    pub secret: bool,
}

#[derive(Clone, Default)]
pub struct Seat {
    pub goods: [i16; 6],
    pub yields: [i16; 6],
    pub standing: i16,
    pub passed: bool,
}

#[derive(Clone)]
pub struct State {
    /// How many play; the seats after them are empty.
    pub n: usize,
    pub seats: [Seat; N],
    pub place: [Place; KINDS],
    pub used: [bool; KINDS],
    pub markers: [u8; KINDS],
    pub warmth: u8,
    pub cover: u8,
    pub pools: u8,
    /// What lies on each cell, and whose it is (pools are nobody's).
    pub tiles: [Option<(Tile, u8)>; CELLS],
    pub honours: [Option<u8>; HONOURS],
    pub contests: [Option<u8>; CONTESTS],
    pub year: u8,
    pub first: usize,
    pub turn: usize,
    pub phase: Phase,
    /// Actions done this turn.
    pub acted: u8,
    /// Tiles still to place and markers to add, the last first.
    todo: Vec<Phase>,
    pub over: bool,
    /// What the last action did, unless `quiet`.
    pub events: Vec<Event>,
    pub quiet: bool,
    rng: Rng,
}

#[derive(Clone, Copy, Default, PartialEq, Eq, Debug)]
pub struct Score {
    pub standing: i32,
    pub honours: i32,
    pub contests: i32,
    pub groves: i32,
    pub villages: i32,
    pub cards: i32,
}

impl Score {
    pub fn total(&self) -> i32 {
        self.standing + self.honours + self.contests + self.groves + self.villages + self.cards
    }
}

impl State {
    pub fn deal(seed: u64, n: usize) -> Self {
        assert!((1..=N).contains(&n));
        let seat = Seat { standing: if n == 1 { ALONE } else { START }, ..Seat::default() };
        let mut s = State {
            n, seats: std::array::from_fn(|_| seat.clone()), place: std::array::from_fn(|k| if k < PROJECTS { Place::Deck } else { Place::Out }), used: [false; KINDS],
            markers: [0; KINDS], warmth: 0, cover: 0, pools: 0, tiles: [None; CELLS], honours: [None; HONOURS], contests: [None; CONTESTS],
            year: 1, first: 0, turn: 0, phase: Phase::Founder, acted: 0, todo: Vec::new(), over: false, events: Vec::new(), quiet: true, rng: Rng(seed),
        };
        let mut pool: Vec<usize> = (PROJECTS..KINDS).collect();
        for p in 0..n {
            for _ in 0..2 {
                let k = pool.swap_remove(s.rng.below(pool.len()));
                s.place[k] = Place::Look(p as u8);
            }
            for _ in 0..10 {
                s.deal_to(Place::Look(p as u8));
            }
        }
        if n == 1 {
            s.settle();
        }
        s.quiet = false;
        s
    }

    /// Two villages with a grove beside each, for a game alone. They raise nothing.
    fn settle(&mut self) {
        for _ in 0..2 {
            let spots: Vec<usize> = (0..CELLS).filter(|&c| self.can_place(NOBODY as usize, Tile::Village, c) && near(c).any(|b| self.free(b))).collect();
            let c = spots[self.rng.below(spots.len())];
            self.tiles[c] = Some((Tile::Village, NOBODY));
            let spots: Vec<usize> = near(c).filter(|&b| self.free(b)).collect();
            self.tiles[spots[self.rng.below(spots.len())]] = Some((Tile::Grove, NOBODY));
        }
    }
    fn free(&self, cell: usize) -> bool {
        self.tiles[cell].is_none() && !map().hollow[cell]
    }

    /// The other players, the next one first.
    pub fn others(&self, p: usize) -> impl Iterator<Item = usize> + use<> {
        let n = self.n;
        (1..n).map(move |i| (p + i) % n)
    }

    pub fn at(&self, place: Place) -> impl Iterator<Item = usize> + '_ {
        (0..KINDS).filter(move |&k| self.place[k] == place)
    }
    pub fn count(&self, place: Place) -> usize {
        self.at(place).count()
    }
    pub fn tagged(&self, p: usize, tag: usize) -> usize {
        self.at(Place::Built(p as u8)).map(|k| CARDS[k].tags.iter().filter(|&&t| t == tag).count()).sum()
    }
    pub fn tiles_of(&self, p: usize, tile: Tile) -> usize {
        self.tiles.iter().filter(|x| **x == Some((tile, p as u8))).count()
    }

    pub fn cost(&self, p: usize, k: usize) -> i16 {
        let off: i16 = self.at(Place::Built(p as u8)).filter_map(|b| CARDS[b].cheaper).filter(|x| x.0.is_none_or(|t| CARDS[k].has(t))).map(|x| i16::from(x.1)).sum();
        (i16::from(CARDS[k].cost) - off).max(0)
    }

    /// What a stone and an iron are worth to a seat.
    pub fn worth(&self, p: usize) -> [i16; 2] {
        self.at(Place::Built(p as u8)).filter_map(|k| CARDS[k].metal).fold([WORTH_STONE, WORTH_IRON], |w, m| [w[0] + m[0], w[1] + m[1]])
    }

    /// How paying for a card starts: (coins, stone, iron), or None if it can't be paid. Stone and iron go
    /// first, as far as none of their worth is wasted; more only if there aren't enough coins.
    pub fn payment(&self, p: usize, k: usize) -> Option<(i16, i16, i16)> {
        let [ws, wi] = self.worth(p);
        let (have, mut left) = (&self.seats[p].goods, self.cost(p, k));
        let mut iron = if CARDS[k].has(RAIL) { have[IRON].min(left / wi) } else { 0 };
        left -= iron * wi;
        let mut stone = if CARDS[k].has(WORKS) { have[STONE].min(left / ws) } else { 0 };
        left -= stone * ws;
        if left > have[COIN] && CARDS[k].has(WORKS) && have[STONE] > stone {
            stone += 1;
            left -= ws;
        }
        if left > have[COIN] && CARDS[k].has(RAIL) && have[IRON] > iron {
            iron += 1;
            left -= wi;
        }
        let coins = left.max(0);
        (coins <= have[COIN]).then_some((coins, stone, iron))
    }

    /// The coins and stone for a card once the iron is chosen, or None if there isn't enough.
    fn rest(&self, p: usize, k: usize, iron: i16) -> Option<(i16, i16)> {
        let [ws, wi] = self.worth(p);
        let (have, left) = (&self.seats[p].goods, (self.cost(p, k) - iron * wi).max(0));
        let mut stone = if CARDS[k].has(WORKS) { have[STONE].min(left / ws) } else { 0 };
        if left - stone * ws > have[COIN] && CARDS[k].has(WORKS) && have[STONE] > stone {
            stone += 1;
        }
        let coins = (left - stone * ws).max(0);
        (coins <= have[COIN]).then_some((coins, stone))
    }

    /// The coins that a payment leaves to pay.
    pub fn coins_for(&self, x: &Pay) -> i16 {
        let [ws, wi] = self.worth(self.turn);
        (self.cost(self.turn, x.card as usize) - x.iron * wi - x.stone * ws).max(0)
    }

    /// Whether one less, and one more, of what is being chosen is possible.
    fn pay_choices(&self, x: &Pay) -> (bool, bool) {
        let [ws, wi] = self.worth(self.turn);
        let (p, k) = (self.turn, x.card as usize);
        let (have, cost) = (&self.seats[p].goods, self.cost(p, k));
        if x.more {
            (false, false)
        } else if x.of as usize == IRON {
            (x.iron > 0 && self.rest(p, k, x.iron - 1).is_some(), CARDS[k].has(RAIL) && have[IRON] > x.iron && x.iron == cost / wi && x.iron * wi < cost)
        } else {
            let left = cost - x.iron * wi;
            let less = Pay { stone: x.stone - 1, ..*x };
            (x.stone > 0 && self.coins_for(&less) <= have[COIN], CARDS[k].has(WORKS) && have[STONE] > x.stone && x.stone == left / ws && x.stone * ws < left)
        }
    }

    /// Ask what there is to choose about a payment, then play the card.
    fn pay(&mut self, p: usize, mut x: Pay, asked: bool) {
        if asked || self.pay_choices(&x) == (false, false) {
            if x.of as usize == IRON {
                let stone = self.rest(p, x.card as usize, x.iron).unwrap().1;
                x = Pay { stone, of: STONE as u8, more: false, ..x };
                self.pay(p, x, false);
            } else {
                self.phase = Phase::Work;
                self.play(p, x);
                self.go_on(p);
            }
        } else {
            self.phase = Phase::Pay(x);
        }
    }

    pub fn gauge(&self, w: Gauge) -> u8 {
        match w {
            Gauge::Warmth => self.warmth,
            Gauge::Cover => self.cover,
            Gauge::Pools => self.pools,
        }
    }

    pub fn needs_met(&self, p: usize, k: usize) -> bool {
        match CARDS[k].need {
            Need::None => true,
            Need::AtLeast(w, n) => self.gauge(w) >= n,
            Need::AtMost(w, n) => self.gauge(w) <= n,
            Need::Tags(t, n) => self.tagged(p, t) >= n as usize,
        }
    }

    /// Whether the seat's yields allow the change: only coins may go below 0, down to -5.
    fn bears(&self, p: usize, x: &Goods) -> bool {
        (0..6).all(|i| x[i] >= 0 || self.seats[p].yields[i] + i16::from(x[i]) >= if i == COIN { -5 } else { 0 })
    }
    fn has_goods(&self, p: usize, x: &Goods) -> bool {
        (0..6).all(|i| self.seats[p].goods[i] >= i16::from(x[i]))
    }

    pub fn can_place(&self, p: usize, t: Tile, cell: usize) -> bool {
        let m = map();
        if self.tiles[cell].is_some() || m.hollow[cell] != (t == Tile::Pool) {
            return false;
        }
        match t {
            Tile::Pool => true,
            Tile::Village => !near(cell).any(|b| matches!(self.tiles[b], Some((Tile::Village, _)))),
            Tile::Grove => self.beside_own(p, cell) || !(0..CELLS).any(|c| self.free(c) && self.beside_own(p, c)),
        }
    }
    fn beside_own(&self, p: usize, cell: usize) -> bool {
        near(cell).any(|b| matches!(self.tiles[b], Some((t, q)) if t != Tile::Pool && q as usize == p))
    }
    fn room(&self, p: usize, t: Tile) -> bool {
        (0..CELLS).any(|c| self.can_place(p, t, c))
    }

    pub fn can_play(&self, p: usize, k: usize) -> bool {
        self.place[k] == Place::Hand(p as u8) && self.needs_met(p, k) && self.payment(p, k).is_some() && self.bears(p, &CARDS[k].now.yields)
            && CARDS[k].now.tiles.iter().all(|&t| t == Tile::Pool || self.room(p, t))
    }

    pub fn can_use(&self, p: usize, k: usize) -> bool {
        let Some((pay, d)) = &CARDS[k].ability else { return false };
        self.place[k] == Place::Built(p as u8) && !self.used[k] && self.has_goods(p, pay) && !(d.tiles.contains(&Tile::Pool) && self.pools == POOLS)
    }

    pub fn reached(&self, p: usize, h: usize) -> i16 {
        match h {
            0 => self.seats[p].standing,
            1 => self.tiles_of(p, Tile::Village) as i16,
            2 => self.tiles_of(p, Tile::Grove) as i16,
            3 => self.tagged(p, WORKS) as i16,
            _ => self.count(Place::Hand(p as u8)) as i16,
        }
    }
    pub fn standing_in(&self, p: usize, c: usize) -> i16 {
        let q = &self.seats[p];
        match c {
            0 => (self.tiles_of(p, Tile::Village) + self.tiles_of(p, Tile::Grove)) as i16,
            1 => q.yields[COIN],
            2 => self.tagged(p, STUDY) as i16,
            3 => q.goods[HEAT],
            _ => q.goods[STONE] + q.goods[IRON],
        }
    }
    pub fn contest_price(&self) -> Option<i16> {
        CONTEST_PRICES.get(self.contests.iter().flatten().count()).copied()
    }

    pub fn is_legal(&self, a: usize) -> bool {
        if self.over || a >= N_ACTIONS {
            return false;
        }
        let p = self.turn;
        let (me, i) = (&self.seats[p], p as u8);
        let taking = (TAKE..SELL).contains(&a).then(|| a - TAKE);
        match self.phase {
            Phase::Founder => taking.is_some_and(|k| k >= PROJECTS && self.place[k] == Place::Look(i)),
            Phase::Research => a == DONE || taking.is_some_and(|k| k < PROJECTS && self.place[k] == Place::Look(i) && me.goods[COIN] >= CARD),
            Phase::Pay(x) => a == DONE || (a == LESS && self.pay_choices(&x).0) || (a == MORE && self.pay_choices(&x).1),
            Phase::Sale => a == DONE || ((SELL..PLACE).contains(&a) && self.place[a - SELL] == Place::Hand(i)),
            Phase::Tile(t) => (PLACE..ORDER).contains(&a) && self.can_place(p, t, a - PLACE),
            Phase::Feed(_) => taking.is_some_and(|k| self.feeds(p, k)),
            Phase::Target(i, _) => (TARGET..N_ACTIONS).contains(&a) && a - TARGET + 1 < self.n && self.seats[(p + 1 + a - TARGET) % self.n].goods[i as usize] > 0,
            Phase::Last => a == DONE || (a == PLANT_GROVE && me.goods[SEED] >= PLANTING && self.room(p, Tile::Grove)),
            Phase::Work => match a {
                _ if a < USES => self.can_play(p, a),
                _ if a < TAKE => self.can_use(p, a - USES),
                _ if a < SELL => false,
                _ if a < PLACE => self.place[a - SELL] == Place::Hand(i),
                _ if a < ORDER => false,
                _ if a < PLANT_GROVE => {
                    let o = a - ORDER;
                    me.goods[COIN] >= PRICES[o] && match o {
                        0 => true,
                        1 => self.warmth < WARMTH,
                        2 => self.pools < POOLS,
                        3 => self.room(p, Tile::Grove),
                        _ => self.room(p, Tile::Village),
                    }
                }
                PLANT_GROVE => me.goods[SEED] >= PLANTING && self.room(p, Tile::Grove),
                WARM_UP => me.goods[HEAT] >= HEATING && self.warmth < WARMTH,
                _ if a < CONTEST => {
                    let h = a - HONOUR;
                    self.n > 1 && self.honours[h].is_none() && self.honours.iter().flatten().count() < 3 && me.goods[COIN] >= HONOUR_PRICE && self.reached(p, h) >= i16::from(HONOUR_NEEDS[h])
                }
                _ if a < DONE => self.n > 1 && self.contests[a - CONTEST].is_none() && self.contest_price().is_some_and(|n| me.goods[COIN] >= n),
                _ => a == DONE,
            },
        }
    }

    fn feeds(&self, p: usize, k: usize) -> bool {
        self.place[k] == Place::Built(p as u8) && CARDS[k].has(ANIMAL) && CARDS[k].holds()
    }

    pub fn legal(&self) -> Vec<usize> {
        (0..N_ACTIONS).filter(|&a| self.is_legal(a)).collect()
    }

    fn say(&mut self, what: What, p: usize, card: Option<usize>, x: usize, n: i16, secret: bool) {
        if !self.quiet {
            self.events.push(Event { what, p: p as u8, card: card.map(|k| k as u8), x: x as u8, n, secret });
        }
    }

    /// Move a random card of the deck, made anew from the discards if it is empty.
    fn deal_to(&mut self, to: Place) -> Option<usize> {
        if self.count(Place::Deck) == 0 {
            self.place.iter_mut().filter(|x| **x == Place::Discard).for_each(|x| *x = Place::Deck);
            self.say(What::Shuffle, 0, None, 0, 1, false);
        }
        let n = self.count(Place::Deck);
        if n == 0 {
            return None;
        }
        let i = self.rng.below(n);
        let k = self.at(Place::Deck).nth(i).unwrap();
        self.place[k] = to;
        Some(k)
    }
    fn draw(&mut self, p: usize, n: u8) {
        for _ in 0..n {
            if let Some(k) = self.deal_to(Place::Hand(p as u8)) {
                self.say(What::Draw, p, Some(k), 0, 1, true);
            }
        }
    }

    fn get(&mut self, p: usize, i: usize, n: i16) {
        if n > 0 {
            self.seats[p].goods[i] += n;
            self.say(What::Get, p, None, i, n, false);
        }
    }

    fn standing(&mut self, p: usize, n: i16) {
        self.seats[p].standing += n;
        self.say(What::Standing, p, None, 0, self.seats[p].standing, false);
    }

    fn change_yield(&mut self, p: usize, i: usize, n: i16) {
        if n != 0 {
            self.seats[p].yields[i] += n;
            self.say(if n > 0 { What::Yield } else { What::Less }, p, None, i, n.abs(), false);
        }
    }

    fn warm(&mut self, p: usize) {
        if self.warmth == WARMTH {
            return;
        }
        self.warmth += 1;
        self.say(What::Warmth, p, None, 0, degrees(self.warmth) as i16, false);
        self.standing(p, 1);
        match self.warmth {
            3 | 5 => self.change_yield(p, HEAT, 1),
            15 if self.pools < POOLS => self.todo.push(Phase::Tile(Tile::Pool)),
            _ => {}
        }
    }

    /// Do what a card says; `k` is the card that markers go on.
    fn carry_out(&mut self, p: usize, k: usize, d: &Do) {
        (0..6).for_each(|i| self.change_yield(p, i, i16::from(d.yields[i])));
        (0..6).for_each(|i| self.get(p, i, i16::from(d.get[i])));
        d.tiles.iter().for_each(|&t| self.todo.push(Phase::Tile(t)));
        (0..d.warmth).for_each(|_| self.warm(p));
        if d.standing > 0 {
            self.standing(p, i16::from(d.standing));
        }
        self.draw(p, d.draw);
        if d.mark > 0 {
            self.mark(p, k, d.mark);
        }
    }
    fn mark(&mut self, p: usize, k: usize, n: u8) {
        self.markers[k] += n;
        self.say(What::Mark, p, Some(k), 0, i16::from(n), false);
    }

    fn answer(&mut self, p: usize, is: impl Fn(When) -> bool) {
        for k in 0..KINDS {
            if self.place[k] == Place::Built(p as u8) && is(CARDS[k].when) {
                self.carry_out(p, k, &CARDS[k].answer);
            }
        }
    }

    pub fn step(&mut self, a: usize) -> Result<(), String> {
        if !self.is_legal(a) {
            return Err(format!("illegal action {a} in phase {:?}", self.phase));
        }
        self.events.clear();
        let p = self.turn;
        match self.phase {
            Phase::Founder => {
                let k = a - TAKE;
                let other = self.at(Place::Look(p as u8)).find(|&b| b >= PROJECTS && b != k).unwrap();
                self.place[other] = Place::Out;
                self.place[k] = Place::Built(p as u8);
                self.say(What::Founder, p, Some(k), 0, 1, false);
                self.carry_out(p, k, &CARDS[k].now);
                self.phase = Phase::Research;
            }
            Phase::Research if a == DONE => self.research_done(p),
            Phase::Research => {
                self.seats[p].goods[COIN] -= CARD;
                self.place[a - TAKE] = Place::Hand(p as u8);
                self.say(What::Buy, p, Some(a - TAKE), 0, 1, true);
                if !self.at(Place::Look(p as u8)).any(|k| k < PROJECTS) {
                    self.research_done(p);
                }
            }
            Phase::Pay(mut x) => {
                let n = if x.of as usize == IRON { &mut x.iron } else { &mut x.stone };
                *n += i16::from(a == MORE) - i16::from(a == LESS);
                x.more = a == MORE;
                // after one less, one more would only undo it
                if a == LESS && self.pay_choices(&x).0 {
                    self.phase = Phase::Pay(x);
                } else {
                    self.pay(p, x, true);
                }
            }
            Phase::Sale if a == DONE => self.acted(p),
            Phase::Sale => self.sell(p, a - SELL),
            Phase::Tile(t) => {
                self.lay(p, t, a - PLACE);
                self.go_on(p);
            }
            Phase::Feed(n) => {
                self.mark(p, a - TAKE, n);
                self.go_on(p);
            }
            Phase::Target(i, n) => {
                self.lose((p + 1 + a - TARGET) % self.n, i as usize, n);
                self.go_on(p);
            }
            Phase::Last if a == DONE => {
                self.turn = (p + 1) % self.n;
                self.over = self.turn == self.first;
            }
            Phase::Last => self.plant(p),
            Phase::Work => self.work(p, a),
        }
        Ok(())
    }

    fn work(&mut self, p: usize, a: usize) {
        match a {
            _ if a < USES => {
                let (_, stone, iron) = self.payment(p, a).unwrap();
                self.pay(p, Pay { card: a as u8, iron, stone, of: IRON as u8, more: false }, false);
                return;
            }
            _ if a < TAKE => {
                let k = a - USES;
                let (pay, d) = CARDS[k].ability.as_ref().unwrap();
                self.used[k] = true;
                (0..6).for_each(|i| self.seats[p].goods[i] -= i16::from(pay[i]));
                self.say(What::Use, p, Some(k), 0, 1, false);
                self.carry_out(p, k, d);
            }
            _ if a < PLACE => {
                self.sell(p, a - SELL);
                return;
            }
            _ if a < PLANT_GROVE => {
                let o = a - ORDER;
                self.seats[p].goods[COIN] -= PRICES[o];
                self.say(What::Order, p, None, o, PRICES[o], false);
                match o {
                    0 => self.change_yield(p, POWER, 1),
                    1 => self.warm(p),
                    2 => self.todo.push(Phase::Tile(Tile::Pool)),
                    3 => self.todo.push(Phase::Tile(Tile::Grove)),
                    _ => {
                        self.change_yield(p, COIN, 1);
                        self.todo.push(Phase::Tile(Tile::Village));
                    }
                }
            }
            PLANT_GROVE => {
                self.plant(p);
                return;
            }
            WARM_UP => {
                self.seats[p].goods[HEAT] -= HEATING;
                self.say(What::WarmUp, p, None, 0, HEATING, false);
                self.warm(p);
            }
            _ if a < CONTEST => {
                self.seats[p].goods[COIN] -= HONOUR_PRICE;
                self.honours[a - HONOUR] = Some(p as u8);
                self.say(What::Honour, p, None, a - HONOUR, HONOUR_PRICE, false);
            }
            _ if a < DONE => {
                let price = self.contest_price().unwrap();
                self.seats[p].goods[COIN] -= price;
                self.contests[a - CONTEST] = Some(p as u8);
                self.say(What::Contest, p, None, a - CONTEST, price, false);
            }
            _ => {
                if self.acted == 0 {
                    self.seats[p].passed = true;
                    self.say(What::Pass, p, None, 0, 1, false);
                }
                self.end_turn(p);
                return;
            }
        }
        self.go_on(p);
    }

    fn plant(&mut self, p: usize) {
        self.seats[p].goods[SEED] -= PLANTING;
        self.say(What::Plant, p, None, 0, PLANTING, false);
        if self.phase == Phase::Last {
            self.todo.push(Phase::Last);
        }
        self.phase = Phase::Tile(Tile::Grove);
    }

    fn sell(&mut self, p: usize, k: usize) {
        self.place[k] = Place::Discard;
        self.seats[p].goods[COIN] += 1;
        self.say(What::Sell, p, Some(k), 0, 1, true);
        if self.count(Place::Hand(p as u8)) == 0 {
            self.acted(p);
        } else {
            self.phase = Phase::Sale;
        }
    }

    fn play(&mut self, p: usize, x: Pay) {
        let k = x.card as usize;
        let c = &CARDS[k];
        let (coins, stone, iron) = (self.coins_for(&x), x.stone, x.iron);
        for (i, n) in [(COIN, coins), (STONE, stone), (IRON, iron)] {
            self.seats[p].goods[i] -= n;
        }
        self.say(What::Play, p, Some(k), 0, coins, false);
        self.place[k] = if c.job { Place::Done(p as u8) } else { Place::Built(p as u8) };
        (self.used[k], self.markers[k]) = (false, 0);
        if c.feed > 0 && (0..KINDS).any(|b| self.feeds(p, b)) {
            self.todo.push(Phase::Feed(c.feed));
        }
        if let Some((i, n)) = c.hit {
            let some: Vec<usize> = self.others(p).filter(|&q| self.seats[q].goods[i] > 0).collect();
            match some[..] {
                [] => {}
                [q] => self.lose(q, i, n),
                _ => self.todo.push(Phase::Target(i as u8, n)),
            }
        }
        self.carry_out(p, k, &c.now);
        if let Some((t, n, i)) = c.per {
            // a job's own tags count while it is played
            let tags = self.tagged(p, t) + if c.job { c.tags.iter().filter(|&&x| x == t).count() } else { 0 };
            self.change_yield(p, i, (tags / n as usize) as i16);
        }
        for b in 0..KINDS {
            // "another" card: not the one just played
            if b != k && self.place[b] == Place::Built(p as u8) && matches!(CARDS[b].when, When::Play(t) if c.has(t)) {
                self.carry_out(p, b, &CARDS[b].answer);
            }
        }
    }

    fn lose(&mut self, q: usize, i: usize, n: u8) {
        let n = self.seats[q].goods[i].min(i16::from(n));
        self.seats[q].goods[i] -= n;
        self.say(What::Lose, q, None, i, n, false);
    }

    fn lay(&mut self, p: usize, t: Tile, cell: usize) {
        self.tiles[cell] = Some((t, p as u8));
        self.say(What::Tile, p, None, cell, t as i16, false);
        let b = map().bonus[cell];
        for (i, n) in [(STONE, b.stone), (IRON, b.iron), (SEED, b.seed)] {
            self.get(p, i, i16::from(n));
        }
        let beside = near(cell).filter(|&c| matches!(self.tiles[c], Some((Tile::Pool, _)))).count() as i16;
        self.get(p, COIN, 2 * beside);
        self.draw(p, b.card);
        match t {
            Tile::Pool => {
                self.pools += 1;
                self.standing(p, 1);
            }
            Tile::Grove if self.cover < COVER => {
                self.cover += 1;
                self.say(What::Cover, p, None, 0, i16::from(self.cover), false);
                self.standing(p, 1);
                if self.cover == 8 {
                    self.warm(p);
                }
            }
            _ => {}
        }
        for q in std::iter::once(p).chain(self.others(p)) {
            self.answer(q, |w| w == When::Any(t) || (q == p && w == When::Mine(t)));
        }
    }

    /// The next thing left to do, or the end of the action.
    fn go_on(&mut self, p: usize) {
        while let Some(x) = self.todo.pop() {
            let possible = match x {
                Phase::Tile(Tile::Pool) => self.pools < POOLS,
                Phase::Tile(t) => self.room(p, t),
                _ => true,
            };
            if possible {
                self.phase = x;
                return;
            }
        }
        self.acted(p);
    }

    fn acted(&mut self, p: usize) {
        self.phase = Phase::Work;
        self.acted += 1;
        if self.acted == 2 {
            self.end_turn(p);
        }
    }

    fn end_turn(&mut self, p: usize) {
        self.acted = 0;
        self.phase = Phase::Work;
        let next = self.others(p).chain(std::iter::once(p)).find(|&q| !self.seats[q].passed);
        match next {
            Some(q) => self.turn = q,
            None => self.end_year(),
        }
    }

    fn research_done(&mut self, p: usize) {
        for b in 0..PROJECTS {
            if self.place[b] == Place::Look(p as u8) {
                self.place[b] = Place::Discard;
            }
        }
        self.say(What::Reject, p, None, 0, 1, false);
        self.turn = (p + 1) % self.n;
        self.phase = if self.turn == self.first {
            Phase::Work
        } else if self.year == 1 {
            Phase::Founder
        } else {
            Phase::Research
        };
    }

    pub fn full(&self) -> bool {
        self.warmth == WARMTH && self.cover == COVER && self.pools == POOLS
    }

    fn end_year(&mut self) {
        let done = if self.n == 1 { self.year == ALONE_YEARS } else { self.full() || self.year == YEARS };
        if !done {
            self.year += 1;
            self.first = (self.first + 1) % self.n;
        }
        self.say(What::Year, self.first, None, 0, i16::from(self.year), false);
        for p in 0..self.n {
            let q = &mut self.seats[p];
            q.passed = false;
            q.goods[HEAT] += std::mem::take(&mut q.goods[POWER]);
            let (y, coins) = (q.yields, q.standing + q.yields[COIN]);
            self.get(p, COIN, coins);
            (1..6).for_each(|i| self.get(p, i, y[i]));
        }
        self.used = [false; KINDS];
        self.turn = self.first;
        if done {
            self.phase = Phase::Last;
            return;
        }
        let (first, n) = (self.first, self.n);
        for p in (0..n).map(|i| (first + i) % n) {
            for _ in 0..4 {
                self.deal_to(Place::Look(p as u8));
            }
        }
        self.phase = Phase::Research;
    }

    /// Points a card is worth to a seat now, if it is or were in play.
    pub fn card_points(&self, p: usize, k: usize) -> i32 {
        let (c, built) = (&CARDS[k], self.place[k] == Place::Built(p as u8));
        i32::from(c.points) + match c.end {
            End::None => 0,
            End::Tag(t, n) => ((self.tagged(p, t) + usize::from(!built && c.has(t))) / n as usize) as i32,
            End::Markers(n) => if built { i32::from(self.markers[k] / n) } else { 0 },
        }
    }

    pub fn points(&self, p: usize) -> Score {
        let i = p as u8;
        let villages = (0..CELLS).filter(|&c| self.tiles[c] == Some((Tile::Village, i)));
        Score {
            standing: i32::from(self.seats[p].standing),
            honours: PRIZE * self.honours.iter().filter(|x| **x == Some(i)).count() as i32,
            contests: (0..CONTESTS).filter(|&c| self.contests[c].is_some()).map(|c| self.prize(p, c)).sum(),
            groves: self.tiles_of(p, Tile::Grove) as i32,
            villages: villages.map(|c| near(c).filter(|&b| matches!(self.tiles[b], Some((Tile::Grove, _)))).count() as i32).sum(),
            cards: self.at(Place::Built(i)).map(|k| self.card_points(p, k)).sum(),
        }
    }
    /// What a contest brings a seat. Level players share a place, and if the first is shared there
    /// is no second. With two players there never is.
    pub fn prize(&self, p: usize, c: usize) -> i32 {
        let mine = self.standing_in(p, c);
        match self.others(p).filter(|&q| self.standing_in(q, c) > mine).count() {
            0 => PRIZE,
            1 if self.n > 2 => SECOND,
            _ => 0,
        }
    }

    pub fn score(&self, p: usize) -> i32 {
        self.points(p).total()
    }

    /// The seat that wins, or would if the game were over now. (Still level: the later seat.)
    pub fn leader(&self) -> usize {
        (0..self.n).max_by_key(|&p| (self.score(p), self.seats[p].goods[COIN], p)).unwrap()
    }

    /// The winner gets 1, the others share -1, and everyone gets `coef` for every point that
    /// they are ahead of the best of the others, up to `clip` points. Alone, winning is filling the gauges.
    pub fn rewards(&self, coef: f64, clip: f64) -> [f32; N] {
        if self.n == 1 {
            let left = f64::from(WARMTH + COVER + POOLS - self.warmth - self.cover - self.pools);
            let x = if left == 0.0 { 1.0 + coef * f64::from(self.score(0) - 60).clamp(-clip, clip) } else { -1.0 - coef * left.min(clip) };
            return std::array::from_fn(|p| if p == 0 { x as f32 } else { 0.0 });
        }
        let (w, m) = (self.leader(), (self.n - 1) as f64);
        let all: Vec<i32> = (0..self.n).map(|p| self.score(p)).collect();
        std::array::from_fn(|p| {
            if p >= self.n {
                return 0.0;
            }
            let best = self.others(p).map(|q| all[q]).max().unwrap();
            let ahead = f64::from(all[p] - best).clamp(-clip, clip);
            (if p == w { 1.0 } else { -1.0 / m } + coef * ahead) as f32
        })
    }

    /// Deal anew what `seat` doesn't know: the others' hands and looks, what they left, and
    /// all luck to come. (Rejected cards lie face down, but which ones is only their
    /// secret; the seat is taken to have forgotten its own.)
    pub fn redeal(&mut self, seat: usize, rng: Rng) {
        self.rng = rng;
        self.quiet = true;
        let mine = seat as u8;
        let hidden = |k: usize, x: Place| match x {
            Place::Deck | Place::Discard => true,
            Place::Hand(i) | Place::Look(i) => i != mine && k < PROJECTS,
            _ => false,
        };
        let mut pool: Vec<usize> = (0..PROJECTS).filter(|&k| hidden(k, self.place[k])).collect();
        let places: Vec<Place> = pool.iter().map(|&k| self.place[k]).collect();
        for x in places {
            let k = pool.swap_remove(self.rng.below(pool.len()));
            self.place[k] = x;
        }
        // founders the others are choosing from: any that are left
        let mut pool: Vec<usize> = (PROJECTS..KINDS).filter(|&k| matches!(self.place[k], Place::Look(i) if i != mine) || (self.place[k] == Place::Out && self.phase == Phase::Founder)).collect();
        let places: Vec<Place> = pool.iter().map(|&k| self.place[k]).collect();
        for x in places {
            let k = pool.swap_remove(self.rng.below(pool.len()));
            self.place[k] = x;
        }
    }
}
