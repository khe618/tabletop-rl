//! What a seat sees, as numbers of about 0 to 1: itself first, then the other. Nothing is
//! secret. And what a placement does to a quilt, as a few numbers that mean the same for
//! every piece and place, so that the network can judge all placements with the same weights.

use crate::patches::{bit, turned, Place, CELLS, PIECES, LEATHER, PATCHES, SIDE, STRIDE, QUILT};
use crate::state::{incomes_after, State, INCOMES, END, LEATHERS, NOBODY, NOTHING, OPEN_COST, REACH, SQUARES};

const BUTTON_STEPS: usize = 14;
const LEAD_STEPS: usize = 10;
const SLOTS: usize = 2 * REACH;
const SLOT: usize = 13;
const HAND: usize = PATCHES + 1 + 5;
const COMMON: usize = 2 + LEAD_STEPS + LEATHERS.len() + 3 + 1;
const SEAT: usize = 1 + 2 + BUTTON_STEPS + 2 + 6 + INCOMES.len() + 3;
const SHAPE: usize = 14 + 4;

/// (name, start, end) of every part.
pub fn layout() -> Vec<(&'static str, usize, usize)> {
    let mut at = 0;
    [("common", COMMON), ("hand", HAND), ("slots", SLOTS * SLOT), ("me", SEAT), ("other", SEAT), ("my_shape", SHAPE),
     ("other_shape", SHAPE), ("my_quilt", CELLS), ("other_quilt", CELLS), ("circle", PATCHES * PATCHES)]
        .into_iter().map(|(k, n)| { at += n; (k, at - n, at) }).collect()
}

pub fn obs_dim() -> usize {
    layout().last().unwrap().2
}

/// Counts about the open cells of a quilt.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Facts {
    open: i32,
    /// Pairs of open cells side by side.
    pairs: i32,
    /// Open cells with 0, 1, 2 and 3 open neighbors.
    by_neighbors: [i32; 4],
    /// Open 2 x 2 and 3 x 3 squares, and lines of four.
    squares2: i32,
    squares3: i32,
    lines: i32,
    /// Filled cells of the fullest 7 x 7 square.
    best: i32,
}

impl Facts {
    #[inline]
    pub fn of(filled: u128) -> Self {
        let e = !filled & QUILT;
        let n = |x: u128| x.count_ones() as i32;
        let (a, b, c, d) = (e << 1, e >> 1, e << STRIDE, e >> STRIDE);
        let odd = a ^ b ^ c ^ d;
        let two = (a & b) | (c & d) | ((a | b) & (c | d));
        let three = (a & b & (c | d)) | (c & d & (a | b));
        let across = e & a;
        let down = e & c;
        let square = across & down & across << STRIDE;
        let across2 = across & across << 1;
        let three_sq = across2 & across2 << STRIDE & across2 << (2 * STRIDE);
        Facts {
            open: n(e),
            pairs: n(across) + n(down),
            by_neighbors: [n(e & !(a | b | c | d)), n(e & odd & !three), n(e & two & !three), n(e & odd & three)],
            squares2: n(square),
            squares3: n(three_sq),
            lines: n(across2 & across << 2) + n(down & down << STRIDE & down << (2 * STRIDE)),
            best: SQUARES.iter().map(|&m| n(m & filled)).max().unwrap(),
        }
    }

    /// How well the open cells hang together, for the scripted bots. `square`: the points for
    /// the 7 x 7 square can still be had.
    pub fn tidy(&self, square: bool) -> i32 {
        2 * self.pairs + self.squares2 + self.squares3 - 12 * self.by_neighbors[0] - 4 * self.by_neighbors[1]
            + if square { self.best / 2 + if self.best == 49 { 40 } else { 0 } } else { 0 }
    }
}

pub const FACTS: usize = 13;

/// What sewing a piece on here does; `before` is `Facts::of(filled)`.
#[inline]
pub fn place_facts(before: &Facts, filled: u128, place: &Place, out: &mut [f32]) {
    let after = Facts::of(filled | place.mask);
    let size = place.cells.len() as i32;
    let touching = 4 * size - i32::from(place.inner) - (before.pairs - after.pairs);
    let by = |i: usize| (after.by_neighbors[i] - before.by_neighbors[i]) as f32;
    out[0] = touching as f32 / 8.0;
    out[1] = by(0);
    out[2] = by(1) / 2.0;
    out[3] = by(2) / 4.0;
    out[4] = by(3) / 4.0;
    out[5] = (before.squares2 - after.squares2) as f32 / 8.0;
    out[6] = (before.squares3 - after.squares3) as f32 / 8.0;
    out[7] = (before.lines - after.lines) as f32 / 16.0;
    out[8] = (after.best - before.best) as f32 / 8.0;
    out[9] = f32::from(u8::from(after.best == 49 && before.best < 49));
    out[10] = f32::from(u8::from(after.by_neighbors[0] == 0));
    out[11] = touching as f32 / (4 * size - 2 * i32::from(place.inner)) as f32;
    out[12] = f32::from(u8::from(touching == 4 * size - 2 * i32::from(place.inner)));
}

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
    /// The row starts as zeros.
    fn steps(&mut self, n: usize, most: usize) {
        self.row[self.at..self.at + n.min(most)].fill(1.0);
        self.at += most;
    }
    fn one(&mut self, i: usize, of: usize) {
        self.row[self.at + i.min(of - 1)] = 1.0;
        self.at += of;
    }

    fn seat(&mut self, s: &State, p: usize) {
        let (time, buttons) = (s.time[p], s.buttons[p]);
        let incomes = s.incomes_left(p);
        self.put(f32::from(time) / f32::from(END));
        self.put((f32::from(buttons) / 40.0).min(1.5));
        self.put(f32::from(buttons.min(10)) / 10.0);
        self.steps(buttons.max(0) as usize, BUTTON_STEPS);
        self.put((f32::from(s.income[p]) / 20.0).min(1.5));
        self.put((f32::from(s.income[p]) * incomes as f32 / 60.0).min(1.5));
        let next = INCOMES.iter().find(|&&b| b > time).map_or(5, |b| b - time - 1);
        self.one(next as usize, 6);
        self.steps(incomes, INCOMES.len());
        self.put(f32::from(s.open(p)) / 81.0);
        self.flag(s.square == p as u8);
        // the end, if the seat only advances from here
        let rest = s.income[p] as f32 * incomes as f32 + f32::from(END - time);
        self.put(((f32::from(s.score(p)) + rest) / 100.0).clamp(-1.5, 1.5));
    }

    fn shape(&mut self, filled: u128, square_open: bool) {
        let f = Facts::of(filled);
        self.put(f.open as f32 / 81.0);
        self.put(f.pairs as f32 / 144.0);
        self.put(((4 * f.open - 2 * f.pairs) as f32 / 100.0).min(1.5));         // the outline
        self.steps(f.by_neighbors[0] as usize, 3);
        self.put((f.by_neighbors[1] as f32 / 10.0).min(1.5));
        self.put((f.by_neighbors[2] as f32 / 20.0).min(1.5));
        self.put(f.squares2 as f32 / 64.0);
        self.put((f.squares2 as f32 / 10.0).min(1.0));
        self.put(f.squares3 as f32 / 49.0);
        self.put(f.lines as f32 / 108.0);
        self.put(if square_open { f.best as f32 / 49.0 } else { 0.0 });
        self.put(if square_open { (f.best - 39).max(0) as f32 / 10.0 } else { 0.0 });
        // the open regions: how many, small ones, and the largest
        let (mut left, mut n, mut small, mut most) = (!filled & QUILT, 0, 0, 0);
        while left != 0 {
            let mut region = left & left.wrapping_neg();
            loop {
                let more = (region | region << 1 | region >> 1 | region << STRIDE | region >> STRIDE) & left;
                if more == region {
                    break;
                }
                region = more;
            }
            left &= !region;
            let size = region.count_ones();
            n += 1;
            small += u32::from(size < 5);
            most = most.max(size);
        }
        self.put((n as f32 / 8.0).min(1.5));
        self.put((small as f32 / 6.0).min(1.5));
        self.put(most as f32 / 81.0);
        self.put((most as f32 / 12.0).min(1.0));
    }
}

/// `turns`: one of the eight turns and mirrorings for the own quilt and for the other's.
/// They change nothing but the order of the cells.
pub fn observe(s: &State, p: usize, turns: [usize; 2], row: &mut [f32]) {
    row.fill(0.0);
    let q = 1 - p;
    let mut o = Out { row, at: 0 };
    o.flag(s.seat() == p);
    o.flag(s.hand == NOTHING);
    let lead = i16::from(s.time[q]) - i16::from(s.time[p]);
    o.one(lead.unsigned_abs() as usize, LEAD_STEPS);
    o.steps(LEATHERS.len() - s.leathers as usize, LEATHERS.len());
    let leather = LEATHERS.get(s.leathers as usize);
    for h in [s.time[p], s.time[q]] {
        o.put(leather.map_or(1.0, |&j| f32::from(j.saturating_sub(h)) / 20.0));
    }
    o.flag(s.square == NOBODY);
    o.put(f32::from(s.on_circle) / 33.0);

    if s.hand != NOTHING {
        let g = &PIECES[s.hand as usize];
        o.one(s.hand as usize, PATCHES + 1);
        o.flag(s.hand as usize != LEATHER);
        for x in [g.size, g.cost, g.time, g.income] {
            o.put(f32::from(x) / 10.0);
        }
    } else {
        o.at += HAND;
    }
    for i in 0..SLOTS {
        let Some(&k) = s.circle().get(i) else {
            o.at += SLOT;
            continue;
        };
        let g = &PIECES[k as usize];
        let to = (s.time[p] + g.time).min(END);
        let incomes = incomes_after(s.time[p]) - incomes_after(to);
        o.flag(true);
        o.put(f32::from(g.size) / 8.0);
        o.put(f32::from(g.cost) / 10.0);
        o.put(f32::from(g.time) / 6.0);
        o.put(f32::from(g.income) / 3.0);
        // what it's worth in points by the end, for either
        for h in [s.time[p], s.time[q]] {
            let worth = OPEN_COST * i16::from(g.size) + i16::from(g.income) * incomes_after(h) as i16
                - i16::from(g.cost) - i16::from(g.time);
            o.put(f32::from(worth) / 30.0);
        }
        o.flag(i16::from(g.cost) <= s.buttons[p] && s.fits(p, k as usize));
        o.flag(i16::from(g.cost) <= s.buttons[q] && s.fits(q, k as usize));
        o.flag(to <= s.time[q]);                                // moves again
        o.flag(incomes > 0);
        o.flag(leather.is_some_and(|&j| to >= j));
        o.put((f32::from(s.buttons[p]) - f32::from(g.cost)).clamp(-10.0, 10.0) / 10.0);
    }
    o.seat(s, p);
    o.seat(s, q);
    o.shape(s.filled[p], s.square == NOBODY);
    o.shape(s.filled[q], s.square == NOBODY);
    for (who, sym) in [(p, turns[0]), (q, turns[1])] {
        for c in 0..CELLS {
            if s.filled[who] & bit(c) != 0 {
                o.row[o.at + turned(c, sym)] = 1.0;
            }
        }
        o.at += CELLS;
    }
    for (i, &k) in s.circle().iter().enumerate() {
        o.row[o.at + i * PATCHES + k as usize] = 1.0;
    }
    debug_assert_eq!(o.at + PATCHES * PATCHES, obs_dim());
    debug_assert_eq!(SIDE * SIDE, CELLS);
}
