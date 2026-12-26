//! The scripted bots of `tabletop_rl/games/ticket_to_ride/bots.py`, which describes them.
//! `builder` and `sprinter` choose the same moves here, except that equally wanted cards are
//! picked between at random; `random` draws its own.

use crate::data::{map, BUILD, DRAW_DECK, DRAW_OPEN, DRAW_TICKETS, GREY, KEEP, LOCO, N_COLORS, N_ROUTES};
use crate::rng::Rng;
use crate::state::{distances, is_open, Phase, State, NOBODY};

#[derive(Clone, Copy)]
pub enum Bot {
    Random,
    Sprinter,
    Builder,
}

pub const BOT_NAMES: [&str; 3] = ["random", "sprinter", "builder"];

impl Bot {
    pub fn parse(name: &str) -> Option<Bot> {
        [Bot::Random, Bot::Sprinter, Bot::Builder].into_iter().zip(BOT_NAMES).find(|x| x.1 == name).map(|x| x.0)
    }
}

type Want = [f64; N_COLORS];

/// The first of the best.
fn best<T>(xs: impl Iterator<Item = T>, key: impl Fn(&T) -> f64) -> Option<T> {
    let mut out: Option<(f64, T)> = None;
    for x in xs {
        let k = key(&x);
        if out.as_ref().is_none_or(|o| k > o.0) {
            out = Some((k, x));
        }
    }
    out.map(|o| o.1)
}

/// The subset of the offer with the best points for the trains it takes.
fn keep(s: &State, p: usize, picky: bool, m: &[bool]) -> usize {
    let me = &s.seats()[p];
    let trains = me.trains as f64;
    let worth = |&k: &usize| {
        let (mut total, mut need) = (0.0, 0.0);
        for (i, &c) in me.offer.iter().enumerate() {
            if k >> i & 1 == 1 {
                let t = &map().tickets[c as usize];
                let (left, points) = (me.dist[t.a][t.b] as f64, t.points as f64);
                let ok = left <= trains - 4.0;
                total += if ok { points } else { -2.0 * points };
                need += if ok { left * 0.7 } else { 0.0 };
            }
        }
        if picky { total - (need - 0.65 * trains).max(0.0) * 3.0 } else { -need }
    };
    KEEP - 1 + best((1..8).filter(|k| m[KEEP - 1 + k]), worth).expect("something to keep")
}

fn any(m: &[bool], rng: &mut Rng) -> usize {
    let n = rng.below(m.iter().filter(|&&x| x).count());
    m.iter().enumerate().filter(|x| *x.1).nth(n).unwrap().0
}

/// Take the face-up card most wanted, a loco if short, else the deck's.
fn draw(want: &Want, m: &[bool], rng: &mut Rng) -> usize {
    let most = (0..N_COLORS).filter(|c| m[DRAW_OPEN + c] && want[*c] > 0.0).map(|c| want[c]).fold(0.0, f64::max);
    if most > 0.0 {
        let ties: Vec<usize> = (0..N_COLORS).filter(|c| m[DRAW_OPEN + c] && want[*c] == most).collect();
        return DRAW_OPEN + ties[rng.below(ties.len())];
    }
    if m[DRAW_OPEN + LOCO] && want.iter().any(|&w| w > 0.0) {
        return DRAW_OPEN + LOCO;
    }
    if m[DRAW_DECK] { DRAW_DECK } else { any(m, rng) }
}

fn builds(m: &[bool]) -> impl Iterator<Item = usize> + '_ {
    (0..m.len() - BUILD).filter(|i| m[BUILD + i])
}

/// The longest route that can be built, with the fewest locos.
fn longest(m: &[bool], least: u8) -> Option<usize> {
    let len = |i: usize| map().routes[map().builds[i].route].len;
    best(builds(m).filter(|&i| len(i) >= least), |&i| len(i) as f64 - 0.6 * map().builds[i].locos as f64).map(|i| BUILD + i)
}

/// Cards that bring the longest free routes closest.
fn want_long(s: &State, p: usize) -> Want {
    let (mut want, me) = ([0.0; N_COLORS], &s.seats()[p]);
    for (t, r) in map().routes.iter().enumerate() {
        if r.len > me.trains || !is_open(&s.owner, t, p, s.n) {
            continue;
        }
        for c in if r.color == GREY { 0..N_COLORS } else { r.color..r.color + 1 } {
            let short = r.len.saturating_sub(me.hand[c]);
            if short > 0 {
                want[c] = f64::max(want[c], r.len as f64 - short as f64 * 0.8);
            }
        }
    }
    want
}

/// Whether anything but drawing tickets is possible: then the bots don't.
fn no_tickets(m: &mut [bool]) {
    if m[..DRAW_TICKETS].contains(&true) || m[BUILD..].contains(&true) {
        m[DRAW_TICKETS] = false;
    }
}

fn sprinter(s: &State, p: usize, m: &mut [bool], rng: &mut Rng) -> usize {
    if s.phase == Phase::Turn {
        let me = &s.seats()[p];
        let urgent = s.final_turns.is_some() || me.hand.iter().sum::<u8>() >= 14;
        if let Some(a) = longest(m, if urgent || me.trains <= 5 { 1 } else { 3 }) {
            return a;
        }
        no_tickets(m);
    }
    draw(&want_long(s, p), m, rng)
}

/// Free routes on a cheapest way to join every open ticket that can still be done, the
/// dearest ticket first (each way uses those before it).
fn plan(s: &State, p: usize) -> Vec<usize> {
    let (me, routes) = (&s.seats()[p], &map().routes);
    let (mut owner, mut left, mut plan) = (s.owner, me.trains, Vec::new());
    let mut tickets: Vec<_> = me.tickets.iter().map(|&c| &map().tickets[c as usize]).collect();
    tickets.sort_by_key(|t| std::cmp::Reverse(t.points));
    for ticket in tickets {
        let (mut at, b) = (ticket.a, ticket.b);
        let d = if plan.is_empty() { me.dist } else { distances(&owner, p, s.n) };
        if d[at][b] == 0 || d[at][b] > left {
            continue;
        }
        let free: [bool; N_ROUTES] = std::array::from_fn(|t| is_open(&owner, t, p, s.n));
        let mut seen = 1u64 << at;
        while at != b {
            // walk down the distances to b
            let step = routes.iter().enumerate().find_map(|(t, r)| {
                let to = if r.a == at { r.b } else if r.b == at { r.a } else { return None };
                let mine = owner[t] == p as u8;
                let cost = if mine { 0 } else { r.len };
                ((free[t] || mine) && seen >> to & 1 == 0 && d[at][b] == cost + d[to][b]).then_some((t, to))
            });
            let Some((t, to)) = step else { break };
            if owner[t] == NOBODY {
                plan.push(t);
                owner[t] = p as u8;
                left -= routes[t].len;
            }
            seen |= 1 << to;
            at = to;
        }
    }
    plan
}

fn builder(s: &State, p: usize, m: &mut [bool], rng: &mut Rng) -> usize {
    let (me, plan, routes) = (&s.seats()[p], plan(s, p), &map().routes);
    if s.phase == Phase::Turn {
        // the hardest to replace first: long, then few locos; keep color other planned routes need
        let mut need = [0.0; N_COLORS + 1];
        plan.iter().for_each(|&t| need[routes[t].color] += routes[t].len as f64);
        let key = |&i: &usize| {
            let b = &map().builds[i];
            let r = &routes[b.route];
            let kept = if r.color == GREY && b.color < LOCO { 0.5 * need[b.color] } else { 0.0 };
            r.len as f64 - 1.5 * b.locos as f64 - kept
        };
        if let Some(i) = best(builds(m).filter(|&i| plan.contains(&map().builds[i].route)), key) {
            return BUILD + i;
        }
        let last = s.final_turns.is_some();
        if plan.is_empty() {
            let low = s.seats().iter().map(|x| x.trains).min().unwrap();
            if m[DRAW_TICKETS] && !last && me.trains >= 18 && low >= 12 {
                return DRAW_TICKETS;
            }
        }
        if plan.is_empty() || last {
            if let Some(a) = longest(m, if last || me.trains <= 5 { 1 } else { 3 }) {
                return a;
            }
        }
        no_tickets(m);
    }
    if plan.is_empty() {
        return draw(&want_long(s, p), m, rng);
    }
    let mut want = [0.0; N_COLORS];
    let most = best(0..N_COLORS, |&c| me.hand[c] as f64).unwrap();
    for t in plan {
        let r = &routes[t];
        let c = if r.color == GREY { most } else { r.color };
        let short = r.len.saturating_sub(me.hand[c]);
        if short > 0 {
            let w = if r.color == GREY { r.len as f64 } else { 1.0 + r.len as f64 - 0.1 * short as f64 };
            want[c] = f64::max(want[c], w);
        }
    }
    draw(&want, m, rng)
}

/// An action for seat `p`; `m` is what it can do, and is used up.
pub fn act(bot: Bot, s: &State, p: usize, m: &mut [bool], rng: &mut Rng) -> usize {
    let choosing = matches!(s.phase, Phase::Setup | Phase::Choose);
    match bot {
        Bot::Random => any(m, rng),
        Bot::Sprinter if choosing => keep(s, p, false, m),
        Bot::Builder if choosing => keep(s, p, true, m),
        Bot::Sprinter => sprinter(s, p, m, rng),
        Bot::Builder => builder(s, p, m, rng),
    }
}
