//! What the network sees: a position just after seat `p` moved, before the next draw,
//! from `p`'s side. `G` numbers about the whole game, one token of `F` numbers for every
//! feature that is occupied or can still grow, and one of `H` for every empty place beside
//! a tile: which features meet there, whose they are and what filling it would finish.
//! Three players.

use crate::state::{State, MEEPLES};
use crate::tiles::{tables, COUNTS, ROAD, MAX_SEGS, FIELD, MONASTERY, N_KINDS, N_TILES, OPEN, CITY};

pub const N: usize = 3;
pub const F: usize = 36;
pub const H: usize = 48;
pub const G: usize = 2 + N + 2 + N * (MEEPLES as usize + 1) + 3 * N + 2 * N + N_KINDS + 2;

/// One feature while it is being described.
#[derive(Clone, Copy, Default)]
struct Row {
    root: usize,
    holes: u8,
    min_fit: u8,
    min_close: u8,
    /// Chance that all its holes get filled, by anyone, and shut, by one player's draws.
    p_fill: f32,
    p_shut: f32,
    rival_meeples: u8,
    own_meeples: u8,
    rival_worth: i32,
    free_worth: i32,
    rivals: [bool; 2],
}

pub struct Encoded {
    pub global: [f32; G],
    pub tokens: Vec<[f32; F]>,
    pub places: Vec<[f32; H]>,
    /// Points each seat (from `p` on) can expect: scored, plus what its features are worth.
    pub expect: [f32; N],
}

fn copies(mask: u32, left: &[u8; N_KINDS]) -> u8 {
    let (mut m, mut c) = (mask, 0);
    while m != 0 {
        c += left[m.trailing_zeros() as usize];
        m &= m - 1;
    }
    c
}

/// Chance to see at least one of `good` tiles in `draws` of `all`.
fn chance(good: u8, all: usize, draws: f32) -> f32 {
    if good == 0 || all == 0 {
        return 0.0;
    }
    1.0 - (1.0 - good as f32 / all as f32).max(0.0).powf(draws)
}

pub fn encode(s: &State, p: usize) -> Encoded {
    debug_assert_eq!(s.n, N);
    let t = tables();
    let left = s.tiles_left();
    let own = left as f32 / N as f32;
    let mut row_of = [u16::MAX; N_TILES * MAX_SEGS];
    let mut rows: Vec<Row> = Vec::with_capacity(64);
    let mut worth: Vec<i32> = Vec::with_capacity(64);

    // fields: finished cities, and unfinished ones by root, for each
    let mut cities: Vec<(usize, usize)> = Vec::with_capacity(96);
    for i in 0..s.n_tiles {
        for (g, seg) in s.shape(i).parts().iter().enumerate() {
            let r = s.root(i, g);
            if row_of[r] == u16::MAX {
                let f = s.feat(r);
                if !f.empty() || (f.open > 0 && f.kind != MONASTERY) || f.kind == FIELD {
                    row_of[r] = rows.len() as u16;
                    rows.push(Row { root: r, min_fit: 99, min_close: 99, p_fill: 1.0, p_shut: 1.0, ..Row::default() });
                    worth.push(if f.kind == FIELD { 0 } else { s.worth(r) });
                }
            }
            if seg.cities != 0 {
                for c in (0..MAX_SEGS).filter(|c| seg.cities >> c & 1 == 1) {
                    cities.push((r, s.root(i, c)));
                }
            }
        }
    }
    cities.sort_unstable();
    cities.dedup();
    for &(r, c) in &cities {
        if s.feat(c).open == 0 {
            worth[row_of[r] as usize] += 3;
        }
    }

    // the empty places: who meets there, and what could fill them
    let mut here: Vec<(u16, u8, u8)> = Vec::with_capacity(12);     // row, copies that shut it, kind
    let mut meet: Vec<(u16, u8)> = Vec::with_capacity(128);         // row, copies that shut it: place by place
    let mut spans: Vec<(usize, u8, u8)> = Vec::with_capacity(s.edge.len());     // end in `meet`, copies that fit, open sides
    for &(x, y) in &s.edge {
        let pat = s.pattern(x, y);
        let fit = copies(t.fit[pat as usize], &s.left);
        let p_fill = chance(fit, left, left as f32);
        here.clear();
        for side in (0..4).filter(|&q| pat >> (2 * q) & 3 != OPEN) {
            let (a, b) = State::beside(x, y, side);
            let j = s.tile_at(a, b).unwrap();
            let (u, o) = (s.shape(j), (side + 2) % 4);
            if u.edge[o] == CITY || u.edge[o] == ROAD {
                let r = row_of[s.root(j, u.at_side[o] as usize)];
                here.push((r, copies(t.close[pat as usize][side], &s.left), u.edge[o]));
            }
            if u.edge[o] != CITY {
                for h in 0..2 {
                    let r = row_of[s.root(j, u.at_half[2 * o + h] as usize)];
                    if !here.iter().any(|q| q.0 == r) {
                        here.push((r, fit, FIELD));
                    }
                }
            }
        }
        for a in 0..here.len() {
            let (r, shut, kind) = here[a];
            if here[..a].iter().any(|q| q.0 == r) {
                continue;
            }
            meet.push((r, shut));
            let w = &mut rows[r as usize];
            w.holes += 1;
            w.min_fit = w.min_fit.min(fit);
            w.min_close = w.min_close.min(shut);
            w.p_fill *= p_fill;
            w.p_shut *= chance(shut, left, own);
            for &(q, _, k) in &here {
                if q == r || k != kind {
                    continue;
                }
                let (f, v) = (s.feat(rows[q as usize].root), worth[q as usize]);
                let w = &mut rows[r as usize];
                if f.empty() {
                    w.free_worth = w.free_worth.max(v);
                }
                w.own_meeples = w.own_meeples.max(f.meeples[p]);
                for d in 1..N {
                    let c = f.meeples[(p + d) % N];
                    if c > 0 {
                        w.rivals[d - 1] = true;
                        w.rival_meeples = w.rival_meeples.max(c);
                        w.rival_worth = w.rival_worth.max(v);
                    }
                }
            }
        }
        spans.push((meet.len(), fit, (0..4).filter(|q| pat >> (2 * q) & 3 == OPEN).count() as u8));
    }
    // monasteries: every missing neighbour is a hole
    for w in rows.iter_mut() {
        if s.feat(w.root).kind == MONASTERY {
            let c = s.tiles[w.root / MAX_SEGS];
            let near = |q: &&(u8, u8)| q.0.abs_diff(c.x) <= 1 && q.1.abs_diff(c.y) <= 1;
            w.holes = 8 - s.around(c.x, c.y) as u8;
            for &(x, y) in s.edge.iter().filter(near) {
                let fit = copies(t.fit[s.pattern(x, y) as usize], &s.left);
                w.min_fit = w.min_fit.min(fit);
                w.min_close = w.min_close.min(fit);
                w.p_fill *= chance(fit, left, left as f32);
                w.p_shut *= chance(fit, left, own);
            }
            w.p_shut *= (own / w.holes.max(1) as f32).min(1.0);
        }
    }

    let mut e = Encoded { global: [0.0; G], tokens: Vec::with_capacity(rows.len()),
                          places: Vec::with_capacity(s.edge.len()), expect: [0.0; N] };
    let mut sure = [0.0f32; N];
    for (i, w) in rows.iter().enumerate() {
        let f = s.feat(w.root);
        let v = worth[i] as f32;
        let (mut done, mut near, mut coming, mut full) = (0, 0, 0.0, v);
        match f.kind {
            CITY => full = 2.0 * v,
            MONASTERY => full = 9.0,
            FIELD => {
                let from = cities.partition_point(|q| q.0 < w.root);
                for &(_, c) in cities[from..].iter().take_while(|q| q.0 == w.root) {
                    if s.feat(c).open == 0 {
                        done += 1;
                    } else {
                        near += 1;
                        coming += rows[row_of[c] as usize].p_shut;
                    }
                }
                full = v + 3.0 * coming;
            }
            _ => {}
        }
        let sure_of = if f.kind == FIELD { full } else { v + w.p_shut * (full - v) };
        for d in 0..N {
            if f.leads((p + d) % N) {
                sure[d] += v;
                e.expect[d] += sure_of;
            }
        }
        if f.empty() && f.kind == FIELD && w.holes == 0 {
            continue;       // closed in, and nobody there: it can't matter any more
        }
        let mut o = [0.0f32; F];
        o[f.kind as usize] = 1.0;
        for d in 0..N {
            let q = (p + d) % N;
            o[4 + d] = f.meeples[q] as f32 / 2.0;
            o[7 + d] = f.leads(q) as u8 as f32;
        }
        o[10] = f.empty() as u8 as f32;
        o[11] = f.size() as f32 / 8.0;
        o[12] = f.pennants as f32 / 3.0;
        o[13] = v / 10.0;
        o[14] = full / 10.0;
        o[15] = f.open as f32 / 4.0;
        o[16] = w.holes as f32 / 4.0;
        o[17] = (w.holes == 1) as u8 as f32;
        o[18] = (w.holes == 2) as u8 as f32;
        o[19] = w.min_fit.min(30) as f32 / 10.0;
        o[20] = w.min_close.min(30) as f32 / 10.0;
        o[21] = w.p_shut;
        o[22] = w.p_fill;
        o[23] = (w.min_fit == 0) as u8 as f32;
        o[24] = left as f32 / N_TILES as f32;
        o[25] = done as f32 / 4.0;
        o[26] = coming / 4.0;
        o[27] = near as f32 / 4.0;
        o[28] = w.rival_meeples as f32 / 2.0;
        o[29] = w.own_meeples as f32 / 2.0;
        o[30] = w.rival_worth as f32 / 10.0;
        o[31] = w.free_worth as f32 / 10.0;
        o[32] = w.rivals[0] as u8 as f32;
        o[33] = w.rivals[1] as u8 as f32;
        o[34] = sure_of / 10.0;
        o[35] = (left < 2 * N) as u8 as f32;
        e.tokens.push(o);
    }

    let monasteries: Vec<(u8, u8, usize, u8)> = rows.iter().filter(|w| s.feat(w.root).kind == MONASTERY)
        .map(|w| {
            let (t, f) = (s.tiles[w.root / MAX_SEGS], s.feat(w.root));
            (t.x, t.y, (0..N).find(|&d| f.meeples[(p + d) % N] > 0).unwrap_or(0), w.holes)
        }).collect();
    let mut from = 0;
    for (&(end, fit, open), &(x, y)) in spans.iter().zip(&s.edge) {
        let mut o = [0.0f32; H];
        o[0] = fit as f32 / 10.0;
        o[1] = (fit == 0) as u8 as f32;
        o[2] = chance(fit, left, own);
        o[3] = open as f32 / 3.0;
        o[4] = left as f32 / N_TILES as f32;
        for &(r, shut) in &meet[from..end] {
            let (w, v) = (&rows[r as usize], worth[r as usize] as f32 / 10.0);
            let f = s.feat(w.root);
            let kind = match f.kind { CITY => 0, ROAD => 1, _ => 2 };
            if f.empty() {
                o[5 + kind] += v;
                o[8 + kind] += 0.5;
                continue;
            }
            for d in 0..N {
                let q = (p + d) % N;
                let at = 11 + 3 * d + kind;
                o[at] += f.meeples[q] as f32 / 2.0;
                if f.leads(q) {
                    o[at + 9] += v;
                    if kind < 2 && w.holes == 1 {
                        // filling this place could finish it
                        o[29 + 4 * d] += v;
                        o[30 + 4 * d] += shut as f32 / 10.0;
                        o[31 + 4 * d] += chance(shut, left, own);
                        o[32 + 4 * d] += f.meeples[q] as f32 / 2.0;
                    }
                }
            }
        }
        from = end;
        for &(a, b, d, holes) in &monasteries {
            if a.abs_diff(x) <= 1 && b.abs_diff(y) <= 1 {
                o[41 + d] += 0.5;
                o[44 + d] += (holes <= 2) as u8 as f32;
            }
        }
        o[47] = (left < 2 * N) as u8 as f32;
        e.places.push(o);
    }

    let g = &mut e.global;
    let mut at = 0;
    let mut put = |v: f32| {
        g[at] = v;
        at += 1;
    };
    put(left as f32 / N_TILES as f32);
    put((-(left as f32) / 8.0).exp());
    let seat = |d: usize| (p + d) % N;
    let score: [f32; N] = std::array::from_fn(|d| s.score[seat(d)] as f32);
    (0..N).for_each(|d| put(score[d] / 50.0));
    (1..N).for_each(|d| put((score[0] - score[d]) / 20.0));
    for d in 0..N {
        (0..=MEEPLES).for_each(|c| put((s.supply[seat(d)] == c) as u8 as f32));
    }
    for d in 0..N {
        e.expect[d] += score[d];
        sure[d] += score[d];
    }
    (0..N).for_each(|d| put(sure[d] / 50.0));
    (0..N).for_each(|d| put(e.expect[d] / 50.0));
    (0..N).for_each(|d| put(e.expect[d] / 50.0 * left as f32 / N_TILES as f32));
    for d in 1..N {
        put((sure[0] - sure[d]) / 20.0);
        put((e.expect[0] - e.expect[d]) / 20.0);
        put(((e.expect[0] - e.expect[d]) / 4.0).tanh() * (1.0 - left as f32 / N_TILES as f32));
    }
    (0..N_KINDS).for_each(|k| put(s.left[k] as f32 / COUNTS[k] as f32));
    // who still draws a tile when the turns left don't come out even
    put((left % N >= 1) as u8 as f32);
    put((left % N >= 2) as u8 as f32);
    debug_assert_eq!(at, G);
    e
}
