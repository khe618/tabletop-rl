//! The scripted bots of `tabletop_rl/games/splendor/bots.py`, which describes them.
//! `planner` and `shopper` choose the same moves here; `random` draws its own.

use crate::data::{card, noble, GOLD, NC};
use crate::state::{has, Mask, Phase, State, BUY, GIVE, GOAL, N_BOARD, N_PLACES, NOBLE_POINTS, PAID, PAIR, RESERVE, TAKES,
                   TOKEN_LIMIT};

#[derive(Clone, Copy)]
pub enum Bot {
    Planner,
    Shopper,
    Random,
}

pub const BOT_NAMES: [&str; 3] = ["planner", "shopper", "random"];

impl Bot {
    pub fn parse(name: &str) -> Option<Bot> {
        [Bot::Planner, Bot::Shopper, Bot::Random].into_iter().zip(BOT_NAMES).find(|x| x.1 == name).map(|x| x.0)
    }
}

/// splitmix64
pub struct Rng(pub u64);

impl Rng {
    fn next(&mut self) -> u64 {
        self.0 = self.0.wrapping_add(0x9e37_79b9_7f4a_7c15);
        let mut z = self.0;
        z = (z ^ (z >> 30)).wrapping_mul(0xbf58_476d_1ce4_e5b9);
        z = (z ^ (z >> 27)).wrapping_mul(0x94d0_49bb_1331_11eb);
        z ^ (z >> 31)
    }

    /// A number below `n` (small, so the bias is negligible).
    pub fn below(&mut self, n: usize) -> usize {
        (self.next() % n as u64) as usize
    }
}

/// The action of the seat to act.
pub fn act(bot: Bot, s: &State, rng: &mut Rng) -> usize {
    match bot {
        Bot::Planner => planner(s),
        Bot::Shopper => shopper(s),
        Bot::Random => {
            let mut m = s.legal();
            for _ in 0..rng.next() % u64::from(m.count_ones()) {
                m &= m - 1;
            }
            first(m)
        }
    }
}

type Gems = [u8; NC];

fn first(m: Mask) -> usize {
    m.trailing_zeros() as usize
}

/// The first of the best, like Python's `max`.
fn best<T, K: PartialOrd>(xs: impl Iterator<Item = T>, key: impl Fn(&T) -> K) -> Option<T> {
    xs.reduce(|a, b| if key(&b) > key(&a) { b } else { a })
}

/// Gems still missing per color, gold aside.
fn missing(s: &State, c: u8) -> Gems {
    let me = &s.seats()[s.turn];
    std::array::from_fn(|i| card(c).cost[i].saturating_sub(me.bonus[i] + me.tokens[i]))
}

/// About how many turns of taking gems that is.
fn turns(s: &State, miss: &Gems) -> f64 {
    let gold = s.seats()[s.turn].tokens[GOLD] as i32;
    let total = miss.iter().sum::<u8>() as i32 - gold;
    if total <= 0 {
        return 0.0;
    }
    let most = *miss.iter().max().unwrap() as i32 - gold;
    (total as f64 / 2.6).max(most as f64 / 1.4).max(1.0)
}

/// (place, card) of every card the seat could buy some day without drawing.
fn places(s: &State) -> impl Iterator<Item = (usize, u8)> + '_ {
    (0..N_PLACES).filter_map(|i| Some((i, s.card_at(s.turn, i)?)))
}

/// What one more card of each color is worth, in points.
fn color_worth(s: &State) -> [f64; NC] {
    let mut out = [0.0; NC];
    let bonus = &s.seats()[s.turn].bonus;
    let lead = s.seats().iter().map(|q| q.points).max().unwrap();
    let early = (1.0 - lead as f64 / GOAL as f64).max(0.0);
    for (_, c) in places(s) {
        let k = card(c);
        for i in (0..NC).filter(|&i| k.cost[i] > bonus[i]) {
            out[i] += (0.06 + 0.035 * k.points as f64) * early;
        }
    }
    for &k in s.nobles().iter().flatten() {
        let need: Gems = std::array::from_fn(|i| noble(k)[i].saturating_sub(bonus[i]));
        let all = need.iter().sum::<u8>() as f64;
        for i in (0..NC).filter(|&i| need[i] > 0) {
            out[i] += NOBLE_POINTS as f64 / (all + 0.5);
        }
    }
    out.map(|w| w + 0.25 * early)
}

/// The gems worth most to the wanted cards (weight, missing).
fn pay_towards(s: &State, wants: &[(f64, Gems)], legal: Mask) -> Option<usize> {
    let room = TOKEN_LIMIT.saturating_sub(s.seats()[s.turn].total());
    let (mut choice, mut most) = (None, 0.0);
    for a in (0..RESERVE).filter(|&a| has(legal, a)) {
        let gems: Gems = std::array::from_fn(|c| if a < PAIR { TAKES[a] >> c & 1 } else { 2 * u8::from(a - PAIR == c) });
        let mut worth = 0.0;
        for (weight, miss) in wants {
            let useful: u8 = gems.iter().zip(miss).map(|(g, m)| g.min(m)).sum();
            worth += weight * useful.min(room) as f64;
        }
        if worth > most + 1e-5 {
            (choice, most) = (Some(a), worth);
        }
    }
    choice
}

/// Give back the gem least needed for `target`, and gold last.
fn give(s: &State, target: Option<u8>) -> usize {
    let me = &s.seats()[s.turn];
    let cost = target.map_or([0; NC], |c| card(c).cost);
    let over = |c: usize| me.tokens[c] as i32 - cost[c].saturating_sub(me.bonus[c]) as i32;
    GIVE + best((0..NC).filter(|&c| me.tokens[c] > 0), |&c| (over(c), me.tokens[c])).unwrap_or(GOLD)
}

struct Plan {
    rate: f64,
    turns: f64,
    place: usize,
    card: u8,
    miss: Gems,
}

fn planner(s: &State) -> usize {
    let legal = s.legal();
    match s.phase {
        _ if legal.count_ones() == 1 => return first(legal),
        Phase::Pay => return PAID,
        Phase::Noble => return first(legal),
        _ => {}
    }
    let me = &s.seats()[s.turn];
    let worth = color_worth(s);
    let mut plans: Vec<Plan> = places(s)
        .map(|(place, c)| {
            let (k, miss) = (card(c), missing(s, c));
            let turns = turns(s, &miss);
            let mut value = k.points as f64 + worth[k.color];
            if me.points + k.points >= GOAL {
                value += 10.0;
            }
            Plan { rate: value / (turns + 1.2), turns, place, card: c, miss }
        })
        .collect();
    plans.sort_by(|a, b| b.rate.total_cmp(&a.rate));
    if s.phase == Phase::Return {
        return give(s, plans.first().map(|x| x.card));
    }
    let can = plans.iter().find(|x| x.turns == 0.0 && has(legal, BUY + x.place));
    let Some(top) = plans.first() else { return first(legal) };
    if let Some(x) = can.filter(|x| x.rate >= 0.6 * top.rate) {
        return BUY + x.place;
    }
    let reserve = |x: &Plan| x.place < N_BOARD && has(legal, RESERVE + x.place);
    let short = top.miss.iter().sum::<u8>() as i32 - me.tokens[GOLD] as i32;
    if short == 1 && card(top.card).points >= 2 && s.bank[GOLD] > 0 && reserve(top) {
        return RESERVE + top.place;
    }
    let wants: Vec<_> = plans.iter().take(5).map(|x| (x.rate * x.rate, x.miss)).collect();
    pay_towards(s, &wants, legal)
        .or_else(|| plans.iter().find(|x| reserve(x)).map(|x| RESERVE + x.place))
        .or(can.map(|x| BUY + x.place))
        .unwrap_or(first(legal))
}

fn shopper(s: &State) -> usize {
    let legal = s.legal();
    match s.phase {
        Phase::Pay => return PAID,
        Phase::Noble => return first(legal),
        _ => {}
    }
    let near = places(s)
        .map(|(i, c)| (missing(s, c), i, c))
        .min_by_key(|&(m, i, c)| (m.iter().sum::<u8>(), -(card(c).points as i32), i));
    if s.phase == Phase::Return {
        return give(s, near.map(|x| x.2));
    }
    let points = |&(_, c): &(usize, u8)| card(c).points;
    if let Some((i, _)) = best(places(s).filter(|x| has(legal, BUY + x.0)), points) {
        return BUY + i;
    }
    near.and_then(|x| pay_towards(s, &[(1.0, x.0)], legal)).unwrap_or(first(legal))
}
