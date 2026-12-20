//! The rules engine: a port of `tabletop_rl/games/seven_wonders/engine/{state,game,powers,scoring}.py`.
//!
//! The Python engine is the reference implementation; every judgement call
//! (order of resolution, Olympia / Babylon / Halikarnassos timing, payment
//! semantics, the action encoding) follows its docstrings and is checked by
//! differential tests (`tests/test_rust_engine.py`). Unlike Python's pure
//! `step`, `Game::step` mutates in place, but only after the whole joint
//! action has been validated (an illegal action leaves the game unchanged).
//!
//! Seat convention: the left neighbour of `p` is `(p + 1) % n`, the right one
//! `(p - 1) % n`. Cards are referred to by their index in `cards.json`.

use crate::data::*;
use crate::payment::{splits, Market};
use crate::rng::Rng;

pub const START_COINS: i32 = 3;
pub const HAND_SIZE: usize = 7;
pub const TURNS_PER_AGE: u8 = 6;
pub const DISCARD_COINS: i32 = 3;
pub const MIN_PLAYERS: usize = 3;
pub const MAX_PLAYERS: usize = 7;

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum Decision {
    Pick,
    DiscardBuild,
    Seventh,
    Pay,
    Done,
}

impl Decision {
    pub fn name(self) -> &'static str {
        match self {
            Decision::Pick => "pick",
            Decision::DiscardBuild => "discard_build",
            Decision::Seventh => "seventh",
            Decision::Pay => "pay",
            Decision::Done => "done",
        }
    }
    pub fn parse(s: &str) -> Option<Decision> {
        Some(match s {
            "pick" => Decision::Pick,
            "discard_build" => Decision::DiscardBuild,
            "seventh" => Decision::Seventh,
            "pay" => Decision::Pay,
            "done" => Decision::Done,
            _ => return None,
        })
    }
}

/// Card action kinds, in Python `KINDS` order (the action encoding uses it).
#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum ActKind {
    Build = 0,
    BuildFree = 1,
    Wonder = 2,
    Discard = 3,
}

pub const KIND_NAMES: [&str; 4] = ["build", "build_free", "wonder", "discard"];
const KINDS: [ActKind; 4] = [ActKind::Build, ActKind::BuildFree, ActKind::Wonder, ActKind::Discard];

impl ActKind {
    pub fn name(self) -> &'static str {
        KIND_NAMES[self as usize]
    }
    pub fn parse(s: &str) -> Option<ActKind> {
        KIND_NAMES.iter().position(|k| *k == s).map(|i| KINDS[i])
    }
}

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub struct Pay {
    pub left: u8,
    pub right: u8,
    pub bank: i32,
}

impl Pay {
    #[inline]
    pub fn total(&self) -> i32 {
        self.left as i32 + self.right as i32 + self.bank
    }
}

pub const FREE: Pay = Pay { left: 0, right: 0, bank: 0 };

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub struct CardAct {
    pub kind: ActKind,
    pub card: u8,
}

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum Act {
    Card(CardAct),
    Pay(u8, u8),
}

#[derive(Clone, Debug, PartialEq)]
pub struct LastEntry {
    pub player: u8,
    pub kind: ActKind,
    pub card: u8,
    pub pay: [i32; 3],
    pub gain: i32,
    pub stage: Option<u8>,
    pub from_discard: bool,
}

/// Fixed-capacity list of "one of" producers (resource bitmasks).
#[derive(Clone, Copy, Debug)]
pub struct Flex {
    n: u8,
    m: [u8; 24],
}

impl Default for Flex {
    fn default() -> Self {
        Flex { n: 0, m: [0; 24] }
    }
}

impl Flex {
    #[inline]
    fn push(&mut self, x: u8) {
        self.m[self.n as usize] = x;
        self.n += 1;
    }
    #[inline]
    pub fn as_slice(&self) -> &[u8] {
        &self.m[..self.n as usize]
    }
}

/// Derived per-seat information (Python `PlayerInfo`), recomputed whenever the
/// seat's city or wonder changes.
#[derive(Clone, Copy, Debug, Default)]
pub struct Info {
    pub names: u128,
    pub colors: [u8; 7],
    pub chains: u32,
    pub stages: u8,
    pub shields: i32,
    pub science: [i32; 3],
    pub wild: i32,
    pub own_fixed: [u8; N_RES],
    pub own_flex: Flex,
    pub trade_fixed: [u8; N_RES],
    pub trade_flex: Flex,
    pub price_left: [u8; 2],
    pub price_right: [u8; 2],
    pub powers: u8,
}

pub const CATEGORIES: [&str; 7] = ["military", "treasury", "wonder", "civilian", "science", "commercial", "guilds"];

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct Breakdown(pub [i32; 7]);

impl Breakdown {
    pub fn total(&self) -> i32 {
        self.0.iter().sum()
    }
}

/// Action-encoding constants (Python `N_NAMES`, `PAY_BASE`, `PAY_K`, `ACTION_SIZE`).
pub fn n_names() -> usize {
    data().names.len()
}
pub fn pay_base() -> usize {
    4 * n_names()
}
pub fn pay_k() -> usize {
    2 * data().max_cost_units as usize + 1
}
pub fn action_size() -> usize {
    pay_base() + pay_k() * pay_k()
}

#[derive(Clone, Debug)]
pub struct Game {
    pub n: usize,
    pub seed: Option<i64>,
    pub wonders: Vec<u8>,
    pub sides: Vec<u8>,
    pub age: u8,
    pub turn: u8,
    pub coins: Vec<i32>,
    pub hands: Vec<Vec<u8>>,
    pub cities: Vec<Vec<u8>>,
    pub wonder_cards: Vec<Vec<u8>>,
    pub military: Vec<Vec<i32>>,
    pub discard: Vec<u8>,
    pub decks: [Vec<u8>; 3],
    pub removed: Vec<u8>,
    pub pending: Decision,
    pub players: Vec<u8>,
    pub hal_queue: Vec<u8>,
    pub seventh_queue: Vec<u8>,
    /// Picks waiting for a `pay` decision (empty when there is none).
    pub held: Vec<Option<CardAct>>,
    pub held_kind: Option<Decision>,
    pub decisions: i64,
    pub last: Vec<LastEntry>,
    pub info: Vec<Info>,
    /// The full Age decks as dealt (seat p gets cards 7p..7p+7), for Rust-dealt games.
    pub initial_decks: Option<[Vec<u8>; 3]>,
}

impl Game {
    // ------------------------------------------------------------- setup
    /// A new game dealt with the Rust RNG. `wonders` / `sides` are wonder
    /// indices / 0=day 1=night; `None` draws them at random.
    pub fn new(seed: u64, n: usize, wonders: Option<Vec<u8>>, sides: Option<Vec<u8>>) -> Result<Game, String> {
        if !(MIN_PLAYERS..=MAX_PLAYERS).contains(&n) {
            return Err(format!("n_players must be in {MIN_PLAYERS}..{MAX_PLAYERS}"));
        }
        let d = data();
        let mut rng = Rng::new(seed);
        let wonders = match wonders {
            Some(w) => {
                let mut s = w.clone();
                s.sort_unstable();
                s.dedup();
                if w.len() != n || s.len() != n || w.iter().any(|&x| x as usize >= d.wonders.len()) {
                    return Err(format!("wonders must be {n} distinct wonder ids"));
                }
                w
            }
            None => {
                if n > d.wonders.len() {
                    return Err("not enough wonders".into());
                }
                let mut all: Vec<u8> = (0..d.wonders.len() as u8).collect();
                rng.shuffle(&mut all);
                all.truncate(n);
                all
            }
        };
        let sides = match sides {
            Some(s) => {
                if s.len() != n || s.iter().any(|&x| x > 1) {
                    return Err("sides must be 'day'/'night' per player".into());
                }
                s
            }
            None => (0..n).map(|_| rng.below(2) as u8).collect(),
        };
        let mut decks: [Vec<u8>; 3] = [Vec::new(), Vec::new(), Vec::new()];
        for age in 1..=3u8 {
            let mut deck = Vec::with_capacity(7 * n);
            let mut guilds = Vec::new();
            for (i, c) in d.cards.iter().enumerate() {
                if c.age != age {
                    continue;
                }
                if c.color == PURPLE {
                    guilds.push(i as u8);
                } else {
                    for _ in 0..c.copies(n) {
                        deck.push(i as u8);
                    }
                }
            }
            if age == 3 {
                if guilds.len() < n + 2 {
                    return Err("not enough guilds".into());
                }
                rng.shuffle(&mut guilds);
                deck.extend_from_slice(&guilds[..n + 2]);
            }
            if deck.len() != 7 * n {
                return Err(format!("Age {age} deck for {n} players has {} cards, expected {}", deck.len(), 7 * n));
            }
            rng.shuffle(&mut deck);
            decks[age as usize - 1] = deck;
        }
        // removed = every setup copy (non-guild copies for n, all guilds) minus the decks
        let mut count = vec![0i32; d.cards.len()];
        for (i, c) in d.cards.iter().enumerate() {
            count[i] = if c.color == PURPLE { c.min_players.len() } else { c.copies(n) } as i32;
        }
        for deck in &decks {
            for &c in deck {
                count[c as usize] -= 1;
            }
        }
        let mut removed = Vec::new();
        let mut order: Vec<usize> = (0..d.cards.len()).collect();
        order.sort_by_key(|&i| d.id_rank[i]);
        for i in order {
            for _ in 0..count[i].max(0) {
                removed.push(i as u8);
            }
        }
        let mut g = Game {
            n,
            seed: None,
            wonders,
            sides,
            age: 1,
            turn: 1,
            coins: vec![START_COINS; n],
            hands: vec![Vec::new(); n],
            cities: vec![Vec::new(); n],
            wonder_cards: vec![Vec::new(); n],
            military: vec![Vec::new(); n],
            discard: Vec::new(),
            decks: decks.clone(),
            removed,
            pending: Decision::Pick,
            players: (0..n as u8).collect(),
            hal_queue: Vec::new(),
            seventh_queue: Vec::new(),
            held: Vec::new(),
            held_kind: None,
            decisions: 0,
            last: Vec::new(),
            info: vec![Info::default(); n],
            initial_decks: Some(decks),
        };
        g.deal();
        g.refresh_all();
        Ok(g)
    }

    fn deal(&mut self) {
        let a = self.age as usize - 1;
        let deck = std::mem::take(&mut self.decks[a]);
        for p in 0..self.n {
            self.hands[p].clear();
            self.hands[p].extend_from_slice(&deck[p * HAND_SIZE..(p + 1) * HAND_SIZE]);
        }
        self.decks[a] = deck[self.n * HAND_SIZE..].to_vec();
    }

    /// The Age decks as dealt at the start of the game, if known: stored for
    /// Rust-dealt games, else reconstructed when no decision has been made.
    pub fn initial_decks(&self) -> Option<[Vec<u8>; 3]> {
        if let Some(d) = &self.initial_decks {
            return Some(d.clone());
        }
        if self.decisions == 0 && self.age == 1 && self.turn == 1 {
            let mut a1: Vec<u8> = self.hands.iter().flatten().copied().collect();
            a1.extend_from_slice(&self.decks[0]);
            return Some([a1, self.decks[1].clone(), self.decks[2].clone()]);
        }
        None
    }

    // ----------------------------------------------------------- basics
    #[inline]
    pub fn left(&self, p: usize) -> usize {
        (p + 1) % self.n
    }
    #[inline]
    pub fn right(&self, p: usize) -> usize {
        (p + self.n - 1) % self.n
    }
    #[inline]
    pub fn side(&self, p: usize) -> &'static Side {
        &data().wonders[self.wonders[p] as usize].sides[self.sides[p] as usize]
    }
    pub fn is_terminal(&self) -> bool {
        self.pending == Decision::Done
    }

    pub fn refresh_all(&mut self) {
        for p in 0..self.n {
            self.refresh(p);
        }
    }

    pub fn refresh(&mut self, p: usize) {
        self.info[p] = self.compute_info(p);
    }

    fn compute_info(&self, p: usize) -> Info {
        let d = data();
        let side = self.side(p);
        let mut i = Info::default();
        let r0 = side.resource as usize;
        i.own_fixed[r0] += 1;
        i.trade_fixed[r0] += 1;
        let mut disc = [[2u8, 2u8], [2u8, 2u8]];
        fn apply(i: &mut Info, disc: &mut [[u8; 2]; 2], effects: &[Effect], tradable_ok: bool) {
            for e in effects {
                match *e {
                    Effect::Produce { mask, single, tradable } => {
                        let trade = tradable_ok && tradable;
                        if single >= 0 {
                            i.own_fixed[single as usize] += 1;
                            if trade {
                                i.trade_fixed[single as usize] += 1;
                            }
                        } else {
                            i.own_flex.push(mask);
                            if trade {
                                i.trade_flex.push(mask);
                            }
                        }
                    }
                    Effect::Shields(n) => i.shields += n,
                    Effect::Science(s) => i.science[s as usize] += 1,
                    Effect::ScienceChoice => i.wild += 1,
                    Effect::TradeDiscount { rare, left, right } => {
                        let k = rare as usize;
                        if left {
                            disc[0][k] = 1;
                        }
                        if right {
                            disc[1][k] = 1;
                        }
                    }
                    _ => {}
                }
            }
        }
        for &cid in &self.cities[p] {
            let c = &d.cards[cid as usize];
            i.names |= 1u128 << c.name_idx;
            i.colors[c.color as usize] += 1;
            i.chains |= c.chain_out;
            apply(&mut i, &mut disc, &c.effects, c.color == BROWN || c.color == GREY);
        }
        let ns = self.wonder_cards[p].len();
        i.stages = ns as u8;
        for st in side.stages.iter().take(ns) {
            apply(&mut i, &mut disc, &st.effects, false);
            i.powers |= st.powers;
        }
        i.price_left = disc[0];
        i.price_right = disc[1];
        i
    }

    // ---------------------------------------------------------- payment
    fn market(&self, p: usize) -> Market<'_> {
        let me = &self.info[p];
        let l = &self.info[self.left(p)];
        let r = &self.info[self.right(p)];
        Market {
            own_fixed: &me.own_fixed,
            own_flex: me.own_flex.as_slice(),
            lfix: &l.trade_fixed,
            lflex: l.trade_flex.as_slice(),
            rfix: &r.trade_fixed,
            rflex: r.trade_flex.as_slice(),
            lprice: me.price_left,
            rprice: me.price_right,
        }
    }

    /// Every legal payment of `cost` for seat `p` now (Python `payment_options`).
    pub fn pay_options(&self, p: usize, cost: &Cost) -> Vec<Pay> {
        let sp = splits(&cost.res, &self.market(p));
        let budget = self.coins[p] - cost.coin;
        sp.iter()
            .filter(|&&(l, r)| (l as i32 + r as i32) <= budget)
            .map(|&(l, r)| Pay { left: l, right: r, bank: cost.coin })
            .collect()
    }

    /// Cheapest payment (the first option), or None.
    pub fn cheapest(&self, p: usize, cost: &Cost) -> Option<Pay> {
        let sp = splits(&cost.res, &self.market(p));
        let &(l, r) = sp.first()?;
        if l as i32 + r as i32 + cost.coin <= self.coins[p] {
            Some(Pay { left: l, right: r, bank: cost.coin })
        } else {
            None
        }
    }

    #[inline]
    fn is_dup(&self, p: usize, card: u8) -> bool {
        self.info[p].names & (1u128 << data().cards[card as usize].name_idx) != 0
    }

    #[inline]
    fn chain_free(&self, p: usize, card: u8) -> bool {
        data().cards[card as usize].chain_in & self.info[p].chains != 0
    }

    pub fn build_options(&self, p: usize, card: u8) -> Vec<Pay> {
        if self.is_dup(p, card) {
            return Vec::new();
        }
        if self.chain_free(p, card) {
            return vec![FREE];
        }
        self.pay_options(p, &data().cards[card as usize].cost)
    }

    pub fn build_cheapest(&self, p: usize, card: u8) -> Option<Pay> {
        if self.is_dup(p, card) {
            return None;
        }
        if self.chain_free(p, card) {
            return Some(FREE);
        }
        self.cheapest(p, &data().cards[card as usize].cost)
    }

    pub fn stage_options(&self, p: usize) -> Vec<Pay> {
        let side = self.side(p);
        let k = self.wonder_cards[p].len();
        if k >= side.stages.len() {
            return Vec::new();
        }
        self.pay_options(p, &side.stages[k].cost)
    }

    pub fn stage_cheapest(&self, p: usize) -> Option<Pay> {
        let side = self.side(p);
        let k = self.wonder_cards[p].len();
        if k >= side.stages.len() {
            return None;
        }
        self.cheapest(p, &side.stages[k].cost)
    }

    // ------------------------------------------------------------ powers
    pub fn has_power(&self, p: usize, power: u8) -> bool {
        self.info[p].powers & power != 0
    }

    fn free_build_applies(&self, p: usize, card: u8, kind: Decision) -> bool {
        let pw = self.info[p].powers;
        if pw == 0 {
            return false;
        }
        let c = &data().cards[card as usize];
        if pw & P_FREE_COLOR != 0 && self.info[p].colors[c.color as usize] == 0 {
            return true;
        }
        if kind == Decision::Pick {
            if pw & P_FREE_FIRST != 0 && self.turn == 1 {
                return true;
            }
            if pw & P_FREE_LAST != 0 && self.turn == 6 {
                return true;
            }
        }
        false
    }

    /// Discard-pile cards seat `p` may build for free (first copy per name).
    pub fn discard_build_options(&self, p: usize) -> Vec<u8> {
        let d = data();
        let names = self.info[p].names;
        let mut seen = 0u128;
        let mut out = Vec::new();
        for &cid in &self.discard {
            let bit = 1u128 << d.cards[cid as usize].name_idx;
            if names & bit != 0 || seen & bit != 0 {
                continue;
            }
            seen |= bit;
            out.push(cid);
        }
        out
    }

    fn has_discard_build_option(&self, p: usize) -> bool {
        let d = data();
        let names = self.info[p].names;
        self.discard.iter().any(|&c| names & (1u128 << d.cards[c as usize].name_idx) == 0)
    }

    // ---------------------------------------------------------- legality
    /// Every legal payment of card action `a` by `p` in a decision of `kind`
    /// (Python `_card_options`); empty if illegal.
    pub fn card_options(&self, p: usize, a: CardAct, kind: Decision) -> Vec<Pay> {
        if kind == Decision::DiscardBuild {
            if a.kind != ActKind::Build || !self.discard_build_options(p).contains(&a.card) {
                return Vec::new();
            }
            return vec![FREE];
        }
        if !(kind == Decision::Pick || kind == Decision::Seventh) || !self.hands[p].contains(&a.card) {
            return Vec::new();
        }
        match a.kind {
            ActKind::Discard => vec![FREE],
            ActKind::Build => self.build_options(p, a.card),
            ActKind::Wonder => self.stage_options(p),
            ActKind::BuildFree => {
                if self.is_dup(p, a.card) || !self.free_build_applies(p, a.card, kind) {
                    return Vec::new();
                }
                match self.build_cheapest(p, a.card) {
                    Some(c) if c.total() == 0 => Vec::new(),
                    _ => vec![FREE],
                }
            }
        }
    }

    /// Payment choices for `p` in the current decision (Python
    /// `payment_choices`): of `a`, or in a `pay` decision of p's held pick.
    pub fn payment_choices(&self, p: usize, a: Option<CardAct>) -> Vec<Pay> {
        if !self.players.contains(&(p as u8)) {
            return Vec::new();
        }
        if self.pending == Decision::Pay {
            return match self.held.get(p).copied().flatten() {
                Some(h) => self.card_options(p, h, self.held_kind.unwrap()),
                None => Vec::new(),
            };
        }
        match a {
            Some(a) => self.card_options(p, a, self.pending),
            None => Vec::new(),
        }
    }

    #[inline]
    pub fn card_index(kind: ActKind, card: u8) -> usize {
        kind as usize * n_names() + data().cards[card as usize].name_idx as usize
    }

    #[inline]
    pub fn pay_index(l: u8, r: u8) -> usize {
        pay_base() + l as usize * pay_k() + r as usize
    }

    /// Legal actions of `p` in Python `priced_actions` order, as
    /// (flat index, action); empty if `p` is not to act.
    pub fn legal(&self, p: usize, out: &mut Vec<(u16, Act)>) {
        out.clear();
        if p >= self.n || !self.players.contains(&(p as u8)) {
            return;
        }
        match self.pending {
            Decision::Done => {}
            Decision::Pay => {
                for o in self.payment_choices(p, None) {
                    out.push((Self::pay_index(o.left, o.right) as u16, Act::Pay(o.left, o.right)));
                }
            }
            Decision::DiscardBuild => {
                for c in self.discard_build_options(p) {
                    let a = CardAct { kind: ActKind::Build, card: c };
                    out.push((Self::card_index(ActKind::Build, c) as u16, Act::Card(a)));
                }
            }
            Decision::Pick | Decision::Seventh => {
                let d = data();
                let nn = n_names();
                let names = self.info[p].names;
                let sc = self.stage_cheapest(p).is_some();
                let mut seen = 0u128;
                for &c in &self.hands[p] {
                    let card = &d.cards[c as usize];
                    let bit = 1u128 << card.name_idx;
                    if seen & bit != 0 {
                        continue;
                    }
                    seen |= bit;
                    let ni = card.name_idx as usize;
                    let dup = names & bit != 0;
                    let bc = if dup { None } else { self.build_cheapest(p, c) };
                    if bc.is_some() {
                        out.push((ni as u16, Act::Card(CardAct { kind: ActKind::Build, card: c })));
                    }
                    if !dup && bc.map_or(true, |b| b.total() > 0) && self.free_build_applies(p, c, self.pending) {
                        out.push(((nn + ni) as u16, Act::Card(CardAct { kind: ActKind::BuildFree, card: c })));
                    }
                    if sc {
                        out.push(((2 * nn + ni) as u16, Act::Card(CardAct { kind: ActKind::Wonder, card: c })));
                    }
                    out.push(((3 * nn + ni) as u16, Act::Card(CardAct { kind: ActKind::Discard, card: c })));
                }
            }
        }
    }

    pub fn legal_indices(&self, p: usize) -> Vec<u16> {
        let mut v = Vec::new();
        self.legal(p, &mut v);
        v.into_iter().map(|(i, _)| i).collect()
    }

    /// Decode a flat index for seat `p` in the current decision: the concrete
    /// card is the first one with that name in the hand (or discard pile).
    /// Legality is checked separately by `card_options`.
    pub fn decode(&self, p: usize, idx: usize) -> Option<Act> {
        if idx >= action_size() {
            return None;
        }
        if idx >= pay_base() {
            let k = idx - pay_base();
            return Some(Act::Pay((k / pay_k()) as u8, (k % pay_k()) as u8));
        }
        let nn = n_names();
        let kind = KINDS[idx / nn];
        let name = (idx % nn) as u8;
        let d = data();
        let pile = if self.pending == Decision::DiscardBuild { &self.discard } else { &self.hands[p] };
        pile.iter()
            .find(|&&c| d.cards[c as usize].name_idx == name)
            .map(|&c| Act::Card(CardAct { kind, card: c }))
    }

    // -------------------------------------------------------------- step
    /// Apply the joint action `acts` (seat, flat action index).
    pub fn step(&mut self, acts: &[(usize, usize)]) -> Result<(), String> {
        if self.pending == Decision::Done {
            return Err("game is over".into());
        }
        let mut got: Vec<usize> = acts.iter().map(|&(p, _)| p).collect();
        got.sort_unstable();
        let mut want: Vec<usize> = self.players.iter().map(|&p| p as usize).collect();
        want.sort_unstable();
        if got != want {
            return Err(format!("expected actions for players {want:?}, got {got:?}"));
        }
        let lookup = |p: usize| acts.iter().find(|&&(q, _)| q == p).unwrap().1;
        if self.pending == Decision::Pay {
            return self.step_pay(&lookup);
        }
        let kind = self.pending;
        let mut chosen: Vec<(usize, CardAct, Vec<Pay>)> = Vec::with_capacity(self.players.len());
        for &p8 in &self.players {
            let p = p8 as usize;
            let idx = lookup(p);
            let opts = match self.decode(p, idx) {
                Some(Act::Card(a)) => (self.card_options(p, a, kind), a),
                _ => (Vec::new(), CardAct { kind: ActKind::Discard, card: 0 }),
            };
            if opts.0.is_empty() {
                return Err(format!("illegal action {idx} for player {p} ({}, age {} turn {})",
                                   kind.name(), self.age, self.turn));
            }
            chosen.push((p, opts.1, opts.0));
        }
        self.decisions += 1;
        self.last.clear();
        if kind == Decision::DiscardBuild {
            for &(p, a, _) in &chosen {
                self.resolve_discard_build(p, a.card);
            }
            self.advance();
            return Ok(());
        }
        if chosen.iter().any(|(_, _, o)| o.len() > 1) {
            self.held = vec![None; self.n];
            for &(p, a, _) in &chosen {
                self.held[p] = Some(a);
            }
            self.held_kind = Some(kind);
            self.players = chosen.iter().filter(|(_, _, o)| o.len() > 1).map(|&(p, _, _)| p as u8).collect();
            self.pending = Decision::Pay;
            return Ok(());
        }
        let resolved: Vec<(usize, CardAct, Pay)> = chosen.iter().map(|(p, a, o)| (*p, *a, o[0])).collect();
        self.resolve_turn(&resolved, kind);
        self.advance();
        Ok(())
    }

    fn step_pay(&mut self, lookup: &dyn Fn(usize) -> usize) -> Result<(), String> {
        let kind = self.held_kind.expect("pay decision without held picks");
        let mut resolved: Vec<(usize, CardAct, Pay)> = Vec::with_capacity(self.n);
        for p in 0..self.n {
            let a = match self.held.get(p).copied().flatten() {
                Some(a) => a,
                None => continue,
            };
            let opts = self.card_options(p, a, kind);
            let pay = if self.players.contains(&(p as u8)) {
                let idx = lookup(p);
                let c = match self.decode(p, idx) {
                    Some(Act::Pay(l, r)) => opts.iter().find(|o| o.left == l && o.right == r).copied(),
                    _ => None,
                };
                match c {
                    Some(c) => c,
                    None => {
                        let os: Vec<(u8, u8)> = opts.iter().map(|o| (o.left, o.right)).collect();
                        return Err(format!("illegal payment {idx} for player {p} (options {os:?})"));
                    }
                }
            } else {
                match opts.first() {
                    Some(&o) => o,
                    None => return Err(format!("held pick of player {p} is no longer legal")),
                }
            };
            resolved.push((p, a, pay));
        }
        self.decisions += 1;
        self.last.clear();
        self.held.clear();
        self.held_kind = None;
        self.pending = kind;
        self.players = resolved.iter().map(|&(p, _, _)| p as u8).collect();
        self.resolve_turn(&resolved, kind);
        self.advance();
        Ok(())
    }

    fn resolve_turn(&mut self, acts: &[(usize, CardAct, Pay)], kind: Decision) {
        let d = data();
        let n = self.n;
        let mut gain = vec![0i32; n];
        let mut built: Vec<(usize, &'static [Effect])> = Vec::with_capacity(acts.len());
        for &(p, a, pay) in acts {
            if let Some(pos) = self.hands[p].iter().position(|&c| c == a.card) {
                self.hands[p].remove(pos);
            }
            self.coins[p] -= pay.total();
            gain[self.left(p)] += pay.left as i32;
            gain[self.right(p)] += pay.right as i32;
            let mut entry = LastEntry {
                player: p as u8, kind: a.kind, card: a.card,
                pay: [pay.left as i32, pay.right as i32, pay.bank],
                gain: 0, stage: None, from_discard: false,
            };
            match a.kind {
                ActKind::Build | ActKind::BuildFree => {
                    self.cities[p].push(a.card);
                    built.push((p, &d.cards[a.card as usize].effects));
                }
                ActKind::Wonder => {
                    let idx = self.wonder_cards[p].len();
                    self.wonder_cards[p].push(a.card);
                    let st = &self.side(p).stages[idx];
                    built.push((p, &st.effects));
                    entry.stage = Some(idx as u8);
                    if st.powers & P_DISCARD_BUILD != 0 {
                        self.hal_queue.push(p as u8);
                    }
                }
                ActKind::Discard => {
                    self.discard.push(a.card);
                    gain[p] += DISCARD_COINS;
                }
            }
            self.last.push(entry);
        }
        for &(p, _) in &built {
            self.refresh(p);
        }
        for &(p, effs) in &built {
            gain[p] += self.immediate_coins(p, effs);
        }
        for p in 0..n {
            self.coins[p] += gain[p];
        }
        for e in self.last.iter_mut() {
            e.gain = gain[e.player as usize];
        }
        if kind == Decision::Pick && self.turn == TURNS_PER_AGE {
            for p in 0..n {
                if self.hands[p].is_empty() {
                    continue;
                }
                if self.has_power(p, P_SEVENTH) {
                    self.seventh_queue.push(p as u8);
                } else {
                    let h = std::mem::take(&mut self.hands[p]);
                    self.discard.extend_from_slice(&h);
                }
            }
        }
    }

    #[inline]
    fn count_of(&self, p: usize, of: Of) -> i32 {
        match of {
            Of::Stages => self.info[p].stages as i32,
            Of::Color(c) => self.info[p].colors[c as usize] as i32,
        }
    }

    fn scope_count(&self, p: usize, of: Of, scope: Scope) -> i32 {
        let mut c = 0;
        if matches!(scope, Scope::Own | Scope::Both) {
            c += self.count_of(p, of);
        }
        if matches!(scope, Scope::Neighbors | Scope::Both) {
            c += self.count_of(self.left(p), of) + self.count_of(self.right(p), of);
        }
        c
    }

    fn immediate_coins(&self, p: usize, effects: &[Effect]) -> i32 {
        let mut g = 0;
        for e in effects {
            match *e {
                Effect::Coins(n) => g += n,
                Effect::CoinsPer { of, scope, n } => g += n * self.scope_count(p, of, scope),
                _ => {}
            }
        }
        g
    }

    fn resolve_discard_build(&mut self, p: usize, card: u8) {
        if let Some(pos) = self.discard.iter().position(|&c| c == card) {
            self.discard.remove(pos);
        }
        self.cities[p].push(card);
        self.refresh(p);
        let g = self.immediate_coins(p, &data().cards[card as usize].effects);
        self.coins[p] += g;
        self.last.push(LastEntry {
            player: p as u8, kind: ActKind::Build, card, pay: [0, 0, 0], gain: g,
            stage: None, from_discard: true,
        });
    }

    fn advance(&mut self) {
        while !self.hal_queue.is_empty() {
            let p = self.hal_queue.remove(0) as usize;
            if self.has_discard_build_option(p) {
                self.pending = Decision::DiscardBuild;
                self.players.clear();
                self.players.push(p as u8);
                return;
            }
        }
        if !self.seventh_queue.is_empty() {
            self.pending = Decision::Seventh;
            self.players = std::mem::take(&mut self.seventh_queue);
            return;
        }
        if self.turn < TURNS_PER_AGE {
            if self.age == 2 {
                self.hands.rotate_left(1); // right: seat p receives p+1's hand
            } else {
                self.hands.rotate_right(1); // left: seat p receives p-1's hand
            }
            self.turn += 1;
            self.set_pick_all();
            return;
        }
        for p in 0..self.n {
            if !self.hands[p].is_empty() {
                let h = std::mem::take(&mut self.hands[p]);
                self.discard.extend_from_slice(&h);
            }
        }
        self.resolve_military();
        if self.age < 3 {
            self.age += 1;
            self.turn = 1;
            self.deal();
            self.set_pick_all();
        } else {
            self.pending = Decision::Done;
            self.players.clear();
        }
    }

    fn set_pick_all(&mut self) {
        self.pending = Decision::Pick;
        self.players.clear();
        self.players.extend(0..self.n as u8);
    }

    fn resolve_military(&mut self) {
        let win = match self.age {
            1 => 1,
            2 => 3,
            _ => 5,
        };
        for p in 0..self.n {
            let sp = self.info[p].shields;
            for q in [self.left(p), self.right(p)] {
                let sq = self.info[q].shields;
                if sp > sq {
                    self.military[p].push(win);
                } else if sp < sq {
                    self.military[p].push(-1);
                }
            }
        }
    }

    // ----------------------------------------------------------- scoring
    pub fn player_score(&self, p: usize) -> Breakdown {
        let d = data();
        let info = &self.info[p];
        let side = self.side(p);
        let mut wonder = 0;
        for st in side.stages.iter().take(info.stages as usize) {
            for e in &st.effects {
                match *e {
                    Effect::Vp(n) => wonder += n,
                    Effect::VpPer { of, scope, n } => wonder += n * self.scope_count(p, of, scope),
                    _ => {}
                }
            }
        }
        let (mut civilian, mut commercial, mut guilds) = (0, 0, 0);
        for &cid in &self.cities[p] {
            let c = &d.cards[cid as usize];
            let mut pts = 0;
            for e in &c.effects {
                match *e {
                    Effect::Vp(n) => pts += n,
                    Effect::VpPer { of, scope, n } => pts += n * self.scope_count(p, of, scope),
                    Effect::Decorators if info.stages as usize == side.stages.len() => pts += 7,
                    _ => {}
                }
            }
            match c.color {
                BLUE => civilian += pts,
                PURPLE => guilds += pts,
                YELLOW => commercial += pts,
                _ => civilian += pts,
            }
        }
        Breakdown([
            self.military[p].iter().sum(),
            self.coins[p].div_euclid(3),
            wonder,
            civilian,
            science_points(info.science, info.wild),
            commercial,
            guilds,
        ])
    }

    pub fn score(&self) -> Vec<Breakdown> {
        (0..self.n).map(|p| self.player_score(p)).collect()
    }

    /// Seats best-first: total desc, coins desc, then seat asc.
    pub fn placing(&self) -> Vec<usize> {
        let sc = self.score();
        let mut v: Vec<usize> = (0..self.n).collect();
        v.sort_by_key(|&p| (-sc[p].total(), -self.coins[p], p));
        v
    }

    /// 1-based rank per seat; ties on total and coins share a rank.
    pub fn ranks(&self) -> Vec<usize> {
        let sc = self.score();
        let key: Vec<(i32, i32)> = (0..self.n).map(|p| (sc[p].total(), self.coins[p])).collect();
        (0..self.n).map(|p| 1 + key.iter().filter(|&&k| k > key[p]).count()).collect()
    }

    // ------------------------------------------------------ random play
    /// One decision with uniformly random legal actions.
    pub fn random_step(&mut self, rng: &mut Rng, buf: &mut Vec<(u16, Act)>) {
        let mut acts: Vec<(usize, usize)> = Vec::with_capacity(self.players.len());
        for &p in &self.players {
            self.legal(p as usize, buf);
            let i = rng.below(buf.len());
            acts.push((p as usize, buf[i].0 as usize));
        }
        self.step(&acts).expect("random legal action rejected");
    }
}

/// Best science score for `counts` plus `wild` free symbols.
pub fn science_points(counts: [i32; 3], wild: i32) -> i32 {
    let pts = |c: [i32; 3]| c.iter().map(|x| x * x).sum::<i32>() + 7 * c.iter().copied().min().unwrap();
    if wild <= 0 {
        return pts(counts);
    }
    let mut best = 0;
    for a in 0..=wild {
        for b in 0..=(wild - a) {
            let c = wild - a - b;
            best = best.max(pts([counts[0] + a, counts[1] + b, counts[2] + c]));
        }
    }
    best
}
