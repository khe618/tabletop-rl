//! What a seat sees, number for number as `TicketToRideEnv.observe` (`env.py` explains it).

use crate::data::{map, GREY, LOCO, N_CARDS, N_COLORS, N_ROUTES, N_TICKETS};
use crate::state::{is_open, Phase, State, ALL_CARDS, COPIES, NOBODY, OFFER, TRAINS};

const SEAT: usize = 5;
/// Numbers about one more seat: its routes, public facts and the cards it was seen to take.
const FAR_SEAT: usize = N_ROUTES + SEAT + N_CARDS;
/// With three players (`env.py`, `obs_layout`).
const OBS_DIM: usize = 4 + 4 + N_CARDS + 6 * N_COLORS + N_CARDS + 1 + N_CARDS + 1 + 7 * N_ROUTES + N_CARDS
    + 3 * N_TICKETS + N_TICKETS + 2 * OFFER + 1 + 3 * SEAT + 2 * N_CARDS;

pub const fn obs_dim(n: usize) -> usize {
    match n {
        2 => OBS_DIM - FAR_SEAT,
        _ => OBS_DIM + (n - 3) * (FAR_SEAT + 1),
    }
}

/// Hands out the observation part by part.
struct Parts<'a>(&'a mut [f32]);

impl<'a> Parts<'a> {
    fn next(&mut self, n: usize) -> &'a mut [f32] {
        let (part, rest) = std::mem::take(&mut self.0).split_at_mut(n);
        self.0 = rest;
        part
    }

    fn one(&mut self, x: f32) {
        self.next(1)[0] = x;
    }

    fn cards(&mut self, cards: &[u8; N_CARDS], over: f32) {
        self.next(N_CARDS).iter_mut().zip(cards).for_each(|(x, &n)| *x = n as f32 / over);
    }
}

/// Per route, how many of `tickets` have a shortest way for seat `p` through it.
fn useful_routes(s: &State, p: usize, tickets: &[u8]) -> [u8; N_ROUTES] {
    let (mut out, me) = ([0; N_ROUTES], &s.seats()[p]);
    for &c in tickets {
        let t = &map().tickets[c as usize];
        let (from, to) = (&me.dist[t.a], &me.dist[t.b]);
        let best = from[t.b];
        if best == 0 || best > me.trains {
            continue;
        }
        for (i, r) in map().routes.iter().enumerate() {
            let via = (from[r.a] + to[r.b]).min(from[r.b] + to[r.a]) + r.len;
            out[i] += (via == best && is_open(&s.owner, i, p, s.n)) as u8;
        }
    }
    out
}

pub fn observe(s: &State, p: usize, row: &mut [f32]) {
    row.fill(0.0);
    let (mut o, me, m) = (Parts(row), &s.seats()[p], map());
    let phase = o.next(4);
    match s.phase {
        Phase::Setup => phase[0] = 1.0,
        Phase::Turn => phase[1] = 1.0,
        Phase::Second => phase[2] = 1.0,
        Phase::Choose => phase[3] = 1.0,
        Phase::Over => {}
    }
    let last_call = o.next(4);
    if let Some(x) = s.final_turns.and_then(|n| last_call.get_mut(n as usize)) {
        *x = 1.0;
    }
    o.cards(&me.hand, 8.0);
    for (c, x) in o.next(6 * N_COLORS).chunks_exact_mut(6).enumerate() {
        x.iter_mut().take(me.hand[c] as usize).for_each(|x| *x = 1.0);
    }
    let mut market = [0; N_CARDS];
    s.market.iter().for_each(|&c| market[c as usize] += 1);
    o.cards(&market, 3.0);
    o.one(s.deck.len() as f32 / ALL_CARDS as f32);
    for (c, x) in o.next(N_CARDS).iter_mut().enumerate() {
        *x = s.discard[c] as f32 / COPIES[c] as f32;
    }
    o.one(s.ticket_deck.len() as f32 / N_TICKETS as f32);

    // the seat, the one after it and the one before it; those between come at the end
    let seats: Vec<usize> = [0, 1, s.n - 1][..s.n.min(3)].iter().map(|i| (p + i) % s.n).collect();
    let routes = |o: &mut Parts, q: usize| {
        o.next(N_ROUTES).iter_mut().zip(&s.owner).for_each(|(x, &w)| *x = (w == q as u8) as u8 as f32);
    };
    seats.iter().for_each(|&q| routes(&mut o, q));
    let free: [bool; N_ROUTES] = std::array::from_fn(|t| is_open(&s.owner, t, p, s.n));
    o.next(N_ROUTES).iter_mut().zip(free).for_each(|(x, f)| *x = f as u8 as f32);
    let most = *me.hand[..N_COLORS].iter().max().unwrap();
    for ((x, r), f) in o.next(N_ROUTES).iter_mut().zip(&m.routes).zip(free) {
        let have = if r.color == GREY { most } else { me.hand[r.color] };
        *x = if f { r.len.saturating_sub(have + me.hand[LOCO]) as f32 / 6.0 } else { 1.0 };
    }
    let useful = useful_routes(s, p, &me.tickets);
    o.next(N_ROUTES).iter_mut().zip(useful).for_each(|(x, n)| *x = n as f32 / 2.0);
    let offered = useful_routes(s, p, &me.offer);
    o.next(N_ROUTES).iter_mut().zip(offered).for_each(|(x, n)| *x = n as f32 / 2.0);
    let (mut wanted, mut trains) = ([0u16; N_CARDS], 0u16);
    for (r, _) in m.routes.iter().zip(useful).filter(|x| x.1 > 0) {
        wanted[r.color] += r.len as u16;
        trains += r.len as u16;
    }
    o.next(N_CARDS).iter_mut().zip(wanted).for_each(|(x, n)| *x = n as f32 / 12.0);

    let left = |c: u8| {
        let t = &m.tickets[c as usize];
        me.dist[t.a][t.b]
    };
    let close = |n: u8| if n <= me.trains { n as f32 / 20.0 } else { 1.5 };
    let (open, done, far) = (o.next(N_TICKETS), o.next(N_TICKETS), o.next(N_TICKETS));
    for &c in me.tickets.iter() {
        let n = left(c);
        let list = if n == 0 { &mut *done } else { &mut *open };
        list[c as usize] = 1.0;
        far[c as usize] = close(n);
    }
    let (offer, offer_left, offer_points) = (o.next(N_TICKETS), o.next(OFFER), o.next(OFFER));
    for (i, &c) in me.offer.iter().enumerate() {
        offer[c as usize] = 1.0;
        offer_left[i] = close(left(c));
        offer_points[i] = m.tickets[c as usize].points as f32 / 20.0;
    }
    o.one((me.trains as f32 - trains as f32) / TRAINS as f32);
    let facts = |o: &mut Parts, q: usize| {
        let w = &s.seats()[q];
        o.one(w.trains as f32 / TRAINS as f32);
        o.one(w.route_points as f32 / 100.0);
        o.one(w.hand.iter().sum::<u8>() as f32 / 25.0);
        o.one(w.tickets.len() as f32 / 6.0);
        o.one(w.path as f32 / TRAINS as f32);
    };
    seats.iter().for_each(|&q| facts(&mut o, q));
    for q in &seats[1..] {
        o.cards(&s.seats()[*q].seen, 6.0);
    }
    for i in 2..s.n.max(3) - 1 {
        let q = (p + i) % s.n;
        routes(&mut o, q);
        facts(&mut o, q);
        o.cards(&s.seats()[q].seen, 6.0);
    }
    if let Some(n @ 4..) = s.final_turns {
        o.0[n as usize - 4] = 1.0;
    }
    o.next(s.n.max(3) - 3);
    debug_assert!(o.0.is_empty() && s.owner.iter().all(|&w| w == NOBODY || (w as usize) < s.n));
}
