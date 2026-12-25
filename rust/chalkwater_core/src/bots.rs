//! Scripted bots, for the first opponents and to measure against.
//!
//! - `random`: any legal action.
//! - `digger`: raises tracks whenever it can, and builds only what adds to its yields.
//! - `planner`: weighs what every card would bring in the seasons left against its price, and
//!   turns to the tracks when no card is worth it.

use crate::cards::*;
use crate::rng::Rng;
use crate::state::*;

pub const BOT_NAMES: [&str; 3] = ["random", "digger", "planner"];

/// In stone.
const WORTH: [f32; 3] = [1.0, 1.4, 1.4];
const POINT: f32 = 2.6;
const STEP: f32 = 7.5;
const CARD: f32 = 2.5;

fn worth(x: &Three) -> f32 {
    (0..3).map(|i| f32::from(x[i]) * WORTH[i]).sum()
}

fn steps(s: &State, x: &Three) -> f32 {
    (0..3).map(|t| f32::from(x[t].min(TOP - s.tracks[t])) * STEP).sum()
}

/// Seasons that will still begin, more or less: the tracks fill up before the last.
fn left(s: &State) -> f32 {
    let empty: u8 = s.tracks.iter().map(|n| TOP - n).sum();
    f32::from(SEASONS - s.season).min(f32::from(empty) / 3.0 + 0.5)
}

/// What a card would bring its owner from now on, in stone.
pub fn value(s: &State, p: usize, k: usize) -> f32 {
    let (c, n) = (&CARDS[k], left(s));
    let mut v = worth(&c.yields) * n + worth(&c.get) + steps(s, &c.raise) + CARD * f32::from(c.draw) + POINT * f32::from(c.points);
    if let Some(u) = &c.ability {
        let marks = match c.end {
            End::Markers(m) => POINT * f32::from(u.mark) / f32::from(m),
            _ => 0.0,
        };
        let once = worth(&u.get) + steps(s, &u.raise) + CARD * f32::from(u.draw) + marks - worth(&u.pay);
        v += once.max(0.0) * (n + 1.0) * 0.8;
    }
    v += worth(&c.pays) * match c.when {
        When::Never => 0.0,
        When::Build(_) => 0.35 * n,
        When::Raise(t) => 0.5 * f32::from(TOP - s.tracks[t]),
        When::AnyoneRaises(t) => 0.9 * f32::from(TOP - s.tracks[t]),
    };
    if let Some((_, m)) = c.cheaper {
        v += f32::from(m) * 0.5 * n;
    }
    if let End::Tag(t, m) = c.end {
        let more = s.tagged(p, t) as f32 + f32::from(u8::from(c.has(t))) + 0.4 * n;
        v += POINT * more / f32::from(m);
    }
    v
}

fn gain(s: &State, k: usize) -> f32 {
    value(s, s.turn, k) - worth(&s.cost(s.turn, k))
}

pub fn act(bot: usize, s: &State, rng: &mut Rng) -> usize {
    if bot == 0 {
        let all = s.legal();
        return all[rng.below(all.len())];
    }
    let p = s.turn;
    let best = |all: Vec<(usize, f32)>, least: f32| all.into_iter().filter(|x| x.1 > least).max_by(|a, b| a.1.total_cmp(&b.1)).map(|x| x.0);
    if s.keep > 0 {
        // hard to reach: worth less
        let far = |k: usize| match CARDS[k].need {
            Need::AtLeast(t, n) => f32::from(n.saturating_sub(s.tracks[t])),
            _ => if s.needs_met(k) { 0.0 } else { 20.0 },
        };
        return KEEP + best(s.at(Place::Look(p as u8)).map(|k| (k, gain(s, k) - 1.5 * far(k))).collect(), f32::MIN).unwrap();
    }
    let digger = bot == 1;
    let uses = (0..KINDS).filter(|&k| s.can_use(p, k)).collect::<Vec<_>>();
    // abilities that need no goods, or turn them into better ones
    if let Some(&k) = uses.iter().find(|&&k| {
        let u = CARDS[k].ability.as_ref().unwrap();
        u.mark > 0 || worth(&u.get) + steps(s, &u.raise) + CARD * f32::from(u.draw) > worth(&u.pay)
    }) {
        return USES + k;
    }
    let work = |keep: u8| (0..3).filter(|&t| s.is_legal(WORK + t) && s.seats[p].goods[t] >= WORK_COST[t] + keep).max_by_key(|&t| (s.tracks[t] + 1 == EXTRA[0], s.tracks[t] + 1 == TOP, s.seats[p].goods[t]));
    if digger {
        if let Some(t) = work(0) {
            return WORK + t;
        }
    }
    let ready = (0..KINDS).filter(|&k| s.can_build(p, k) && (!digger || worth(&CARDS[k].yields) > 0.0)).map(|k| (k, gain(s, k)));
    if let Some(k) = best(ready.collect(), 0.5) {
        return BUILD + k;
    }
    let last = left(s) < 1.0;
    if let Some(t) = work(if last || s.season > 3 { 0 } else { 3 }) {
        return WORK + t;
    }
    if last {
        // nothing left to save for
        if let Some(k) = s.at(Place::Hand(p as u8)).next() {
            return SELL + k;
        }
        for (i, &(from, to)) in SWAPS.iter().enumerate() {
            let g = &s.seats[p].goods;
            if s.tracks[to] < TOP && g[from] >= SWAP && g[to] + g[from] / SWAP >= WORK_COST[to] {
                return TRADE + i;
            }
        }
    }
    PASS
}
