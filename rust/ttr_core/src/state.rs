//! The rules, as in `tabletop_rl/games/ticket_to_ride/engine.py`, which explains them,
//! for 2 to 5 players. The state is plain numbers, so a copy is cheap.

use crate::data::{map, BUILD, DRAW_DECK, DRAW_OPEN, DRAW_TICKETS, KEEP, LOCO, N_CARDS, N_CITIES, N_COLORS, N_ROUTES,
                  N_TICKETS, PASS};
use crate::paths::longest;
use crate::rng::{PyRandom, Rng, Shuffler};

/// The most that can play.
pub const MAX: usize = 5;
pub const COPIES: [u8; N_CARDS] = [12, 12, 12, 12, 12, 12, 12, 12, 14];
pub const ALL_CARDS: usize = 110;
const ROUTE_POINTS: [u8; 7] = [0, 1, 2, 4, 7, 10, 15];
const PATH_BONUS: i32 = 10;
pub const TRAINS: u8 = 45;
const LAST_CALL: u8 = 2;
const START_CARDS: usize = 4;
const MARKET: usize = 5;
pub const OFFER: usize = 3;
const MARKET_LOCOS: usize = 3;
/// The distance between cities that can't be joined any more.
pub const FAR: u8 = 99;
/// The owner of a free route.
pub const NOBODY: u8 = u8::MAX;

/// A short list without a heap allocation.
#[derive(Clone, Copy)]
pub struct List<const K: usize> {
    a: [u8; K],
    n: u8,
}

impl<const K: usize> List<K> {
    pub const fn new() -> Self {
        List { a: [0; K], n: 0 }
    }

    pub fn push(&mut self, x: u8) {
        self.a[self.n as usize] = x;
        self.n += 1;
    }

    pub fn pop(&mut self) -> Option<u8> {
        self.n = self.n.checked_sub(1)?;
        Some(self.a[self.n as usize])
    }

    pub fn remove(&mut self, i: usize) -> u8 {
        let x = self[i];
        self.a.copy_within(i + 1..self.n as usize, i);
        self.n -= 1;
        x
    }

    fn insert(&mut self, i: usize, x: u8) {
        self.a.copy_within(i..self.n as usize, i + 1);
        self.a[i] = x;
        self.n += 1;
    }
}

impl<const K: usize> std::ops::Deref for List<K> {
    type Target = [u8];
    fn deref(&self) -> &[u8] {
        &self.a[..self.n as usize]
    }
}

impl<const K: usize> std::ops::DerefMut for List<K> {
    fn deref_mut(&mut self) -> &mut [u8] {
        &mut self.a[..self.n as usize]
    }
}

#[derive(Clone, Copy, PartialEq, Debug)]
pub enum Phase {
    Setup,
    Turn,
    Second,
    Choose,
    Over,
}

pub type Cards = [u8; N_CARDS];
pub type Owner = [u8; N_ROUTES];
pub type Dist = [[u8; N_CITIES]; N_CITIES];

#[derive(Clone)]
pub struct Seat {
    pub hand: Cards,
    /// Cards everyone knows it holds: taken face up and not spent since.
    pub seen: Cards,
    pub trains: u8,
    pub tickets: List<N_TICKETS>,
    pub offer: List<OFFER>,
    /// Trains it still needs between any two cities.
    pub dist: Dist,
    pub path: u8,
    pub route_points: u8,
}

#[derive(Clone)]
pub struct State {
    /// How many play; the seats after them are never used.
    pub n: usize,
    rng: Shuffler,
    pub deck: List<ALL_CARDS>,
    pub discard: Cards,
    pub market: List<MARKET>,
    all_seats: [Seat; MAX],
    pub owner: Owner,
    pub ticket_deck: List<N_TICKETS>,
    pub phase: Phase,
    pub turn: usize,
    /// Turns left once the last call has gone out.
    pub final_turns: Option<u8>,
    pub passes: u8,
}

/// May seat `p` still claim the route (cards and trains aside)? With 2 or 3 players one track of
/// a double route closes the other; with more, only for the seat that has it.
pub fn is_open(owner: &Owner, t: usize, p: usize, n: usize) -> bool {
    owner[t] == NOBODY && map().routes[t].twin.is_none_or(|x| if n > 3 { owner[x] != p as u8 } else { owner[x] == NOBODY })
}

/// Trains seat `p` still needs between any two cities: its own routes are free, those
/// it can't claim any more are closed.
pub fn distances(owner: &Owner, p: usize, n: usize) -> Dist {
    let mut d = [[FAR; N_CITIES]; N_CITIES];
    for (t, r) in map().routes.iter().enumerate() {
        let cost = if owner[t] == p as u8 { 0 } else if is_open(owner, t, p, n) { r.len } else { FAR };
        let best = d[r.a][r.b].min(cost);
        d[r.a][r.b] = best;
        d[r.b][r.a] = best;
    }
    for (i, row) in d.iter_mut().enumerate() {
        row[i] = 0;
    }
    for k in 0..N_CITIES {
        let via = d[k];
        for row in &mut d {
            let to = row[k];
            if to < FAR {
                row.iter_mut().zip(&via).for_each(|(x, y)| *x = (*x).min(to + y)); // at most 98 + 99
            }
        }
    }
    d
}

pub struct Score {
    pub routes: i32,
    pub tickets: i32,
    pub missed: i32,
    pub path: i32,
    pub finished: i32,
}

impl Score {
    pub fn total(&self) -> i32 {
        self.routes + self.tickets + self.missed + self.path
    }
}

impl State {
    pub fn deal(seed: u64, n: usize) -> Self {
        let mut rng = Shuffler::Python(Box::new(PyRandom::new(&format!("ticket_to_ride:{seed}"))));
        let mut deck = List::new();
        for (c, &n) in COPIES.iter().enumerate() {
            (0..n).for_each(|_| deck.push(c as u8));
        }
        rng.shuffle(&mut deck);
        let mut ticket_deck = List::new();
        (0..N_TICKETS as u8).for_each(|c| ticket_deck.push(c));
        rng.shuffle(&mut ticket_deck);
        let owner = [NOBODY; N_ROUTES];
        let seat = Seat { hand: [0; N_CARDS], seen: [0; N_CARDS], trains: TRAINS, tickets: List::new(), offer: List::new(),
                          dist: distances(&owner, 0, n), path: 0, route_points: 0 };
        let mut s = State { n, rng, deck, discard: [0; N_CARDS], market: List::new(), all_seats: std::array::from_fn(|_| seat.clone()),
                            owner, ticket_deck, phase: Phase::Setup, turn: 0, final_turns: None, passes: 0 };
        for i in 0..START_CARDS * n {
            let c = s.deck.pop().expect("a card");
            s.all_seats[i % n].hand[c as usize] += 1;
        }
        s.refill();
        for p in 0..n {
            s.offer(p);
        }
        s
    }

    /// Those who play.
    pub fn seats(&self) -> &[Seat] {
        &self.all_seats[..self.n]
    }

    fn offer(&mut self, p: usize) {
        for _ in 0..OFFER {
            if let Some(c) = self.ticket_deck.pop() {
                self.all_seats[p].offer.push(c);
            }
        }
    }

    pub fn is_over(&self) -> bool {
        self.phase == Phase::Over
    }

    pub fn acts(&self, p: usize) -> bool {
        match self.phase {
            Phase::Over => false,
            Phase::Setup => true,
            _ => p == self.turn,
        }
    }

    fn cards_to_draw(&self) -> bool {
        !self.deck.is_empty() || self.discard.iter().any(|&n| n > 0)
    }

    /// Whether seat `p` can do each action; `m` is all false before.
    pub fn legal(&self, p: usize, m: &mut [bool]) {
        if !self.acts(p) {
            return;
        }
        let me = &self.all_seats[p];
        if matches!(self.phase, Phase::Setup | Phase::Choose) {
            let least = if self.phase == Phase::Setup { 2 } else { 1 };
            for k in 1..1u32 << me.offer.len() {
                m[KEEP + k as usize - 1] = k.count_ones() >= least;
            }
            return;
        }
        m[DRAW_DECK] = self.cards_to_draw();
        for &c in self.market.iter() {
            m[DRAW_OPEN + c as usize] = c as usize != LOCO || self.phase == Phase::Turn;
        }
        if self.phase == Phase::Turn {
            m[DRAW_TICKETS] = !self.ticket_deck.is_empty();
            let mut open = [false; N_ROUTES];
            for (t, r) in map().routes.iter().enumerate() {
                open[t] = r.len <= me.trains && is_open(&self.owner, t, p, self.n);
            }
            for (x, b) in m[BUILD..].iter_mut().zip(&map().builds) {
                *x = open[b.route] && me.hand[LOCO] >= b.locos && (b.real == 0 || me.hand[b.color] >= b.real);
            }
            if !m.contains(&true) {
                m[PASS] = true;
            }
        }
    }

    /// Everyone's choice at the start: legal actions, one for each seat.
    pub fn setup(&mut self, acts: &[usize]) {
        for (p, &a) in acts.iter().enumerate() {
            self.keep(p, a);
        }
        self.phase = Phase::Turn;
    }

    /// The turn's seat plays a legal action.
    pub fn play(&mut self, a: usize) {
        let p = self.turn;
        if a != PASS {
            self.passes = 0;
        }
        if self.phase == Phase::Choose {
            self.keep(p, a);
            self.end_turn();
        } else if a == DRAW_TICKETS {
            self.offer(p);
            self.phase = Phase::Choose;
        } else if a == PASS {
            self.passes += 1;
            self.end_turn();
        } else if a >= BUILD {
            self.build(p, a - BUILD);
            self.end_turn();
        } else {
            self.draw(p, a);
        }
    }

    fn keep(&mut self, p: usize, a: usize) {
        let offer = std::mem::replace(&mut self.all_seats[p].offer, List::new());
        let mut back = 0;
        for (i, &c) in offer.iter().enumerate() {
            if (a - KEEP + 1) >> i & 1 == 1 {
                self.all_seats[p].tickets.push(c);
            } else {
                self.ticket_deck.insert(back, c); // to the bottom
                back += 1;
            }
        }
    }

    fn draw(&mut self, p: usize, a: usize) {
        let first = self.phase == Phase::Turn;
        let c = if a == DRAW_DECK {
            self.pop()
        } else {
            let c = (a - DRAW_OPEN) as u8;
            let i = self.market.iter().position(|&x| x == c).expect("face up");
            self.market.remove(i);
            self.all_seats[p].seen[c as usize] += 1;
            c
        } as usize;
        self.all_seats[p].hand[c] += 1;
        self.refill();
        if first && (a == DRAW_DECK || c != LOCO)
            && (self.cards_to_draw() || self.market.iter().any(|&x| x as usize != LOCO))
        {
            self.phase = Phase::Second;
            return;
        }
        self.end_turn();
    }

    fn build(&mut self, p: usize, i: usize) {
        let b = &map().builds[i];
        let r = &map().routes[b.route];
        let me = &mut self.all_seats[p];
        for (c, k) in [(b.color, b.real), (LOCO, b.locos)] {
            me.hand[c] -= k;
            me.seen[c] = me.seen[c].saturating_sub(k);
            self.discard[c] += k;
        }
        self.owner[b.route] = p as u8;
        me.trains -= r.len;
        me.route_points += ROUTE_POINTS[r.len as usize];
        me.path = longest(&self.owner, p);
        for (q, s) in self.all_seats[..self.n].iter_mut().enumerate() {
            s.dist = distances(&self.owner, q, self.n);
        }
        self.refill();
    }

    fn end_turn(&mut self) {
        let p = self.turn;
        if let Some(n) = &mut self.final_turns {
            *n -= 1;
        } else if self.all_seats[p].trains <= LAST_CALL {
            self.final_turns = Some(self.n as u8);
        }
        if self.final_turns == Some(0) || self.passes as usize >= self.n {
            self.phase = Phase::Over;
            return;
        }
        self.phase = Phase::Turn;
        self.turn = (p + 1) % self.n;
    }

    fn pop(&mut self) -> u8 {
        self.restock();
        self.deck.pop().expect("a card")
    }

    /// An empty deck: the discards are shuffled into a new one.
    fn restock(&mut self) {
        if self.deck.is_empty() && self.discard.iter().any(|&n| n > 0) {
            for (c, n) in std::mem::take(&mut self.discard).into_iter().enumerate() {
                (0..n).for_each(|_| self.deck.push(c as u8));
            }
            self.rng.shuffle(&mut self.deck);
        }
    }

    /// Five cards face up, and a new deck at once if that (or a draw) took the last card.
    fn refill(&mut self) {
        self.fill_market();
        self.restock();
    }

    fn fill_market(&mut self) {
        loop {
            while self.market.len() < MARKET && self.cards_to_draw() {
                let c = self.pop();
                self.market.push(c);
            }
            let locos = |v: &[u8]| v.iter().filter(|&&c| c as usize == LOCO).count();
            if locos(&self.market) < MARKET_LOCOS {
                return;
            }
            let rest = self.deck.len() - locos(&self.deck) + self.market.len() - locos(&self.market)
                + self.discard[..N_COLORS].iter().map(|&n| n as usize).sum::<usize>();
            if rest < MARKET - MARKET_LOCOS + 1 {
                return;
            }
            while let Some(c) = self.market.pop() {
                self.discard[c as usize] += 1;
            }
        }
    }

    /// Deal everything seat `p` can't see again: the cards the others drew from the deck,
    /// the deck, their tickets, and the order of the tickets left. With `hint` above 0 their
    /// tickets fit their routes: the odds of one are exp(hint * the share of its way built).
    pub fn redeal(&mut self, p: usize, seed: u64, hint: f64) {
        let mut rng = Rng(seed);
        let mut unseen = [0; MAX];
        for (q, s) in self.all_seats[..self.n].iter_mut().enumerate() {
            if q != p {
                for c in 0..N_CARDS {
                    let n = s.hand[c] - s.seen[c];
                    unseen[q] += n;
                    (0..n).for_each(|_| self.deck.push(c as u8));
                }
                s.hand = s.seen;
                for list in [&s.tickets[..], &s.offer[..]] {
                    list.iter().for_each(|&c| self.ticket_deck.push(c));
                }
            }
        }
        rng.shuffle(&mut self.deck);
        rng.shuffle(&mut self.ticket_deck);
        let fresh = if hint > 0.0 { distances(&[NOBODY; N_ROUTES], p, self.n) } else { [[0; N_CITIES]; N_CITIES] };
        for (q, s) in self.all_seats[..self.n].iter_mut().enumerate() {
            if q != p {
                for _ in 0..unseen[q] {
                    s.hand[self.deck.pop().expect("a card") as usize] += 1;
                }
                if hint > 0.0 {
                    for x in s.tickets.iter_mut() {
                        // the largest of (progress + noise) picks with odds of exp(hint * progress)
                        let best = (0..self.ticket_deck.len()).map(|i| {
                            let t = &map().tickets[self.ticket_deck[i] as usize];
                            let left = (s.dist[t.a][t.b] as f64 / fresh[t.a][t.b] as f64).min(1.0);
                            let u = ((rng.next() >> 11) as f64 + 0.5) / (1u64 << 53) as f64;
                            (hint * (1.0 - left) - (-u.ln()).ln(), i)
                        }).max_by(|a, b| a.0.total_cmp(&b.0)).expect("a ticket").1;
                        let last = self.ticket_deck.len() - 1;
                        self.ticket_deck.swap(best, last);
                        *x = self.ticket_deck.pop().expect("a ticket");
                    }
                }
                let drawn = if hint > 0.0 { s.tickets.len() } else { 0 };
                for x in s.tickets.iter_mut().chain(s.offer.iter_mut()).skip(drawn) {
                    *x = self.ticket_deck.pop().expect("a ticket");
                }
            }
        }
        self.rng = Shuffler::Fast(rng);
    }

    /// Per seat, as if the game ended now.
    pub fn scores(&self) -> Vec<Score> {
        let best = self.seats().iter().map(|s| s.path).max().unwrap();
        self.seats().iter().map(|s| {
            let mut out = Score { routes: s.route_points as i32, tickets: 0, missed: 0, finished: 0,
                                  path: if s.path > 0 && s.path == best { PATH_BONUS } else { 0 } };
            for &c in s.tickets.iter() {
                let t = &map().tickets[c as usize];
                if s.dist[t.a][t.b] == 0 {
                    out.tickets += t.points as i32;
                    out.finished += 1;
                } else {
                    out.missed -= t.points as i32;
                }
            }
            out
        }).collect()
    }

    /// +1 / 0 / -1 by place (shared places share), plus `coef * clip(own - best other)`.
    pub fn rewards(&self, coef: f64, clip: f64) -> Vec<f32> {
        let scores = self.scores();
        let keys: Vec<_> = scores.iter().map(|s| (s.total(), s.finished, s.path)).collect();
        (0..self.n).map(|p| {
            let (mut place, mut best) = (0i32, i32::MIN);
            for q in (0..self.n).filter(|&q| q != p) {
                place += (keys[p] > keys[q]) as i32 - (keys[p] < keys[q]) as i32;
                best = best.max(keys[q].0);
            }
            let margin = coef * ((keys[p].0 - best) as f64).clamp(-clip, clip);
            place as f32 / (self.n - 1) as f32 + margin as f32
        }).collect()
    }
}
