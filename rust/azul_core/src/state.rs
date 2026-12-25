//! The rules of Azul (the base game, colored side of the wall) for 2 to 4 players.
//!
//! - 100 tiles, 20 of each of five colors, in a bag. 5, 7 or 9 factories for 2, 3 or 4
//!   players get 4 tiles each at the start of a round; the marker lies in the center.
//! - A turn: take all tiles of one color from a factory, moving the rest of it to the
//!   center, or all of one color from the center. The first to take from the center also
//!   takes the marker, onto the next free place of their floor line, and starts the next round.
//! - The tiles go into one of five pattern lines (of 1 to 5 places), which holds one color at a
//!   time and never one that its wall row already has. What doesn't fit falls to the floor
//!   line; all of them may be put there. What doesn't fit on the floor goes to the lid.
//! - When all tiles are taken, every full pattern line puts one tile on the wall, from the top
//!   down, and the rest of the line goes to the lid. A tile scores the length of the row it is
//!   now part of, plus that of the column; a line of just itself doesn't count, but a tile
//!   without neighbors scores 1. Then the floor line costs 1, 1, 2, 2, 2, 3 and 3 points, never
//!   going below 0, and is cleared to the lid.
//! - An empty bag is refilled from the lid. If both are empty, the round starts with what there is.
//! - The game ends after the round in which someone fills a row of the wall. A full row is worth
//!   2 more points, a full column 7, all five tiles of a color 10. Most points win, then most
//!   full rows; players still tied share the win.
//!
//! The rulebook leaves two cases open. If the marker is taken with a full floor line, it costs
//! nothing more. And the game is over after `MAX_ROUNDS`, several times as long as real games,
//! so that bots which only drop tiles can't play for ever.
//!
//! The state is plain numbers, so a copy is cheap. The bag is kept as counts: which tiles come
//! out is drawn when a round is dealt, so the only secret in a state is its random generator.

use crate::rng::Rng;

pub const COLORS: usize = 5;
pub const ROWS: usize = 5;
pub const FLOOR: usize = 7;
pub const PENALTY: [i16; FLOOR + 1] = [0, 1, 2, 4, 6, 8, 11, 14]; // of the first n places
pub const PER_COLOR: u8 = 20;
pub const MAX_SEATS: usize = 4;
pub const MAX_SOURCES: usize = 10;
pub const MAX_ROUNDS: u8 = 30;
pub const ROW_BONUS: i16 = 2;
pub const COLUMN_BONUS: i16 = 7;
pub const COLOR_BONUS: i16 = 10;
/// On the floor line: the starting player's marker.
pub const MARKER: u8 = COLORS as u8;
/// The center among the sources; the factories are 1, 2, ...
pub const CENTER: usize = 0;
/// As a line: straight to the floor.
pub const TO_FLOOR: usize = ROWS;
/// Actions of one source: every color to every line or the floor.
pub const PER_SOURCE: usize = COLORS * (ROWS + 1);

pub const fn factories(players: usize) -> usize {
    2 * players + 1
}

pub const fn n_actions(players: usize) -> usize {
    (factories(players) + 1) * PER_SOURCE
}

pub fn action(source: usize, color: usize, line: usize) -> usize {
    source * PER_SOURCE + color * (ROWS + 1) + line
}

/// (source, color, line)
pub fn parts(a: usize) -> (usize, usize, usize) {
    (a / PER_SOURCE, a % PER_SOURCE / (ROWS + 1), a % (ROWS + 1))
}

/// The column of a color in a row of the wall.
pub fn column(row: usize, color: usize) -> usize {
    (row + color) % COLORS
}

/// The color of a place on the wall.
pub fn color_at(row: usize, col: usize) -> usize {
    (col + COLORS - row) % COLORS
}

#[derive(Clone, Copy, PartialEq, Debug)]
pub enum Phase {
    /// The seat `turn` takes tiles.
    Take,
    /// The round is over and the next one isn't dealt yet: only between `play` and `deal`.
    Deal,
    Over,
}

/// Rows of the wall, each a set of columns (bits).
pub type Wall = [u8; ROWS];

pub fn has(w: &Wall, row: usize, col: usize) -> bool {
    w[row] >> col & 1 == 1
}

/// Points for a tile put at (row, col), whose neighbors are in `w`: (across, down), 0 for a
/// line of just itself. A lonely tile scores 1.
pub fn lines_of(w: &Wall, row: usize, col: usize) -> (i16, i16) {
    let run = |dr: isize, dc: isize| {
        let (mut n, mut r, mut c) = (0, row as isize + dr, col as isize + dc);
        while (0..5).contains(&r) && (0..5).contains(&c) && has(w, r as usize, c as usize) {
            n += 1;
            r += dr;
            c += dc;
        }
        n
    };
    let line = |n: i16| if n > 0 { n + 1 } else { 0 };
    (line(run(0, -1) + run(0, 1)), line(run(-1, 0) + run(1, 0)))
}

pub fn points_at(w: &Wall, row: usize, col: usize) -> i16 {
    let (h, v) = lines_of(w, row, col);
    (h + v).max(1)
}

#[derive(Clone, Copy, Default, Debug)]
pub struct Line {
    pub color: u8, // meaningless while n is 0
    pub n: u8,
}

#[derive(Clone, Copy, Default, Debug)]
pub struct Seat {
    pub wall: Wall,
    pub lines: [Line; ROWS],
    pub floor: [u8; FLOOR],
    pub n_floor: u8,
    pub score: i16,
    /// Points so far for tiles put on the wall, and lost on the floor line.
    pub placed: i16,
    pub lost: i16,
}

impl Seat {
    pub fn fits(&self, color: usize, row: usize) -> bool {
        let l = self.lines[row];
        !has(&self.wall, row, column(row, color))
            && (l.n == 0 || (l.color as usize == color && (l.n as usize) < row + 1))
    }

    pub fn full(&self, row: usize) -> bool {
        self.lines[row].n as usize == row + 1
    }

    pub fn has_marker(&self) -> bool {
        self.floor[..self.n_floor as usize].contains(&MARKER)
    }

    pub fn full_rows(&self) -> i16 {
        self.wall.iter().filter(|&&r| r == 31).count() as i16
    }

    pub fn full_columns(&self) -> i16 {
        self.wall.iter().fold(31, |a, b| a & b).count_ones() as i16
    }

    pub fn full_colors(&self) -> i16 {
        (0..COLORS).filter(|&c| (0..ROWS).all(|r| has(&self.wall, r, column(r, c)))).count() as i16
    }

    pub fn bonus(&self) -> i16 {
        ROW_BONUS * self.full_rows() + COLUMN_BONUS * self.full_columns() + COLOR_BONUS * self.full_colors()
    }

    /// The wall, and the points gained, once this seat's full lines are on the wall.
    pub fn tiled(&self) -> (Wall, i16) {
        let (mut w, mut points) = (self.wall, 0);
        for r in (0..ROWS).filter(|&r| self.full(r)) {
            let c = column(r, self.lines[r].color as usize);
            points += points_at(&w, r, c);
            w[r] |= 1 << c;
        }
        (w, points)
    }
}

/// What happened, for the site's texts and pictures.
#[derive(Clone, Copy, Debug, PartialEq)]
pub enum Event {
    Take { seat: u8, source: u8, color: u8, n: u8, line: u8, fallen: u8, marker: bool },
    Place { seat: u8, row: u8, color: u8, across: i16, down: i16 },
    Floor { seat: u8, lost: i16 },
    Bonus { seat: u8, rows: i16, columns: i16, colors: i16 },
    Deal { round: u8 },
}

#[derive(Clone, Copy, Debug)]
pub struct State {
    pub n: usize,
    /// Tiles by color in the center (0) and on each factory.
    pub sources: [[u8; COLORS]; MAX_SOURCES],
    /// The marker is still in the center.
    pub marker: bool,
    pub bag: [u8; COLORS],
    pub lid: [u8; COLORS],
    pub seats: [Seat; MAX_SEATS],
    pub turn: usize,
    /// Who starts the next round.
    pub next: usize,
    /// Rounds dealt so far.
    pub round: u8,
    pub phase: Phase,
    rng: Rng,
}

impl State {
    /// A new game, with its first round dealt; seat 0 starts.
    pub fn new(players: usize, seed: u64) -> Self {
        assert!((2..=MAX_SEATS).contains(&players));
        let mut s = State {
            n: players,
            sources: [[0; COLORS]; MAX_SOURCES],
            marker: false,
            bag: [PER_COLOR; COLORS],
            lid: [0; COLORS],
            seats: [Seat::default(); MAX_SEATS],
            turn: 0,
            next: 0,
            round: 0,
            phase: Phase::Deal,
            rng: Rng(seed),
        };
        s.deal();
        s
    }

    pub fn is_over(&self) -> bool {
        self.phase == Phase::Over
    }

    pub fn n_sources(&self) -> usize {
        factories(self.n) + 1
    }

    /// Make the tiles still to come a new random draw.
    pub fn reseed(&mut self, seed: u64) {
        self.rng = Rng(seed);
    }

    /// Fill the factories. Their places mean nothing, so they are kept in a fixed order
    /// (by content), which gives a network fewer positions to learn.
    pub fn deal(&mut self) {
        debug_assert_eq!(self.phase, Phase::Deal);
        for f in 1..self.n_sources() {
            for _ in 0..4 {
                let mut left: usize = self.bag.iter().map(|&x| x as usize).sum();
                if left == 0 {
                    self.bag = std::mem::take(&mut self.lid);
                    left = self.bag.iter().map(|&x| x as usize).sum();
                    if left == 0 {
                        break;
                    }
                }
                let mut k = self.rng.below(left);
                let c = (0..COLORS)
                    .find(|&c| {
                        let here = k < self.bag[c] as usize;
                        if !here {
                            k -= self.bag[c] as usize;
                        }
                        here
                    })
                    .expect("a tile");
                self.bag[c] -= 1;
                self.sources[f][c] += 1;
            }
        }
        let n = self.n_sources();
        self.sources[1..n].sort_unstable_by(|a, b| b.cmp(a));
        self.marker = true;
        self.round += 1;
        self.turn = self.next;
        self.phase = Phase::Take;
    }

    pub fn is_legal(&self, a: usize) -> bool {
        let (s, c, l) = parts(a);
        self.phase == Phase::Take
            && s < self.n_sources()
            && self.sources[s][c] > 0
            && (l == TO_FLOOR || self.seats[self.turn].fits(c, l))
    }

    /// Calls `f` with every legal action, in order.
    pub fn each_legal(&self, mut f: impl FnMut(usize)) {
        if self.phase != Phase::Take {
            return;
        }
        let me = &self.seats[self.turn];
        let mut fits = [0u8; COLORS];
        for (c, m) in fits.iter_mut().enumerate() {
            *m = (0..ROWS).filter(|&r| me.fits(c, r)).fold(1 << TO_FLOOR, |m, r| m | 1 << r);
        }
        for s in 0..self.n_sources() {
            for c in (0..COLORS).filter(|&c| self.sources[s][c] > 0) {
                (0..=ROWS).filter(|&l| fits[c] >> l & 1 == 1).for_each(|l| f(action(s, c, l)));
            }
        }
    }

    pub fn legal(&self) -> Vec<usize> {
        let mut out = Vec::with_capacity(96);
        self.each_legal(|a| out.push(a));
        out
    }

    /// One turn, and what follows from it up to the next one.
    pub fn step(&mut self, a: usize, mut log: impl FnMut(Event)) {
        self.play(a, &mut log);
        if self.phase == Phase::Deal {
            self.deal();
            log(Event::Deal { round: self.round });
        }
    }

    /// Like `step`, but a new round is left to `deal`, so nothing random happens here.
    /// The action must be legal.
    pub fn play(&mut self, a: usize, log: &mut impl FnMut(Event)) {
        debug_assert!(self.is_legal(a));
        let (source, color, line) = parts(a);
        let p = self.turn;
        let n = std::mem::take(&mut self.sources[source][color]);
        let marker = source == CENTER && self.marker;
        if source == CENTER {
            if marker {
                self.marker = false;
                self.next = p;
                self.drop(p, MARKER);
            }
        } else {
            let rest = std::mem::take(&mut self.sources[source]);
            (0..COLORS).for_each(|c| self.sources[CENTER][c] += rest[c]);
        }
        let mut kept = 0;
        if line != TO_FLOOR {
            let l = &mut self.seats[p].lines[line];
            kept = n.min(line as u8 + 1 - l.n);
            *l = Line { color: color as u8, n: l.n + kept };
        }
        (kept..n).for_each(|_| self.drop(p, color as u8));
        log(Event::Take {
            seat: p as u8, source: source as u8, color: color as u8, n, line: line as u8, fallen: n - kept, marker,
        });
        self.turn = (p + 1) % self.n;
        if self.sources[..self.n_sources()].iter().all(|s| *s == [0; COLORS]) {
            self.end_round(log);
        }
    }

    /// One tile to a floor line, or to the lid if that is full.
    fn drop(&mut self, p: usize, tile: u8) {
        let me = &mut self.seats[p];
        if (me.n_floor as usize) < FLOOR {
            me.floor[me.n_floor as usize] = tile;
            me.n_floor += 1;
        } else if tile != MARKER {
            self.lid[tile as usize] += 1;
        }
    }

    fn end_round(&mut self, log: &mut impl FnMut(Event)) {
        let mut last = self.round >= MAX_ROUNDS;
        for p in 0..self.n {
            let me = &mut self.seats[p];
            for row in 0..ROWS {
                if !me.full(row) {
                    continue;
                }
                let color = std::mem::take(&mut me.lines[row]).color as usize;
                let col = column(row, color);
                let (across, down) = lines_of(&me.wall, row, col);
                let points = (across + down).max(1);
                me.wall[row] |= 1 << col;
                me.score += points;
                me.placed += points;
                self.lid[color] += row as u8;
                log(Event::Place { seat: p as u8, row: row as u8, color: color as u8, across, down });
            }
            if me.n_floor > 0 {
                let lost = PENALTY[me.n_floor as usize].min(me.score);
                me.score -= lost;
                me.lost += lost;
                me.floor[..me.n_floor as usize].iter().filter(|&&t| t != MARKER).for_each(|&t| self.lid[t as usize] += 1);
                me.n_floor = 0;
                log(Event::Floor { seat: p as u8, lost });
            }
            last |= me.full_rows() > 0;
        }
        self.turn = self.next;
        self.phase = Phase::Deal;
        if last {
            self.phase = Phase::Over;
            for (p, me) in self.seats[..self.n].iter_mut().enumerate() {
                me.score += me.bonus();
                if me.bonus() > 0 {
                    log(Event::Bonus {
                        seat: p as u8, rows: me.full_rows(), columns: me.full_columns(), colors: me.full_colors(),
                    });
                }
            }
        }
    }

    /// What places are decided by: more is better.
    pub fn rank_key(&self, p: usize) -> (i16, i16) {
        (self.seats[p].score, self.seats[p].full_rows())
    }

    /// +1 to -1 by place (shared places share), plus `coef * clip(own - best other)`.
    pub fn rewards(&self, coef: f64, clip: f64) -> [f32; MAX_SEATS] {
        let mut out = [0.0; MAX_SEATS];
        for p in 0..self.n {
            let others = || (0..self.n).filter(move |&q| q != p);
            let above = others().filter(|&q| self.rank_key(q) > self.rank_key(p)).count() as f64;
            let below = others().filter(|&q| self.rank_key(q) < self.rank_key(p)).count() as f64;
            let best = others().map(|q| self.seats[q].score).max().unwrap();
            let margin = f64::from(self.seats[p].score - best).clamp(-clip, clip);
            out[p] = ((below - above) / (self.n - 1) as f64) as f32 + (coef * margin) as f32;
        }
        out
    }
}
