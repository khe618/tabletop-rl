//! Scripted bots, for the first opponents and to measure against.
//!
//! - `random`: any legal action.
//! - `digger`: plays the first card it can that adds to its yields, and spends the rest on
//!   standing orders.
//! - `planner`: weighs what every card would bring in the years left against its price.

use crate::cards::*;
use crate::map::{map, near};
use crate::rng::Rng;
use crate::state::*;

pub const BOT_NAMES: [&str; 3] = ["random", "digger", "planner"];

/// In coins.
const WORTH: [f32; 6] = [1.0, 2.0, 3.0, 1.8, 1.0, 1.0];
const POINT: f32 = 5.0;
const DRAWN: f32 = 3.5;

fn worth(x: &Goods) -> f32 {
    (0..6).map(|i| f32::from(x[i]) * WORTH[i]).sum()
}

/// Years that will still end, more or less.
fn left(s: &State) -> f32 {
    let empty = f32::from(WARMTH + COVER + POOLS - s.warmth - s.cover - s.pools);
    empty / (2.5 + 0.5 * f32::from(s.year)).min(7.0)
}

fn of(s: &State, d: &Do, n: f32, marks: f32) -> f32 {
    let step = POINT + n;
    let tiles: f32 = d.tiles.iter().map(|t| match t {
        Tile::Pool if s.pools == POOLS => 0.0,
        Tile::Pool => step + 5.0,
        Tile::Grove => (if s.cover < COVER { step } else { 0.0 }) + POINT * 1.6,
        Tile::Village => POINT * 2.5,
    }).sum();
    worth(&d.get) + worth(&d.yields) * n + step * f32::from(d.warmth.min(WARMTH - s.warmth) + d.standing) + tiles + DRAWN * f32::from(d.draw) + marks * f32::from(d.mark)
}

/// What a card would bring its owner from now on, in coins.
pub fn value(s: &State, p: usize, k: usize) -> f32 {
    let (c, n) = (&CARDS[k], left(s));
    let mark = if let End::Markers(m) = c.end { POINT / f32::from(m) } else { 0.0 };
    let mut v = of(s, &c.now, n, 0.0) + POINT * f32::from(c.points) + mark.max(2.0) * f32::from(c.feed);
    if let Some((pay, d)) = &c.ability {
        v += (of(s, d, n, mark) - worth(pay)).max(0.0) * (n + 0.5) * 0.8;
    }
    if let Some((i, m)) = c.hit {
        v += 0.6 * WORTH[i] * f32::from(m);
    }
    v += of(s, &c.answer, n, mark) * match c.when {
        When::Never => 0.0,
        When::Play(_) => 0.5 * n,
        When::Mine(_) => 0.6 * n,
        When::Any(Tile::Pool) => f32::from(POOLS - s.pools),
        When::Any(_) => 0.7 * n,
    };
    if let Some((t, m, i)) = c.per {
        v += WORTH[i] * n * f32::from((s.tagged(p, t) as u8 + u8::from(c.has(t))) / m);
    }
    if let Some(m) = c.metal {
        v += n * f32::from(s.seats[p].yields[STONE] * m[0] + s.seats[p].yields[IRON] * m[1]) + 3.0;
    }
    if let Some((t, m)) = c.cheaper {
        v += f32::from(m) * n * if t.is_none() { 1.7 } else { 0.5 };
    }
    if let End::Tag(t, m) = c.end {
        v += POINT * (s.tagged(p, t) as f32 + f32::from(u8::from(c.has(t))) + 0.5 * n) / f32::from(m);
    }
    v
}

fn spot(s: &State, p: usize, t: Tile, c: usize) -> f32 {
    let b = &map().bonus[c];
    let mut v = 2.0 * f32::from(b.stone) + 3.0 * f32::from(b.iron) + 1.8 * f32::from(b.seed) + DRAWN * f32::from(b.card);
    for x in near(c) {
        v += match (s.tiles[x], t) {
            (Some((Tile::Pool, _)), _) => 2.0,
            (Some((Tile::Village, q)), Tile::Grove) => if q as usize == p { POINT } else { -POINT },
            (Some((Tile::Grove, _)), Tile::Village) => POINT,
            (None, Tile::Village) if !map().hollow[x] => 1.0,
            _ => 0.0,
        };
    }
    v
}

pub fn act(bot: usize, s: &State, rng: &mut Rng) -> usize {
    let all = s.legal();
    if bot == 0 {
        return all[rng.below(all.len())];
    }
    let (p, n) = (s.turn, left(s));
    let me = &s.seats[p];
    let best = |score: &dyn Fn(usize) -> f32| all.iter().map(|&a| (a, score(a))).max_by(|a, b| a.1.total_cmp(&b.1)).unwrap();
    let digger = bot == 1;
    match s.phase {
        Phase::Founder => return best(&|a| value(s, p, a - TAKE)).0,
        Phase::Research => {
            let score = |a: usize| {
                if a == DONE {
                    return 0.0;
                }
                let k = a - TAKE;
                let far = match CARDS[k].need {
                    Need::AtLeast(w, m) => f32::from(m.saturating_sub(s.gauge(w))),
                    _ => if s.needs_met(p, k) { 0.0 } else { 6.0 },
                };
                let fits = f32::from(me.goods[COIN] - CARD) + 10.0 - f32::from(s.cost(p, k)) * 0.5;
                (value(s, p, k) - f32::from(s.cost(p, k)) - 4.0 - 0.8 * far).min(fits)
            };
            return best(&score).0;
        }
        Phase::Sale | Phase::Pay(_) => return DONE,
        Phase::Tile(t) => return best(&|a| spot(s, p, t, a - PLACE)).0,
        Phase::Feed(_) => return best(&|a| if a == DONE { 0.0 } else { value(s, p, a - TAKE) }).0,
        // the one who has the most points of those who can lose something
        Phase::Target(..) => return best(&|a| s.score((p + 1 + a - TARGET) % s.n) as f32).0,
        Phase::Last => return all[0],
        Phase::Work => {}
    }
    // coins are worth little once there is no time left to use them
    let coin = if s.full() || n < 0.7 { 0.1 } else if n < 1.5 { 0.6 } else { 1.0 };
    let rich = f32::from(me.goods[COIN]) > 35.0;
    let score = |a: usize| -> f32 {
        match a {
            _ if a < USES => {
                let v = value(s, p, a) - coin * f32::from(s.cost(p, a));
                if digger { if worth(&CARDS[a].now.yields) > 0.0 { 50.0 } else { -1.0 } } else { v }
            }
            _ if a < TAKE => {
                let (pay, d) = CARDS[a - USES].ability.as_ref().unwrap();
                let mark = if let End::Markers(m) = CARDS[a - USES].end { POINT / f32::from(m) } else { 0.0 };
                of(s, d, n, mark) - worth(pay) + 0.5
            }
            _ if a < PLACE => -1.0,
            _ if a < PLANT_GROVE => {
                let o = a - ORDER;
                let v = match o {
                    0 => n,
                    1 => POINT + n,
                    2 => POINT + n + 5.0,
                    3 => of(s, &Do { tiles: &[Tile::Grove], ..D }, n, 0.0),
                    _ => of(s, &Do { tiles: &[Tile::Village], ..D }, n, 0.0) + n,
                };
                v - f32::from(PRICES[o]) * if digger || rich { coin.min(0.4) } else { coin }
            }
            PLANT_GROVE => 40.0,
            WARM_UP => 39.0,
            _ if a < CONTEST => 60.0,
            _ if a < DONE => {
                let c = a - CONTEST;
                let ahead = f32::from(s.standing_in(p, c) - s.others(p).map(|q| s.standing_in(q, c)).max().unwrap_or(0));
                if n < 2.5 && ahead > 0.0 { POINT * 5.0 * (ahead / 3.0).min(1.0) - coin * f32::from(s.contest_price().unwrap()) } else { -1.0 }
            }
            _ => 0.0,
        }
    };
    best(&score).0
}
