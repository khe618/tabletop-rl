//! The rules.
//!
//! Three players settle a chain of 15 islands. Every island yields one of five goods, in two of
//! the six kinds of weather; each pair of signs is on exactly one island. Who first has 22
//! renown wins.
//!
//! **Setting out.** In the order 1, 2, 3, 3, 2, 1, everyone builds two houses, each on an
//! island of its own, and takes one of its goods with each. The third player, whose days come
//! last, takes two with the first house.
//!
//! **A day** belongs to one player, in turn:
//!
//! 1. Two weather cards are turned up. For each card, everyone with a house on an island that
//!    shows its sign gets one of the island's goods, or two if they keep its lighthouse. When
//!    fewer than six cards are left after that, the deck is shuffled anew.
//! 2. The player whose day it is builds, trades and fills orders, in any order and as often as
//!    they can pay:
//!    - a **ferry** on an empty lane that touches an island where they have a house;
//!    - a **house** on an island with room (two houses, of different players), one ferry away
//!      from a house of theirs. The ferry may be someone else's: then its owner gets one of
//!      the traveller's goods, which the traveller picks (if both others have one, the one
//!      with less renown gets it, then the next in turn);
//!    - a **lighthouse** on an island where they have a house and nobody has a lighthouse;
//!    - an **order** for the mainland, one of four on show; the next one takes its place;
//!    - one **swap with the mainland**, by the mail boat, which calls once a day: three alike for
//!      any one, two if they keep a lighthouse on an island of that good;
//!    - up to two **offers** to the other players: one for one, two for one or one for two.
//!      Those who can pay say yes or no in turn; if both say yes, the player picks one.
//! 3. At the end of the day they keep at most ten goods.
//!
//! **Renown:** 2 for the first house on an island and 1 for the second, 2 for a lighthouse, 2
//! to 4 for an order, and 2, once, for having houses on islands of all five goods.
//!
//! The game ends with the day on which someone has 22, or after round 25. The most renown wins;
//! then the most goods left, then the later seat.
//!
//! Everybody's goods are open. Only the weather and the orders to come are unknown, so the
//! decks are kept as counts and drawn from at random.

use crate::chart::*;
use crate::rng::Rng;

pub const N: usize = 3;
pub const TARGET: u32 = 22;
pub const ROUNDS: u8 = 25;
pub const ROOM: usize = 2;
pub const SHOWN: usize = 4;
pub const STORE: u8 = 10;
pub const OFFERS: u8 = 2;
/// The weather deck is shuffled anew when fewer cards than this are left.
pub const LOW: u8 = 6;
pub const ALL_GOODS: u32 = 2;
/// Nobody, or no order.
pub const NONE: u8 = 255;

pub const PAIRS: usize = GOODS * (GOODS - 1);
pub const SETTLE: usize = 0;
pub const LIGHT: usize = SETTLE + ISLES;
pub const FERRY: usize = LIGHT + ISLES;
pub const FILL: usize = FERRY + LANES;
/// Swaps, by `pair`: with the mainland, then offers of one for one, two for one, one for two.
pub const BANK: usize = FILL + SHOWN;
pub const OFFER: usize = BANK + PAIRS;
/// The good to pay a toll with, or to throw out.
pub const GOOD: usize = OFFER + 3 * PAIRS;
pub const YES: usize = GOOD + GOODS;
pub const NO: usize = YES + 1;
/// Whose yes to take: the next player's or the one after.
pub const PICK: usize = NO + 1;
pub const END: usize = PICK + 2;
pub const N_ACTIONS: usize = END + 1;

/// What the three kinds of offer give and ask for.
pub const DEALS: [(u8, u8); 3] = [(1, 1), (2, 1), (1, 2)];

pub fn pair(i: usize) -> (usize, usize) {
    let (give, get) = (i / (GOODS - 1), i % (GOODS - 1));
    (give, get + usize::from(get >= give))
}
pub fn pair_index(give: usize, get: usize) -> usize {
    give * (GOODS - 1) + get - usize::from(get > give)
}

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum Phase {
    /// Setting out: a first or second house.
    Place,
    Day,
    /// Yes or no to an offer.
    Answer,
    /// Both said yes.
    Pick,
    /// Which good to pay for the use of a ferry.
    Toll,
    /// What to throw out, one at a time.
    Store,
}
pub const PHASES: usize = 6;

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum What {
    /// The weather: signs `a` and `b`.
    Dawn,
    Shuffle,
    /// Got `n` of good `a`.
    Yield,
    /// `a`: the island, or the lane for a ferry.
    House,
    Light,
    Ferry,
    /// Order `a`.
    Fill,
    /// Houses on islands of all goods.
    Range,
    /// Gave the mainland `n` of good `a` for one `b`.
    Bank,
    /// `n / 4` of good `a` for `n % 4` of good `b`.
    Offer,
    Yes,
    No,
    /// The offer went through with seat `a`.
    Deal,
    /// Paid good `a` to seat `b`.
    Toll,
    Discard,
}

#[derive(Clone, Copy, Debug)]
pub struct Event {
    pub what: What,
    pub p: u8,
    pub a: u8,
    pub b: u8,
    pub n: u8,
}

#[derive(Clone, Copy, Debug)]
pub struct Offer {
    pub give: usize,
    pub get: usize,
    pub gives: u8,
    pub gets: u8,
}

#[derive(Clone)]
pub struct State {
    pub good: [u8; ISLES],
    pub signs: [[u8; 2]; ISLES],
    /// Who has a house there, in the order they came.
    pub houses: [[u8; ROOM]; ISLES],
    pub light: [u8; ISLES],
    pub ferry: [u8; LANES],
    pub goods: [Goods; N],
    /// Orders on show, and those that haven't been.
    pub orders: [u8; SHOWN],
    pub unseen: [bool; ORDERS],
    pub filled: [Vec<u8>; N],
    pub range: [bool; N],
    /// Weather cards left in the deck, and today's.
    pub deck: [u8; SIGNS],
    pub weather: [u8; 2],
    pub phase: Phase,
    /// Whose day it is, and who acts now.
    pub turn: usize,
    pub actor: usize,
    /// 0 while setting out.
    pub day: u8,
    pub placed: usize,
    pub offers: u8,
    /// The mail boat has been today: no more swaps with the mainland.
    pub mailed: bool,
    /// Offers already made today, by their action.
    pub made: u64,
    pub offer: Option<Offer>,
    pub yes: [bool; N],
    /// Who the toll goes to.
    pub toll: u8,
    pub over: bool,
    /// What the last action did, unless `quiet`.
    pub events: Vec<Event>,
    pub quiet: bool,
    rng: Rng,
}

pub fn count(g: &Goods) -> u8 {
    g.iter().sum()
}
pub fn covers(have: &Goods, cost: &Goods) -> bool {
    have.iter().zip(cost).all(|(h, c)| h >= c)
}

const PLACING: [usize; 2 * N] = [0, 1, 2, 2, 1, 0];

impl State {
    pub fn deal(seed: u64) -> Self {
        let mut rng = Rng(seed);
        let shuffle = |x: &mut [u8], rng: &mut Rng| (1..x.len()).rev().for_each(|i| x.swap(i, rng.below(i + 1)));
        let mut good: [u8; ISLES] = std::array::from_fn(|i| (i % GOODS) as u8);
        // neighbours yield different goods
        loop {
            shuffle(&mut good, &mut rng);
            if LANE.iter().all(|&(a, b)| good[a] != good[b]) {
                break;
            }
        }
        let mut at: [u8; ISLES] = std::array::from_fn(|i| i as u8);
        shuffle(&mut at, &mut rng);
        let mut signs = [[0; 2]; ISLES];
        let all = (0..SIGNS as u8).flat_map(|a| (a + 1..SIGNS as u8).map(move |b| [a, b]));
        all.zip(at).for_each(|(s, i)| signs[i as usize] = s);
        let mut s = State {
            good, signs, houses: [[NONE; ROOM]; ISLES], light: [NONE; ISLES], ferry: [NONE; LANES],
            goods: [[0; GOODS]; N], orders: [NONE; SHOWN], unseen: [true; ORDERS], filled: Default::default(),
            range: [false; N], deck: SIGN_CARDS, weather: [NONE; 2], phase: Phase::Place, turn: 0, actor: 0, day: 0,
            placed: 0, offers: 0, mailed: false, made: 0, offer: None, yes: [false; N], toll: NONE, over: false,
            events: Vec::new(), quiet: false, rng,
        };
        (0..SHOWN).for_each(|k| s.show_order(k));
        s
    }

    /// The same table with other weather and orders to come.
    pub fn redeal(&mut self, rng: Rng) {
        self.rng = rng;
    }

    // ------------------------------------------------------------ questions
    pub fn has_house(&self, p: usize, i: usize) -> bool {
        self.houses[i].contains(&(p as u8))
    }
    pub fn room(&self, i: usize) -> usize {
        self.houses[i].iter().filter(|&&q| q == NONE).count()
    }
    pub fn round(&self) -> u8 {
        self.day.div_ceil(N as u8)
    }
    /// Weather cards, of the 20, in which an island yields.
    pub fn pips(&self, i: usize) -> u8 {
        self.signs[i].iter().map(|&s| SIGN_CARDS[s as usize]).sum()
    }
    /// How many of its good an island gives a seat for one card.
    pub fn harvest(&self, p: usize, i: usize) -> u8 {
        if !self.has_house(p, i) { 0 } else { 1 + u8::from(self.light[i] == p as u8) }
    }
    /// Three of a good for one from the mainland, or two.
    pub fn rate(&self, p: usize, g: usize) -> u8 {
        3 - u8::from((0..ISLES).any(|i| self.light[i] == p as u8 && self.good[i] as usize == g))
    }
    /// How a seat gets to an island, with or without room there: the seat that is paid, or
    /// `NONE` for its own ferry.
    pub fn way(&self, p: usize, i: usize) -> Option<u8> {
        let ferries = lanes_of(i).filter(|&(l, j)| self.ferry[l] != NONE && self.has_house(p, j)).map(|(l, _)| self.ferry[l]);
        ferries.map(|q| if q == p as u8 { NONE } else { q })
            .min_by_key(|&q| if q == NONE { (0, 0) } else { (1 + self.score(q as usize), (q as usize + N - p) % N) })
    }

    /// Renown for houses, lighthouses, orders, and houses on islands of all goods.
    pub fn renown(&self, p: usize) -> [u32; 4] {
        let q = p as u8;
        let houses = self.houses.iter().map(|h| if h[0] == q { 2 } else { u32::from(h[1] == q) }).sum();
        let lights = 2 * self.light.iter().filter(|&&x| x == q).count() as u32;
        let orders = self.filled[p].iter().map(|&o| u32::from(ORDER[o as usize].worth)).sum();
        [houses, lights, orders, if self.range[p] { ALL_GOODS } else { 0 }]
    }
    pub fn score(&self, p: usize) -> u32 {
        self.renown(p).iter().sum()
    }
    /// The seats from first to last.
    pub fn placing(&self) -> [usize; N] {
        let mut x: [usize; N] = std::array::from_fn(|p| p);
        x.sort_by_key(|&p| std::cmp::Reverse((self.score(p), count(&self.goods[p]), p)));
        x
    }
    /// 1, 0 and -1 by place, and a little for the margin. (With nothing for the second place, players
    /// who had no chance left traded anyhow, and decided who won.)
    pub fn rewards(&self, coef: f64, clip: f64) -> [f32; N] {
        let placing = self.placing();
        std::array::from_fn(|p| {
            let best = (0..N).filter(|&q| q != p).map(|q| self.score(q)).max().unwrap();
            let margin = (f64::from(self.score(p)) - f64::from(best)).clamp(-clip, clip);
            (1.0 - placing.iter().position(|&q| q == p).unwrap() as f64 + coef * margin) as f32
        })
    }

    pub fn is_legal(&self, a: usize) -> bool {
        if self.over {
            return false;
        }
        let p = self.actor;
        let have = &self.goods[p];
        match self.phase {
            Phase::Place => a < LIGHT && self.room(a) == ROOM,
            Phase::Day => match a {
                END => true,
                _ if a < LIGHT => {
                    self.room(a) > 0 && !self.has_house(p, a) && covers(have, &HOUSE_COST)
                        && self.way(p, a).is_some_and(|q| q == NONE || count(have) > count(&HOUSE_COST))
                }
                _ if a < FERRY => self.light[a - LIGHT] == NONE && self.has_house(p, a - LIGHT) && covers(have, &LIGHT_COST),
                _ if a < FILL => {
                    let (l, (i, j)) = (a - FERRY, LANE[a - FERRY]);
                    self.ferry[l] == NONE && (self.has_house(p, i) || self.has_house(p, j)) && covers(have, &FERRY_COST)
                }
                _ if a < BANK => {
                    let o = self.orders[a - FILL];
                    o != NONE && covers(have, &ORDER[o as usize].needs)
                }
                _ if a < OFFER => {
                    let give = pair(a - BANK).0;
                    !self.mailed && have[give] >= self.rate(p, give)
                }
                _ if a < GOOD => {
                    let (k, (give, get)) = (a - OFFER, pair((a - OFFER) % PAIRS));
                    let (gives, gets) = DEALS[k / PAIRS];
                    self.offers > 0 && self.made >> k & 1 == 0 && have[give] >= gives
                        && (0..N).any(|q| q != p && self.goods[q][get] >= gets)
                }
                _ => false,
            },
            Phase::Answer => a == YES || a == NO,
            Phase::Pick => a == PICK || a == PICK + 1,
            Phase::Toll | Phase::Store => (GOOD..YES).contains(&a) && have[a - GOOD] > 0,
        }
    }
    pub fn legal(&self) -> Vec<usize> {
        (0..N_ACTIONS).filter(|&a| self.is_legal(a)).collect()
    }

    // ------------------------------------------------------------ playing
    fn tell(&mut self, what: What, p: usize, a: usize, b: usize, n: u8) {
        if !self.quiet {
            self.events.push(Event { what, p: p as u8, a: a as u8, b: b as u8, n });
        }
    }

    fn pay(&mut self, p: usize, cost: &Goods) {
        self.goods[p].iter_mut().zip(cost).for_each(|(h, c)| *h -= c);
    }

    fn show_order(&mut self, k: usize) {
        let left: Vec<usize> = (0..ORDERS).filter(|&o| self.unseen[o]).collect();
        self.orders[k] = NONE;
        if !left.is_empty() {
            let o = left[self.rng.below(left.len())];
            self.unseen[o] = false;
            self.orders[k] = o as u8;
        }
    }

    pub fn step(&mut self, a: usize) -> Result<(), String> {
        if !self.is_legal(a) {
            return Err(format!("action {a} is illegal now ({:?})", self.phase));
        }
        self.events.clear();
        let p = self.actor;
        match self.phase {
            Phase::Place => {
                self.build_house(p, a);
                let g = self.good[a] as usize;
                let n = 1 + u8::from(self.placed == N - 1);
                self.goods[p][g] += n;
                self.tell(What::Yield, p, g, 0, n);
                self.placed += 1;
                if self.placed < PLACING.len() {
                    self.turn = PLACING[self.placed];
                    self.actor = self.turn;
                } else {
                    self.dawn(0);
                }
            }
            Phase::Day => self.act(p, a),
            Phase::Answer => {
                self.yes[p] = a == YES;
                self.tell(if a == YES { What::Yes } else { What::No }, p, 0, 0, 0);
                self.ask_next();
            }
            Phase::Pick => self.deal_with((p + 1 + a - PICK) % N),
            Phase::Toll => {
                let q = self.toll as usize;
                self.goods[p][a - GOOD] -= 1;
                self.goods[q][a - GOOD] += 1;
                self.tell(What::Toll, p, a - GOOD, q, 1);
                self.toll = NONE;
                self.phase = Phase::Day;
            }
            Phase::Store => {
                self.goods[p][a - GOOD] -= 1;
                self.tell(What::Discard, p, a - GOOD, 0, 1);
                self.camp();
            }
        }
        Ok(())
    }

    fn act(&mut self, p: usize, a: usize) {
        if a == END {
            self.camp();
        } else if a < LIGHT {
            let toll = self.way(p, a).unwrap();
            self.pay(p, &HOUSE_COST);
            self.build_house(p, a);
            if toll != NONE {
                self.toll = toll;
                self.phase = Phase::Toll;
            }
        } else if a < FERRY {
            self.pay(p, &LIGHT_COST);
            self.light[a - LIGHT] = p as u8;
            self.tell(What::Light, p, a - LIGHT, 0, 0);
        } else if a < FILL {
            self.pay(p, &FERRY_COST);
            self.ferry[a - FERRY] = p as u8;
            self.tell(What::Ferry, p, a - FERRY, 0, 0);
        } else if a < BANK {
            let o = self.orders[a - FILL];
            self.pay(p, &ORDER[o as usize].needs);
            self.filled[p].push(o);
            self.tell(What::Fill, p, o as usize, 0, ORDER[o as usize].worth);
            self.show_order(a - FILL);
        } else if a < OFFER {
            let (give, get) = pair(a - BANK);
            let n = self.rate(p, give);
            self.mailed = true;
            self.goods[p][give] -= n;
            self.goods[p][get] += 1;
            self.tell(What::Bank, p, give, get, n);
        } else {
            let k = a - OFFER;
            let ((give, get), (gives, gets)) = (pair(k % PAIRS), DEALS[k / PAIRS]);
            self.made |= 1 << k;
            self.offers -= 1;
            self.offer = Some(Offer { give, get, gives, gets });
            self.yes = [false; N];
            self.tell(What::Offer, p, give, get, 4 * gives + gets);
            self.ask_next();
        }
    }

    /// The offer goes to the next player who can pay; after the last one, it is settled.
    fn ask_next(&mut self) {
        let o = self.offer.unwrap();
        let next = (self.actor + N - self.turn) % N + 1..N;
        for q in next.map(|k| (self.turn + k) % N) {
            if self.goods[q][o.get] >= o.gets {
                self.actor = q;
                self.phase = Phase::Answer;
                return;
            }
        }
        self.actor = self.turn;
        let said: Vec<usize> = (0..N).filter(|&q| self.yes[q]).collect();
        match said[..] {
            [] => {
                self.offer = None;
                self.phase = Phase::Day;
            }
            [q] => self.deal_with(q),
            _ => self.phase = Phase::Pick,
        }
    }

    fn deal_with(&mut self, q: usize) {
        let (p, o) = (self.turn, self.offer.take().unwrap());
        self.goods[p][o.give] -= o.gives;
        self.goods[q][o.give] += o.gives;
        self.goods[q][o.get] -= o.gets;
        self.goods[p][o.get] += o.gets;
        self.tell(What::Deal, p, q, 0, 0);
        self.phase = Phase::Day;
    }

    fn build_house(&mut self, p: usize, i: usize) {
        let free = self.houses[i].iter().position(|&q| q == NONE).unwrap();
        self.houses[i][free] = p as u8;
        self.tell(What::House, p, i, free, 0);
        let all = (0..GOODS).all(|g| (0..ISLES).any(|j| self.good[j] as usize == g && self.has_house(p, j)));
        if all && !self.range[p] {
            self.range[p] = true;
            self.tell(What::Range, p, 0, 0, ALL_GOODS as u8);
        }
    }

    /// The end of a day: throw out what doesn't keep, then the next one begins.
    fn camp(&mut self) {
        let p = self.turn;
        if count(&self.goods[p]) > STORE {
            self.phase = Phase::Store;
            return;
        }
        let won = (0..N).any(|q| self.score(q) >= TARGET);
        if won || (p == N - 1 && self.round() == ROUNDS) {
            self.over = true;
            return;
        }
        self.dawn((p + 1) % N);
    }

    fn dawn(&mut self, p: usize) {
        self.day += 1;
        (self.turn, self.actor, self.phase) = (p, p, Phase::Day);
        (self.offers, self.made, self.mailed) = (OFFERS, 0, false);
        for k in 0..2 {
            let mut n = self.rng.below(count_signs(&self.deck));
            let s = (0..SIGNS).find(|&s| {
                let here = n < self.deck[s] as usize;
                n = n.wrapping_sub(self.deck[s] as usize);
                here
            }).unwrap();
            self.deck[s] -= 1;
            self.weather[k] = s as u8;
        }
        let w = self.weather;
        self.tell(What::Dawn, p, w[0] as usize, w[1] as usize, 0);
        for q in 0..N {
            let mut got = [0; GOODS];
            for i in 0..ISLES {
                let cards = w.iter().filter(|s| self.signs[i].contains(s)).count() as u8;
                got[self.good[i] as usize] += cards * self.harvest(q, i);
            }
            for g in (0..GOODS).filter(|&g| got[g] > 0) {
                self.goods[q][g] += got[g];
                self.tell(What::Yield, q, g, 0, got[g]);
            }
        }
        if count_signs(&self.deck) < LOW as usize {
            self.deck = SIGN_CARDS;
            self.tell(What::Shuffle, p, 0, 0, 0);
        }
    }
}

pub fn count_signs(d: &[u8; SIGNS]) -> usize {
    d.iter().map(|&n| n as usize).sum()
}
