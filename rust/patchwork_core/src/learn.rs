//! What a trainer learns from: positions with what the search found, kept here in a few bytes
//! each and written out as numbers when they are drawn. Every time, both quilts are turned
//! or mirrored at random, which changes nothing about how good a position is.

use crate::patches::{turned, CELLS, PIECES};
use crate::obs::{obs_dim, observe, place_facts, Facts, FACTS};
use crate::rng::Rng;
use crate::state::{State, FIRST_PLACE, NOTHING};

/// Numbers per placement: the cells it fills, the open cells it touches, the facts.
pub const PLACE_DIM: usize = 2 * CELLS + FACTS;

pub struct Row {
    pub state: State,
    /// The improved policy over the legal actions, in order; empty if there wasn't a full search.
    pub policy: Vec<f32>,
    /// The game's result for the seat to act.
    pub result: f32,
    /// What the search thought the position was worth to it.
    pub value: f32,
}

/// Positions as numbers. The placements of all positions follow each other in `places`;
/// `of[i]` is the row that placement `i` belongs to.
#[derive(Default)]
pub struct Batch {
    pub obs: Vec<f32>,
    /// (rows, FIRST_PLACE): may this be chosen, and how often it should be.
    pub choices: Vec<bool>,
    pub choice_policy: Vec<f32>,
    pub places: Vec<f32>,
    pub of: Vec<i64>,
    pub place_policy: Vec<f32>,
    pub result: Vec<f32>,
    pub value: Vec<f32>,
}

impl Batch {
    /// `moves`: is the policy wanted? Positions without one get no placements.
    pub fn add(&mut self, row: &Row, turns: [usize; 2]) {
        let (s, at, i) = (&row.state, self.obs.len(), self.result.len());
        self.obs.resize(at + obs_dim(), 0.0);
        observe(s, s.seat(), turns, &mut self.obs[at..]);
        self.result.push(row.result);
        self.value.push(row.value);
        let at = self.choices.len();
        self.choices.resize(at + FIRST_PLACE, false);
        self.choice_policy.resize(at + FIRST_PLACE, 0.0);
        if row.policy.is_empty() {
            return;
        }
        let mut wanted = row.policy.iter().copied();
        if s.hand == NOTHING {
            s.each_legal(|a| {
                self.choices[at + a] = true;
                self.choice_policy[at + a] = wanted.next().unwrap();
            });
            return;
        }
        let filled = s.filled[s.seat()];
        let before = Facts::of(filled);
        for x in PIECES[s.hand as usize].places.iter().filter(|x| x.mask & filled == 0) {
            let at = self.places.len();
            self.places.resize(at + PLACE_DIM, 0.0);
            let out = &mut self.places[at..];
            x.cells.iter().for_each(|&c| out[turned(c as usize, turns[0])] = 1.0);
            let open = |c: &&u8| filled & crate::patches::bit(**c as usize) == 0;
            x.rim_cells.iter().filter(open).for_each(|&c| out[CELLS + turned(c as usize, turns[0])] = 1.0);
            place_facts(&before, filled, x, &mut out[2 * CELLS..]);
            self.of.push(i as i64);
            self.place_policy.push(wanted.next().unwrap());
        }
    }
}

/// The latest positions.
#[derive(Default)]
pub struct Memory {
    pub rows: Vec<Row>,
    next: usize,
}

impl Memory {
    pub fn add(&mut self, rows: Vec<Row>, most: usize) {
        for r in rows {
            if self.rows.len() < most {
                self.rows.push(r);
            } else {
                self.rows[self.next % most] = r;
            }
            self.next = (self.next + 1) % most;
        }
    }

    pub fn draw(&self, n: usize, rng: &mut Rng) -> Batch {
        let mut b = Batch::default();
        for _ in 0..n {
            let row = &self.rows[rng.below(self.rows.len())];
            b.add(row, [rng.below(8), rng.below(8)]);
        }
        b
    }
}
