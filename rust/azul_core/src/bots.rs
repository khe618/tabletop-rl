//! The scripted bots. They look only at their own board and one turn ahead.
//!
//! - `planner`: rates the board each move leaves: points when the round ends, how far the
//!   unfinished lines are, and progress towards the bonuses.
//! - `simple`: the most tiles into a line without dropping any, longer lines last.
//! - `random`: any legal move.

use crate::rng::Rng;
use crate::state::{
    column, has, parts, points_at, Seat, State, COLORS, COLOR_BONUS, COLUMN_BONUS, PENALTY, ROWS, ROW_BONUS, TO_FLOOR,
};

#[derive(Clone, Copy, PartialEq, Debug)]
pub enum Bot {
    Planner,
    Simple,
    Random,
}

pub const BOT_NAMES: [&str; 3] = ["planner", "simple", "random"];

impl Bot {
    pub fn parse(name: &str) -> Option<Bot> {
        [Bot::Planner, Bot::Simple, Bot::Random].into_iter().zip(BOT_NAMES).find(|x| x.1 == name).map(|x| x.0)
    }
}

/// The action of the seat to act.
pub fn act(bot: Bot, s: &State, rng: &mut Rng) -> usize {
    let legal = s.legal();
    if bot == Bot::Random {
        return legal[rng.below(legal.len())];
    }
    let me = &s.seats[s.turn];
    let rate = |a: usize| {
        let (source, color, line) = parts(a);
        let n = s.sources[source][color];
        let room = if line == TO_FLOOR { 0 } else { line as u8 + 1 - me.lines[line].n };
        let fallen = n.saturating_sub(room) + u8::from(source == 0 && s.marker);
        match bot {
            Bot::Simple => f32::from(n.min(room)) - 2.0 * f32::from(fallen) - 0.1 * f32::from(room - n.min(room)),
            _ => {
                let mut after = *me;
                if line != TO_FLOOR {
                    after.lines[line].color = color as u8;
                    after.lines[line].n += n.min(room);
                }
                after.n_floor = (after.n_floor + fallen).min(7);
                board(&after)
            }
        }
    };
    let mut best = (f32::NEG_INFINITY, legal[0]);
    for a in legal {
        let r = rate(a);
        if r > best.0 {
            best = (r, a);
        }
    }
    best.1
}

fn board(q: &Seat) -> f32 {
    let (w, gain) = q.tiled();
    let mut v = f32::from(gain - PENALTY[q.n_floor as usize]);
    for (r, l) in q.lines.iter().enumerate().filter(|&(r, l)| l.n > 0 && !q.full(r)) {
        let part = f32::from(l.n) / (r + 1) as f32;
        v += 0.7 * part * part * f32::from(points_at(&w, r, column(r, l.color as usize)));
    }
    let part = |n: usize| (n as f32 / 5.0).powi(2);
    v += w.iter().map(|r| f32::from(ROW_BONUS) * part(r.count_ones() as usize)).sum::<f32>();
    for c in 0..COLORS {
        v += f32::from(COLUMN_BONUS) * part((0..ROWS).filter(|&r| has(&w, r, c)).count());
        v += f32::from(COLOR_BONUS) * part((0..ROWS).filter(|&r| has(&w, r, column(r, c))).count());
    }
    v
}
