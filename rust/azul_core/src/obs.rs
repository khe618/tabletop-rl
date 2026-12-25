//! What a seat sees, as numbers of about 0 to 1: itself first, then the others in turn
//! order. Nothing in Azul is secret except which tiles come next, so nothing is left out.
//! Counts that matter by the piece are also given as steps ("at least 1, at least 2, ...").

use crate::state::{
    color_at, column, has, points_at, Phase, Seat, State, COLORS, COLUMN_BONUS, COLOR_BONUS, FLOOR, MAX_ROUNDS, PENALTY, ROWS,
};

const CENTER_STEPS: usize = 8;
const FLAGS: usize = 6;
const FACTORY: usize = COLORS * 4;
const CENTER: usize = COLORS * (CENTER_STEPS + 1) + 1;
const BAG: usize = 2 * COLORS;
const LINE: usize = COLORS + 1 + ROWS;

pub fn obs_dim(players: usize) -> usize {
    layout(players).last().unwrap().2
}

/// (name, start, end) of every part.
pub fn layout(players: usize) -> Vec<(String, usize, usize)> {
    let mut parts = vec![("flags".into(), FLAGS), ("center".into(), CENTER)];
    parts.push(("factories".into(), (2 * players + 1) * FACTORY));
    parts.push(("bag_and_lid".into(), BAG));
    for i in 0..players {
        let who = if i == 0 { "me".into() } else { format!("other{i}") };
        for (k, n) in [("wall", 25), ("lines", ROWS * LINE), ("floor", FLOOR + 1), ("points", 5),
                       ("rows", ROWS), ("columns", ROWS), ("colors", ROWS), ("worth", 25)] {
            parts.push((format!("{who}.{k}"), n));
        }
    }
    let mut at = 0;
    parts.into_iter().map(|(k, n): (String, usize)| { at += n; (k, at - n, at) }).collect()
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

    fn seat(&mut self, q: &Seat) {
        for r in 0..ROWS {
            (0..COLORS).for_each(|c| self.flag(has(&q.wall, r, c)));
        }
        for (r, l) in q.lines.iter().enumerate() {
            (0..COLORS).for_each(|c| self.flag(l.n > 0 && l.color as usize == c));
            self.put(f32::from(l.n) / (r + 1) as f32);
            self.steps(r + 1 - l.n as usize, ROWS);       // places left
        }
        self.steps(q.n_floor as usize, FLOOR);
        self.flag(q.has_marker());
        // the wall as it will be if the round ends now
        let (w, gain) = q.tiled();
        let lost = PENALTY[q.n_floor as usize];
        self.put(f32::from(q.score) / 50.0);
        self.put(f32::from(gain) / 20.0);
        self.put(f32::from(lost) / 14.0);
        self.put(f32::from((q.score + gain - lost).max(0)) / 50.0);
        self.flag(w.contains(&31));
        w.iter().for_each(|r| self.put(r.count_ones() as f32 / 5.0));
        (0..COLORS).for_each(|c| self.put((0..ROWS).filter(|&r| has(&w, r, c)).count() as f32 / 5.0));
        (0..COLORS).for_each(|c| self.put((0..ROWS).filter(|&r| has(&w, r, column(r, c))).count() as f32 / 5.0));
        for r in 0..ROWS {
            (0..COLORS).for_each(|c| self.put(if has(&w, r, c) { 0.0 } else { f32::from(worth(&w, r, c)) / 10.0 }));
        }
    }
}

/// Points for a tile here, with the bonus if it fills a column or a color.
fn worth(w: &[u8; ROWS], r: usize, c: usize) -> i16 {
    let rest = |f: &dyn Fn(usize) -> usize| (0..ROWS).filter(|&k| k != r).all(|k| has(w, k, f(k)));
    let color = color_at(r, c);
    points_at(w, r, c)
        + if rest(&|_| c) { COLUMN_BONUS } else { 0 }
        + if rest(&|k| column(k, color)) { COLOR_BONUS } else { 0 }
}

pub fn observe(s: &State, p: usize, row: &mut [f32]) {
    row.fill(0.0);
    let mut o = Out { row, at: 0 };
    let sources = &s.sources[..s.n_sources()];
    let groups: usize = sources.iter().map(|x| x.iter().filter(|&&n| n > 0).count()).sum();
    o.flag(s.turn == p);
    o.flag(s.phase == Phase::Take);
    o.put(f32::from(s.round) / 10.0);
    o.flag(s.round >= MAX_ROUNDS);
    o.put(groups as f32 / 20.0);
    o.flag(groups % 2 == 1);
    for &n in &sources[0] {
        o.steps(n as usize, CENTER_STEPS);
        o.put(f32::from(n) / 10.0);
    }
    o.flag(s.marker);
    sources[1..].iter().flatten().for_each(|&n| o.steps(n as usize, 4));
    s.bag.iter().chain(&s.lid).for_each(|&n| o.put(f32::from(n) / 20.0));
    (0..s.n).for_each(|i| o.seat(&s.seats[(p + i) % s.n]));
    debug_assert_eq!(o.at, obs_dim(s.n));
}

