//! Whole games without Python, for tests and benchmarks.

use crate::bots::{act, Bot};
use crate::rng::Rng;
use crate::state::State;

/// Answer at random until the game is over; returns the number of questions asked.
pub fn play_random(s: &mut State, rng: &mut Rng) -> u32 {
    let mut n = 0;
    while !s.is_over() {
        let m = s.legal();
        let a = m.nth(rng.below(m.count() as usize) as u32).expect("a legal answer");
        s.apply(a).expect("legal");
        n += 1;
    }
    n
}

/// A bot for each seat to the end; returns the number of questions asked.
pub fn play_bots(s: &mut State, bots: &[Bot], rng: &mut Rng) -> u32 {
    let mut n = 0;
    while let Some(p) = s.to_act() {
        let a = act(bots[p as usize], s, p, rng).expect("a question");
        s.apply_for(p, a).expect("legal");
        n += 1;
    }
    n
}
