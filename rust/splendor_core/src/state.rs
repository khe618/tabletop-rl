//! The rules, as in `tabletop_rl/games/splendor/engine.py`, which explains them, for
//! 2 to 4 players. The state is plain numbers, so a copy is cheap.

use crate::bots::Rng;
use crate::data::{card, noble, GOLD, N_CARDS, NC};
use crate::rng::PyRandom;

pub const MAX_SEATS: usize = 4;
pub const N_LEVELS: usize = 3;
const N_FACE_UP: usize = 4;
pub const N_BOARD: usize = N_LEVELS * N_FACE_UP;
pub const HAND: usize = 3;
pub const N_PLACES: usize = N_BOARD + HAND;
const MAX_NOBLES: usize = MAX_SEATS + 1; // one more than there are players
const GEMS: [u8; MAX_SEATS + 1] = [0, 0, 4, 5, 7]; // of each color, by the number of players
const N_GOLD: u8 = 5;
pub const TOKEN_LIMIT: u8 = 10;
pub const PAIR_NEEDS: u8 = 4;
pub const GOAL: u8 = 15;
pub const NOBLE_POINTS: u8 = 3;
const MAX_ROUNDS: u16 = 150;

// ---- actions: the same numbers as in Python
/// Which colors (bits) each "take different gems" action takes: 3, then 2, then 1.
pub const TAKES: [u8; 25] = takes();
pub const PAIR: usize = TAKES.len();
pub const RESERVE: usize = PAIR + NC;
pub const RESERVE_DECK: usize = RESERVE + N_BOARD;
pub const BUY: usize = RESERVE_DECK + N_LEVELS;
const BUY_CHOOSE: usize = BUY + N_PLACES;
pub const GIVE: usize = BUY_CHOOSE + N_PLACES;
const VISIT: usize = GIVE + NC + 1;
const SWAP: usize = VISIT + MAX_NOBLES;
pub const PAID: usize = SWAP + NC;
const PASS: usize = PAID + 1;
pub const N_ACTIONS: usize = PASS + 1;

const fn takes() -> [u8; 25] {
    let (mut out, mut k, mut size) = ([0u8; 25], 0, 3);
    while size > 0 {
        // in the order of itertools.combinations: the first color first, so read
        // the bits from the top (color 0 = bit 4) and count down
        let mut m = 32u8;
        while m > 0 {
            m -= 1;
            if m.count_ones() == size {
                out[k] = m.reverse_bits() >> 3;
                k += 1;
            }
        }
        size -= 1;
    }
    out
}

/// A set of actions.
pub type Mask = u128;

pub fn has(m: Mask, a: usize) -> bool {
    m >> a & 1 == 1
}

#[derive(Clone, Copy, PartialEq, Debug)]
pub enum Phase {
    Turn,
    Return,
    Noble,
    Pay,
    Over,
}

pub type Tokens = [u8; NC + 1];

#[derive(Clone, Copy, Default)]
pub struct Reserved {
    pub card: u8,
    /// Taken from the board, so everybody saw it.
    pub seen: bool,
}

#[derive(Clone, Default)]
pub struct Seat {
    pub tokens: Tokens,
    pub bonus: [u8; NC],
    pub points: u8,
    pub bought: u8,
    pub nobles: u8,
    hand: [Reserved; HAND],
    n_hand: u8,
}

impl Seat {
    pub fn hand(&self) -> &[Reserved] {
        &self.hand[..self.n_hand as usize]
    }

    pub fn total(&self) -> u8 {
        self.tokens.iter().sum()
    }

    /// The tokens paid for a card with as little gold as possible; None: too expensive.
    fn payment(&self, c: u8) -> Option<Tokens> {
        let (mut pay, mut gold) = ([0; NC + 1], 0);
        for (i, &n) in card(c).cost.iter().enumerate() {
            let owed = n.saturating_sub(self.bonus[i]);
            pay[i] = owed.min(self.tokens[i]);
            gold += owed - pay[i];
        }
        pay[GOLD] = gold;
        (gold <= self.tokens[GOLD]).then_some(pay)
    }
}

#[derive(Clone)]
struct Deck {
    cards: [u8; 40], // level 1 has the most
    n: u8,
}

impl Deck {
    fn pop(&mut self) -> Option<u8> {
        self.n = self.n.checked_sub(1)?;
        Some(self.cards[self.n as usize])
    }
}

#[derive(Clone)]
pub struct State {
    /// Players: seats and nobles past the first `n` and `n + 1` stay empty.
    n: u8,
    decks: [Deck; N_LEVELS],
    pub board: [Option<u8>; N_BOARD],
    nobles: [Option<u8>; MAX_NOBLES],
    pub bank: Tokens,
    seats: [Seat; MAX_SEATS],
    pub turn: usize,
    pub phase: Phase,
    pub rounds: u16,
    pub last_round: bool,
    passes: u8,
    /// In `Pay`: the place of the card, and what is paid for it.
    pub paying: Option<(usize, Tokens)>,
}

impl State {
    pub fn deal(seed: u64, n: usize) -> Self {
        assert!((2..=MAX_SEATS).contains(&n), "2 to 4 players");
        let mut rng = PyRandom::new(seed);
        let mut decks: [Deck; N_LEVELS] = std::array::from_fn(|lv| {
            let mut d = Deck { cards: [0; 40], n: 0 };
            for i in (0..N_CARDS as u8).filter(|&i| card(i).level == lv) {
                d.cards[d.n as usize] = i;
                d.n += 1;
            }
            rng.shuffle(&mut d.cards[..d.n as usize]);
            d
        });
        let mut bank = [GEMS[n]; NC + 1];
        bank[GOLD] = N_GOLD;
        // the first few of a longer sample are what Python's shorter one gives
        let nobles = rng.sample::<MAX_NOBLES>(crate::data::N_NOBLES);
        State {
            n: n as u8,
            board: std::array::from_fn(|i| decks[i / N_FACE_UP].pop()),
            nobles: std::array::from_fn(|i| (i <= n).then_some(nobles[i])),
            decks,
            bank,
            seats: Default::default(),
            turn: 0,
            phase: Phase::Turn,
            rounds: 0,
            last_round: false,
            passes: 0,
            paying: None,
        }
    }

    // ---- reading
    pub fn n(&self) -> usize {
        self.n as usize
    }

    pub fn seats(&self) -> &[Seat] {
        &self.seats[..self.n()]
    }

    /// What lies in each noble's place.
    pub fn nobles(&self) -> &[Option<u8>] {
        &self.nobles[..=self.n()]
    }

    pub fn is_over(&self) -> bool {
        self.phase == Phase::Over
    }

    pub fn deck_len(&self, level: usize) -> u8 {
        self.decks[level].n
    }

    /// The card on the board, or in `p`'s hand from `N_BOARD` on.
    pub fn card_at(&self, p: usize, place: usize) -> Option<u8> {
        match place.checked_sub(N_BOARD) {
            None => self.board[place],
            Some(i) => self.seats[p].hand().get(i).map(|r| r.card),
        }
    }

    /// Places (bits) of the nobles that would come to `p` now.
    fn visitors(&self, p: usize) -> u8 {
        let b = &self.seats[p].bonus;
        let comes = |k: u8| noble(k).iter().zip(b).all(|(need, have)| have >= need);
        (0..MAX_NOBLES).filter(|&i| self.nobles[i].is_some_and(comes)).fold(0, |m, i| m | 1 << i)
    }

    /// The legal actions of the seat to act.
    pub fn legal(&self) -> Mask {
        let me = &self.seats[self.turn];
        let mut m: Mask = 0;
        match self.phase {
            Phase::Turn => return self.turn_actions(),
            Phase::Return => (0..=NC).filter(|&c| me.tokens[c] > 0).for_each(|c| m |= 1 << (GIVE + c)),
            Phase::Noble => m = (self.visitors(self.turn) as Mask) << VISIT,
            Phase::Pay => {
                let pay = self.paying.expect("a payment").1;
                if me.tokens[GOLD] > pay[GOLD] {
                    (0..NC).filter(|&c| pay[c] > 0).for_each(|c| m |= 1 << (SWAP + c));
                }
                m |= 1 << PAID;
            }
            Phase::Over => {}
        }
        m
    }

    fn turn_actions(&self) -> Mask {
        let me = &self.seats[self.turn];
        let mut m: Mask = 0;
        let there = (0..NC).filter(|&c| self.bank[c] > 0).fold(0u8, |b, c| b | 1 << c);
        let size = there.count_ones().min(3);
        for (i, &t) in TAKES.iter().enumerate() {
            if t.count_ones() == size && t & !there == 0 {
                m |= 1 << i;
            }
        }
        (0..NC).filter(|&c| self.bank[c] >= PAIR_NEEDS).for_each(|c| m |= 1 << (PAIR + c));
        if me.hand().len() < HAND {
            (0..N_BOARD).filter(|&i| self.board[i].is_some()).for_each(|i| m |= 1 << (RESERVE + i));
            (0..N_LEVELS).filter(|&i| self.decks[i].n > 0).for_each(|i| m |= 1 << (RESERVE_DECK + i));
        }
        for place in 0..N_PLACES {
            if let Some(pay) = self.card_at(self.turn, place).and_then(|c| me.payment(c)) {
                m |= 1 << (BUY + place);
                if me.tokens[GOLD] > pay[GOLD] && pay[..NC].iter().any(|&n| n > 0) {
                    m |= 1 << (BUY_CHOOSE + place);
                }
            }
        }
        if m == 0 { 1 << PASS } else { m }
    }

    /// +1 / 0 / -1 by place (shared places share), plus `coef * clip(own - best other)`.
    pub fn rewards(&self, coef: f64, clip: f64) -> Vec<f32> {
        let key = |p: usize| (self.seats[p].points, -(self.seats[p].bought as i32));
        let one = |p: usize| {
            let others = || (0..self.n()).filter(move |&q| q != p);
            let above = others().filter(|&q| key(q) > key(p)).count() as f64;
            let below = others().filter(|&q| key(q) < key(p)).count() as f64;
            let best = others().map(|q| self.seats[q].points).max().unwrap() as f64;
            let margin = (self.seats[p].points as f64 - best).clamp(-clip, clip);
            ((below - above) / (self.n() - 1) as f64) as f32 + (coef * margin) as f32
        };
        (0..self.n()).map(one).collect()
    }

    /// Redeal at random what `p` can't know: the order of each deck, and the cards
    /// the others drew from it into their hands (only their level is public).
    pub fn redeal(&mut self, p: usize, rng: &mut Rng) {
        let seats = self.n();
        for (lv, deck) in self.decks.iter_mut().enumerate() {
            let hidden = |r: &Reserved| !r.seen && card(r.card).level == lv;
            let others = || (0..seats).filter(move |&q| q != p);
            let (mut pool, mut n) = ([0u8; 40], deck.n as usize);
            pool[..n].copy_from_slice(&deck.cards[..n]);
            for r in others().flat_map(|q| self.seats[q].hand()).filter(|r| hidden(r)) {
                pool[n] = r.card;
                n += 1;
            }
            for i in (1..n).rev() {
                pool.swap(i, rng.below(i + 1));
            }
            for q in others() {
                let seat = &mut self.seats[q];
                for r in seat.hand[..seat.n_hand as usize].iter_mut().filter(|r| hidden(r)) {
                    n -= 1;
                    r.card = pool[n];
                }
            }
            deck.cards[..n].copy_from_slice(&pool[..n]);
        }
    }

    // ---- playing
    pub fn step(&mut self, p: usize, a: usize) -> Result<(), String> {
        if self.is_over() || p != self.turn {
            return Err(format!("seat {p} is not to act"));
        }
        if a >= N_ACTIONS || !has(self.legal(), a) {
            return Err(format!("illegal action {a} for seat {p} in phase {:?}", self.phase));
        }
        match self.phase {
            Phase::Turn => {
                self.act(p, a);
                if self.phase == Phase::Pay {
                    return Ok(());
                }
            }
            Phase::Return => {
                self.seats[p].tokens[a - GIVE] -= 1;
                self.bank[a - GIVE] += 1;
            }
            Phase::Noble => {
                self.visit(p, a - VISIT);
                self.next();
                return Ok(());
            }
            Phase::Pay if a == PAID => {
                let (place, pay) = self.paying.take().expect("a payment");
                self.buy(p, place, pay);
            }
            _ => {
                let pay = &mut self.paying.as_mut().expect("a payment").1;
                pay[a - SWAP] -= 1;
                pay[GOLD] += 1;
                return Ok(());
            }
        }
        self.end_turn(p);
        Ok(())
    }

    fn act(&mut self, p: usize, a: usize) {
        self.passes = if a == PASS { self.passes + 1 } else { 0 };
        if a == PASS {
            return;
        }
        if a < RESERVE {
            for c in 0..NC {
                let n = if a < PAIR { TAKES[a] >> c & 1 } else { 2 * u8::from(a - PAIR == c) };
                self.bank[c] -= n;
                self.seats[p].tokens[c] += n;
            }
        } else if a < BUY {
            let seen = a < RESERVE_DECK;
            let card = if seen { self.draw_from(a - RESERVE) } else { self.decks[a - RESERVE_DECK].pop().expect("a card") };
            let gold = self.bank[GOLD].min(1);
            self.bank[GOLD] -= gold;
            let me = &mut self.seats[p];
            me.hand[me.n_hand as usize] = Reserved { card, seen };
            me.n_hand += 1;
            me.tokens[GOLD] += gold;
        } else {
            let choose = a >= BUY_CHOOSE;
            let place = a - if choose { BUY_CHOOSE } else { BUY };
            let pay = self.card_at(p, place).and_then(|c| self.seats[p].payment(c)).expect("legal");
            if choose {
                self.paying = Some((place, pay));
                self.phase = Phase::Pay;
            } else {
                self.buy(p, place, pay);
            }
        }
    }

    /// Take a face-up card; its deck fills the gap.
    fn draw_from(&mut self, place: usize) -> u8 {
        std::mem::replace(&mut self.board[place], self.decks[place / N_FACE_UP].pop()).expect("a card")
    }

    fn buy(&mut self, p: usize, place: usize, pay: Tokens) {
        let c = match place.checked_sub(N_BOARD) {
            None => self.draw_from(place),
            Some(i) => {
                let me = &mut self.seats[p];
                let c = me.hand[i].card;
                me.hand.copy_within(i + 1.., i);
                me.n_hand -= 1;
                c
            }
        };
        let me = &mut self.seats[p];
        for (i, n) in pay.into_iter().enumerate() {
            me.tokens[i] -= n;
            self.bank[i] += n;
        }
        me.bought += 1;
        me.bonus[card(c).color] += 1;
        me.points += card(c).points;
    }

    fn visit(&mut self, p: usize, place: usize) {
        self.nobles[place] = None;
        self.seats[p].nobles += 1;
        self.seats[p].points += NOBLE_POINTS;
    }

    fn end_turn(&mut self, p: usize) {
        if self.seats[p].total() > TOKEN_LIMIT {
            self.phase = Phase::Return;
            return;
        }
        let nobles = self.visitors(p);
        if nobles.count_ones() > 1 {
            self.phase = Phase::Noble;
            return;
        }
        if nobles != 0 {
            self.visit(p, nobles.trailing_zeros() as usize);
        }
        self.next();
    }

    fn next(&mut self) {
        self.phase = Phase::Turn;
        self.last_round |= self.seats[self.turn].points >= GOAL;
        self.turn = (self.turn + 1) % self.n();
        let round_over = self.turn == 0;
        self.rounds += u16::from(round_over);
        if (round_over && self.last_round) || self.passes >= self.n || self.rounds >= MAX_ROUNDS {
            self.phase = Phase::Over;
        }
    }
}
