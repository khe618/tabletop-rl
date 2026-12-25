//! The rules.
//!
//! Two wardens bring an abandoned chalk quarry back to life. They share three tracks of eight
//! steps, the terraces, the pond and the meadow, and each has goods (stone, water, seed),
//! yields (what comes in every season), a hand, and the cards they have built.
//!
//! A season:
//!
//! 1. **Yields** come in (not in the first season: there are goods to start with), and four
//!    cards are laid out on the notice board in place of what is left there.
//! 2. **Plans.** Each player looks at three cards and keeps one (six and three in the first
//!    season). The others are discarded, face up.
//! 3. **Work.** In turn, one action each, until both have passed for the season:
//!    build a card from the hand, or from the board for 2 more stone; use a card already built,
//!    once a season each; raise a track for 7 stone, 5 water or 5 seed; swap 2 of a good for 1
//!    of another; sell a card from the hand for 2 stone; or pass. Whoever passes first starts
//!    the next season.
//!
//! A step is worth 2 points to the player who made it. The third step of a track also adds 1
//! to that player's yield of the track's good, the fifth draws a card and the eighth is worth 3
//! points more. The game ends after the season in which the last track is full, or after the
//! tenth. The most points win, then the most cards built, then the player who went second.
//!
//! Hands, and cards looked at, are secret. Everything else is open, apart from the order of the
//! deck: nobody knows it, so cards are drawn at random when they are needed.

use crate::cards::*;
use crate::rng::Rng;

pub const N: usize = 2;
pub const SEASONS: u8 = 10;
pub const TOP: u8 = 8;
/// Steps of a track with something extra: a yield, a card, points.
pub const EXTRA: [u8; 3] = [3, 5, 8];
pub const STEP_POINTS: i32 = 2;
pub const TOP_POINTS: i32 = 3;
pub const BOARD: usize = 4;
pub const BOARD_COST: u8 = 2;
pub const SALE: u8 = 2;
/// Goods for a step, each of the track's own kind.
pub const WORK_COST: Three = [7, 5, 5];
pub const SWAP: u8 = 2;
pub const START: Three = [14, 2, 2];
/// More stone to start with for the player who goes second.
pub const SECOND: u8 = 2;
pub const YIELDS: Three = [5, 1, 1];

pub const BUILD: usize = 0;
pub const USES: usize = KINDS;
pub const SELL: usize = 2 * KINDS;
pub const KEEP: usize = 3 * KINDS;
/// Raise a track.
pub const WORK: usize = 4 * KINDS;
/// Swap one good for another (`SWAPS`).
pub const TRADE: usize = WORK + 3;
pub const PASS: usize = TRADE + 6;
pub const N_ACTIONS: usize = PASS + 1;
pub const SWAPS: [(usize, usize); 6] = [(0, 1), (0, 2), (1, 0), (1, 2), (2, 0), (2, 1)];

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum Place {
    Deck,
    Discard,
    Board,
    Hand(u8),
    Look(u8),
    Built(u8),
}

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum What {
    Season,
    Keep,
    Reject,
    Build,
    /// Built from the board, not the hand.
    Hire,
    Use,
    Sell,
    /// Paid for a step.
    Work,
    Raise,
    /// Got goods (`x`: which).
    Get,
    Yield,
    Points,
    Draw,
    Mark,
    Swap,
    Pass,
    Shuffle,
}

#[derive(Clone, Copy, Debug)]
pub struct Event {
    pub what: What,
    pub p: u8,
    pub card: Option<u8>,
    /// Which good or track.
    pub x: u8,
    pub n: u8,
    /// The other player knows that it happened, but not which card.
    pub secret: bool,
}

#[derive(Clone, Default)]
pub struct Seat {
    pub goods: Three,
    pub yields: Three,
    /// Steps raised.
    pub steps: u8,
    /// Tracks finished.
    pub tops: u8,
    pub passed: bool,
}

#[derive(Clone)]
pub struct State {
    pub seats: [Seat; N],
    pub place: [Place; KINDS],
    /// Abilities used this season.
    pub used: [bool; KINDS],
    pub markers: [u8; KINDS],
    pub tracks: Three,
    pub turn: usize,
    /// Who started the season.
    pub first: usize,
    /// From 1.
    pub season: u8,
    /// Cards the player to act still has to keep; 0 during the work.
    pub keep: u8,
    pub over: bool,
    /// What the last action did, unless `quiet`.
    pub events: Vec<Event>,
    pub quiet: bool,
    rng: Rng,
}

/// Points by where they come from.
#[derive(Clone, Copy, Default, PartialEq, Eq, Debug)]
pub struct Score {
    pub steps: i32,
    pub tops: i32,
    pub cards: i32,
    pub markers: i32,
    pub sets: i32,
}

impl Score {
    pub fn total(&self) -> i32 {
        self.steps + self.tops + self.cards + self.markers + self.sets
    }
}

impl State {
    pub fn deal(seed: u64) -> Self {
        let seat = Seat { goods: START, yields: YIELDS, ..Seat::default() };
        let mut s = State {
            seats: [seat.clone(), seat], place: [Place::Deck; KINDS], used: [false; KINDS], markers: [0; KINDS], tracks: [0; 3], turn: 0,
            first: 0, season: 1, keep: 0, over: false, events: Vec::new(), quiet: true, rng: Rng(seed),
        };
        s.seats[1].goods[STONE] += SECOND;
        s.plans();
        s.quiet = false;
        s
    }

    pub fn at(&self, place: Place) -> impl Iterator<Item = usize> + '_ {
        (0..KINDS).filter(move |&k| self.place[k] == place)
    }
    pub fn count(&self, place: Place) -> usize {
        self.at(place).count()
    }
    pub fn tagged(&self, p: usize, tag: usize) -> usize {
        self.at(Place::Built(p as u8)).filter(|&k| CARDS[k].has(tag)).count()
    }

    /// What card `k` would cost a seat now.
    pub fn cost(&self, p: usize, k: usize) -> Three {
        let mut cost = CARDS[k].cost;
        let off = self.at(Place::Built(p as u8)).filter_map(|b| CARDS[b].cheaper).filter(|x| CARDS[k].has(x.0)).map(|x| x.1).sum();
        cost[STONE] = cost[STONE].saturating_sub(off) + if self.place[k] == Place::Board { BOARD_COST } else { 0 };
        cost
    }

    pub fn can_pay(&self, p: usize, cost: &Three) -> bool {
        (0..3).all(|i| self.seats[p].goods[i] >= cost[i])
    }

    pub fn needs_met(&self, k: usize) -> bool {
        match CARDS[k].need {
            Need::None => true,
            Need::AtLeast(t, n) => self.tracks[t] >= n,
            Need::AtMost(t, n) => self.tracks[t] <= n,
        }
    }

    pub fn can_build(&self, p: usize, k: usize) -> bool {
        (self.place[k] == Place::Hand(p as u8) || self.place[k] == Place::Board) && self.needs_met(k) && self.can_pay(p, &self.cost(p, k))
    }

    pub fn can_use(&self, p: usize, k: usize) -> bool {
        let Some(u) = &CARDS[k].ability else { return false };
        self.place[k] == Place::Built(p as u8) && !self.used[k] && self.can_pay(p, &u.pay)
            // nothing but steps on tracks that are full
            && !((0..3).any(|t| u.raise[t] > 0) && (0..3).all(|t| u.raise[t] == 0 || self.tracks[t] == TOP))
    }

    pub fn is_legal(&self, a: usize) -> bool {
        if self.over || a >= N_ACTIONS {
            return false;
        }
        let (p, k) = (self.turn, a % KINDS);
        if self.keep > 0 {
            return (KEEP..WORK).contains(&a) && self.place[k] == Place::Look(p as u8);
        }
        match a {
            _ if a < USES => self.can_build(p, k),
            _ if a < SELL => self.can_use(p, k),
            _ if a < KEEP => self.place[k] == Place::Hand(p as u8),
            _ if a < WORK => false,
            _ if a < TRADE => self.tracks[a - WORK] < TOP && self.seats[p].goods[a - WORK] >= WORK_COST[a - WORK],
            _ if a < PASS => self.seats[p].goods[SWAPS[a - TRADE].0] >= SWAP,
            _ => true,
        }
    }

    pub fn legal(&self) -> Vec<usize> {
        (0..N_ACTIONS).filter(|&a| self.is_legal(a)).collect()
    }

    fn say(&mut self, what: What, p: usize, card: Option<usize>, x: usize, n: usize, secret: bool) {
        if !self.quiet {
            self.events.push(Event { what, p: p as u8, card: card.map(|k| k as u8), x: x as u8, n: n as u8, secret });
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

    fn get(&mut self, p: usize, x: &Three) {
        for i in (0..3).filter(|&i| x[i] > 0) {
            self.seats[p].goods[i] = self.seats[p].goods[i].saturating_add(x[i]);
            self.say(What::Get, p, None, i, x[i] as usize, false);
        }
    }

    fn pay(&mut self, p: usize, x: &Three) {
        (0..3).for_each(|i| self.seats[p].goods[i] -= x[i]);
    }

    fn more(&mut self, p: usize, good: usize, n: u8) {
        self.seats[p].yields[good] += n;
        self.say(What::Yield, p, None, good, n as usize, false);
    }

    fn raise(&mut self, p: usize, steps: &Three) {
        for t in 0..3 {
            for _ in 0..steps[t] {
                if self.tracks[t] == TOP {
                    break;
                }
                self.tracks[t] += 1;
                self.seats[p].steps += 1;
                let level = self.tracks[t];
                self.say(What::Raise, p, None, t, level as usize, false);
                if level == EXTRA[0] {
                    self.more(p, t, 1);
                } else if level == EXTRA[1] {
                    self.draw(p, 1);
                } else if level == EXTRA[2] {
                    self.seats[p].tops += 1;
                    self.say(What::Points, p, None, t, TOP_POINTS as usize, false);
                }
                for q in [p, 1 - p] {
                    self.pay_out(q, |w| w == When::AnyoneRaises(t) || (q == p && w == When::Raise(t)));
                }
            }
        }
    }

    fn pay_out(&mut self, p: usize, is: impl Fn(When) -> bool) {
        for k in 0..KINDS {
            if self.place[k] == Place::Built(p as u8) && is(CARDS[k].when) {
                self.get(p, &CARDS[k].pays);
            }
        }
    }

    pub fn step(&mut self, a: usize) -> Result<(), String> {
        if !self.is_legal(a) {
            return Err(format!("illegal action {a}"));
        }
        self.events.clear();
        let (p, k) = (self.turn, a % KINDS);
        if self.keep > 0 {
            self.keep_card(p, k);
            return Ok(());
        }
        match a {
            _ if a < USES => self.build(p, k),
            _ if a < SELL => {
                let u = CARDS[k].ability.as_ref().unwrap();
                self.used[k] = true;
                self.pay(p, &u.pay);
                self.say(What::Use, p, Some(k), 0, 1, false);
                self.get(p, &u.get);
                if u.mark > 0 {
                    self.markers[k] += u.mark;
                    self.say(What::Mark, p, Some(k), 0, u.mark as usize, false);
                }
                self.raise(p, &u.raise);
                self.draw(p, u.draw);
            }
            _ if a < KEEP => {
                self.place[k] = Place::Discard;
                self.say(What::Sell, p, Some(k), 0, SALE as usize, false);
                self.seats[p].goods[STONE] = self.seats[p].goods[STONE].saturating_add(SALE);
            }
            _ if a < TRADE => {
                let t = a - WORK;
                self.seats[p].goods[t] -= WORK_COST[t];
                self.say(What::Work, p, None, t, WORK_COST[t] as usize, false);
                let mut one = [0; 3];
                one[t] = 1;
                self.raise(p, &one);
            }
            _ if a < PASS => {
                let (from, to) = SWAPS[a - TRADE];
                self.seats[p].goods[from] -= SWAP;
                self.seats[p].goods[to] += 1;
                self.say(What::Swap, p, None, a - TRADE, 1, false);
            }
            _ => {
                self.say(What::Pass, p, None, 0, 1, false);
                self.seats[p].passed = true;
                if !self.seats[1 - p].passed {
                    self.first = p;
                } else {
                    self.end_season();
                    return Ok(());
                }
            }
        }
        if !self.seats[1 - p].passed {
            self.turn = 1 - p;
        }
        Ok(())
    }

    fn build(&mut self, p: usize, k: usize) {
        let c = &CARDS[k];
        let cost = self.cost(p, k);
        self.pay(p, &cost);
        self.say(if self.place[k] == Place::Board { What::Hire } else { What::Build }, p, Some(k), 0, 1, false);
        // the card itself doesn't count as "another"
        self.pay_out(p, |w| matches!(w, When::Build(t) if c.has(t)));
        self.place[k] = if c.job { Place::Discard } else { Place::Built(p as u8) };
        (self.markers[k], self.used[k]) = (0, false);
        for i in (0..3).filter(|&i| c.yields[i] > 0) {
            self.more(p, i, c.yields[i]);
        }
        self.raise(p, &c.raise);
        self.get(p, &c.get);
        self.draw(p, c.draw);
    }

    /// Deal both players the cards they choose from.
    fn plans(&mut self) {
        for k in 0..KINDS {
            if self.place[k] == Place::Board {
                self.place[k] = Place::Discard;
            }
        }
        for _ in 0..BOARD {
            self.deal_to(Place::Board);
        }
        for p in 0..N as u8 {
            for _ in 0..if self.season == 1 { 6 } else { 3 } {
                self.deal_to(Place::Look(p));
            }
        }
        self.turn = self.first;
        self.start_keeping();
    }

    fn start_keeping(&mut self) {
        let all = self.count(Place::Look(self.turn as u8));
        self.keep = all.min(if self.season == 1 { 3 } else { 1 }) as u8;
        if self.keep == 0 {
            self.next_plans();
        }
    }

    fn keep_card(&mut self, p: usize, k: usize) {
        self.place[k] = Place::Hand(p as u8);
        self.keep -= 1;
        self.say(What::Keep, p, Some(k), 0, 1, true);
        if self.keep == 0 {
            for b in 0..KINDS {
                if self.place[b] == Place::Look(p as u8) {
                    self.place[b] = Place::Discard;
                    self.say(What::Reject, p, Some(b), 0, 1, false);
                }
            }
            self.next_plans();
        }
    }

    /// The other player's plans, or the work if both have made theirs.
    fn next_plans(&mut self) {
        let was_first = self.turn == self.first;
        self.turn = 1 - self.turn;
        if was_first {
            self.start_keeping();
        }
    }

    fn end_season(&mut self) {
        if self.season == SEASONS || self.tracks == [TOP; 3] {
            self.over = true;
            return;
        }
        self.season += 1;
        self.used = [false; KINDS];
        self.say(What::Season, self.first, None, 0, self.season as usize, false);
        for p in 0..N {
            self.seats[p].passed = false;
            let y = self.seats[p].yields;
            self.get(p, &y);
        }
        self.plans();
    }

    /// Points that a card's `end` is worth to a seat now, if the card is or were built.
    pub fn end_points(&self, p: usize, k: usize) -> i32 {
        let built = self.place[k] == Place::Built(p as u8);
        i32::from(match CARDS[k].end {
            End::None => 0,
            End::Tag(t, n) => (self.tagged(p, t) + usize::from(!built && CARDS[k].has(t))) as u8 / n,
            End::Markers(n) => if built { self.markers[k] / n } else { 0 },
        })
    }

    pub fn points(&self, p: usize) -> Score {
        let me = &self.seats[p];
        let mut out = Score { steps: STEP_POINTS * i32::from(me.steps), tops: TOP_POINTS * i32::from(me.tops), ..Score::default() };
        for k in self.at(Place::Built(p as u8)) {
            out.cards += i32::from(CARDS[k].points);
            let x = self.end_points(p, k);
            if matches!(CARDS[k].end, End::Markers(_)) { out.markers += x } else { out.sets += x }
        }
        out
    }

    pub fn score(&self, p: usize) -> i32 {
        self.points(p).total()
    }

    /// The seat that wins, or would if the game were over now.
    pub fn leader(&self) -> usize {
        let key = |p: usize| (self.score(p), self.count(Place::Built(p as u8)), p);
        usize::from(key(1) > key(0))
    }

    /// +1 and -1 for winning and losing, and `coef` for every point between them, up to `clip`.
    pub fn rewards(&self, coef: f64, clip: f64) -> [f32; N] {
        let w = self.leader();
        let gap = f64::from(self.score(0) - self.score(1));
        let x = coef * gap.clamp(-clip, clip);
        [(if w == 0 { 1.0 + x } else { x - 1.0 }) as f32, (if w == 1 { 1.0 - x } else { -1.0 - x }) as f32]
    }

    /// Deal anew what `seat` doesn't know: the other's hand and plans, and all luck to come.
    pub fn redeal(&mut self, seat: usize, rng: Rng) {
        self.rng = rng;
        self.quiet = true;
        let q = 1 - seat as u8;
        let mut hidden: Vec<usize> = (0..KINDS).filter(|&k| [Place::Deck, Place::Hand(q), Place::Look(q)].contains(&self.place[k])).collect();
        let places: Vec<Place> = hidden.iter().map(|&k| self.place[k]).collect();
        for x in places {
            let k = hidden.swap_remove(self.rng.below(hidden.len()));
            self.place[k] = x;
        }
    }
}
