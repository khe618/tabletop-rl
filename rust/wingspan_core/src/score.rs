//! Goals, bonus cards and the final score.

use crate::data::{data, Condition, Count, Scoring};
use crate::state::{State, MAX_PLAYERS};

pub const CATEGORIES: [&str; 6] = ["birds", "bonus_cards", "goals", "eggs", "cached_food", "tucked_cards"];

/// What a count of `mine` earns among `counts`: players who tie share the points
/// of the places they take up, rounded down.
fn goal_share(r: usize, counts: &[u8; MAX_PLAYERS], mine: u8) -> u8 {
    let ahead = counts.iter().filter(|&&x| x > mine).count();
    let level = counts.iter().filter(|&&x| x == mine).count();
    data().goal_points[r][ahead..ahead + level].iter().sum::<u8>() / level as u8
}

impl State {
    /// How much of a goal's item `p` has.
    pub fn goal_count(&self, p: u8, goal: u8) -> u8 {
        let count = &self.count[p as usize];
        let eggs_in = |h: u8| (0..5).map(|c| self.at(p, h * 5 + c).eggs).sum::<u8>();
        let nesting = |n: u8| self.places(p).filter(move |&s| self.bird_at(p, s).is_some_and(|b| b.nests(n)));
        match data().goals[goal as usize].count {
            Count::Birds { habitat: Some(h) } => count[h as usize],
            Count::Birds { habitat: None } => count.iter().sum(),
            Count::EggsIn(h) => eggs_in(h),
            Count::EggsOn(n) => nesting(n).map(|s| self.at(p, s).eggs).sum(),
            Count::BirdsWithEggs(n) => nesting(n).filter(|&s| self.at(p, s).eggs > 0).count() as u8,
            Count::EggSets => (0..3).map(eggs_in).min().unwrap_or(0),
        }
    }

    /// Points for the round just played (rulings 53 and 54).
    pub(crate) fn score_goal(&mut self) {
        let r = self.round as usize;
        let points = self.goal_places(r);
        self.seats().for_each(|p| self.goal_points[p as usize][r] = points[p as usize]);
    }

    /// The points each player would get if the goal of round `r` were scored now.
    pub fn goal_places(&self, r: usize) -> [u8; MAX_PLAYERS] {
        let mut n = [0; MAX_PLAYERS];
        self.seats().for_each(|p| n[p as usize] = self.goal_count(p, self.goals[r]));
        std::array::from_fn(|p| if n[p] == 0 { 0 } else { goal_share(r, &n, n[p]) })
    }

    /// How much `p` has of what a bonus card counts.
    pub fn bonus_count(&self, p: u8, card: u8) -> u8 {
        match data().bonus[card as usize].condition {
            Condition::Birds(set) => self.places(p).filter(|&s| set.has(self.at(p, s).bird)).count() as u8,
            Condition::EggsAtLeast(e) => self.places(p).filter(|&s| self.at(p, s).eggs >= e).count() as u8,
            Condition::FewestBirdsHabitat => *self.count[p as usize].iter().min().unwrap_or(&0),
            Condition::CardsInHand => self.hand[p as usize].len() as u8,
        }
    }

    pub fn bonus_points(&self, p: u8, card: u8) -> u8 {
        let n = self.bonus_count(p, card);
        match data().bonus[card as usize].scoring {
            Scoring::PerBird(pts) => n * pts,
            Scoring::Tiers(t) => t.iter().rev().find(|(min, _)| n >= *min).map_or(0, |(_, pts)| *pts),
        }
    }

    /// Points by `CATEGORIES`. In a running game: what they would be now, with
    /// the goals of the rounds already over.
    pub fn score(&self, p: u8) -> [u16; 6] {
        let mut out = [0; 6];
        for s in self.places(p) {
            let x = self.at(p, s);
            out[0] += data().birds[x.bird as usize].points as u16;
            out[3] += x.eggs as u16;
            out[4] += x.cached as u16;
            out[5] += x.tucked as u16;
        }
        let cards = self.bonus[p as usize];
        out[1] = (0..32u8).filter(|c| cards >> c & 1 == 1).map(|c| self.bonus_points(p, c) as u16).sum();
        out[2] = self.goal_points[p as usize].iter().map(|&x| x as u16).sum();
        out
    }

    pub fn total(&self, p: u8) -> u16 {
        self.score(p).iter().sum()
    }

    /// Who has won: more points, then more unused food; a full tie is shared (ruling 57).
    pub fn winners(&self) -> Vec<bool> {
        let keys = self.standing();
        let best = keys.iter().max().copied();
        keys.iter().map(|k| Some(*k) == best).collect()
    }

    /// Points and unused food of each player: the higher, the better the place.
    pub fn standing(&self) -> Vec<(u16, u16)> {
        let food = |p: u8| self.food[p as usize].iter().map(|&n| n as u16).sum::<u16>();
        self.seats().map(|p| (self.total(p), food(p))).collect()
    }

    /// Training rewards, as `placement_rewards` + `margin_rewards` in
    /// `tabletop_rl/rl/env.py`: from 1 for the winner down to -1 for the last, even
    /// steps between, ties sharing their places; and `coef` per point ahead of (or
    /// behind) the best of the others, up to `clip` points.
    pub fn rewards(&self, coef: f64, clip: f64) -> Vec<f32> {
        let keys = self.standing();
        let n = keys.len();
        let one = |p: usize| {
            let above = keys.iter().filter(|k| **k > keys[p]).count();
            let level = keys.iter().filter(|k| **k == keys[p]).count();
            // the middle of the places taken up
            let place = 1.0 - (2 * above + level - 1) as f64 / (n - 1) as f64;
            let best = (0..n).filter(|&q| q != p).map(|q| keys[q].0).max().unwrap_or(0);
            let margin = coef * (keys[p].0 as f64 - best as f64).clamp(-clip, clip);
            place as f32 + margin as f32
        };
        (0..n).map(one).collect()
    }
}
