//! What a seat sees, number for number as `SplendorEnv.observe`, whose `OBS_LAYOUT`
//! names the parts. They are written here in that order.

use crate::data::{card, noble, GOLD, NC};
use crate::state::{Phase, Seat, State, GOAL, HAND, N_BOARD, N_LEVELS, MAX_SEATS, PAIR_NEEDS, TOKEN_LIMIT};

/// here, level, color, points | still to pay after own cards, and after own gems | gold needed, can buy
const CARD: usize = 1 + N_LEVELS + NC + 1 + NC + NC + 2;
const SEAT: usize = NC + 1 + 1 + NC + 4;

/// How long an observation is with `n` players.
pub const fn obs_dim(n: usize) -> usize {
    4 + (NC + 1) + NC + NC + 1 + N_LEVELS + 1 + 1 + n + (NC + 1)
        + (n + 1) * (1 + NC + n) + n * SEAT + N_BOARD * (CARD + n - 1) + HAND * CARD + (n - 1) * HAND * (CARD + 1)
}

const DECKS: [f32; N_LEVELS] = [36.0, 26.0, 16.0]; // after the board is dealt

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
    fn all(&mut self, xs: &[u8], scale: f32) {
        xs.iter().for_each(|&x| self.put(f32::from(x) / scale));
    }
    fn one_hot(&mut self, i: usize, n: usize) {
        (0..n).for_each(|k| self.flag(k == i));
    }
    /// The row starts as zeros.
    fn skip(&mut self, n: usize) {
        self.at += n;
    }

    /// A card, for a seat with these gems and cards.
    fn card(&mut self, c: Option<u8>, me: &Seat) {
        let Some(c) = c else { return self.skip(CARD) };
        let k = card(c);
        self.put(1.0);
        self.one_hot(k.level, N_LEVELS);
        self.one_hot(k.color, NC);
        self.put(f32::from(k.points) / 5.0);
        let owed: [u8; NC] = std::array::from_fn(|i| k.cost[i].saturating_sub(me.bonus[i]));
        let short: [u8; NC] = std::array::from_fn(|i| owed[i].saturating_sub(me.tokens[i]));
        self.all(&owed, 5.0);
        self.all(&short, 5.0);
        let need: u8 = short.iter().sum();
        self.put(f32::from(need) / 8.0);
        self.flag(need <= me.tokens[GOLD]);
    }

    /// Tokens a seat is short of a card.
    fn need(&mut self, c: Option<u8>, q: &Seat) {
        let short = |c: u8| (0..NC).map(|i| card(c).cost[i].saturating_sub(q.bonus[i] + q.tokens[i])).sum::<u8>();
        self.put(c.map_or(0.0, |c| f32::from(short(c).saturating_sub(q.tokens[GOLD])) / 8.0));
    }
}

pub fn observe(s: &State, p: usize, row: &mut [f32]) {
    row.fill(0.0);
    let mut o = Out { row, at: 0 };
    let n = s.n();
    // the observer first, then in turn order
    let around: [&Seat; MAX_SEATS] = std::array::from_fn(|i| &s.seats()[(p + i) % n]);
    let seats = &around[..n];
    let me = seats[0];

    [Phase::Turn, Phase::Return, Phase::Noble, Phase::Pay].iter().for_each(|&f| o.flag(s.phase == f));
    o.all(&s.bank, 5.0);
    s.bank[..NC].iter().for_each(|&n| o.flag(n > 0));
    s.bank[..NC].iter().for_each(|&n| o.flag(n >= PAIR_NEEDS));
    o.flag(s.bank[GOLD] > 0);
    (0..N_LEVELS).for_each(|i| o.put(f32::from(s.deck_len(i)) / DECKS[i]));
    o.put(f32::from(s.rounds.min(40)) / 30.0);
    o.flag(s.last_round);
    o.one_hot(p, n);
    o.all(&s.paying.map_or([0; NC + 1], |x| x.1), 5.0);

    for &k in s.nobles() {
        let Some(k) = k else {
            o.skip(1 + NC + n);
            continue;
        };
        let need = |q: &Seat| -> [u8; NC] { std::array::from_fn(|c| noble(k)[c].saturating_sub(q.bonus[c])) };
        o.put(1.0);
        o.all(&need(me), 4.0);
        seats.iter().for_each(|q| o.put(f32::from(need(q).iter().sum::<u8>()) / 9.0));
    }
    for q in seats {
        o.all(&q.tokens, 5.0);
        o.put(f32::from(q.total()) / f32::from(TOKEN_LIMIT));
        o.all(&q.bonus, 5.0);
        o.put(f32::from(q.points) / f32::from(GOAL));
        o.flag(q.points + 5 >= GOAL);
        o.put(f32::from(q.bought) / 15.0);
        o.put(q.hand().len() as f32 / HAND as f32);
    }
    for c in s.board {
        o.card(c, me);
        seats[1..].iter().for_each(|q| o.need(c, q));
    }
    (0..HAND).for_each(|i| o.card(me.hand().get(i).map(|r| r.card), me));
    for q in &seats[1..] {
        for i in 0..HAND {
            // of a card drawn from a deck, only its level
            let r = q.hand().get(i);
            let seen = r.filter(|r| r.seen).map(|r| r.card);
            let start = o.at;
            o.card(seen, me);
            o.need(seen, q);
            if let Some(r) = r {
                o.row[start + 1 + card(r.card).level] = 1.0;
            }
        }
    }
    debug_assert_eq!(o.at, obs_dim(n));
}
