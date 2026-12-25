//! Scripted bots, for the first opponents and to measure against.
//!
//! - `random`: any legal action.
//! - `settler`: works towards whatever it is closest to paying for, and swaps with the
//!   mainland only.
//! - `merchant`: the same, but it also makes offers and takes good ones.

use crate::chart::*;
use crate::rng::Rng;
use crate::state::*;

pub const BOT_NAMES: [&str; 3] = ["random", "settler", "merchant"];

pub fn act(bot: usize, s: &State, rng: &mut Rng) -> usize {
    if bot == 0 {
        let all = s.legal();
        return all[rng.below(all.len())];
    }
    let p = s.actor;
    match s.phase {
        Phase::Place => (0..ISLES).filter(|&i| s.is_legal(i)).max_by_key(|&i| (site(s, p, i), i)).unwrap(),
        Phase::Day => day(bot, s, p),
        Phase::Answer => if bot == 2 && fair(s, p) { YES } else { NO },
        // the partner further behind
        Phase::Pick => PICK + usize::from(s.score((p + 1) % N) > s.score((p + 2) % N)),
        Phase::Toll | Phase::Store => {
            let spare = spare(&s.goods[p], &goal(s, p).0);
            GOOD + (0..GOODS).filter(|&g| s.goods[p][g] > 0).max_by_key(|&g| (spare[g], g)).unwrap()
        }
    }
}

/// How good a place for a house is: how often it yields, renown, and goods it would add.
fn site(s: &State, p: usize, i: usize) -> i32 {
    let new = !(0..ISLES).any(|j| s.good[j] == s.good[i] && s.has_house(p, j));
    let near: i32 = lanes_of(i).filter(|&(_, j)| s.room(j) == ROOM).count() as i32;
    2 * i32::from(s.pips(i)) + 4 * i32::from(new) + near + 3 * i32::from(s.room(i) == ROOM)
}

fn spare(have: &Goods, need: &Goods) -> Goods {
    std::array::from_fn(|g| have[g].saturating_sub(need[g]))
}

/// What to save for, and the action it is for.
fn goal(s: &State, p: usize) -> (Goods, usize) {
    let have = &s.goods[p];
    let mut all: Vec<(Goods, usize, i32)> = Vec::new();
    let open = |i: usize| s.room(i) > 0 && !s.has_house(p, i);
    let reach: Vec<usize> = (0..ISLES).filter(|&i| open(i) && s.way(p, i).is_some()).collect();
    if let Some(&i) = reach.iter().max_by_key(|&&i| (site(s, p, i), i)) {
        all.push((HOUSE_COST, SETTLE + i, 5));
    }
    let lane = |l: usize| {
        let (a, b) = LANE[l];
        let to = if s.has_house(p, a) { b } else { a };
        (s.ferry[l] == NONE && (s.has_house(p, a) || s.has_house(p, b)) && open(to) && s.way(p, to).is_none()).then(|| site(s, p, to))
    };
    if reach.len() < 2 {
        if let Some((_, l)) = (0..LANES).filter_map(|l| lane(l).map(|x| (x, l))).max() {
            all.push((FERRY_COST, FERRY + l, if reach.is_empty() { 4 } else { 0 }));
        }
    }
    let mine = (0..ISLES).filter(|&i| s.has_house(p, i) && s.light[i] == NONE);
    if let Some(i) = mine.max_by_key(|&i| s.pips(i)) {
        all.push((LIGHT_COST, LIGHT + i, 5));
    }
    for (k, &o) in s.orders.iter().enumerate().filter(|x| *x.1 != NONE) {
        all.push((ORDER[o as usize].needs, FILL + k, 2 * i32::from(ORDER[o as usize].worth) - 2));
    }
    let lack = |c: &Goods| (0..GOODS).map(|g| i32::from(c[g].saturating_sub(have[g]))).sum::<i32>();
    let best = all.into_iter().max_by_key(|(c, a, worth)| (worth - 3 * lack(c), *a));
    best.map_or(([0; GOODS], END), |(c, a, _)| (c, a))
}

fn day(bot: usize, s: &State, p: usize) -> usize {
    let (need, a) = goal(s, p);
    if s.is_legal(a) {
        return a;
    }
    let have = &s.goods[p];
    let (extra, lack) = (spare(have, &need), spare(&need, have));
    let wanted: Vec<usize> = (0..GOODS).filter(|&g| lack[g] > 0).collect();
    let mut gives: Vec<usize> = (0..GOODS).filter(|&g| extra[g] > 0).collect();
    gives.sort_by_key(|&g| std::cmp::Reverse(extra[g]));
    if bot == 2 {
        for d in 0..2 {
            for &give in gives.iter().filter(|&&g| extra[g] > d as u8) {
                for &get in &wanted {
                    let a = OFFER + d * PAIRS + pair_index(give, get);
                    if s.is_legal(a) {
                        return a;
                    }
                }
            }
        }
    }
    for &give in &gives {
        if let Some(&get) = wanted.first().filter(|_| !s.mailed && extra[give] >= s.rate(p, give)) {
            return BANK + pair_index(give, get);
        }
    }
    END
}

/// Take an offer that brings the goal closer, or more goods, but not from someone about to win.
fn fair(s: &State, p: usize) -> bool {
    let (o, need) = (s.offer.unwrap(), goal(s, p).0);
    if s.score(s.turn) + 4 > TARGET {
        return false;
    }
    let mut then = s.goods[p];
    then[o.get] -= o.gets;
    then[o.give] += o.gives;
    let lack = |h: &Goods| count(&spare(&need, h));
    let (now, after) = (lack(&s.goods[p]), lack(&then));
    after < now || (after == now && o.gives > o.gets)
}
