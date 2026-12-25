//! The rules.
//!
//! Two players lead caravans along the salt road, one day each in turn. A caravan is a deck:
//! at first 6 Pinches of Salt, 3 Sand and an Old Mule, and a hand of five. A day:
//!
//! 1. **On the road.** You have 2 daylight. Playing a company card takes 1 and does what the
//!    card says. At any time you may also pack one card of your hand in your saddlebag:
//!    it is out of play today and will be in your hand tomorrow.
//! 2. **At the market.** All goods left in your hand turn into salt, on top of what company
//!    earned. Buy as many cards as you can pay for; they go to your discard pile. Salt
//!    doesn't keep.
//! 3. **At the camp.** Discard your hand and what you played, and draw until hand and
//!    saddlebag together have five cards. An empty deck is made anew from the discard pile.
//!
//! After a round in which the last Colossus was taken, or after day 24, the game is over. The
//! most prestige wins; then the smaller caravan, and then the player who went second.
//!
//! What has been bought, discarded, played and packed is open. Hands and the order of the
//! decks aren't. As nobody knows that order, a deck is kept as counts and a card is drawn at
//! random when it is needed, apart from cards that were put on top (`top`).

use crate::cards::*;
use crate::rng::Rng;

pub const N: usize = 2;
pub const HAND: usize = 5;
pub const DAYLIGHT: u8 = 2;
pub const DAYS: u8 = 24;

pub const PLAY: usize = 0;
pub const PACK: usize = KINDS;
pub const BUY: usize = 2 * KINDS;
/// The answer to what a card asks (`Phase::Look` and after).
pub const CHOOSE: usize = 3 * KINDS;
/// Go to the market, end the day, or remove or trade nothing (more).
pub const DONE: usize = 4 * KINDS;
pub const N_ACTIONS: usize = DONE + 1;

pub type Pile = [u8; KINDS];

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum Phase {
    Road,
    Market,
    /// Pathfinder: which of `look` to take.
    Look,
    /// Camel Train: what goes on top of the deck.
    Stow,
    /// Sand Sweeper: what to remove, up to `sweeps` more.
    Sweep,
    /// Pilgrim: what to trade in.
    Trade,
    /// Backtracker: what to take back.
    Recover,
}
pub const PHASES: usize = 7;

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum What {
    Dawn,
    Play,
    Draw,
    Pack,
    Salt,
    Light,
    Market,
    Buy,
    /// Took a card without buying it.
    Gain,
    Remove,
    Discard,
    Take,
    Stow,
    Recover,
    Raided,
    Shade,
    Guarded,
    Cheaper,
    Camp,
    Shuffle,
}

#[derive(Clone, Copy, Debug)]
pub struct Event {
    pub what: What,
    pub p: u8,
    pub card: Option<u8>,
    pub n: u8,
    /// The other player knows that it happened, but not which card.
    pub secret: bool,
}

#[derive(Clone, Default)]
pub struct Seat {
    pub hand: Pile,
    /// The draw pile, without `top`.
    pub deck: Pile,
    /// Put on the draw pile by its owner; the last one is drawn first.
    pub top: Vec<u8>,
    pub discard: Pile,
    pub played: Pile,
    pub bag: Pile,
    /// Has 1 daylight less on its next day.
    pub shaded: bool,
}

impl Seat {
    /// All its cards, apart from those the player is looking at: see `State::owned`.
    fn piles(&self) -> Pile {
        let mut all: Pile = std::array::from_fn(|k| self.hand[k] + self.deck[k] + self.discard[k] + self.played[k] + self.bag[k]);
        self.top.iter().for_each(|&k| all[k as usize] += 1);
        all
    }
    pub fn deck_size(&self) -> usize {
        size(&self.deck) + self.top.len()
    }
}

pub fn size(p: &Pile) -> usize {
    p.iter().map(|&n| n as usize).sum()
}

#[derive(Clone)]
pub struct State {
    pub seats: [Seat; N],
    pub supply: Pile,
    pub market: [bool; KINDS],
    pub turn: usize,
    /// From 1.
    pub day: u8,
    pub phase: Phase,
    pub light: u8,
    pub salt: u8,
    /// Cards played today.
    pub count: u8,
    pub cheaper: bool,
    /// Cards that may still be packed today.
    pub room: u8,
    pub sweeps: u8,
    pub look: Pile,
    pub over: bool,
    /// What the last action did, unless `quiet`.
    pub events: Vec<Event>,
    pub quiet: bool,
    rng: Rng,
}

/// What a Pilgrim makes of a card.
pub fn next_larger(k: usize) -> Option<usize> {
    match k {
        SAND => Some(TRINKET),
        TRINKET => Some(IDOL),
        IDOL => Some(COLOSSUS),
        _ => None,
    }
}

/// Prestige of everything in a caravan: (relics, chroniclers).
pub fn prestige(all: &Pile) -> (u32, u32) {
    let relics = (0..KINDS).map(|k| u32::from(all[k]) * u32::from(CARDS[k].prestige)).sum();
    let kinds = all.iter().filter(|&&n| n > 0).count() as u32;
    (relics, u32::from(all[CHRONICLER]) * (kinds / 5))
}

impl State {
    pub fn deal(seed: u64) -> Self {
        let mut rng = Rng(seed);
        let mut pool: Vec<usize> = (BASIC..KINDS).collect();
        let picked = (0..MARKET).map(|_| pool.swap_remove(rng.below(pool.len()))).collect::<Vec<_>>();
        Self::with_market(&picked, rng)
    }

    /// A deal for training that starts later in the story: both caravans also own the same few
    /// cards from the market. Otherwise self-play settles on a few kinds before it has found
    /// out what the others are good for.
    pub fn deal_varied(seed: u64) -> Self {
        let mut s = Self::deal(seed);
        let company: Vec<usize> = (BASIC..KINDS).filter(|&k| s.market[k]).collect();
        let mut extra: Vec<usize> = (0..1 + s.rng.below(7)).map(|_| company[s.rng.below(MARKET)]).collect();
        extra.extend(vec![SACK; s.rng.below(4)]);
        let gone = s.rng.below(4) as u8;
        for q in &mut s.seats {
            *q = Seat::default();
            (q.deck[PINCH], q.deck[SAND], q.deck[MULE]) = (6, 3 - gone, 1);
            for &k in &extra {
                q.deck[k] += 1;
            }
        }
        for k in extra {
            s.supply[k] = s.supply[k].saturating_sub(2);
        }
        s.quiet = true;
        (0..N).for_each(|p| s.draw(p, HAND));
        s.quiet = false;
        s
    }

    pub fn with_market(company: &[usize], rng: Rng) -> Self {
        let market: [bool; KINDS] = std::array::from_fn(|k| if k < BASIC { CARDS[k].pile > 0 } else { company.contains(&k) });
        let mut supply: Pile = std::array::from_fn(|k| if market[k] { CARDS[k].pile } else { 0 });
        supply[SAND] = SAND_PILE;
        let mut seat = Seat::default();
        (seat.deck[PINCH], seat.deck[SAND], seat.deck[MULE]) = (6, 3, 1);
        let mut s = State {
            seats: [seat.clone(), seat], supply, market, turn: 0, day: 1, phase: Phase::Road, light: DAYLIGHT, salt: 0, count: 0,
            cheaper: false, room: 1, sweeps: 0, look: [0; KINDS], over: false, events: Vec::new(), quiet: true, rng,
        };
        (0..N).for_each(|p| s.draw(p, HAND));
        s.quiet = false;
        s
    }

    pub fn cost(&self, k: usize) -> u8 {
        let c = CARDS[k].cost;
        if self.cheaper && is(k, Type::Company) { c.saturating_sub(2).max(1) } else { c }
    }

    /// Salt that the goods in a seat's hand are worth.
    pub fn goods(&self, p: usize) -> u8 {
        (0..KINDS).map(|k| self.seats[p].hand[k] * CARDS[k].salt).sum()
    }

    fn can_buy(&self, k: usize) -> bool {
        self.market[k] && self.supply[k] > 0 && self.cost(k) <= self.salt
    }

    pub fn is_legal(&self, a: usize) -> bool {
        if self.over || a >= N_ACTIONS {
            return false;
        }
        let me = &self.seats[self.turn];
        let (group, k) = (a / KINDS, a % KINDS);
        if a == DONE {
            return matches!(self.phase, Phase::Road | Phase::Market | Phase::Sweep | Phase::Trade);
        }
        match (self.phase, group * KINDS) {
            (Phase::Road, PLAY) => self.light > 0 && me.hand[k] > 0 && is(k, Type::Company),
            (Phase::Road, PACK) => self.room > 0 && me.hand[k] > 0,
            (Phase::Market, BUY) => self.can_buy(k),
            (Phase::Look, CHOOSE) => self.look[k] > 0,
            (Phase::Stow | Phase::Sweep, CHOOSE) => me.hand[k] > 0,
            (Phase::Trade, CHOOSE) => me.hand[k] > 0 && self.can_trade(k),
            (Phase::Recover, CHOOSE) => me.discard[k] > 0,
            _ => false,
        }
    }

    fn can_trade(&self, k: usize) -> bool {
        next_larger(k).is_some_and(|b| self.supply[b] > 0)
    }

    pub fn legal(&self) -> Vec<usize> {
        (0..N_ACTIONS).filter(|&a| self.is_legal(a)).collect()
    }

    fn say(&mut self, what: What, p: usize, card: Option<usize>, n: usize, secret: bool) {
        if !self.quiet {
            self.events.push(Event { what, p: p as u8, card: card.map(|k| k as u8), n: n as u8, secret });
        }
    }

    /// The next card of a deck, or None if deck and discard pile are both empty.
    fn next_card(&mut self, p: usize) -> Option<usize> {
        if let Some(k) = self.seats[p].top.pop() {
            return Some(k as usize);
        }
        if size(&self.seats[p].deck) == 0 {
            if size(&self.seats[p].discard) == 0 {
                return None;
            }
            self.seats[p].deck = std::mem::take(&mut self.seats[p].discard);
            self.say(What::Shuffle, p, None, 1, false);
        }
        let k = pick(&self.seats[p].deck, &mut self.rng);
        self.seats[p].deck[k] -= 1;
        Some(k)
    }

    fn draw(&mut self, p: usize, n: usize) {
        for _ in 0..n {
            let Some(k) = self.next_card(p) else { return };
            self.seats[p].hand[k] += 1;
            self.say(What::Draw, p, Some(k), 1, true);
        }
    }

    fn earn(&mut self, n: u8) {
        self.salt = self.salt.saturating_add(n);
        self.say(What::Salt, self.turn, None, n as usize, false);
    }

    /// A card from the market or the sand pit to a seat's discard pile, if there is one.
    fn gain(&mut self, p: usize, k: usize) {
        if self.supply[k] > 0 {
            self.supply[k] -= 1;
            self.seats[p].discard[k] += 1;
            self.say(What::Gain, p, Some(k), 1, false);
        }
    }

    pub fn step(&mut self, a: usize) -> Result<(), String> {
        if !self.is_legal(a) {
            return Err(format!("illegal action {a} in phase {:?}", self.phase));
        }
        self.events.clear();
        let (p, k) = (self.turn, a % KINDS);
        match (self.phase, a) {
            (Phase::Road, DONE) => self.to_market(),
            (Phase::Market, DONE) => self.camp(),
            (_, DONE) => self.phase = Phase::Road,
            (Phase::Road, a) if a < PACK => self.play(k),
            (Phase::Road, _) => {
                self.room -= 1;
                self.seats[p].hand[k] -= 1;
                self.seats[p].bag[k] += 1;
                self.say(What::Pack, p, Some(k), 1, false);
            }
            (Phase::Market, _) => {
                self.salt -= self.cost(k);
                self.supply[k] -= 1;
                self.seats[p].discard[k] += 1;
                self.say(What::Buy, p, Some(k), 1, false);
            }
            (Phase::Look, _) => {
                self.look[k] -= 1;
                self.seats[p].hand[k] += 1;
                self.say(What::Take, p, Some(k), 1, true);
                for (b, n) in std::mem::take(&mut self.look).into_iter().enumerate().filter(|x| x.1 > 0) {
                    self.seats[p].discard[b] += n;
                    self.say(What::Discard, p, Some(b), n as usize, false);
                }
                self.phase = Phase::Road;
            }
            (Phase::Stow, _) => {
                self.seats[p].hand[k] -= 1;
                self.seats[p].top.push(k as u8);
                self.say(What::Stow, p, Some(k), 1, true);
                self.phase = Phase::Road;
            }
            (Phase::Sweep, _) => {
                self.seats[p].hand[k] -= 1;
                self.say(What::Remove, p, Some(k), 1, false);
                self.sweeps -= 1;
                if self.sweeps == 0 || size(&self.seats[p].hand) == 0 {
                    self.phase = Phase::Road;
                }
            }
            (Phase::Trade, _) => {
                self.seats[p].hand[k] -= 1;
                self.say(What::Remove, p, Some(k), 1, false);
                self.gain(p, next_larger(k).unwrap());
                self.phase = Phase::Road;
            }
            (Phase::Recover, _) => {
                self.seats[p].discard[k] -= 1;
                self.seats[p].hand[k] += 1;
                self.say(What::Recover, p, Some(k), 1, false);
                self.phase = Phase::Road;
            }
        }
        // nothing left to decide: move on
        if self.phase == Phase::Road && self.turn == p && !self.over && size(&self.seats[p].hand) == 0 {
            self.to_market();
        }
        if self.phase == Phase::Market && !(0..KINDS).any(|k| self.can_buy(k)) {
            self.camp();
        }
        Ok(())
    }

    fn play(&mut self, k: usize) {
        let (p, other) = (self.turn, 1 - self.turn);
        self.light -= 1;
        self.count += 1;
        self.seats[p].hand[k] -= 1;
        self.seats[p].played[k] += 1;
        self.say(What::Play, p, Some(k), 1, false);
        let light = match k {
            DAWN_SINGER => 1 + u8::from(self.count == 1),
            PATHFINDER | WATER_SELLER | QUARTERMASTER | RECRUITER | GLASSBLOWER | BACKTRACKER | CARAVAN_MASTER | WATCHDOG => 1,
            _ => 0,
        };
        if light > 0 {
            self.light += light;
            self.say(What::Light, p, None, light as usize, false);
        }
        match k {
            MULE => {
                self.earn(1);
                self.draw(p, 1);
            }
            DAWN_SINGER if self.count == 1 => self.draw(p, 2),
            PATHFINDER => {
                for _ in 0..3 {
                    if let Some(b) = self.next_card(p) {
                        self.look[b] += 1;
                    }
                }
                if size(&self.look) > 0 {
                    self.phase = Phase::Look;
                }
            }
            CAMEL_TRAIN => {
                self.draw(p, 3);
                if size(&self.seats[p].hand) > 0 {
                    self.phase = Phase::Stow;
                }
            }
            WATER_SELLER => self.earn(1 + self.count),
            RELIC_BEARER => {
                let relics: u8 = (0..KINDS).filter(|&b| is(b, Type::Relic)).map(|b| self.seats[p].hand[b]).sum();
                self.earn(2 + 2 * relics);
            }
            SAND_SWEEPER => {
                if size(&self.seats[p].hand) > 0 {
                    (self.phase, self.sweeps) = (Phase::Sweep, 2);
                }
            }
            PILGRIM => {
                self.earn(1);
                if (0..KINDS).any(|b| self.seats[p].hand[b] > 0 && self.can_trade(b)) {
                    self.phase = Phase::Trade;
                }
            }
            RAIDER => {
                self.earn(1);
                if self.seats[other].bag[WATCHDOG] > 0 {
                    self.say(What::Guarded, other, None, 1, false);
                } else if size(&self.seats[other].bag) > 0 {
                    let bag = std::mem::take(&mut self.seats[other].bag);
                    for (b, n) in bag.into_iter().enumerate().filter(|x| x.1 > 0) {
                        self.seats[other].discard[b] += n;
                        self.say(What::Raided, other, Some(b), n as usize, false);
                    }
                } else {
                    self.gain(other, SAND);
                }
            }
            DUSK_PROPHET => {
                self.draw(p, 2);
                if self.seats[other].bag[WATCHDOG] > 0 {
                    self.say(What::Guarded, other, None, 1, false);
                } else {
                    self.seats[other].shaded = true;
                    self.say(What::Shade, other, None, 1, false);
                }
            }
            QUARTERMASTER => {
                self.earn(1);
                self.room += 1;
                self.draw(p, 1);
            }
            RECRUITER => {
                self.earn(2);
                self.cheaper = true;
                self.say(What::Cheaper, p, None, 2, false);
            }
            SALT_DIGGER => {
                if self.supply[SACK] > 0 {
                    self.supply[SACK] -= 1;
                    self.seats[p].hand[SACK] += 1;
                    self.say(What::Gain, p, Some(SACK), 1, false);
                }
            }
            GLASSBLOWER => {
                let n = std::mem::take(&mut self.seats[p].hand[SAND]);
                if n > 0 {
                    self.say(What::Remove, p, Some(SAND), n as usize, false);
                    self.earn(2 * n);
                }
            }
            BACKTRACKER if size(&self.seats[p].discard) > 0 => self.phase = Phase::Recover,
            CARAVAN_MASTER => self.draw(p, usize::from(self.count.clamp(2, 4))),
            SMUGGLER => {
                self.earn(5);
                self.gain(p, SAND);
            }
            CHRONICLER => self.draw(p, 2),
            _ => {
                if k == WATCHDOG {
                    self.draw(p, 1);
                }
            }
        }
    }

    fn to_market(&mut self) {
        let p = self.turn;
        self.phase = Phase::Market;
        self.salt = self.salt.saturating_add(self.goods(p));
        for k in (0..KINDS).filter(|&k| is(k, Type::Goods)) {
            let n = std::mem::take(&mut self.seats[p].hand[k]);
            self.seats[p].played[k] += n;
        }
        self.say(What::Market, p, None, self.salt as usize, false);
    }

    /// The end of a day, and the other player's dawn.
    fn camp(&mut self) {
        let p = self.turn;
        let (hand, played) = (std::mem::take(&mut self.seats[p].hand), std::mem::take(&mut self.seats[p].played));
        (0..KINDS).for_each(|k| self.seats[p].discard[k] += hand[k] + played[k]);
        self.say(What::Camp, p, None, 1, false);
        self.draw(p, HAND.saturating_sub(size(&self.seats[p].bag)));
        if p == N - 1 {
            if self.supply[COLOSSUS] == 0 || self.day == DAYS {
                self.over = true;
                self.salt = 0;
                return;
            }
            self.day += 1;
        }
        let q = N - 1 - p;
        self.turn = q;
        let shaded = std::mem::take(&mut self.seats[q].shaded);
        (self.phase, self.salt, self.count, self.cheaper, self.room) = (Phase::Road, 0, 0, false, 1);
        self.light = DAYLIGHT - u8::from(shaded);
        let bag = std::mem::take(&mut self.seats[q].bag);
        (0..KINDS).for_each(|k| self.seats[q].hand[k] += bag[k]);
        self.say(What::Dawn, q, None, self.day as usize, false);
    }

    /// All cards of a caravan. The ones being looked at count: if they went missing from the totals,
    /// which everyone sees, the other seat could tell what they are.
    pub fn owned(&self, p: usize) -> Pile {
        let all = self.seats[p].piles();
        if p == self.turn { std::array::from_fn(|k| all[k] + self.look[k]) } else { all }
    }

    pub fn score(&self, p: usize) -> u32 {
        let (a, b) = prestige(&self.owned(p));
        a + b
    }

    /// The seat that wins, or would if the game were over now.
    pub fn leader(&self) -> usize {
        let key = |p: usize| (self.score(p), std::cmp::Reverse(size(&self.owned(p))), p);
        usize::from(key(1) > key(0))
    }

    /// +1 and -1 for winning and losing, and `coef` for every point between them, up to `clip`.
    pub fn rewards(&self, coef: f64, clip: f64) -> [f32; N] {
        let w = self.leader();
        let gap = f64::from(self.score(0)) - f64::from(self.score(1));
        let x = coef * gap.clamp(-clip, clip);
        [(if w == 0 { 1.0 + x } else { x - 1.0 }) as f32, (if w == 1 { 1.0 - x } else { -1.0 - x }) as f32]
    }

    /// Deal anew what `seat` doesn't know: the other's hand and deck, and all luck to come.
    pub fn redeal(&mut self, seat: usize, rng: Rng) {
        self.rng = rng;
        self.quiet = true;
        let q = &mut self.seats[1 - seat];
        let n = size(&q.hand);
        for k in std::mem::take(&mut q.top) {
            q.deck[k as usize] += 1;
        }
        let hand = std::mem::take(&mut q.hand);
        (0..KINDS).for_each(|k| q.deck[k] += hand[k]);
        for _ in 0..n {
            let k = pick(&q.deck, &mut self.rng);
            q.deck[k] -= 1;
            q.hand[k] += 1;
        }
    }
}

/// A card of a pile that isn't empty, at random.
fn pick(p: &Pile, rng: &mut Rng) -> usize {
    let mut i = rng.below(size(p));
    for (k, &n) in p.iter().enumerate() {
        if i < n as usize {
            return k;
        }
        i -= n as usize;
    }
    unreachable!()
}
