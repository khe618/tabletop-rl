//! The rules of Patchwork, Uwe Rosenberg's game for two.
//!
//! Each player sews a quilt of 9 x 9 cells while both move along the time board, from space 0
//! to 53. The player whose time token is further back moves; when both are on the same space,
//! the one who got there last (seat 0 at the start). A turn is one of two things:
//!
//! - **Advance**: move to the space after the other player's, and get a button for every space
//!   moved.
//! - **Buy** one of the next three patches of the circle, pay for it, sew it on the quilt
//!   (turned or mirrored at will) and move on by its time. The circle goes on from behind the
//!   bought patch, and those passed over come round again.
//!
//! Passing or reaching an **income space** pays a button for every button sewn on the quilt.
//! The first to pass or reach each of five other spaces gets the **leather patch** there, one
//! cell, and places it at once. The first to fill some 7 x 7 square gets 7 points. Nobody goes
//! past the last space, and when both are there the game is over. Then every button is a point
//! and every open cell costs 2. A tie goes to whoever got to the last space first.
//!
//! A patch that doesn't fit can't be bought. A leather patch for a full quilt is lost. After
//! the circle is shuffled nothing is random and nothing is secret.
//!
//! Buying is two actions, first which patch and then where. **Actions**: 0 advances, 1 to 3 buy
//! that patch of the circle, and `FIRST_PLACE + i` puts the piece at hand in its `i`-th place
//! (`patches::Patch::places`).

use crate::patches::{bit, CELLS, PIECES, LEATHER, MOST_PLACES, PATCHES, SIDE, SMALLEST, QUILT};
use crate::rng::Rng;

pub const END: u8 = 53;
pub const INCOMES: [u8; 9] = [5, 11, 17, 23, 29, 35, 41, 47, 53];
pub const LEATHERS: [u8; 5] = [20, 26, 32, 44, 50];
pub const START_BUTTONS: i16 = 5;
pub const SQUARE: usize = 7;
pub const SQUARE_POINTS: i16 = 7;
pub const OPEN_COST: i16 = 2;
/// How many patches of the circle are within reach.
pub const REACH: usize = 3;
pub const FIRST_PLACE: usize = REACH + 1;
pub const NOBODY: u8 = 2;
pub const NOTHING: u8 = u8::MAX;

pub fn n_actions() -> usize {
    FIRST_PLACE + *MOST_PLACES
}

/// The nine 7 x 7 squares.
pub const SQUARES: [u128; 9] = {
    let (mut out, mut i) = ([0; 9], 0);
    while i < 9 {
        let mut c = 0;
        while c < SQUARE * SQUARE {
            out[i] |= bit((i / 3 + c / SQUARE) * SIDE + i % 3 + c % SQUARE);
            c += 1;
        }
        i += 1;
    }
    out
};

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct State {
    /// Filled cells; the border counts as filled.
    pub filled: [u128; 2],
    pub buttons: [i16; 2],
    pub income: [u8; 2],
    pub time: [u8; 2],
    pub turn: u8,
    /// The piece the seat to act has to place, or `NOTHING`.
    pub hand: u8,
    /// Who has the points for the square.
    pub square: u8,
    /// Who got to the last space first.
    pub first: u8,
    /// Leather patches that are gone.
    pub leathers: u8,
    pub on_circle: u8,
    circle: [u8; PATCHES],
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Event {
    Advance { seat: u8, spaces: u8 },
    Buy { seat: u8, patch: u8, slot: u8 },
    Place { seat: u8, piece: u8, place: u16 },
    Income { seat: u8, buttons: u8 },
    Leather { seat: u8, lost: bool },
    Square { seat: u8 },
    End { seat: u8 },
}

impl State {
    pub fn new(seed: u64) -> Self {
        let mut rng = Rng(seed);
        let mut circle: [u8; PATCHES] = std::array::from_fn(|i| i as u8);
        // the smallest patch is the last of the circle
        circle.swap(SMALLEST, PATCHES - 1);
        for i in (1..PATCHES - 1).rev() {
            circle.swap(i, rng.below(i + 1));
        }
        State {
            filled: [!QUILT; 2], buttons: [START_BUTTONS; 2], income: [0; 2], time: [0; 2], turn: 0, hand: NOTHING,
            square: NOBODY, first: NOBODY, leathers: 0, on_circle: PATCHES as u8, circle,
        }
    }

    /// For `from_bytes`: each field in order, the lowest byte first.
    pub fn to_bytes(&self) -> Vec<u8> {
        let mut out: Vec<u8> = self.filled.iter().flat_map(|x| x.to_le_bytes()).collect();
        out.extend(self.buttons.iter().flat_map(|x| x.to_le_bytes()));
        out.extend(self.income);
        out.extend(self.time);
        out.extend([self.turn, self.hand, self.square, self.first, self.leathers, self.on_circle]);
        out.extend(self.circle);
        out
    }

    /// None if that can't be a position.
    pub fn from_bytes(x: &[u8]) -> Option<Self> {
        let x: &[u8; 46 + PATCHES] = x.try_into().ok()?;
        let cells = |i: usize| u128::from_le_bytes(std::array::from_fn(|k| x[16 * i + k]));
        let buttons = |i: usize| i16::from_le_bytes([x[32 + 2 * i], x[33 + 2 * i]]);
        let s = State {
            filled: [cells(0), cells(1)], buttons: [buttons(0), buttons(1)], income: [x[36], x[37]],
            time: [x[38], x[39]], turn: x[40], hand: x[41], square: x[42], first: x[43], leathers: x[44],
            on_circle: x[45], circle: std::array::from_fn(|i| x[46 + i]),
        };
        let fine = s.filled.iter().all(|f| f & !QUILT == !QUILT) && s.time.iter().all(|&t| t <= END) && s.turn < 2
            && (s.hand == NOTHING || PIECES.get(s.hand as usize).is_some_and(|_| s.fits(s.seat(), s.hand as usize)))
            && s.square <= NOBODY && s.first <= NOBODY && s.leathers as usize <= LEATHERS.len()
            && s.on_circle as usize <= PATCHES && s.circle.iter().all(|&k| (k as usize) < PATCHES);
        fine.then_some(s)
    }

    pub fn circle(&self) -> &[u8] {
        &self.circle[..self.on_circle as usize]
    }

    pub fn seat(&self) -> usize {
        self.turn as usize
    }

    pub fn is_over(&self) -> bool {
        self.time == [END; 2] && self.hand == NOTHING
    }

    pub fn open(&self, p: usize) -> i16 {
        CELLS as i16 - (self.filled[p] & QUILT).count_ones() as i16
    }

    pub fn incomes_left(&self, p: usize) -> usize {
        incomes_after(self.time[p])
    }

    /// Points if the game ended now.
    pub fn score(&self, p: usize) -> i16 {
        self.buttons[p] - OPEN_COST * self.open(p) + if self.square == p as u8 { SQUARE_POINTS } else { 0 }
    }

    pub fn winner(&self) -> usize {
        match self.score(0).cmp(&self.score(1)) {
            std::cmp::Ordering::Greater => 0,
            std::cmp::Ordering::Less => 1,
            std::cmp::Ordering::Equal => usize::from(self.first != 0),
        }
    }

    /// +1 and -1, and a little for the margin.
    pub fn rewards(&self, coef: f64, clip: f64) -> [f32; 2] {
        let won = if self.winner() == 0 { 1.0 } else { -1.0 };
        let x = (won + coef * f64::from(self.score(0) - self.score(1)).clamp(-clip, clip)) as f32;
        [x, -x]
    }

    pub fn fits(&self, p: usize, piece: usize) -> bool {
        PIECES[piece].places.iter().any(|x| x.mask & self.filled[p] == 0)
    }

    pub fn each_legal(&self, mut f: impl FnMut(usize)) {
        if self.is_over() {
            return;
        }
        let p = self.seat();
        if self.hand != NOTHING {
            for (i, x) in PIECES[self.hand as usize].places.iter().enumerate() {
                if x.mask & self.filled[p] == 0 {
                    f(FIRST_PLACE + i);
                }
            }
            return;
        }
        f(0);
        for (i, &k) in self.circle().iter().take(REACH).enumerate() {
            if i16::from(PIECES[k as usize].cost) <= self.buttons[p] && self.fits(p, k as usize) {
                f(1 + i);
            }
        }
    }

    pub fn legal(&self) -> Vec<usize> {
        let mut out = Vec::new();
        self.each_legal(|a| out.push(a));
        out
    }

    pub fn is_legal(&self, a: usize) -> bool {
        self.legal().contains(&a)
    }

    /// Play a legal action.
    pub fn step(&mut self, a: usize, log: &mut impl FnMut(Event)) {
        let (p, seat) = (self.seat(), self.turn);
        if a == 0 {
            let to = (self.time[1 - p] + 1).min(END);
            let spaces = to - self.time[p];
            self.buttons[p] += i16::from(spaces);
            log(Event::Advance { seat, spaces });
            self.pass(spaces, log);
        } else if a < FIRST_PLACE {
            let (slot, n) = (a - 1, self.on_circle as usize);
            let patch = self.circle[slot];
            self.buttons[p] -= i16::from(PIECES[patch as usize].cost);
            self.circle[..n].rotate_left(slot + 1);           // the bought patch is the last now
            self.on_circle -= 1;
            self.hand = patch;
            log(Event::Buy { seat, patch, slot: slot as u8 });
        } else {
            let piece = std::mem::replace(&mut self.hand, NOTHING);
            let sewn = &PIECES[piece as usize];
            self.filled[p] |= sewn.places[a - FIRST_PLACE].mask;
            self.income[p] += sewn.income;
            log(Event::Place { seat, piece, place: (a - FIRST_PLACE) as u16 });
            if self.square == NOBODY && SQUARES.iter().any(|&m| m & !self.filled[p] == 0) {
                self.square = seat;
                log(Event::Square { seat });
            }
            self.pass(sewn.time, log);
        }
    }

    /// Move the time token of the seat to act, and see who is next.
    fn pass(&mut self, spaces: u8, log: &mut impl FnMut(Event)) {
        let (p, seat) = (self.seat(), self.turn);
        let from = self.time[p];
        let to = (from + spaces).min(END);
        self.time[p] = to;
        for _ in 0..incomes_after(from) - incomes_after(to) {
            self.buttons[p] += i16::from(self.income[p]);
            log(Event::Income { seat, buttons: self.income[p] });
        }
        if to == END && from < END {
            if self.first == NOBODY {
                self.first = seat;
            }
            log(Event::End { seat });
        }
        // no move is long enough to get two
        if LEATHERS.get(self.leathers as usize).is_some_and(|&h| h <= to) {
            self.leathers += 1;
            let lost = self.filled[p] == u128::MAX;
            if !lost {
                self.hand = LEATHER as u8;
            }
            log(Event::Leather { seat, lost });
        }
        if self.hand == NOTHING && to > self.time[1 - p] {
            self.turn = 1 - seat;
        }
    }
}

/// Income spaces still ahead.
pub fn incomes_after(time: u8) -> usize {
    INCOMES.iter().filter(|&&b| b > time).count()
}
