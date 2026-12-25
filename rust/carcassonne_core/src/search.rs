//! Thinking ahead: the likeliest moves are each followed for a round of the table in
//! many futures (the tiles still to come, reshuffled), the network playing everyone,
//! and the network judges where the mover stands after its next turn.

use std::time::{Duration, Instant};

use crate::net::{Cache, Net};
use crate::players::{moves, net_move, play, total, value, Move};
use crate::rng::Rng;
use crate::state::State;

#[derive(Clone, Copy, Debug)]
pub struct Depth {
    /// Moves followed.
    pub top: usize,
    /// Futures per move; every move meets the same ones.
    pub sims: usize,
    /// The mover's own later turns in each.
    pub rounds: usize,
}

/// The mover's result after one future.
fn follow(net: &Net, start: &State, p: usize, seed: u64, rounds: usize, c: &mut Cache) -> (f32, f32) {
    let mut s = start.clone();
    s.reshuffle(&mut Rng(seed));
    let mut own = 0;
    if !s.is_over() {
        s.draw();
    }
    while !s.is_over() {
        let ms = moves(&s);
        let k = net_move(net, &s, &ms, c);
        if s.turn == p {
            own += 1;
            if own == rounds {
                return value(net, &ms[k].after, p, c);
            }
        }
        play(&mut s, &ms[k]);
    }
    (s.placing()[p], crate::players::margin_target(&s, p))
}

/// Better values for the moves in `values` (the network's): those followed get their
/// average result. Stops early, evenly, when `limit` has passed. Returns the moves followed
/// (none if there was nothing to compare or no time).
pub fn deepen(net: &Net, s: &State, ms: &[Move], values: &mut [(f32, f32)], d: Depth, rng: &mut Rng, c: &mut Cache,
              limit: Option<Duration>) -> Vec<usize> {
    let t0 = Instant::now();
    let mut order: Vec<usize> = (0..ms.len()).collect();
    order.sort_by(|&a, &b| total(values[b]).total_cmp(&total(values[a])));
    order.truncate(d.top);
    if order.len() < 2 || ms[order[0]].after.is_over() {
        return Vec::new();
    }
    let mut sum = vec![(0.0f32, 0.0f32); order.len()];
    let mut n = 0;
    while n < d.sims && !limit.is_some_and(|l| t0.elapsed() > l) {
        let seed = rng.next();
        for (q, &i) in sum.iter_mut().zip(&order) {
            let v = follow(net, &ms[i].after, s.turn, seed, d.rounds, c);
            *q = (q.0 + v.0, q.1 + v.1);
        }
        n += 1;
    }
    if n == 0 {
        return Vec::new();
    }
    // moves not followed drop by as much as the last one that was, and stay below it
    let last = *order.last().unwrap();
    let found: Vec<(f32, f32)> = sum.iter().map(|q| (q.0 / n as f32, q.1 / n as f32)).collect();
    let floor = found.iter().map(|&v| total(v)).fold(f32::INFINITY, f32::min);
    let old = total(values[last]);
    for (i, v) in values.iter_mut().enumerate() {
        match order.iter().position(|&o| o == i) {
            Some(k) => *v = found[k],
            None => v.0 += floor - old - 1e-4,
        }
    }
    order
}

/// How a seat stands: the network's (placing, margin) and the tiles left when it last
/// moved, or its share of first place and -1 once the game is over.
pub type Standing = [f32; 3];

/// Where every seat stands after `turns` more turns from `after`, a position `p` has just
/// moved to: the tiles still to come reshuffled from `seed`, the network playing everyone.
/// A seat that hasn't moved by then has zeros.
pub fn outlook(net: &Net, after: &State, p: usize, turns: usize, seed: u64, c: &mut Cache) -> Vec<Standing> {
    let mut s = after.clone();
    s.reshuffle(&mut Rng(seed));
    let mut out = vec![[0.0; 3]; s.n];
    let mut stands = |t: &State, q: usize, c: &mut Cache| {
        let v = value(net, t, q, c);
        out[q] = [v.0, v.1, t.tiles_left() as f32];
    };
    if turns < s.n && !s.is_over() {
        stands(&s, p, c);
    }
    if !s.is_over() {
        s.draw();
    }
    for t in 0..turns {
        if s.is_over() {
            break;
        }
        let ms = moves(&s);
        let k = net_move(net, &s, &ms, c);
        if t + s.n >= turns && !ms[k].after.is_over() {
            stands(&ms[k].after, s.turn, c);
        }
        play(&mut s, &ms[k]);
    }
    if s.is_over() { firsts(&s) } else { out }
}

/// Each seat's share of first place in a finished game; level players split it.
pub fn firsts(s: &State) -> Vec<Standing> {
    let score = &s.score[..s.n];
    let top = score.iter().max().unwrap();
    let level = score.iter().filter(|&x| x == top).count() as f32;
    score.iter().map(|x| [if x == top { 1.0 / level } else { 0.0 }, 0.0, -1.0]).collect()
}

/// One game of the network's: how the mover stood after every turn, each with the share
/// of first place it got in the end. For turning the first into the second.
pub fn trace(net: &Net, players: usize, seed: u64, c: &mut Cache) -> Vec<[f32; 4]> {
    let mut s = State::deal(seed, players);
    let mut seen: Vec<(usize, Standing)> = Vec::with_capacity(72);
    while !s.is_over() {
        let ms = moves(&s);
        let k = net_move(net, &s, &ms, c);
        let t = &ms[k].after;
        if !t.is_over() {
            let v = value(net, t, s.turn, c);
            seen.push((s.turn, [v.0, v.1, t.tiles_left() as f32]));
        }
        play(&mut s, &ms[k]);
    }
    let end = firsts(&s);
    seen.into_iter().map(|(p, v)| [v[0], v[1], v[2], end[p][0]]).collect()
}
