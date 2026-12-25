//! What a seat sees: first facts about the table (`REST`), then sets of like things, each
//! described by the same facts, so that a network can read a set with the same weights
//! (`ITEMS` in `tabletop_rl/games/catan/env.py`): corners, sides, hexes, pairs of resources to
//! swap with the bank, resources, and the other players, in turn order after the one that looks.
//!
//! Hands and development cards of others are never read, only their number, what the seat can be
//! sure of (`State::sure`), and what the rest is on average.

use crate::board::*;
use crate::state::*;

const SEAT: usize = 21 + 3 * RES;
pub const REST: usize = PHASES + N + 7 + 11 + N * SEAT + 3 * DEVS + 1 + RES + 2 * RES + 8 + 1;
pub const NODE_ITEM: usize = 1 + N + 1 + RES + 2 + 6 + 3 + 3 + 2;
const END: usize = 4 + RES + 4;
pub const EDGE_ITEM: usize = 1 + N + 4 + 2 * END + 1;
pub const HEX_ITEM: usize = 6 + 2 + N + 2;
pub const PAIR_ITEM: usize = 2 * RES + 3 + 4 + 1 + 4 + N - 1 + 3;
pub const RES_ITEM: usize = RES + 4 + 3 + 4 + 4 + 4 + 3;
pub const SEAT_ITEM: usize = 6 + RES + 2;

const AT_EDGES: usize = REST + NODES * NODE_ITEM;
const AT_HEXES: usize = AT_EDGES + EDGES * EDGE_ITEM;
const AT_PAIRS: usize = AT_HEXES + HEXES * HEX_ITEM;
const AT_RES: usize = AT_PAIRS + PAIRS * PAIR_ITEM;
const AT_SEATS: usize = AT_RES + RES * RES_ITEM;
/// (first column, things, numbers for each, where the actions on them start)
pub const SETS: [(usize, usize, usize, &[usize]); 6] = [
    (REST, NODES, NODE_ITEM, &[A_HOUSE, A_CITY]),
    (AT_EDGES, EDGES, EDGE_ITEM, &[A_ROAD]),
    (AT_HEXES, HEXES, HEX_ITEM, &[A_ROBBER]),
    (AT_PAIRS, PAIRS, PAIR_ITEM, &[A_BANK, A_QUICK, A_QUICK + PAIRS, A_QUICK + 2 * PAIRS]),
    (AT_RES, RES, RES_ITEM, &[A_RES, A_GIVE, A_GET]),
    (AT_SEATS, N - 1, SEAT_ITEM, &[A_STEAL, A_PICK]),
];
pub const OBS_DIM: usize = AT_SEATS + (N - 1) * SEAT_ITEM;

struct Out<'a> {
    row: &'a mut [f32],
    at: usize,
}

impl Out<'_> {
    fn put(&mut self, x: f32) {
        self.row[self.at] = x;
        self.at += 1;
    }
    fn flag(&mut self, x: bool) {
        self.put(f32::from(u8::from(x)));
    }
    fn n(&mut self, x: u8, scale: f32) {
        self.put(f32::from(x) / scale);
    }
    fn one_of(&mut self, k: usize, n: usize) {
        (0..n).for_each(|i| self.flag(i == k));
    }
}

const COSTS: [Cards; 4] = [ROAD_COST, SETTLEMENT_COST, CITY_COST, DEV_COST];

/// How many of `cost` are missing.
pub fn missing(have: &Cards, cost: &Cards) -> u8 {
    have.iter().zip(cost).map(|(h, c)| c.saturating_sub(*h)).sum()
}

/// Roads that `p` still needs to reach each corner; `FAR` at most.
pub const FAR: u8 = 6;
pub fn reach(s: &State, p: usize) -> [u8; NODES] {
    let mut at = [FAR; NODES];
    let mut todo: Vec<usize> = (0..NODES).filter(|&i| s.house[i] == p as u8 || s.has_road_at(p, i)).collect();
    todo.iter().for_each(|&i| at[i] = 0);
    let mut k = 0;
    while k < todo.len() {
        let i = todo[k];
        k += 1;
        if at[i] + 1 >= FAR || (s.house[i] != NONE && s.house[i] != p as u8) {
            continue;
        }
        for &(e, j) in &geo().node_edges[i] {
            if s.road[e] == NONE && at[j] == FAR {
                at[j] = at[i] + 1;
                todo.push(j);
            }
        }
    }
    at
}

/// The hands as `p` can best tell: what is sure, and the unknown cards spread evenly.
pub fn guess(s: &State, p: usize) -> [[f32; RES]; N] {
    let mut pool: Cards = std::array::from_fn(|r| EACH - s.bank[r] - s.hand[p][r]);
    for q in (0..s.n).filter(|&q| q != p) {
        (0..RES).for_each(|r| pool[r] -= s.sure[p][q][r]);
    }
    let all = f32::from(count(&pool)).max(1.0);
    std::array::from_fn(|q| {
        if q == p {
            return s.hand[p].map(f32::from);
        }
        let left = f32::from(count(&s.hand[q]) - count(&s.sure[p][q]));
        std::array::from_fn(|r| f32::from(s.sure[p][q][r]) + left * f32::from(pool[r]) / all)
    })
}

pub fn observe(s: &State, p: usize, row: &mut [f32]) {
    let mut o = Out { row, at: 0 };
    let g = geo();
    // for three players, the last place at the table stays empty
    let seat = |k: usize| (k < s.n).then(|| (p + k) % s.n);
    let whose = |x: u8| if x == NONE { N } else { (x as usize + s.n - p) % s.n };
    let mine = s.actor == p && !s.over;
    let legal = |a: usize| mine && s.is_legal(a);
    let have = &s.hand[p];
    let hands = guess(s, p);

    let mut income = [[0u8; RES]; N];
    let mut stopped = [0u8; N];
    for i in (0..NODES).filter(|&i| s.house[i] != NONE) {
        let (q, k) = (s.house[i] as usize, 1 + u8::from(s.city[i]));
        (0..RES).for_each(|r| income[q][r] += k * s.board.yields[i][r]);
    }
    for &i in g.hex_nodes[s.robber].iter().filter(|&&i| s.house[i] != NONE) {
        let (q, k) = (s.house[i] as usize, 1 + u8::from(s.city[i]));
        stopped[q] += k * pips(s.board.token[s.robber]);
    }
    let rates: [Cards; N] = std::array::from_fn(|q| if q < s.n { std::array::from_fn(|r| s.rate(q, r)) } else { [4; RES] });
    let open: [u8; N] = std::array::from_fn(|q| if q < s.n { s.open_points(q) } else { 0 });
    let ways: [[u8; NODES]; N] = std::array::from_fn(|q| if q < s.n { reach(s, q) } else { [FAR; NODES] });
    let theirs = |i: usize| (0..s.n).filter(|&q| q != p).map(|q| ways[q][i]).min().unwrap();

    // ---- the table
    o.one_of(s.phase as usize, PHASES);
    o.one_of(whose(s.turn as u8), N);
    o.flag(mine);
    o.n(s.placed as u8, 8.0);
    o.flag(s.rolled);
    o.flag(s.dev_played);
    o.n(s.offers(), 3.0);
    o.put(f32::from(s.turns) / 80.0);
    o.n(s.more, 2.0);
    o.one_of((s.dice[0] + s.dice[1]).wrapping_sub(2) as usize, 11);
    for k in 0..N {
        let Some(q) = seat(k) else {
            (0..SEAT).for_each(|_| o.put(0.0));
            continue;
        };
        let points = if q == p { s.points(p) } else { open[q] };
        let (houses, cities, roads) = s.built(q);
        let cards = count(&s.hand[q]);
        o.n(points, 10.0);
        o.flag(points + 1 >= WIN);
        o.flag(points + 2 >= WIN);
        o.flag(points + 3 >= WIN);
        o.n(cards, 10.0);
        o.flag(cards > 7);
        (0..RES).for_each(|r| o.put(hands[q][r] / 4.0));
        (0..RES).for_each(|r| o.n(income[q][r], 10.0));
        (0..RES).for_each(|r| o.n(4 - rates[q][r], 2.0));
        o.n(count(&income[q]), 30.0);
        o.n(stopped[q], 10.0);
        o.n(houses, 5.0);
        o.n(cities, 4.0);
        o.n(roads, 15.0);
        o.n(s.dev[q].iter().sum(), 4.0);
        o.n(if q == s.turn { s.fresh.iter().sum() } else { 0 }, 2.0);
        o.n(s.played[q][KNIGHT], 4.0);
        o.flag(s.army == q as u8);
        o.n(s.road_len[q], 8.0);
        o.flag(s.longest == q as u8);
        o.n(s.discard[q], 5.0);
        o.flag(s.yes[q] && s.phase == Phase::Pick || s.yes[q] && s.phase == Phase::Answer);
        o.flag(true);
        o.n(s.played[q][ROAD_BUILDING] + s.played[q][PLENTY] + s.played[q][MONOPOLY], 3.0);
    }
    let new = |k: usize| if p == s.turn { s.fresh[k] } else { 0 };
    (0..DEVS).for_each(|k| o.n(s.dev[p][k], 2.0));
    (0..DEVS).for_each(|k| o.n(new(k), 2.0));
    // those that nobody has shown and the seat doesn't have
    (0..DEVS).for_each(|k| {
        let shown: u8 = (0..s.n).map(|q| s.played[q][k]).sum();
        o.n(DEV_CARDS[k] - shown - s.dev[p][k] - new(k), DEV_CARDS[k] as f32);
    });
    o.n(s.deck.iter().sum(), 25.0);
    s.bank.iter().for_each(|&n| o.n(n, 19.0));
    // the offer, from the side of whoever looks: what comes in and what goes out
    let live = matches!(s.phase, Phase::Offer | Phase::Answer | Phase::Pick);
    let (into, out) = if !live { ([0; RES], [0; RES]) } else if p == s.turn { (s.get, s.give) } else { (s.give, s.get) };
    into.iter().for_each(|&n| o.n(n, 2.0));
    out.iter().for_each(|&n| o.n(n, 2.0));
    let then: Cards = std::array::from_fn(|r| (have[r] + into[r]).saturating_sub(out[r]));
    COSTS.iter().for_each(|c| o.n(missing(have, c), 4.0));
    COSTS.iter().for_each(|c| o.n(missing(&then, c), 4.0));
    o.put((f32::from(count(&into)) - f32::from(count(&out))) / 2.0);
    debug_assert_eq!(o.at, REST);

    // ---- corners
    let site = |i: usize| count(&s.board.yields[i]);
    let fresh = |i: usize| (0..RES).filter(|&r| income[p][r] == 0).map(|r| s.board.yields[i][r]).sum::<u8>();
    let free: Vec<bool> = (0..NODES).map(|i| s.is_open(i)).collect();
    for i in 0..NODES {
        o.flag(free[i]);
        let w = whose(s.house[i]);
        (0..N).for_each(|k| o.flag(w == k));
        o.flag(s.city[i]);
        s.board.yields[i].iter().for_each(|&n| o.n(n, 5.0));
        o.n(site(i), 10.0);
        o.n(fresh(i), 10.0);
        let h = g.node_harbor[i];
        o.one_of(if h == NONE { 6 } else { s.board.harbor[h as usize] as usize }, 6);
        // what a harbor for one resource would be worth now
        let own = h != NONE && s.board.harbor[h as usize] != ANY;
        o.n(if own { income[p][s.board.harbor[h as usize] as usize] } else { 0 }, 10.0);
        o.n(ways[p][i], FAR as f32);
        o.n(theirs(i), FAR as f32);
        o.flag(g.node_hexes[i].contains(&s.robber));
        o.flag(legal(A_HOUSE + i));
        o.flag(legal(A_CITY + i));
        let near = g.node_edges[i].iter().flat_map(|&(_, j)| &g.node_edges[j]).filter(|&&(_, k)| k != i && free[k]);
        o.n(near.map(|&(_, k)| site(k)).max().unwrap_or(0), 10.0);
        o.n(if free[i] && ways[p][i] == 0 { 1 } else { 0 }, 1.0);
    }
    debug_assert_eq!(o.at, AT_EDGES);

    // ---- sides, the end nearer to the seat's roads first
    let mut after = s.roads();
    for (e, &(a, b)) in g.edge.iter().enumerate() {
        let w = whose(s.road[e]);
        o.flag(w == N);
        (0..N).for_each(|k| o.flag(w == k));
        let ok = legal(A_ROAD + e);
        o.flag(ok);
        let long = if ok && s.phase != Phase::Lay { after.with(p, e) } else { s.road_len[p] };
        o.n(long, 8.0);
        o.flag(long > s.road_len[p]);
        let best = (0..s.n).filter(|&q| q != p).map(|q| s.road_len[q]).max().unwrap();
        o.flag(ok && s.longest != p as u8 && long >= 5 && long > best);
        let ends = if ways[p][b] < ways[p][a] { [b, a] } else { [a, b] };
        for i in ends {
            o.flag(free[i]);
            o.n(site(i), 10.0);
            o.n(fresh(i), 10.0);
            o.flag(g.node_harbor[i] != NONE);
            s.board.yields[i].iter().for_each(|&n| o.n(n, 5.0));
            o.n(ways[p][i], FAR as f32);
            o.n(theirs(i), FAR as f32);
            o.flag(s.house[i] == p as u8);
            o.flag(s.house[i] != NONE && s.house[i] != p as u8);
        }
        let on = g.node_edges[ends[1]].iter().filter(|&&(d, j)| d != e && free[j]).map(|&(_, j)| site(j));
        o.n(on.max().unwrap_or(0), 10.0);
    }
    debug_assert_eq!(o.at, AT_HEXES);

    // ---- hexes
    for h in 0..HEXES {
        o.one_of(s.board.terrain[h] as usize, 6);
        let n = pips(s.board.token[h]);
        o.n(n, 5.0);
        o.flag(h == s.robber);
        let mut there = [0u8; N];
        g.hex_nodes[h].iter().filter(|&&i| s.house[i] != NONE).for_each(|&i| there[whose(s.house[i])] += 1 + u8::from(s.city[i]));
        there.iter().for_each(|&k| o.n(k * n, 10.0));
        o.flag((1..s.n).any(|k| there[k] > 0 && count(&s.hand[(p + k) % s.n]) > 0));
        o.flag(legal(A_ROBBER + h));
    }
    debug_assert_eq!(o.at, AT_PAIRS);

    // ---- pairs of resources: a swap with the bank or the others
    for k in 0..PAIRS {
        let (give, get) = pair(k);
        o.one_of(give, RES);
        o.one_of(get, RES);
        o.n(have[give], 4.0);
        o.n(have[get], 4.0);
        o.n(rates[p][give], 4.0);
        let mut then = *have;
        then[give] = then[give].saturating_sub(rates[p][give]);
        then[get] += 1;
        for c in &COSTS {
            o.put(f32::from(missing(have, c)) - f32::from(missing(&then, c)));
        }
        o.flag(legal(A_BANK + k));
        // the same with one card for one, from another player
        let mut then = *have;
        then[give] = then[give].saturating_sub(1);
        then[get] += 1;
        for c in &COSTS {
            o.put(f32::from(missing(have, c)) - f32::from(missing(&then, c)));
        }
        (1..N).for_each(|k| o.put(seat(k).map_or(0.0, |q| hands[q][get] / 4.0)));
        (0..3).for_each(|d| o.flag(legal(A_QUICK + d * PAIRS + k) && s.for_bots(A_QUICK + d * PAIRS + k)));
    }
    debug_assert_eq!(o.at, AT_RES);

    // ---- resources
    for r in 0..RES {
        o.one_of(r, RES);
        let of = |k: usize, f: &dyn Fn(usize) -> f32| seat(k).map_or(0.0, f);
        (0..N).for_each(|k| o.put(of(k, &|q| hands[q][r] / 4.0)));
        (1..N).for_each(|k| o.put(of(k, &|q| f32::from(s.sure[p][q][r]) / 4.0)));
        (0..N).for_each(|k| o.put(of(k, &|q| f32::from(income[q][r]) / 10.0)));
        o.n(s.bank[r], 19.0);
        o.n(4 - rates[p][r], 2.0);
        o.n(if live { s.give[r] } else { 0 }, 2.0);
        o.n(if live { s.get[r] } else { 0 }, 2.0);
        COSTS.iter().for_each(|c| o.n(c[r].saturating_sub(have[r]), 2.0));
        o.flag(legal(A_RES + r));
        o.flag(legal(A_GIVE + r));
        o.flag(legal(A_GET + r));
    }
    debug_assert_eq!(o.at, AT_SEATS);

    // ---- the others
    for k in 1..N {
        let Some(q) = seat(k) else {
            (0..SEAT_ITEM).for_each(|_| o.put(0.0));
            continue;
        };
        o.n(open[q], 10.0);
        o.n(count(&s.hand[q]), 10.0);
        o.n(s.dev[q].iter().sum(), 4.0);
        o.n(count(&income[q]), 30.0);
        o.flag((0..s.n).all(|x| open[x] <= open[q]));
        o.flag(s.yes[q]);
        (0..RES).for_each(|r| o.put(hands[q][r] / 4.0));
        o.flag(legal(A_STEAL + k - 1));
        o.flag(legal(A_PICK + k - 1));
    }
    debug_assert_eq!(o.at, OBS_DIM);
}
