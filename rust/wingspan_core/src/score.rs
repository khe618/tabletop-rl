//! Goals, bonus cards and the final score.

use crate::data::{data, Condition, Count, Scoring};
use crate::state::State;

pub const CATEGORIES: [&str; 6] = ["birds", "bonus_cards", "goals", "eggs", "cached_food", "tucked_cards"];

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
        let n = [self.goal_count(0, self.goals[r]), self.goal_count(1, self.goals[r])];
        let pts = data().goal_points[r];
        for p in 0..2 {
            let (mine, theirs) = (n[p], n[1 - p]);
            self.goal_points[p][r] = match mine.cmp(&theirs) {
                _ if mine == 0 => 0,
                std::cmp::Ordering::Greater => pts.first,
                std::cmp::Ordering::Equal => pts.tied,
                std::cmp::Ordering::Less => pts.second,
            };
        }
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
    pub fn winners(&self) -> [bool; 2] {
        let key = |p: u8| (self.total(p), self.food[p as usize].iter().map(|&n| n as u16).sum::<u16>());
        let (a, b) = (key(0), key(1));
        [a >= b, b >= a]
    }

    /// Training rewards, as `placement_rewards` + `margin_rewards` in
    /// `tabletop_rl/rl/env.py`: 1 for the winner, -1 for the loser, 0 each if
    /// shared, and `coef` per point of the margin, up to `clip` points.
    pub fn rewards(&self, coef: f64, clip: f64) -> [f32; 2] {
        let place = match self.winners() {
            [true, false] => 1.0f32,
            [false, true] => -1.0,
            _ => 0.0,
        };
        let margin = coef * (self.total(0) as f64 - self.total(1) as f64).clamp(-clip, clip);
        [place + margin as f32, -place - margin as f32]
    }
}
