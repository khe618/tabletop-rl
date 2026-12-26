//! Scripted bots.
//!
//! - `random`: any legal answer.
//! - `greedy`: tries every answer out to the end of the turn (`quick` makes the
//!   small choices on the way) and takes the one after which `worth` is highest:
//!   points now, plus what the mat, food and hand should still bring in the turns
//!   left. It never looks more than one turn ahead.
//! - `eggs`: plays like `greedy` with more weight on nests for the first two
//!   rounds, then lays eggs whenever there is room for a full action's worth.
//!
//! None of them cheats: they try answers out on copies in which everything they
//! can't see has been dealt again (`redeal.rs`).

use crate::answer::*;
use crate::data::*;
use crate::facts::*;
use crate::rng::Rng;
use crate::state::*;
use crate::turn::{feasible, start_cost, Decision, Kind};

/// What `worth` thinks things are worth, in points. Found by letting variants
/// play each other (`tune` in the tests), starting from guesses.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Weights {
    pub food: f32,
    /// Per food on a card's cost, when judging the card.
    pub cost: f32,
    /// Gaining a card from a power or the wetland.
    pub draw: f32,
    /// The best cards in the hand, by their net value; each next one counts `next` as much.
    pub hand: f32,
    pub next: f32,
    /// A card that can be paid for already.
    pub ready: f32,
    /// A free place for an egg.
    pub room: f32,
    pub egg: f32,
    /// Share of the turns left spent in each habitat's row.
    pub rows: [f32; 3],
    /// Added to the grassland's share by the end of the game.
    pub late: f32,
    pub plays: f32,
    pub goal: f32,
    pub bonus: f32,
    pub opponent: f32,
    /// Food and cards lose their value over this many last turns.
    pub fade: f32,
}

pub const N_WEIGHTS: usize = 17;

impl Weights {
    pub fn to_array(self) -> [f32; N_WEIGHTS] {
        let r = self.rows;
        [self.food, self.cost, self.draw, self.hand, self.next, self.ready, self.room, self.egg, r[0], r[1], r[2],
         self.plays, self.goal, self.bonus, self.opponent, self.fade, self.late]
    }
    pub fn from_array(a: [f32; N_WEIGHTS]) -> Self {
        Weights {
            food: a[0], cost: a[1], draw: a[2], hand: a[3], next: a[4], ready: a[5], room: a[6], egg: a[7],
            rows: [a[8], a[9], a[10]], plays: a[11], goal: a[12], bonus: a[13], opponent: a[14], fade: a[15],
            late: a[16],
        }
    }
}

pub const GREEDY: Weights = Weights {
    food: 1.3, cost: 1.1, draw: 1.3, hand: 0.5, next: 0.7, ready: 2.1, room: 0.36, egg: 0.77, rows: [0.2, 0.17, 0.12],
    late: 0.17, plays: 1.3, goal: 1.0, bonus: 0.4, opponent: 0.19, fade: 6.0,
};
pub const EGGS: Weights = Weights { room: 0.5, rows: [0.2, 0.4, 0.12], ..GREEDY };

#[derive(Clone, Copy, Debug, PartialEq)]
pub enum Bot {
    Random,
    Greedy(Weights),
    Eggs(Weights),
}

pub const BOT_NAMES: [&str; 3] = ["random", "greedy", "eggs"];

impl Bot {
    pub fn parse(name: &str) -> Option<Bot> {
        match name {
            "random" => Some(Bot::Random),
            "greedy" => Some(Bot::Greedy(GREEDY)),
            "eggs" => Some(Bot::Eggs(EGGS)),
            _ => None,
        }
    }
}

/// The answer of `bot` to the question waiting for `p`; `None` if there is none.
pub fn act(bot: Bot, s: &State, p: u8, rng: &mut Rng) -> Option<u8> {
    let d = s.pending(p)?;
    let legal = s.legal_for(p);
    Some(match bot {
        Bot::Random => legal.nth(rng.below(legal.count() as usize) as u32)?,
        Bot::Greedy(w) => best(s, &d, &legal, &w, rng),
        Bot::Eggs(w) => {
            let room: u8 = s.places(p).map(|c| s.room(p, c)).sum();
            let gain = 2 + s.count[p as usize][GRASSLAND as usize] / 2;
            if d.kind == Kind::Turn && s.round >= 2 && room >= gain { LAY } else { best(s, &d, &legal, &w, rng) }
        }
    })
}

fn turns_left(s: &State, p: u8) -> f32 {
    if s.is_over() {
        return 0.0;
    }
    let later: u8 = TURNS[s.round as usize + 1..].iter().sum();
    (s.cubes[p as usize] + later) as f32
}

/// Answer by trying each one out.
fn best(s: &State, d: &Decision, legal: &Mask, w: &Weights, rng: &mut Rng) -> u8 {
    if s.in_setup() {
        return set_up(s, d, legal, w);
    }
    // Luck matters most for the turn itself and for cards; the rest gets one try.
    let tries = match d.kind {
        Kind::Turn | Kind::Draw => 4,
        Kind::TakeDie | Kind::TakeAll | Kind::UsePower | Kind::DiscardEgg | Kind::EggForCard => 2,
        _ => 1,
    };
    let mut sum = [0f32; N_ANSWERS];
    for _ in 0..tries {
        let mut deal = s.clone();
        deal.redeal(d.seat, rng);
        for a in legal.iter() {
            let mut t = deal.clone();
            if t.apply_for(d.seat, a).is_err() {
                continue;
            }
            while !t.is_over() {
                let Some(q) = t.current().filter(|q| q.kind != Kind::Turn) else { break };
                let b = quick(&t, &q, w);
                t.apply_for(q.seat, b).expect("a legal answer");
            }
            sum[a as usize] += worth(&t, d.seat, w);
        }
    }
    legal.iter().max_by(|&a, &b| sum[a as usize].total_cmp(&sum[b as usize])).expect("a legal answer")
}

/// How much food and cards still matter: they need turns to become points.
fn use_left(t: f32, w: &Weights) -> f32 {
    (t / w.fade).min(1.0)
}

/// One use of a power, in points.
fn use_worth(y: &Yield, u: f32, w: &Weights) -> f32 {
    let gain = y[Y_FOOD] * w.food * u + y[Y_CARDS] * w.draw * u + y[Y_EGGS] * w.egg + y[Y_POINTS] + y[Y_PLAYS] * w.plays * u;
    gain - y[Y_OPPONENT] * w.opponent * 1.5
}

/// What playing this card should bring over the rest of the game, less its food.
fn card_worth(s: &State, p: u8, b: u8, t: f32, w: &Weights) -> f32 {
    let (x, c) = (bird(b), &bird(b).cost);
    let food = (c.need.iter().sum::<u8>() + c.wild + u8::from(c.any != 0)) as f32;
    let u = use_left(t, w);
    let power = match x.power {
        None => 0.0,
        Some(Power { color: Color::White, .. }) => use_worth(yields(b), u, w),
        Some(Power { color: Color::Pink, .. }) => use_worth(yields(b), u, w) * (t - 1.0).max(0.0),
        Some(_) => {
            let open = (0..3).filter(|&h| x.habitats >> h & 1 == 1 && s.count[p as usize][h] < COLUMNS);
            let share = open.map(|h| w.rows[h]).fold(0.0, f32::max);
            use_worth(yields(b), u, w).max(0.0) * share * (t - 1.0).max(0.0)
        }
    };
    let own = s.bonus[p as usize];
    let fit = (0..N_BONUS)
        .filter(|&i| own >> i & 1 == 1)
        .filter(|&i| matches!(data().bonus[i].condition, Condition::Birds(set) if set.has(b)))
        .count() as f32;
    x.points as f32 + power + x.eggs as f32 * w.room + fit * w.bonus * 2.0 - food * w.cost
}

/// The position for `p`, in points at the end of the game.
pub fn worth(s: &State, p: u8, w: &Weights) -> f32 {
    let i = p as usize;
    let t = turns_left(s, p);
    let mut v = s.total(p) as f32;
    // the others' scores as far as they can be seen, and what they hold
    let mut ahead = 0.0;
    for o in s.others(p) {
        let theirs = s.score(o);
        let held = s.food[o as usize].iter().sum::<u8>() as f32 + s.hand[o as usize].len() as f32;
        ahead += (theirs.iter().sum::<u16>() - theirs[1]) as f32 + 0.6 * use_left(turns_left(s, o), w) * held;
    }
    v -= w.opponent * ahead / (s.n - 1) as f32;
    if t == 0.0 {
        return v;
    }
    let u = use_left(t, w);

    // food: each further one helps less
    let n = (s.food[i].iter().sum::<u8>() as f32).min(12.0);
    let kinds = s.food[i].iter().filter(|&&f| f > 0).count() as f32;
    v += w.food * u * (n - n * n / 26.0 + 0.15 * kinds);

    // the hand: the best few cards, as many as there is time to play
    let places = 15 - s.count[i].iter().sum::<u8>();
    let mut cards = [0f32; 24];
    let mut k = 0;
    for b in s.hand[i].iter().take(24) {
        let ready = if feasible(&s.food[i], &start_cost(b)) { w.ready } else { 0.0 };
        cards[k] = (card_worth(s, p, b, t, w) + ready).max(0.0);
        k += 1;
    }
    cards[..k].sort_unstable_by(|a, b| b.total_cmp(a));
    let time = (t / 2.5).min(places as f32);
    let mut weight = w.hand;
    for (j, c) in cards[..k].iter().enumerate() {
        v += c * weight * (time - j as f32).clamp(0.0, 1.0);
        weight *= w.next;
    }

    // the mat: what each row will still bring
    let room: u8 = s.places(p).map(|c| s.room(p, c)).sum();
    v += w.room * (room as f32).min(2.5 * t);
    for h in 0..3u8 {
        let n = s.count[i][h as usize];
        let gain = 1.0 + (n / 2) as f32 + 0.3 * (n % 2) as f32;
        let mut row = match h {
            FOREST => gain * w.food * u,
            GRASSLAND => (gain + 1.0) * w.egg,
            _ => gain * w.draw * u,
        };
        for c in h * COLUMNS..h * COLUMNS + n {
            let b = s.at(p, c).bird;
            match bird(b).power {
                Some(Power { color: Color::Brown, .. }) => row += use_worth(yields(b), u, w).max(0.0),
                Some(Power { color: Color::Pink, .. }) => v += use_worth(yields(b), u, w) * t,
                _ => {}
            }
        }
        let late = if h == GRASSLAND { w.late * (1.0 - t / 26.0) } else { 0.0 };
        v += row * (w.rows[h as usize] + late) * t;
    }

    // goals to come: the lead now, less certain the more turns are left
    let mut until = 0.0;
    for r in s.round as usize..4 {
        until += if r == s.round as usize { s.cubes[i] } else { TURNS[r] } as f32;
        let mine = s.goal_count(p, s.goals[r]) as f32;
        // how many are likely to end up ahead, and from that the place, maybe between two
        let behind = |o: u8| {
            let lead = (mine - s.goal_count(o, s.goals[r]) as f32) / (1.0 + 0.25 * until);
            1.0 - (0.5 + 0.5 * (lead * 1.2).clamp(-1.0, 1.0))
        };
        let place: f32 = s.others(p).map(behind).sum();
        let (k, part) = (place as usize, place.fract());
        let at = |k: usize| data().goal_points[r].get(k).map_or(0.0, |&x| x as f32);
        let some = if mine > 0.0 { 1.0 } else { (until / 8.0).min(0.8) };
        v += w.goal * some * (at(k) * (1.0 - part) + at(k + 1) * part);
    }

    // bonus cards with tiers: part of the way to the next one
    for c in (0..N_BONUS as u8).filter(|c| s.bonus[i] >> c & 1 == 1) {
        if let Scoring::Tiers(tiers) = data().bonus[c as usize].scoring {
            let n = s.bonus_count(p, c);
            let mut from = (0, 0);
            for (min, pts) in tiers {
                if n < min {
                    v += w.bonus * u * (pts - from.1) as f32 * (n - from.0) as f32 / (min - from.0) as f32;
                    break;
                }
                from = (min, pts);
            }
        }
    }
    v
}

/// Keep the birds (with the food left for them) and the bonus card that look best.
fn set_up(s: &State, d: &Decision, legal: &Mask, w: &Weights) -> u8 {
    let (p, i) = (d.seat, d.seat as usize);
    match d.kind {
        Kind::SetupBirds => {
            let all: Vec<u8> = s.dealt[i].union(&s.hand[i]).iter().collect();
            let kept: usize = all.iter().enumerate().filter(|(_, &b)| s.hand[i].has(b)).fold(0, |m, (j, _)| m | 1 << j);
            let value: Vec<f32> = all.iter().map(|&b| card_worth(s, p, b, 26.0, w)).collect();
            let score = |set: usize| {
                let n = set.count_ones() as usize;
                let mut wanted = [0u8; N_FOODS];
                let mut v = (5 - n) as f32 * w.food * 1.3;
                let mut weight = 0.9;
                let mut order: Vec<usize> = (0..all.len()).filter(|j| set >> j & 1 == 1).collect();
                order.sort_by(|&a, &b| value[b].total_cmp(&value[a]));
                for j in order {
                    v += value[j].max(0.0) * weight;
                    weight *= 0.8;
                    (0..N_FOODS).for_each(|f| wanted[f] += bird(all[j]).cost.need[f]);
                }
                // food the kept cards need beyond the one of each kind has to be gathered
                v - wanted.iter().map(|&n| n.saturating_sub(1) as f32).sum::<f32>() * 0.3
            };
            let set = (0..1usize << all.len()).filter(|x| x & kept == kept);
            let set = set.max_by(|&a, &b| score(a).total_cmp(&score(b))).unwrap_or(kept);
            (0..all.len()).find(|j| (set & !kept) >> j & 1 == 1).map_or(DONE, |j| BIRD + all[j])
        }
        Kind::SetupFood => legal
            .iter()
            .min_by(|&a, &b| {
                let need = |x: u8| wanted_food(s, p, x - FOOD);
                need(a).total_cmp(&need(b))
            })
            .unwrap(),
        _ => legal.iter().max_by(|&a, &b| bonus_worth(s, p, a - BONUS).total_cmp(&bonus_worth(s, p, b - BONUS))).unwrap(),
    }
}

/// What a bonus card may bring: how common its birds are, and those already held.
fn bonus_worth(s: &State, p: u8, c: u8) -> f32 {
    let n = match data().bonus[c as usize].condition {
        Condition::Birds(set) => {
            let held = s.hand[p as usize].iter().filter(|&b| set.has(b)).count() as f32;
            s.bonus_count(p, c) as f32 + 0.8 * held + 6.0 * set.len() as f32 / N_BIRDS as f32
        }
        Condition::EggsAtLeast(_) => 3.0,
        Condition::FewestBirdsHabitat => 3.0,
        Condition::CardsInHand => 3.0,
    };
    match data().bonus[c as usize].scoring {
        Scoring::PerBird(pts) => n * pts as f32,
        Scoring::Tiers(t) => t.iter().map(|&(min, pts)| pts as f32 * (n / min as f32).min(1.0)).fold(0.0, f32::max),
    }
}

/// How much `p`'s hand wants one more of a food.
fn wanted_food(s: &State, p: u8, f: u8) -> f32 {
    let (i, f) = (p as usize, f as usize);
    let mut n = 0.0;
    for b in s.hand[i].iter() {
        let c = &bird(b).cost;
        if c.need[f] > s.food[i][f] {
            n += 1.0;
        } else if c.need[f] > 0 || c.any >> f & 1 == 1 {
            n += 0.4;
        }
    }
    n + 0.5 / (1.0 + s.food[i][f] as f32)
}

/// A sensible answer without trying anything out, for the rest of a turn.
fn quick(s: &State, d: &Decision, w: &Weights) -> u8 {
    let p = d.seat;
    let legal = s.legal_for(p);
    let t = turns_left(s, p);
    let first = legal.nth(0).expect("a legal answer");
    let by = |f: &dyn Fn(u8) -> f32| {
        legal.iter().filter(|&a| a != DONE && a != REROLL).max_by(|&a, &b| f(a).total_cmp(&f(b))).unwrap_or(first)
    };
    let card = |b: u8| card_worth(s, p, b, t, w);
    let eggs = |a: u8| s.at(p, a - PLACE).eggs as f32;
    match d.kind {
        Kind::Habitat => by(&|a| w.rows[(a - HABITAT) as usize] - 0.3 * s.count[p as usize][(a - HABITAT) as usize] as f32),
        Kind::PayEggs => by(&eggs),
        Kind::PayFood if legal.has(YES) => YES,
        Kind::PayFood => by(&|a| s.food[p as usize][(a - FOOD) as usize] as f32 - wanted_food(s, p, a - FOOD)),
        Kind::TakeDie => by(&|a| wanted_food(s, p, if a - DIE >= 5 { a - DIE - 5 } else { a - DIE })),
        Kind::GainFood => by(&|a| wanted_food(s, p, a - FOOD)),
        Kind::TakeAll if legal.has(YES) => YES,
        Kind::CacheIt | Kind::UsePower => YES,
        Kind::LayEgg => by(&|a| s.room(p, a - PLACE) as f32),
        Kind::Draw => {
            let a = by(&|a| if a == DECK { 2.5 } else { card(s.tray[(a - TRAY) as usize]) });
            if legal.has(a) { a } else { first }
        }
        Kind::WhoFirst => ME_FIRST,
        Kind::Tuck | Kind::DiscardCard => by(&|a| -card(a - BIRD)),
        Kind::DraftPick | Kind::PlayAnother => by(&|a| card(a - BIRD)),
        Kind::KeepBonus => by(&|a| bonus_worth(s, p, a - BONUS)),
        Kind::Repeat => by(&|a| s.bird_at(p, a - PLACE).map_or(0.0, |_| use_worth(yields(s.at(p, a - PLACE).bird), 1.0, w))),
        Kind::FoodForEgg if s.food[p as usize].iter().sum::<u8>() > 3 || t < 3.0 => {
            by(&|a| s.food[p as usize][(a - FOOD) as usize] as f32 - wanted_food(s, p, a - FOOD))
        }
        // offers with a price are left alone
        _ if legal.has(DONE) => DONE,
        Kind::DiscardEgg => by(&eggs),
        _ => first,
    }
}
