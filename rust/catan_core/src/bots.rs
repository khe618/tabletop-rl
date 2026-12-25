//! Scripted bots, for the first opponents and to measure against.
//!
//! - `random`: any legal action.
//! - `builder`: works towards whatever it is closest to paying for, plays its development cards,
//!   and trades with the bank only.
//! - `trader`: the same, but it also makes offers and takes good ones.

use crate::board::*;
use crate::obs::{guess, missing, reach, FAR};
use crate::rng::Rng;
use crate::state::*;

pub const BOT_NAMES: [&str; 3] = ["random", "builder", "trader"];

pub fn act(bot: usize, s: &State, rng: &mut Rng) -> usize {
    if bot == 0 {
        let all = s.legal();
        return all[rng.below(all.len())];
    }
    let p = s.actor;
    let have = &s.hand[p];
    let best = |acts: std::ops::Range<usize>, worth: &dyn Fn(usize) -> i32| {
        acts.clone().filter(|&a| s.is_legal(a)).max_by_key(|&a| (worth(a - acts.start), a)).unwrap()
    };
    match s.phase {
        Phase::Place => best(A_HOUSE..A_CITY, &|i| site(s, p, i)),
        Phase::Lay | Phase::Free => {
            let to = target(s, p, true);
            best(A_ROAD..A_ROBBER, &|e| towards(s, p, e, to))
        }
        Phase::Roll => {
            if s.is_legal(A_PLAY + KNIGHT) && harm(s, p, s.robber) < 0 { A_PLAY + KNIGHT } else { A_ROLL }
        }
        Phase::Main => day(bot, s, p),
        Phase::Discard => {
            let extra = spare(have, &goal(s, p).0);
            best(A_RES..A_ROLL, &|r| 10 * i32::from(extra[r]) + i32::from(have[r]))
        }
        Phase::Robber => best(A_ROBBER..A_STEAL, &|h| harm(s, p, h)),
        Phase::Steal => best(A_STEAL..A_RES, &|k| {
            let q = (p + 1 + k) % s.n;
            4 * i32::from(s.open_points(q)) + i32::from(count(&s.hand[q]))
        }),
        Phase::Plenty => {
            let need = goal(s, p).0;
            best(A_RES..A_ROLL, &|r| 10 * i32::from(need[r].saturating_sub(have[r])) - i32::from(have[r]))
        }
        Phase::Monopoly => A_RES + loot(s, p).1,
        Phase::Offer => {
            let extra = spare(&goal(s, p).0, have);
            let want = (0..RES).filter(|&r| extra[r] > 0 && s.is_legal(A_GET + r)).max_by_key(|&r| extra[r]);
            match want {
                Some(r) if count(&s.get) == 0 => A_GET + r,
                _ if s.is_legal(A_PROPOSE) => A_PROPOSE,
                _ => A_CANCEL,
            }
        }
        Phase::Answer => if bot == 2 && fair(s, p) { A_YES } else { A_NO },
        // the partner further behind
        Phase::Pick => best(A_PICK..A_END, &|k| -i32::from(s.open_points((p + 1 + k) % s.n))),
    }
}

/// How good a corner is for a settlement: rolls that yield, new resources, and a harbor.
fn site(s: &State, p: usize, i: usize) -> i32 {
    let mut has = [false; RES];
    for j in (0..NODES).filter(|&j| s.house[j] == p as u8) {
        (0..RES).for_each(|r| has[r] |= s.board.yields[j][r] > 0);
    }
    let y = &s.board.yields[i];
    let new = (0..RES).filter(|&r| y[r] > 0 && !has[r]).count() as i32;
    2 * i32::from(count(y)) + 3 * new + i32::from(geo().node_harbor[i] != NONE)
}

/// The corner to build roads to; during the setup, from the last settlement.
fn target(s: &State, p: usize, far: bool) -> Option<usize> {
    let way = reach(s, p);
    let from = if far { 1 } else { 0 };
    let to = (0..NODES).filter(|&i| s.is_open(i) && way[i] >= from && way[i] < FAR);
    to.max_by_key(|&i| (site(s, p, i) - 5 * i32::from(way[i]), i))
}

/// How much nearer a road on `e` brings `to`.
fn towards(s: &State, p: usize, e: usize, to: Option<usize>) -> i32 {
    let Some(to) = to else { return 0 };
    let mut then = s.clone();
    then.road[e] = p as u8;
    -i32::from(reach(&then, p)[to])
}

/// What the robber on `h` costs the others, the leader above all, less what it costs `p`.
fn harm(s: &State, p: usize, h: usize) -> i32 {
    let n = i32::from(pips(s.board.token[h]));
    geo().hex_nodes[h].iter().filter(|&&i| s.house[i] != NONE).map(|&i| {
        let (q, k) = (s.house[i] as usize, 1 + i32::from(s.city[i]));
        let some = i32::from(count(&s.hand[q]) > 0);
        if q == p { -20 * n * k } else { (n * k + 2 * some) * (2 + i32::from(s.open_points(q))) }
    }).sum()
}

/// Cards that Monopoly would bring, about, and of which resource: a lacking one.
fn loot(s: &State, p: usize) -> (f32, usize) {
    let (all, need) = (guess(s, p), goal(s, p).0);
    let take = |r: usize| (0..s.n).filter(|&q| q != p).map(|q| all[q][r]).sum::<f32>();
    let worth = |r: usize| take(r) + if need[r] > s.hand[p][r] { 1.0 } else { 0.0 };
    let r = (0..RES).max_by(|&a, &b| worth(a).total_cmp(&worth(b))).unwrap();
    (take(r), r)
}

fn spare(have: &Cards, need: &Cards) -> Cards {
    std::array::from_fn(|r| have[r].saturating_sub(need[r]))
}

/// What to save for, and the action it is for.
fn goal(s: &State, p: usize) -> (Cards, usize) {
    let have = &s.hand[p];
    let (houses, cities, roads) = s.built(p);
    let mut all: Vec<(Cards, usize, i32)> = Vec::new();
    if s.turns > 0 {
        let ready = (0..NODES).filter(|&i| s.is_open(i) && s.has_road_at(p, i)).max_by_key(|&i| (site(s, p, i), i));
        if let Some(i) = ready.filter(|_| houses < SETTLEMENTS) {
            all.push((SETTLEMENT_COST, A_HOUSE + i, 8));
        } else if let Some(to) = target(s, p, true).filter(|_| roads < ROADS && houses < SETTLEMENTS) {
            let e = (0..EDGES).filter(|&e| s.road_fits(p, e)).max_by_key(|&e| (towards(s, p, e, Some(to)), e));
            all.extend(e.map(|e| (ROAD_COST, A_ROAD + e, 5)));
        }
        let mine = (0..NODES).filter(|&i| s.house[i] == p as u8 && !s.city[i]);
        if let Some(i) = mine.max_by_key(|&i| (count(&s.board.yields[i]), i)).filter(|_| cities < CITIES) {
            all.push((CITY_COST, A_CITY + i, 9));
        }
        if s.deck.iter().any(|&n| n > 0) {
            all.push((DEV_COST, A_BUY, 4));
        }
    }
    let best = all.into_iter().max_by_key(|(c, a, worth)| (worth - 3 * i32::from(missing(have, c)), *a));
    best.map_or(([0; RES], A_END), |(c, a, _)| (c, a))
}

fn day(bot: usize, s: &State, p: usize) -> usize {
    let (need, a) = goal(s, p);
    if s.is_legal(a) && a != A_END {
        return a;
    }
    let have = &s.hand[p];
    let (extra, lack) = (spare(have, &need), spare(&need, have));
    let can = |k: usize| s.is_legal(A_PLAY + k);
    if can(PLENTY) && (1..=2).contains(&count(&lack)) {
        return A_PLAY + PLENTY;
    }
    if can(MONOPOLY) && loot(s, p).0 >= 3.0 {
        return A_PLAY + MONOPOLY;
    }
    if can(ROAD_BUILDING) {
        return A_PLAY + ROAD_BUILDING;
    }
    if can(KNIGHT) && (harm(s, p, s.robber) < 0 || s.dev[p][KNIGHT] + s.played[p][KNIGHT] >= 3) {
        return A_PLAY + KNIGHT;
    }
    let mut gives: Vec<usize> = (0..RES).filter(|&r| extra[r] > 0).collect();
    gives.sort_by_key(|&r| std::cmp::Reverse(extra[r]));
    let wanted = (0..RES).filter(|&r| lack[r] > 0).max_by_key(|&r| lack[r]);
    if let Some(want) = wanted {
        for &give in &gives {
            if extra[give] >= s.rate(p, give) && s.is_legal(A_BANK + pair_index(give, want)) {
                return A_BANK + pair_index(give, want);
            }
        }
        if bot == 2 {
            let mut one = ([0; RES], [0; RES]);
            one.1[want] = 1;
            for &give in &gives {
                one.0 = [0; RES];
                one.0[give] = 1;
                if s.is_legal(A_GIVE + give) && !s.made.contains(&one) {
                    return A_GIVE + give;
                }
            }
        }
    }
    A_END
}

/// Take an offer that brings the goal closer, or more cards, but not from someone about to win.
fn fair(s: &State, p: usize) -> bool {
    if s.open_points(s.turn) + 2 >= WIN {
        return false;
    }
    let need = goal(s, p).0;
    let then: Cards = std::array::from_fn(|r| s.hand[p][r] + s.give[r] - s.get[r]);
    let (now, after) = (missing(&s.hand[p], &need), missing(&then, &need));
    after < now || (after == now && count(&s.give) > count(&s.get))
}
