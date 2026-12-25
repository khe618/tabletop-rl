//! Scripted players. The planner counts what a pane brings by the end of the day and puts it
//! where the open cells stay in one piece; the simple one buys the most glass it can.

use crate::glass::GLASS;
use crate::obs::Facts;
use crate::rng::Rng;
use crate::state::{bells_after, State, END, FIRST_PLACE, JEWELS, NOBODY, NOTHING, OPEN_COST, REACH};

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Bot {
    Random,
    Simple,
    Planner,
}

pub const BOT_NAMES: [&str; 3] = ["planner", "simple", "random"];

impl Bot {
    pub fn parse(name: &str) -> Option<Self> {
        match name {
            "planner" => Some(Bot::Planner),
            "simple" => Some(Bot::Simple),
            "random" => Some(Bot::Random),
            _ => None,
        }
    }
}

/// How well the open cells of a window hang together; higher is better.
fn tidy(filled: u128, square: bool) -> i32 {
    Facts::of(filled).tidy(square)
}

fn best(xs: impl Iterator<Item = (usize, i32)>, rng: &mut Rng) -> usize {
    let (mut top, mut n) = ((0, i32::MIN), 0);
    for x in xs {
        if x.1 > top.1 {
            (top, n) = (x, 1);
        } else if x.1 == top.1 {
            n += 1;
            if rng.below(n) == 0 {
                top = x;
            }
        }
    }
    top.0
}

pub fn act(bot: Bot, s: &State, rng: &mut Rng) -> usize {
    let legal = s.legal();
    if bot == Bot::Random {
        return legal[rng.below(legal.len())];
    }
    let p = s.seat();
    if s.hand != NOTHING {
        let places = &GLASS[s.hand as usize].places;
        let square = bot == Bot::Planner && s.square == NOBODY;
        return best(legal.iter().map(|&a| (a, tidy(s.filled[p] | places[a - FIRST_PLACE].mask, square))), rng);
    }
    let worth = |a: usize| {
        if a == 0 {
            return 0;
        }
        let g = &GLASS[s.rack()[a - 1] as usize];
        if bot == Bot::Simple {
            return i32::from(g.size);
        }
        // points by the end of the day; time is money, since waiting pays a coin an hour
        let to = (s.hour[p] + g.time).min(END);
        let jewel = JEWELS.get(s.jewels as usize).is_some_and(|&j| to >= j);
        let bells = bells_after(s.hour[p]) as i32;
        let fill = i32::from(OPEN_COST) * i32::from(g.size) + i32::from(g.suns) * bells;
        fill - i32::from(g.cost) - i32::from(to - s.hour[p]) + 2 * i32::from(jewel) + i32::from(to <= s.hour[1 - p])
    };
    debug_assert!(legal.iter().all(|&a| a <= REACH));
    best(legal.iter().map(|&a| (a, worth(a))), rng)
}
