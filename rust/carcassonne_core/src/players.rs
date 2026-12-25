//! Ways to choose a move: scripted bots and the network, both by looking at every
//! position the drawn tile can lead to.

use crate::net::{Cache, Net};
use crate::obs::{encode, Encoded};
use crate::rng::Rng;
use crate::state::{Phase, State};
use crate::tiles::{MAX_SEGS, FIELD, N_TILES};

pub const BOT_NAMES: [&str; 3] = ["planner", "greedy", "random"];
/// How much the margin counts beside the placing when moves are compared.
pub const MARGIN: f32 = 0.3;

#[derive(Clone, Copy, PartialEq, Debug)]
pub enum Bot {
    Planner,
    Greedy,
    Random,
}

impl Bot {
    pub fn parse(s: &str) -> Option<Bot> {
        BOT_NAMES.iter().position(|b| *b == s).map(|i| [Bot::Planner, Bot::Greedy, Bot::Random][i])
    }
}

/// A whole turn from here: the action that lays the tile (or `usize::MAX` if it is
/// down already), the settling action, and the position after both.
pub struct Move {
    pub lay: usize,
    pub settle: usize,
    pub after: Box<State>,
}

/// Every way to finish the turn. The next tile isn't drawn in `after`, except that
/// nothing is left to draw the game has ended.
pub fn moves(s: &State) -> Vec<Move> {
    let mut out = Vec::with_capacity(64);
    let mut settle = |lay: usize, t: &State| {
        for a in std::iter::once(0).chain((0..MAX_SEGS).filter(|&g| t.can_settle(g)).map(|g| g + 1)) {
            let mut after = Box::new(t.clone());
            after.settle(a.checked_sub(1));
            if after.tiles_left() == 0 {
                after.draw();
            }
            out.push(Move { lay, settle: a, after });
        }
    };
    match s.phase {
        Phase::Lay => {
            for (i, place) in s.places().into_iter().enumerate() {
                let mut t = s.clone();
                t.record = false;
                t.lay(place);
                settle(i, &t);
            }
        }
        Phase::Settle => settle(usize::MAX, s),
        Phase::Over => {}
    }
    out
}

/// What the final margin counts for, as the network's second output.
pub fn margin_target(s: &State, p: usize) -> f32 {
    (s.margin(p) as f32 / 50.0).clamp(-1.0, 1.0)
}

/// (placing, margin) of `s` for `p`, which just moved.
pub fn value(net: &Net, s: &State, p: usize, c: &mut Cache) -> (f32, f32) {
    if s.is_over() { (s.placing()[p], margin_target(s, p)) } else { net.eval(&encode(s, p), c) }
}

pub fn total(v: (f32, f32)) -> f32 {
    v.0 + MARGIN * v.1
}

/// The planner's estimate: expected points against the others', what meeples in hand are
/// worth, and what a field costs early on, since meeples there never come home. The
/// numbers are from a small random search against the greedy bot.
fn plan(e: &Encoded, s: &State, p: usize) -> f32 {
    let left = s.tiles_left() as f32 / N_TILES as f32;
    let shape = |d: usize| {
        let q = (p + d) % s.n;
        let hand = 10.0 * (1.0 - (-0.39 * s.supply[q] as f32).exp()) * (2.0 * left).min(1.0);
        let grazing = s.meeples.iter().filter(|m| m.seat as usize == q && s.feat(m.node as usize).kind == FIELD);
        e.expect[d] + hand - 10.5 * left * grazing.count() as f32
    };
    shape(0) + 0.2 * s.score[p] as f32 - 0.7 / (s.n - 1) as f32 * (1..s.n).map(shape).sum::<f32>()
}

fn best(scores: impl Iterator<Item = f32>) -> usize {
    scores.enumerate().fold((0, f32::NEG_INFINITY), |b, (i, v)| if v > b.1 { (i, v) } else { b }).0
}

pub fn bot_move(bot: Bot, s: &State, ms: &[Move], rng: &mut Rng) -> usize {
    let p = s.turn;
    let mut by = |f: &dyn Fn(&State) -> f32| {
        best(ms.iter().map(|m| f(&m.after) + 1e-3 * rng.unit()).collect::<Vec<_>>().into_iter())
    };
    match bot {
        Bot::Random => rng.below(ms.len()),
        // points now and if the game ended here
        Bot::Greedy => by(&|t| {
            let held: i32 = t.meeples.iter().filter(|m| m.seat as usize == p)
                .map(|m| { let r = t.find(m.node as usize); if t.feat(r).leads(p) { t.worth(r) } else { 0 } }).sum();
            (t.score[p] + held) as f32 + 0.5 * t.supply[p] as f32
        }),
        Bot::Planner => by(&|t| if t.is_over() { t.margin(p) as f32 } else { plan(&encode(t, p), t, p) }),
    }
}

pub fn net_move(net: &Net, s: &State, ms: &[Move], c: &mut Cache) -> usize {
    best(ms.iter().map(|m| total(value(net, &m.after, s.turn, c))))
}

/// Play turn `m` in `s`, and draw.
pub fn play(s: &mut State, m: &Move) {
    if m.lay != usize::MAX {
        let place = s.places()[m.lay];
        s.lay(place);
    }
    s.settle(m.settle.checked_sub(1));
    s.draw();
}
