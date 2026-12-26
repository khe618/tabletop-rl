//! Scripted bots, for the first opponents and to measure against.
//!
//! - `random`: any legal action.
//! - `digger`: plays the first card it can that adds to its production, and spends the rest on
//!   standard projects.
//! - `planner`: weighs what every card would bring in the generations left against its price.

use crate::cards::*;
use crate::map::{map, near};
use crate::rng::Rng;
use crate::state::*;

pub const BOT_NAMES: [&str; 3] = ["random", "digger", "planner"];

/// In M€.
const WORTH: [f32; 6] = [1.0, 2.0, 3.0, 1.8, 1.0, 1.0];
const POINT: f32 = 5.0;
const DRAWN: f32 = 3.5;

fn worth(x: &Goods) -> f32 {
    (0..6).map(|i| f32::from(x[i]) * WORTH[i]).sum()
}

/// Generations that will still end, more or less.
fn left(s: &State) -> f32 {
    let empty = f32::from(TEMPERATURE + OXYGEN + OCEANS - s.temperature - s.oxygen - s.oceans);
    empty / (2.5 + 0.5 * f32::from(s.generation)).min(7.0)
}

/// What a resource on a card is worth.
fn mark(c: &Card) -> f32 {
    match c.end {
        End::Marks(n) => POINT / f32::from(n),
        End::Double => 2.0 * POINT,
        End::Found(n) => 0.4 * POINT * n as f32,
        _ => 2.5,
    }
}

fn number(s: &State, p: usize, c: Count, own: &Card) -> f32 {
    match c {
        Count::Tag(t, n) => ((s.tagged(p, t) + if own.event { 0 } else { own.tags_in(&[t]) }) / n as usize) as f32,
        Count::OthersTag(t) => s.others(p).map(|q| s.tagged(q, t)).sum::<usize>() as f32,
        Count::Cities | Count::CitiesOnMars => s.cities() as f32,
        Count::Events => s.place.iter().filter(|x| matches!(x, Place::Done(_))).count() as f32,
    }
}

/// What a list of effects brings with `n` generations left.
fn of(s: &State, p: usize, k: usize, list: &[Fx], n: f32) -> f32 {
    let (c, step) = (&CARDS[k], POINT + n);
    list.iter().map(|x| match *x {
        Fx::Prod(g) => worth(&g) * n,
        Fx::Get(g) => worth(&g),
        Fx::ProdPer(i, m) => WORTH[i] * n * number(s, p, m, c),
        Fx::GetPer(i, m) => WORTH[i] * number(s, p, m, c),
        Fx::RatingPer(t) => step * number(s, p, Count::Tag(t, 1), c),
        Fx::Cut(i, m) => 0.5 * WORTH[i] * f32::from(m) * n,
        Fx::Hit(i, m) => 0.5 * WORTH[i] * f32::from(m),
        Fx::Rob(steal, list) => if steal { 5.0 } else { 0.4 * WORTH[list[0].0] * f32::from(list[0].1) },
        Fx::Virus => 5.0,
        Fx::Heat(m) => step * f32::from(m.min(TEMPERATURE - s.temperature)),
        Fx::Air(m) => step * f32::from(m.min(OXYGEN - s.oxygen)),
        Fx::Rating(m) => step * f32::from(m),
        Fx::Lay(Tile::Ocean, _) => if s.oceans == OCEANS { 0.0 } else { step + 4.0 },
        Fx::Lay(Tile::Greenery, _) => (if s.oxygen < OXYGEN { step } else { 0.0 }) + POINT * 1.6,
        Fx::Lay(Tile::City, _) => POINT * 2.5,
        Fx::Lay(_, Spot::Metal | Spot::MetalByOwn) => 3.0 + 2.5 * n,
        Fx::Lay(..) => 3.0,
        Fx::Draw(m) => DRAWN * f32::from(m),
        Fx::Mark(m) => mark(c) * f32::from(m),
        Fx::Gift(a, b, m) => {
            let held = |h: Holds| s.built(p).filter(|&b| b != k && CARDS[b].holds == Some(h)).map(|b| mark(&CARDS[b])).fold(0.0, f32::max);
            [WORTH[PLANTS] * f32::from(a), held(Holds::Microbe) * f32::from(b), held(Holds::Animal) * f32::from(m)].into_iter().fold(0.0, f32::max)
        }
        Fx::Favorite => 3.0,
        Fx::Prey => mark(c) + 1.5,
        Fx::Choice(list) => list.iter().map(|x| of(s, p, k, x, n)).fold(0.0, f32::max),
        Fx::Inspect => 1.5,
        Fx::Pick(_, m) => DRAWN * 1.4 * f32::from(m),
        Fx::Search => 1.5,
        Fx::Claim => 2.0,
        Fx::Copy => 3.0 * n,
        Fx::Insulate => 0.0,
        Fx::SellPower => 0.5,
        Fx::NextOff(m) => 0.8 * f32::from(m),
        Fx::NextFlex(_) => 2.0,
        Fx::NitrogenRich => 1.8 * n * if s.tagged(p, PLANT) >= 3 { 4.0 } else { 1.0 },
        Fx::Flood => 2.0,
        Fx::Swap => 1.0,
        Fx::Enhance => 2.0,
        Fx::Confer => 0.5 * DRAWN,
    }).sum()
}

fn price(a: &Ability, n: f32) -> f32 {
    worth(&a.pay) + f32::from(a.energy) * n
}

/// What a card would bring its owner from now on, in M€.
pub fn value(s: &State, p: usize, k: usize) -> f32 {
    let (c, n) = (&CARDS[k], left(s));
    let mut v = of(s, p, k, c.now, n) + POINT * f32::from(c.points);
    // the last one is the best, for those that save up resources
    if let Some(a) = c.abilities.last() {
        let turns = (n + 0.5) * 0.8 / f32::from(a.marks + 1);
        v += (of(s, p, k, a.fx, n * 0.6) - price(a, n * 0.6)).max(0.0) * turns;
    }
    if let Some(x) = c.first {
        v += of(s, p, k, &[x], n);
    }
    for (w, fx) in c.when.iter().chain(&c.also) {
        v += of(s, p, k, fx, n * 0.6) * match w {
            When::Tags(t) => 0.4 * n * t.len() as f32 + c.tags_in(t) as f32,
            When::AnyTag(_) => 0.4 * n,
            When::AnyOcean => f32::from(OCEANS - s.oceans),
            When::AnyCity | When::CityOnMars => 0.6 * n,
            When::Event(None) => 0.6 * n,
            _ => 0.4 * n,
        };
    }
    let [a, b] = c.metal.map(f32::from);
    v += n * (f32::from(s.seats[p].production[STEEL]) * a + f32::from(s.seats[p].production[TITANIUM]) * b) + 3.0 * (a + b);
    if let Some((t, m)) = c.cheaper {
        v += f32::from(m) * n * if t.is_none() { 1.7 } else { 0.5 };
    }
    v + match c.end {
        End::Tag(t) => POINT * (s.tagged(p, t) as f32 + c.tags_in(&[t]) as f32 + 0.3 * n),
        End::OceansBeside | End::CitiesBeside => POINT,
        End::Cities(m) => POINT * (s.cities() as f32 + 0.8 * n) / m as f32,
        _ => 0.0,
    }
}

fn spot(s: &State, p: usize, t: Tile, c: usize) -> f32 {
    let b = &map().bonus[c];
    let mut v = 2.0 * f32::from(b.steel) + 3.0 * f32::from(b.titanium) + 1.8 * f32::from(b.plant) + DRAWN * f32::from(b.card);
    for x in near(c) {
        v += match (s.tiles[x], t) {
            (Some((Tile::Ocean, _)), _) => 2.0,
            (Some((Tile::City, q)), Tile::Greenery) => if q as usize == p { POINT } else { -POINT },
            (Some((Tile::Greenery, _)), Tile::City) => POINT,
            (None, Tile::City) if !map().reserved[x] => 1.0,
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
    let (p, n, by) = (s.turn, left(s), s.by as usize);
    let me = &s.seats[p];
    let best = |score: &dyn Fn(usize) -> f32| all.iter().map(|&a| (a, score(a))).max_by(|a, b| a.1.total_cmp(&b.1)).unwrap();
    let digger = bot == 1;
    // others who have the most points come first, oneself last
    let whom = |a: usize| if a == TARGET { -1000.0 } else { s.score((p + a.wrapping_sub(TARGET)) % s.n) as f32 };
    // a card in play that loses or gets a resource
    let marks = |a: usize| {
        let k = a.wrapping_sub(TAKE);
        if k < KINDS { mark(&CARDS[k]) } else { 0.0 }
    };
    let wanted = |k: usize| {
        let far = CARDS[k].need.iter().map(|x| match *x {
            Need::AtLeast(w, m) => f32::from(m.saturating_sub(s.gauge(w))),
            _ => if s.needs_met(p, k) { 0.0 } else { 6.0 },
        }).fold(0.0, f32::max);
        value(s, p, k) - f32::from(s.cost(p, k)) - 4.0 - 0.8 * far
    };
    match s.phase {
        Phase::Corporation | Phase::Copy => return best(&|a| value(s, p, a - TAKE)).0,
        Phase::Research | Phase::Inspect => {
            let score = |a: usize| {
                if a == DONE {
                    return 0.0;
                }
                let k = a - TAKE;
                let fits = f32::from(me.goods[MC] - CARD) + 10.0 - f32::from(s.cost(p, k)) * 0.5;
                wanted(k).min(fits)
            };
            return best(&score).0;
        }
        Phase::Pick(_) => return best(&|a| wanted(a - TAKE)).0,
        Phase::Sale | Phase::Pay(_) | Phase::Swap | Phase::Insulate => return DONE,
        Phase::SellPower => return if all.contains(&ALL) { ALL } else { all[0] },
        Phase::Tile(t, _) => return best(&|a| spot(s, p, t, a - PLACE)).0,
        Phase::Claim => return best(&|a| spot(s, p, Tile::Greenery, a - PLACE)).0,
        // what costs resources is better, once there are enough
        Phase::Which => return *all.last().unwrap(),
        Phase::Choice(list) => return best(&|a| of(s, p, by, list[a - OPTION], n)).0,
        Phase::Gift(plants, m, x) => return best(&|a| {
            if a == OPTION { WORTH[PLANTS] * f32::from(plants) } else { marks(a) * f32::from(if CARDS[a - TAKE].holds == Some(Holds::Microbe) { m } else { x }) }
        }).0,
        Phase::Favorite => return best(&marks).0,
        Phase::Prey => return best(&|a| marks(a) - if s.has_built(p, a - TAKE) { 10.0 } else { 0.0 }).0,
        Phase::Cut(..) | Phase::Hit(..) | Phase::Flood => return best(&|a| if a == DONE { -500.0 } else { whom(a) }).0,
        Phase::Virus => return best(&|a| if a == DONE { -500.0 } else if a < SELL { 2.0 * marks(a) } else { 5.0 }).0,
        Phase::Rob(..) | Phase::Enhance(_) | Phase::Confer => return *all.iter().rev().find(|&&a| a != DONE).unwrap(),
        Phase::Last => return if all.contains(&PLANT_GREENERY) { PLANT_GREENERY } else { DONE },
        Phase::Work => {}
    }
    // M€ are worth little once there is no time left to use them
    let coin = if s.full() || n < 0.7 { 0.1 } else if n < 1.5 { 0.6 } else { 1.0 };
    let rich = f32::from(me.goods[MC]) > 35.0;
    let score = |a: usize| -> f32 {
        match a {
            _ if a < USES => {
                let v = value(s, p, a) - coin * f32::from(s.cost(p, a));
                if digger { if worth(&CARDS[a].production()) > 0.0 { 50.0 } else { -1.0 } } else { v }
            }
            _ if a < TAKE => {
                let k = a - USES;
                CARDS[k].abilities.iter().enumerate().filter(|&(i, _)| s.can_use(p, k, i)).map(|(_, x)| of(s, p, k, x.fx, n) - price(x, n) + 0.5).fold(-1.0, f32::max)
            }
            _ if a < PLACE => -1.0,
            _ if a < PLANT_GREENERY => {
                let o = a - ORDER;
                let v = match o {
                    0 => n,
                    1 => POINT + n,
                    2 => POINT + n + 4.0,
                    3 => of(s, p, 0, &[Fx::Lay(Tile::Greenery, Spot::Free)], n),
                    _ => POINT * 2.5 + n,
                };
                v - f32::from(s.order_price(p, o)) * if digger || rich { coin.min(0.4) } else { coin }
            }
            PLANT_GREENERY => 40.0,
            WARM_UP => 39.0,
            _ if a < AWARD => 60.0,
            _ if a < DONE => {
                let c = a - AWARD;
                let ahead = f32::from(s.rating_in(p, c) - s.others(p).map(|q| s.rating_in(q, c)).max().unwrap_or(0));
                if n < 2.5 && ahead > 0.0 { POINT * 5.0 * (ahead / 3.0).min(1.0) - coin * f32::from(s.award_price().unwrap()) } else { -1.0 }
            }
            _ => 0.0,
        }
    };
    best(&score).0
}
