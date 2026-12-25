//! Observation encoder, card tracking and rewards: a port of
//! `tabletop_rl/games/seven_wonders/env.py` (`SevenWondersEnv.observe`, `_track`,
//! `rewards`) and `tabletop_rl/rl/env.py` (`placement_rewards`, `margin_rewards`).
//!
//! The vector layout is Python's `obs_layout(n_players)` (1227 floats for three
//! players and the current card data); `Layout` derives it from the data the same way. Every float is
//! produced with the same arithmetic as numpy (float64 division then a cast
//! to float32 where Python divides a Python number; float32 arithmetic where
//! Python divides a float32 array), so observations match bit for bit
//! (`tests/test_rust_obs.py`).

use std::sync::OnceLock;

use crate::data::*;
use crate::game::{ActKind, Decision, Game, MAX_PLAYERS, MIN_PLAYERS, TURNS_PER_AGE};

/// Counts (0 to 3) of cards by card index (`cards.json` order; < 128 cards), as two
/// bit planes. No card has more than three copies.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct Cards {
    lo: u128,
    hi: u128,
}

impl Cards {
    pub fn of(v: &[u8]) -> Cards {
        v.iter().fold(Cards::default(), |mut a, &c| {
            a.add(c);
            a
        })
    }
    #[inline]
    pub fn count(&self, c: u8) -> u8 {
        ((self.lo >> c & 1) | (self.hi >> c & 1) << 1) as u8
    }
    pub fn is_empty(&self) -> bool {
        self.lo | self.hi == 0
    }
    /// One more `c` (never beyond 3).
    pub fn add(&mut self, c: u8) {
        let b = 1u128 << c;
        if self.lo & b == 0 {
            self.lo |= b;
        } else if self.hi & b == 0 {
            self.lo &= !b;
            self.hi |= b;
        }
    }
    /// One `c` fewer; false if there was none.
    pub fn take(&mut self, c: u8) -> bool {
        let b = 1u128 << c;
        if self.lo & b != 0 {
            self.lo &= !b;
        } else if self.hi & b != 0 {
            self.hi &= !b;
            self.lo |= b;
        } else {
            return false;
        }
        true
    }
    /// Every card, as often as it is there.
    pub fn each(&self, mut f: impl FnMut(u8)) {
        let mut b = self.lo | self.hi;
        while b != 0 {
            let c = b.trailing_zeros() as u8;
            b &= b - 1;
            for _ in 0..self.count(c) {
                f(c);
            }
        }
    }
    pub fn add_all(&mut self, o: &Cards) {
        o.each(|c| self.add(c));
    }
    pub fn take_all(&mut self, o: &Cards) {
        o.each(|c| {
            self.take(c);
        });
    }
}

/// Offsets of every part of the observation (Python `OBS_LAYOUT` / `SEAT_LAYOUT`).
#[derive(Debug, Clone)]
pub struct Layout {
    pub nn: usize,
    pub nw: usize,
    pub n_pay: usize,
    pub parts: Vec<(String, usize, usize)>,
    pub dim: usize,
    pub seat_dim: usize,
    // global
    pub age: usize,
    pub turn: usize,
    pub decision: usize,
    pub progress: usize,
    pub discard_count: usize,
    pub seats: [usize; 3],
    // seat-local
    pub s_coins: usize,
    pub s_shields: usize,
    pub s_science: usize,
    pub s_wild: usize,
    pub s_built: usize,
    pub s_colors: usize,
    pub s_wonder: usize,
    pub s_side: usize,
    pub s_stages: usize,
    pub s_stages_left: usize,
    pub s_prod_fixed: usize,
    pub s_prod_flex: usize,
    pub s_trade_fixed: usize,
    pub s_trade_flex: usize,
    pub s_prices: usize,
    pub s_military: usize,
    pub s_powers: usize,
    pub s_score: usize,
    // private
    pub hand: usize,
    pub track_left: usize,
    pub track_right: usize,
    pub gone: usize,
    pub own_discards: usize,
    pub discard_options: usize,
    pub held_kind: usize,
    pub held_card: usize,
    pub pay_options: usize,
    // with four or more players: the seats that aren't neighbours, from the left on
    pub far: Vec<usize>,
    pub far_built: usize,
    pub track_far: usize,
}

/// Python `POWERS` (sorted wonder-only effect names) as power bits.
pub const POWER_ORDER: [u8; 5] = [P_DISCARD_BUILD, P_FREE_FIRST, P_FREE_COLOR, P_FREE_LAST, P_SEVENTH];
const N_CATEGORIES: usize = 7;

static LAYOUTS: OnceLock<Vec<Layout>> = OnceLock::new();

/// The layout for `n` players: the three-player one, then what is only there with more.
pub fn layout(n: usize) -> &'static Layout {
    &LAYOUTS.get_or_init(|| (MIN_PLAYERS..=MAX_PLAYERS).map(build_layout).collect())[n - MIN_PLAYERS]
}

fn build_layout(n_players: usize) -> Layout {
    let d = data();
    let nn = d.names.len();
    let nw = d.wonders.len();
    let pk = 2 * d.max_cost_units as usize + 1;
    let n_pay = pk * pk;
    let global = [("age", 3), ("turn", TURNS_PER_AGE as usize), ("decision", 4), ("progress", 1),
                  ("discard_count", 1)];
    let seat = [("coins", 1), ("shields", 1), ("science", 3), ("science_wild", 1), ("built", nn),
                ("colors", COLORS.len()), ("wonder", nw), ("side", 2), ("stages", 1), ("stages_left", 1),
                ("prod_fixed", N_RES), ("prod_flex", N_RES), ("trade_fixed", N_RES), ("trade_flex", N_RES),
                ("prices", 4), ("military", 2), ("powers", POWER_ORDER.len()), ("score", N_CATEGORIES + 1)];
    let private = [("hand", nn), ("track_left", nn), ("track_right", nn), ("gone", nn),
                   ("own_discards", nn), ("discard_options", nn), ("held_kind", 4), ("held_card", nn),
                   ("pay_options", n_pay)];
    let mut parts = Vec::new();
    let mut off = 0;
    for (k, n) in global {
        parts.push((k.to_string(), off, off + n));
        off += n;
    }
    let mut local = Vec::new();
    let mut o = 0;
    for (k, n) in seat {
        local.push((k, o));
        o += n;
    }
    let seat_dim = o;
    let mut seats = [0; 3];
    for (i, rel) in ["self", "left", "right"].iter().enumerate() {
        seats[i] = off;
        parts.push((rel.to_string(), off, off + seat_dim));
        let mut it = seat.iter().zip(local.iter());
        while let Some(((k, n), (_, lo))) = it.next() {
            parts.push((format!("{rel}.{k}"), off + lo, off + lo + n));
        }
        off += seat_dim;
    }
    for (k, n) in private {
        parts.push((k.to_string(), off, off + n));
        off += n;
    }
    // a far seat's features are a neighbour's without `built`, which is summed over them
    let mut far = Vec::new();
    for i in 2..n_players - 1 {
        far.push(off);
        parts.push((format!("far{i}"), off, off + seat_dim - nn));
        off += seat_dim - nn;
    }
    let (far_built, track_far) = (off, off + nn);
    if n_players > MIN_PLAYERS {
        parts.push(("far_built".into(), far_built, far_built + nn));
        parts.push(("track_far".into(), track_far, track_far + nn));
        off += 2 * nn;
    }
    let g = |k: &str| parts.iter().find(|x| x.0 == k).unwrap().1;
    let s = |k: &str| local.iter().find(|x| x.0 == k).unwrap().1;
    Layout {
        nn, nw, n_pay, dim: off, seat_dim, seats, far, far_built, track_far,
        age: g("age"), turn: g("turn"), decision: g("decision"), progress: g("progress"),
        discard_count: g("discard_count"),
        s_coins: s("coins"), s_shields: s("shields"), s_science: s("science"), s_wild: s("science_wild"),
        s_built: s("built"), s_colors: s("colors"), s_wonder: s("wonder"), s_side: s("side"),
        s_stages: s("stages"), s_stages_left: s("stages_left"), s_prod_fixed: s("prod_fixed"),
        s_prod_flex: s("prod_flex"), s_trade_fixed: s("trade_fixed"), s_trade_flex: s("trade_flex"),
        s_prices: s("prices"), s_military: s("military"), s_powers: s("powers"), s_score: s("score"),
        hand: g("hand"), track_left: g("track_left"), track_right: g("track_right"), gone: g("gone"),
        own_discards: g("own_discards"), discard_options: g("discard_options"), held_kind: g("held_kind"),
        held_card: g("held_card"), pay_options: g("pay_options"),
        parts,
    }
}

pub fn obs_dim(n: usize) -> usize {
    layout(n).dim
}

// --------------------------------------------------------------- tracking
/// What one step showed, captured before the step (Python's `prev` state).
pub struct Prev {
    pending: Decision,
    held_kind: Option<Decision>,
    age: u8,
    turn: u8,
    hands: Vec<Cards>,
}

impl Prev {
    pub fn of(g: &Game) -> Prev {
        Prev {
            pending: g.pending,
            held_kind: g.held_kind,
            age: g.age,
            turn: g.turn,
            hands: g.hands.iter().map(|h| Cards::of(h)).collect(),
        }
    }
}

/// Each player's card memory (Python `_know`, `_gone`, `_own_disc`).
#[derive(Clone, Debug)]
pub struct Tracker {
    n: usize,
    /// know[p * n + q]: cards p believes are in the hand seat q holds now.
    know: Vec<Cards>,
    gone: Vec<Cards>,
    own: Vec<Cards>,
}

impl Tracker {
    pub fn new(n: usize) -> Tracker {
        Tracker { n, know: vec![Cards::default(); n * n], gone: vec![Cards::default(); n], own: vec![Cards::default(); n] }
    }

    /// Redeal, uniformly among the deals `p` can't tell apart, everything
    /// hidden from `p`: the other hands, the face-down cards of the other seats
    /// (of any Age), the guilds left out and the decks to come. Used by search
    /// (`VecEnv.fork`). The other seats' memories follow: a card that took
    /// another's place takes its place in them too.
    pub fn redeal(&mut self, g: &mut Game, p: usize, rng: &mut crate::rng::Rng) {
        let (n, d) = (self.n, data());
        let guild = |c: u8| d.cards[c as usize].color == crate::data::PURPLE;
        // later decks: which guilds are in, then the order
        for a in g.age as usize..3 {
            if a == 2 {
                let mut gs: Vec<u8> = g.decks[2].iter().copied().filter(|&c| guild(c)).collect();
                let k = gs.len();
                gs.extend_from_slice(&g.removed);
                rng.shuffle(&mut gs);
                let mut it = gs.iter();
                for c in g.decks[2].iter_mut().filter(|c| guild(**c)) {
                    *c = *it.next().unwrap();
                }
                g.removed = gs[k..].to_vec();
            }
            rng.shuffle(&mut g.decks[a]);
        }
        // swap cards between places p can't see, keeping what p knows. Which Age a
        // face-down card is from is public: everyone saw when it was put there.
        // (A player building from the discard pile is looking at all of it.)
        let looking = g.pending == Decision::DiscardBuild && g.players.contains(&(p as u8));
        let mut fixed = if looking { Cards::of(&g.discard) } else { self.own[p] };
        // each place belongs to a group: a hand p has seen (its seat), those p hasn't and
        // the guilds left out (`dark`), or a face-down pile (`down`)
        let (dark, down) = (n, n + 1);
        let mut cards: Vec<u8> = Vec::new();
        let mut group: Vec<usize> = Vec::new();
        let mut hand_at = vec![0..0; n];
        for q in (0..n).filter(|&q| q != p) {
            hand_at[q] = cards.len()..cards.len() + g.hands[q].len();
            cards.extend_from_slice(&g.hands[q]);
            group.resize(cards.len(), if self.know[p * n + q].is_empty() { dark } else { q });
        }
        let under_at = cards.len();
        for q in (0..n).filter(|&q| q != p) {
            cards.extend_from_slice(&g.wonder_cards[q]);
        }
        let pile_at = cards.len();
        let pile: Vec<usize> = (0..g.discard.len()).filter(|&i| !fixed.take(g.discard[i])).collect();
        cards.extend(pile.iter().map(|&i| g.discard[i]));
        group.resize(cards.len(), down);
        let out_at = cards.len();
        if g.age == 3 {
            cards.extend_from_slice(&g.removed);
            group.resize(cards.len(), dark);
        }
        // how many of each card a group may hold: a seen hand, no more than p saw there;
        // the unseen places, the copies p hasn't seen
        let nc = d.cards.len();
        let mut have = vec![0i8; (n + 2) * nc];
        let mut most = vec![0i8; (n + 2) * nc];
        most[down * nc..].fill(i8::MAX);
        for (&c, &k) in cards.iter().zip(&group) {
            have[k * nc + c as usize] += 1;
            most[dark * nc + c as usize] += 1;
        }
        self.gone[p].each(|c| most[dark * nc + c as usize] -= 1);
        for q in (0..n).filter(|&q| q != p) {
            self.know[p * n + q].each(|c| {
                most[q * nc + c as usize] += 1;
                most[dark * nc + c as usize] -= 1;
            });
        }
        let before = cards.clone();
        let m = cards.len();
        if m > 1 {
            for _ in 0..m * 75 {
                let (i, j) = (rng.below(m), rng.below(m));
                let (a, b) = (cards[i], cards[j]);
                if a == b || d.cards[a as usize].age != d.cards[b as usize].age
                    || (i >= out_at && !guild(b)) || (j >= out_at && !guild(a)) {
                    continue;
                }
                let (u, w, a, b) = (group[i] * nc, group[j] * nc, a as usize, b as usize);
                if u != w {
                    if have[u + b] >= most[u + b] || have[w + a] >= most[w + a] {
                        continue;
                    }
                    have[u + a] -= 1;
                    have[u + b] += 1;
                    have[w + b] -= 1;
                    have[w + a] += 1;
                }
                cards.swap(i, j);
            }
        }
        // what a memory says of the places `at` (likeliest first), in the new deal
        let moved = |x: Cards, at: &mut dyn Iterator<Item = usize>, not: Option<&Cards>| {
            let (mut left, mut out) = (x, x);
            if let Some(o) = not {
                left.take_all(o);
            }
            let known: Vec<usize> = at.filter(|&i| left.take(before[i])).collect();
            for &i in &known {      // all of them first: `out` never counts past 3
                out.take(before[i]);
            }
            for &i in &known {
                out.add(cards[i]);
            }
            out
        };
        let mine = Cards::of(&g.hands[p]);
        for q in (0..n).filter(|&q| q != p) {
            self.own[q] = moved(self.own[q], &mut (pile_at..out_at), None);
            self.gone[q] = moved(self.gone[q], &mut (under_at..out_at), None);
            for r in 0..n {
                self.know[q * n + r] = moved(self.know[q * n + r],
                                             &mut hand_at[r].clone().chain(under_at..out_at),
                                             (r == p).then_some(&mine));
            }
        }
        let mut it = cards.iter().copied();
        for q in (0..n).filter(|&q| q != p) {
            g.hands[q].iter_mut().for_each(|c| *c = it.next().unwrap());
        }
        for q in (0..n).filter(|&q| q != p) {
            g.wonder_cards[q].iter_mut().for_each(|c| *c = it.next().unwrap());
        }
        for i in pile {
            g.discard[i] = it.next().unwrap();
        }
        if g.age == 3 {
            g.removed.iter_mut().for_each(|c| *c = it.next().unwrap());
        }
    }

    pub fn reset(&mut self) {
        self.know.fill(Cards::default());
        self.gone.fill(Cards::default());
        self.own.fill(Cards::default());
    }

    pub fn know(&self, p: usize, q: usize) -> Cards {
        self.know[p * self.n + q]
    }
    pub fn gone(&self, p: usize) -> Cards {
        self.gone[p]
    }
    pub fn own_discards(&self, p: usize) -> Cards {
        self.own[p]
    }

    /// Python `SevenWondersEnv._track(prev, new)`.
    pub fn update(&mut self, prev: &Prev, g: &Game) {
        if g.last.is_empty() {
            return; // a pay decision was opened: nothing revealed yet
        }
        let n = self.n;
        let resolved = if prev.pending == Decision::Pay { prev.held_kind.unwrap() } else { prev.pending };
        for e in &g.last {
            let (q, c) = (e.player as usize, e.card);
            if e.from_discard {
                for p in 0..n {
                    // (its own first: those are surely in the pile)
                    if !self.own[p].take(c) {
                        self.gone[p].take(c);
                    }
                }
                continue;
            }
            match e.kind {
                ActKind::Discard => self.own[q].add(c),
                ActKind::Build | ActKind::BuildFree => {
                    for p in 0..n {
                        if p != q {
                            self.know[p * n + q].take(c);
                        }
                    }
                }
                ActKind::Wonder => {}
            }
            if resolved == Decision::Pick && prev.turn == TURNS_PER_AGE && !g.has_power(q, P_SEVENTH) {
                let mut left = prev.hands[q];
                left.take(c);
                self.own[q].add_all(&left);
            }
        }
        if g.is_terminal() || g.age != prev.age {
            for p in 0..n {
                for q in 0..n {
                    if q != p {
                        let k = std::mem::take(&mut self.know[p * n + q]);
                        self.gone[p].add_all(&k);
                    }
                }
            }
        } else if g.turn != prev.turn {
            let d = if prev.age == 2 { n - 1 } else { 1 }; // hands pass to seat p + d
            for p in 0..n {
                let mut row = vec![Cards::default(); n];
                for q in 0..n {
                    if q == p {
                        continue;
                    }
                    let dq = (q + d) % n;
                    let mut k = self.know[p * n + q];
                    if dq == p {
                        k.take_all(&Cards::of(&g.hands[p]));
                        self.gone[p].add_all(&k);
                    } else {
                        row[dq] = k;
                    }
                }
                let to = (p + d) % n;
                row[to] = Cards::of(&g.hands[to]);
                self.know[p * n..(p + 1) * n].copy_from_slice(&row);
            }
        }
    }
}

// ------------------------------------------------------------ observation
#[inline]
fn f64c(x: f64) -> f32 {
    x as f32
}

fn add_cards(out: &mut [f32], off: usize, cards: Cards) {
    let d = data();
    cards.each(|c| out[off + d.cards[c as usize].name_idx as usize] += 1.0);
}

/// Python `_seat_block(state, q)` written at `out[0..seat_dim]` (pre-zeroed).
fn seat_block(g: &Game, q: usize, out: &mut [f32]) {
    let l = layout(g.n);
    let d = data();
    let info = &g.info[q];
    out[l.s_coins] = f64c(g.coins[q] as f64 / 20.0);
    out[l.s_shields] = f64c(info.shields as f64 / 10.0);
    for i in 0..3 {
        out[l.s_science + i] = info.science[i] as f32 / 5.0f32;
    }
    out[l.s_wild] = f64c(info.wild as f64 / 3.0);
    for &c in &g.cities[q] {
        out[l.s_built + d.cards[c as usize].name_idx as usize] = 1.0;
    }
    for i in 0..COLORS.len() {
        out[l.s_colors + i] = info.colors[i] as f32 / 5.0f32;
    }
    out[l.s_wonder + g.wonders[q] as usize] = 1.0;
    out[l.s_side + g.sides[q] as usize] = 1.0;
    let n_stages = g.side(q).stages.len() as f64;
    out[l.s_stages] = f64c(info.stages as f64 / 4.0);
    out[l.s_stages_left] = f64c((n_stages - info.stages as f64) / 4.0);
    let third = f64c(1.0 / 3.0);
    for r in 0..N_RES {
        out[l.s_prod_fixed + r] = info.own_fixed[r] as f32 / 4.0f32;
        out[l.s_trade_fixed + r] = info.trade_fixed[r] as f32 / 4.0f32;
    }
    for &m in info.own_flex.as_slice() {
        for r in 0..N_RES {
            if m & (1 << r) != 0 {
                out[l.s_prod_flex + r] += third;
            }
        }
    }
    for &m in info.trade_flex.as_slice() {
        for r in 0..N_RES {
            if m & (1 << r) != 0 {
                out[l.s_trade_flex + r] += third;
            }
        }
    }
    out[l.s_prices] = info.price_left[0] as f32 - 1.0;
    out[l.s_prices + 1] = info.price_left[1] as f32 - 1.0;
    out[l.s_prices + 2] = info.price_right[0] as f32 - 1.0;
    out[l.s_prices + 3] = info.price_right[1] as f32 - 1.0;
    let mil: i32 = g.military[q].iter().sum();
    let defeats = g.military[q].iter().filter(|&&t| t < 0).count();
    out[l.s_military] = f64c(mil as f64 / 18.0);
    out[l.s_military + 1] = f64c(defeats as f64 / 6.0);
    for (i, &pw) in POWER_ORDER.iter().enumerate() {
        if info.powers & pw != 0 {
            out[l.s_powers + i] = 1.0;
        }
    }
    let sc = g.player_score(q);
    for i in 0..N_CATEGORIES {
        out[l.s_score + i] = f64c(sc.0[i] as f64 / 20.0);
    }
    out[l.s_score + N_CATEGORIES] = f64c(sc.total() as f64 / 80.0);
}

/// Python `SevenWondersEnv.observe(p)` into `out` (length `obs_dim(n)`).
/// `mask` is scratch space for the legal mask (ACTION_SIZE bytes).
pub fn observe(g: &Game, trk: &Tracker, p: usize, out: &mut [f32], mask: &mut Vec<u8>) {
    let l = layout(g.n);
    out.iter_mut().for_each(|x| *x = 0.0);
    let (age, turn) = (g.age as usize, g.turn as usize);
    out[l.age + age - 1] = 1.0;
    out[l.turn + turn - 1] = 1.0;
    let di = match g.pending {
        Decision::Pick => Some(0),
        Decision::Pay => Some(1),
        Decision::DiscardBuild => Some(2),
        Decision::Seventh => Some(3),
        Decision::Done => None,
    };
    if let Some(i) = di {
        out[l.decision + i] = 1.0;
    }
    let tpa = TURNS_PER_AGE as usize;
    out[l.progress] = f64c(((age - 1) * tpa + turn) as f64 / (3 * tpa) as f64);
    out[l.discard_count] = f64c(g.discard.len() as f64 / 30.0);
    let seats = [p, g.left(p), g.right(p)];
    for (i, &q) in seats.iter().enumerate() {
        let st = l.seats[i];
        seat_block(g, q, &mut out[st..st + l.seat_dim]);
    }
    let d = data();
    for &c in &g.hands[p] {
        out[l.hand + d.cards[c as usize].name_idx as usize] += 1.0;
    }
    if g.n > MIN_PLAYERS {
        let mut block = vec![0f32; l.seat_dim];
        for (i, &st) in l.far.iter().enumerate() {
            let q = (p + 2 + i) % g.n;
            block.fill(0.0);
            seat_block(g, q, &mut block);
            let (head, tail) = (l.s_built, l.s_built + l.nn);
            out[st..st + head].copy_from_slice(&block[..head]);
            out[st + head..st + l.seat_dim - l.nn].copy_from_slice(&block[tail..]);
            for (x, b) in out[l.far_built..].iter_mut().zip(&block[head..tail]) {
                *x += b;
            }
            add_cards(out, l.track_far, trk.know(p, q));
        }
    }
    add_cards(out, l.track_left, trk.know(p, g.left(p)));
    add_cards(out, l.track_right, trk.know(p, g.right(p)));
    add_cards(out, l.gone, trk.gone(p));
    add_cards(out, l.own_discards, trk.own_discards(p));
    if g.players.contains(&(p as u8)) {
        match g.pending {
            Decision::DiscardBuild => {
                legal_mask(g, p, mask);
                for i in 0..l.nn {
                    out[l.discard_options + i] = mask[i] as f32;
                }
            }
            Decision::Pay => {
                if let Some(h) = g.held.get(p).copied().flatten() {
                    out[l.held_kind + h.kind as usize] = 1.0;
                    out[l.held_card + d.cards[h.card as usize].name_idx as usize] = 1.0;
                }
                legal_mask(g, p, mask);
                let pb = crate::game::pay_base();
                for i in 0..l.n_pay {
                    out[l.pay_options + i] = mask[pb + i] as f32;
                }
            }
            _ => {}
        }
    }
}

/// The legal mask of seat `p` (1 = legal) into `out` (resized to ACTION_SIZE).
pub fn legal_mask(g: &Game, p: usize, out: &mut Vec<u8>) {
    out.clear();
    out.resize(crate::game::action_size(), 0);
    for i in g.legal_indices(p) {
        out[i as usize] = 1;
    }
}

// ----------------------------------------------------------------- rewards
/// Python `placement_rewards(keys)`: +1 .. -1 by place, ties share the average.
pub fn placement_rewards<K: PartialOrd + Copy>(keys: &[K]) -> Vec<f32> {
    let n = keys.len();
    if n == 1 {
        return vec![0.0];
    }
    let vals: Vec<f64> = (0..n).map(|i| 1.0 - 2.0 * i as f64 / (n - 1) as f64).collect();
    let mut order: Vec<usize> = (0..n).collect();
    // Python: sorted(range(n), key=keys, reverse=True) -- stable, so equal keys keep seat order
    order.sort_by(|&a, &b| keys[b].partial_cmp(&keys[a]).unwrap());
    let mut out = vec![0f32; n];
    let mut i = 0;
    while i < n {
        let mut j = i;
        while j + 1 < n && keys[order[j + 1]] == keys[order[i]] {
            j += 1;
        }
        let avg = crate::bots::py_sum(&vals[i..=j]) / (j - i + 1) as f64;
        for k in i..=j {
            out[order[k]] = avg as f32;
        }
        i = j + 1;
    }
    out
}

/// Python `margin_rewards(scores, coef, clip)`.
pub fn margin_rewards(scores: &[f64], coef: f64, clip: f64) -> Vec<f32> {
    let n = scores.len();
    (0..n)
        .map(|p| {
            let best = (0..n).filter(|&q| q != p).map(|q| scores[q]).fold(f64::NEG_INFINITY, f64::max);
            (coef * (scores[p] - best).clamp(-clip, clip)) as f32
        })
        .collect()
}

/// Python `SevenWondersEnv.rewards()`.
pub fn rewards(g: &Game, coef: f64, clip: f64) -> Vec<f32> {
    let sc = g.score();
    let keys: Vec<(i32, i32)> = (0..g.n).map(|p| (sc[p].total(), g.coins[p])).collect();
    let totals: Vec<f64> = sc.iter().map(|b| b.total() as f64).collect();
    let pl = placement_rewards(&keys);
    let mg = margin_rewards(&totals, coef, clip);
    pl.iter().zip(mg.iter()).map(|(a, b)| a + b).collect()
}
