//! Scripted bots: a port of `tabletop_rl/games/seven_wonders/bots` (RandomBot, GreedyBot and the
//! science / military / mixed weight presets).
//!
//! The value terms, their order of evaluation and the tie rules follow
//! `greedy.py` line by line, so wherever the Python bot does not consult its
//! RNG the two choose the same action. Random tie-breaks (and the mixed
//! preset's noise) use the Rust RNG instead of Python's, so those decisions
//! differ in detail; tournaments check the bots are equally strong
//! (`tests/test_rust_bots.py`).
//!
//! Visibility (bots/base.py): only the bot's own hand, public city
//! information (cities, coins, wonder stage counts, military tokens) and the
//! legal actions are read; never other hands, decks, `removed`, cards under
//! wonders or other seats' held picks.

use std::sync::OnceLock;

use crate::data::*;
use crate::game::{Act, ActKind, CardAct, Decision, Game, Info, TURNS_PER_AGE};
use crate::rng::Rng;

const TOTAL_TURNS: f64 = 18.0;

#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Weights {
    pub vp: f64,
    pub science: f64,
    pub science_proj: f64,
    pub military: f64,
    pub resource: f64,
    pub coin: f64,
    pub chain: f64,
    pub stage: f64,
    pub noise: f64,
}

pub const GREEDY: Weights = Weights {
    vp: 1.0, science: 1.2, science_proj: 2.5, military: 2.0, resource: 1.8, coin: 0.8,
    chain: 1.2, stage: 1.0, noise: 0.0,
};
pub const SCIENCE: Weights = Weights { science: 2.0, science_proj: 5.0, military: 1.0, chain: 1.5, ..GREEDY };
pub const MILITARY: Weights = Weights { military: 3.5, science: 0.6, science_proj: 0.5, ..GREEDY };
pub const MIXED: Weights = Weights {
    science: 1.5, science_proj: 3.5, military: 2.5, stage: 1.3, noise: 0.8, ..GREEDY
};

#[derive(Clone, Copy, Debug, PartialEq)]
pub enum Bot {
    Random,
    Greedy(Weights),
}

pub const BOT_NAMES: [&str; 5] = ["random", "greedy", "science", "military", "mixed"];

impl Bot {
    pub fn parse(name: &str) -> Option<Bot> {
        Some(match name {
            "random" => Bot::Random,
            "greedy" => Bot::Greedy(GREEDY),
            "science" => Bot::Greedy(SCIENCE),
            "military" => Bot::Greedy(MILITARY),
            "mixed" => Bot::Greedy(MIXED),
            _ => return None,
        })
    }
}

/// Scratch buffers reused across decisions.
#[derive(Default)]
pub struct Scratch {
    legal: Vec<(u16, Act)>,
}

/// A bot decision: the action index, and whether the RNG decided it (a tie
/// break, a random bot or noise) rather than the heuristic alone.
pub struct Choice {
    pub action: usize,
    pub random: bool,
}

pub fn act(bot: Bot, g: &Game, p: usize, rng: &mut Rng, sc: &mut Scratch) -> Choice {
    g.legal(p, &mut sc.legal);
    let legal = &sc.legal;
    assert!(!legal.is_empty(), "bot asked to act with no legal action");
    match bot {
        Bot::Random => Choice { action: legal[rng.below(legal.len())].0 as usize, random: legal.len() > 1 },
        Bot::Greedy(w) => greedy(&w, g, p, legal, rng),
    }
}

// ------------------------------------------------------------------ chains
/// Per card: the cards each of its chain_out symbols makes free, in Python
/// `_CHAIN_TARGETS` iteration order (symbols in JSON order, targets in card order).
fn chain_targets() -> &'static Vec<Vec<u8>> {
    static T: OnceLock<Vec<Vec<u8>>> = OnceLock::new();
    T.get_or_init(|| {
        let d = data();
        d.cards
            .iter()
            .map(|c| {
                let mut v = Vec::new();
                for &sym in &c.chain_out_list {
                    for (i, t) in d.cards.iter().enumerate() {
                        if t.chain_in & sym != 0 {
                            v.push(i as u8);
                        }
                    }
                }
                v
            })
            .collect()
    })
}

/// Python 3.12+ ``sum()`` of floats: Neumaier-compensated, so results can
/// differ from a plain left-to-right sum in the last bit.
pub fn py_sum(xs: &[f64]) -> f64 {
    let mut f = 0.0f64;
    let mut c = 0.0f64;
    for &x in xs {
        let t = f + x;
        if f.abs() >= x.abs() {
            c += (f - t) + x;
        } else {
            c += (x - t) + f;
        }
        f = t;
    }
    if c != 0.0 && c.is_finite() {
        f += c;
    }
    f
}

#[inline]
fn sig(x: f64) -> f64 {
    1.0 / (1.0 + (-x).exp())
}

fn military_win(age: u8) -> f64 {
    match age {
        1 => 1.0,
        2 => 3.0,
        _ => 5.0,
    }
}

/// Python `science_points` on float counts (the projected symbols).
fn science_points_f(counts: [f64; 3], wild: i32) -> f64 {
    let pts = |c: [f64; 3]| py_sum(&[c[0] * c[0], c[1] * c[1], c[2] * c[2]]) + 7.0 * c[0].min(c[1]).min(c[2]);
    if wild <= 0 {
        return pts(counts);
    }
    let mut best = 0.0f64;
    // combinations_with_replacement(range(3), wild): a symbols to 0, b to 1, the rest to 2
    for a in (0..=wild).rev() {
        for b in (0..=(wild - a)).rev() {
            let k = [a, b, wild - a - b];
            let mut c = counts;
            for i in 0..3 {
                for _ in 0..k[i] {
                    c[i] += 1.0;
                }
            }
            let v = pts(c);
            if v > best {
                best = v;
            }
        }
    }
    best
}

/// `self_per` keys: colours 0..7, wonder stages 7.
const OF_STAGES: usize = 7;

fn of_index(of: Of) -> usize {
    match of {
        Of::Color(c) => c as usize,
        Of::Stages => OF_STAGES,
    }
}

/// Python `_Evaluator`: values actions for seat `p` (one per decision).
struct Evaluator<'a> {
    g: &'a Game,
    w: &'a Weights,
    info: &'a Info,
    rem: f64,
    turns_left_age: i32,
    coin_w: f64,
    nb_info: [&'a Info; 2],
    base_sci: f64,
    base_mil: f64,
    produced: [i32; N_RES],
    stage_need: [i32; N_RES],
    self_per: [i32; 8],
    has_decorators: bool,
    n_stages_total: usize,
    p: usize,
}

impl<'a> Evaluator<'a> {
    fn new(g: &'a Game, p: usize, w: &'a Weights) -> Evaluator<'a> {
        let d = data();
        let info = &g.info[p];
        let left = (g.age as i32 - 1) * 6 + g.turn as i32;
        let rem = ((TOTAL_TURNS - left as f64) / (TOTAL_TURNS - 1.0)).max(0.0);
        let turns_left_age = 6 - g.turn as i32;
        let coin_w = w.coin * (1.0 / 3.0 + 0.25 * rem);
        let nb_info = [&g.info[g.left(p)], &g.info[g.right(p)]];
        let mut produced = [0i32; N_RES];
        for r in 0..N_RES {
            produced[r] = info.own_fixed[r] as i32;
        }
        for &m in info.own_flex.as_slice() {
            for r in 0..N_RES {
                if m & (1 << r) != 0 {
                    produced[r] += 1;
                }
            }
        }
        let side = g.side(p);
        let mut stage_need = [0i32; N_RES];
        for st in side.stages.iter().skip(info.stages as usize) {
            for r in 0..N_RES {
                stage_need[r] = stage_need[r].max(st.cost.res[r] as i32);
            }
        }
        let mut self_per = [0i32; 8];
        let mut deco = false;
        let mut scan = |effs: &[Effect]| {
            for e in effs {
                match *e {
                    Effect::VpPer { of, scope, n } if !matches!(scope, Scope::Neighbors) => {
                        self_per[of_index(of)] += n;
                    }
                    Effect::Decorators => deco = true,
                    _ => {}
                }
            }
        };
        for &c in &g.cities[p] {
            scan(&d.cards[c as usize].effects);
        }
        for st in side.stages.iter().take(info.stages as usize) {
            scan(&st.effects);
        }
        let mut ev = Evaluator {
            g, w, info, rem, turns_left_age, coin_w, nb_info, base_sci: 0.0, base_mil: 0.0, produced,
            stage_need, self_per, has_decorators: deco, n_stages_total: side.stages.len(), p,
        };
        ev.base_sci = ev.sci(info.science, info.wild);
        ev.base_mil = ev.mil(info.shields);
        ev
    }

    fn sci(&self, counts: [i32; 3], wild: i32) -> f64 {
        let f = self.w.science_proj * self.rem / 3.0;
        science_points_f([counts[0] as f64 + f, counts[1] as f64 + f, counts[2] as f64 + f], wild)
    }

    fn mil(&self, my: i32) -> f64 {
        let age = self.g.age;
        let mut v = 0.0;
        for nb in &self.nb_info {
            let d = (my - nb.shields) as f64;
            for a in age..=3 {
                let weight = if a == age { 1.0 } else { 0.5 };
                let u = 0.5 + 0.35 * self.turns_left_age as f64 + 1.5 * (a - age) as f64;
                v += weight * (sig((d - 0.5) / u) * military_win(a) - sig((-d - 0.5) / u));
            }
        }
        v
    }

    fn count(i: &Info, of: Of) -> i32 {
        match of {
            Of::Stages => i.stages as i32,
            Of::Color(c) => i.colors[c as usize] as i32,
        }
    }

    fn scope_count(&self, of: Of, scope: Scope, add_of: usize) -> i32 {
        let mut n = 0;
        if !matches!(scope, Scope::Neighbors) {
            n += Self::count(self.info, of) + (of_index(of) == add_of) as i32;
        }
        if !matches!(scope, Scope::Own) {
            for i in &self.nb_info {
                n += Self::count(i, of);
            }
        }
        n
    }

    fn res_value(&self, mask: u8, single: bool, prod: &mut [i32; N_RES]) -> f64 {
        let mut best = 0.0f64;
        for i in 0..N_RES {
            if mask & (1 << i) == 0 {
                continue;
            }
            let have = prod[i];
            let mut val = if have == 0 { 2.6 } else if have == 1 { 1.2 } else { 0.4 };
            if self.stage_need[i] > have {
                val += 0.4 * self.w.stage;
            }
            if val > best {
                best = val;
            }
        }
        if !single {
            best *= 1.1;
        }
        for i in 0..N_RES {
            if mask & (1 << i) != 0 {
                prod[i] += 1;
            }
        }
        best
    }

    /// Python `_value(effects, add_of, is_stage)`.
    fn value(&self, effects: &[Effect], add_of: usize, is_stage: bool) -> f64 {
        let (w, rem, info) = (self.w, self.rem, self.info);
        let age = self.g.age as f64;
        let mut pts = self.self_per[add_of];
        if is_stage && self.has_decorators && info.stages as usize + 1 == self.n_stages_total {
            pts += 7;
        }
        let mut v = 0.0f64;
        let mut coins = 0i32;
        let mut prod: Option<[i32; N_RES]> = None;
        let mut sci: Option<[i32; 3]> = None;
        let mut wild = info.wild;
        let mut shields = info.shields;
        for e in effects {
            match *e {
                Effect::Vp(n) => pts += n,
                Effect::VpPer { of, scope, n } => pts += n * self.scope_count(of, scope, add_of),
                Effect::Decorators => {
                    if info.stages as usize == self.n_stages_total {
                        pts += 7;
                    }
                }
                Effect::Produce { mask, single, .. } => {
                    let pr = prod.get_or_insert(self.produced);
                    v += w.resource * rem * self.res_value(mask, single >= 0, pr);
                }
                Effect::Shields(n) => shields += n,
                Effect::Science(s) => sci.get_or_insert(info.science)[s as usize] += 1,
                Effect::ScienceChoice => wild += 1,
                Effect::TradeDiscount { rare, left, right } => {
                    let dirs = left as i32 + right as i32;
                    v += w.resource * rem * (if rare { 0.7 } else { 0.8 }) * dirs as f64;
                }
                Effect::Coins(n) => coins += n,
                Effect::CoinsPer { of, scope, n } => coins += n * self.scope_count(of, scope, add_of),
                Effect::Power(P_SEVENTH) => v += w.stage * 2.0 * (4.0 - age),
                Effect::Power(P_DISCARD_BUILD) => v += w.stage * (3.0 + age),
                Effect::Power(P_FREE_COLOR) => {
                    let missing = info.colors.iter().filter(|&&k| k == 0).count();
                    v += w.stage * 1.0 * missing as f64 * rem;
                }
                Effect::Power(P_FREE_FIRST) => v += w.stage * 2.5 * (3.0 - age),
                Effect::Power(P_FREE_LAST) => {
                    let extra = if (self.g.turn as u8) < TURNS_PER_AGE { 1.0 } else { 0.0 };
                    v += w.stage * 2.5 * ((3.0 - age) + extra);
                }
                Effect::Power(_) => {}
            }
        }
        v += w.vp * pts as f64 + coins as f64 * self.coin_w;
        if sci.is_some() || wild != info.wild {
            v += w.science * (self.sci(sci.unwrap_or(info.science), wild) - self.base_sci);
        }
        if shields != info.shields {
            v += w.military * (self.mil(shields) - self.base_mil);
        }
        v
    }

    fn chain_value(&self, card: u8) -> f64 {
        let d = data();
        let c = &d.cards[card as usize];
        if c.chain_out_list.is_empty() {
            return 0.0;
        }
        let names = self.info.names;
        let mut v = 0.0;
        for &t in &chain_targets()[card as usize] {
            let tc = &d.cards[t as usize];
            if names & (1u128 << tc.name_idx) != 0 || tc.age <= self.g.age {
                continue;
            }
            let gap = tc.age - self.g.age;
            let mut m = if gap == 1 { 0.9 } else { 0.6 };
            if tc.color == 5 {
                m *= self.w.science; // green
            } else if tc.color == 4 {
                m *= self.w.military; // red
            }
            v += m;
        }
        self.w.chain * v
    }

    fn build_value(&self, card: u8, paid: i32) -> f64 {
        let c = &data().cards[card as usize];
        let v = self.value(&c.effects, c.color as usize, false) + self.chain_value(card);
        v - paid as f64 * (self.coin_w + 0.1)
    }

    fn stage_value(&self, paid: i32) -> f64 {
        let stage = &self.g.side(self.p).stages[self.info.stages as usize];
        let v = self.value(&stage.effects, OF_STAGES, true) + self.w.stage * 0.6;
        v - paid as f64 * (self.coin_w + 0.1)
    }

    fn discard_value(&self) -> f64 {
        3.0 * self.coin_w
    }
}

/// Cheapest payment of a legal card action, as Python `priced_actions` prices it.
fn price(g: &Game, p: usize, a: CardAct) -> i32 {
    if g.pending == Decision::DiscardBuild {
        return 0;
    }
    match a.kind {
        ActKind::Build => g.build_cheapest(p, a.card).map_or(0, |x| x.total()),
        ActKind::Wonder => g.stage_cheapest(p).map_or(0, |x| x.total()),
        ActKind::BuildFree | ActKind::Discard => 0,
    }
}

fn greedy(w: &Weights, g: &Game, p: usize, legal: &[(u16, Act)], rng: &mut Rng) -> Choice {
    if legal.len() == 1 {
        return Choice { action: legal[0].0 as usize, random: false };
    }
    if g.pending == Decision::Pay {
        return Choice { action: choose_payment(g, p, legal), random: false };
    }
    let ev = Evaluator::new(g, p, w);
    let mut best_v = -1e18f64;
    let mut best: Vec<(u16, CardAct)> = Vec::new();
    let mut cache: [Option<f64>; 2] = [None, None]; // wonder, discard
    let mut used_rng = w.noise != 0.0;
    for &(idx, a) in legal {
        let a = match a {
            Act::Card(a) => a,
            Act::Pay(..) => unreachable!("pay action outside a pay decision"),
        };
        let v = match a.kind {
            ActKind::Wonder | ActKind::Discard => {
                let k = (a.kind == ActKind::Discard) as usize;
                match cache[k] {
                    Some(v) => v,
                    None => {
                        let mut v = if k == 0 { ev.stage_value(price(g, p, a)) } else { ev.discard_value() };
                        if w.noise != 0.0 {
                            v += rng.unit() * w.noise;
                        }
                        cache[k] = Some(v);
                        v
                    }
                }
            }
            _ => {
                let mut v = ev.build_value(a.card, price(g, p, a));
                if w.noise != 0.0 {
                    v += rng.unit() * w.noise;
                }
                v
            }
        };
        if v > best_v + 1e-9 {
            best_v = v;
            best.clear();
            best.push((idx, a));
        } else if v > best_v - 1e-9 {
            best.push((idx, a));
        }
    }
    let builds: Vec<(u16, CardAct)> =
        best.iter().copied().filter(|(_, a)| !matches!(a.kind, ActKind::Wonder | ActKind::Discard)).collect();
    if builds.is_empty() {
        let (action, r) = choose_sacrifice(w, g, p, &best, rng);
        return Choice { action, random: used_rng || r };
    }
    if builds.len() > 1 {
        used_rng = true;
        return Choice { action: builds[rng.below(builds.len())].0 as usize, random: used_rng };
    }
    Choice { action: builds[0].0 as usize, random: used_rng }
}

/// Among equal-valued wonder/discard actions, the card worth most to the
/// player who receives this hand next (denial).
fn choose_sacrifice(w: &Weights, g: &Game, p: usize, cands: &[(u16, CardAct)], rng: &mut Rng) -> (usize, bool) {
    if cands.len() == 1 {
        return (cands[0].0 as usize, false);
    }
    if g.pending != Decision::Pick || g.turn == TURNS_PER_AGE {
        return (cands[rng.below(cands.len())].0 as usize, true);
    }
    let n = g.n;
    let recv = if g.age == 2 { (p + n - 1) % n } else { (p + 1) % n };
    let ev = Evaluator::new(g, recv, w);
    let names = g.info[recv].names;
    let d = data();
    let mut best_v = -1e18;
    let mut best = cands[0].0;
    for &(idx, a) in cands {
        let c = &d.cards[a.card as usize];
        let v = if names & (1u128 << c.name_idx) != 0 {
            -1e9
        } else {
            match g.build_cheapest(recv, a.card) {
                Some(pay) => ev.build_value(a.card, pay.total()),
                None => -1.0,
            }
        };
        if v > best_v {
            best_v = v;
            best = idx;
        }
    }
    (best as usize, false)
}

/// Python `choose_payment`: minimum total; among those, fund the neighbour
/// with the lower public score (ties: pay the left neighbour).
fn choose_payment(g: &Game, p: usize, legal: &[(u16, Act)]) -> usize {
    let split = |a: &Act| match *a {
        Act::Pay(l, r) => (l as i32, r as i32),
        _ => unreachable!(),
    };
    let low = legal.iter().map(|(_, a)| { let (l, r) = split(a); l + r }).min().unwrap();
    let cands: Vec<(u16, i32)> = legal
        .iter()
        .filter(|(_, a)| { let (l, r) = split(a); l + r == low })
        .map(|(i, a)| (*i, split(a).1))
        .collect();
    if cands.len() == 1 {
        return cands[0].0 as usize;
    }
    let sl = g.player_score(g.left(p)).total();
    let sr = g.player_score(g.right(p)).total();
    let mut best = cands[0];
    for &c in &cands[1..] {
        if (sr < sl && c.1 > best.1) || (sr >= sl && c.1 < best.1) {
            best = c;
        }
    }
    best.0 as usize
}

/// Debug helper: the value seat `ev_seat`'s evaluator gives to building each
/// card of seat `p`'s hand at its cheapest price for `ev_seat` (None if it
/// cannot build it), as `_choose_sacrifice` sees them.
pub fn card_values(w: &Weights, g: &Game, p: usize, ev_seat: usize) -> Vec<(u8, Option<f64>)> {
    let ev = Evaluator::new(g, ev_seat, w);
    g.hands[p]
        .iter()
        .map(|&c| (c, g.build_cheapest(ev_seat, c).map(|pay| ev.build_value(c, pay.total()))))
        .collect()
}
