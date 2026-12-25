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
