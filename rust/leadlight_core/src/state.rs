//! The rules of Leadlight, a game for two.
//!
//! Each player glazes a window of 9 x 9 cells while the day passes: 53 hours, from 0. The
//! player whose marker is further back moves; when both are at the same hour, the one who got
//! there last (seat 0 at the start). A turn is one of two things:
//!
//! - **Wait**: move to the hour after the other player's, and get a coin for every hour moved.
//! - **Buy** one of the next three panes of the rack, pay for it, put it in the window (turned
//!   or mirrored at will) and move on by its time. The rack is a ring: it goes on from behind
//!   the bought pane, and those passed over come round again.
//!
//! Passing or reaching a **bell** pays a coin for every sun in the window. The first to pass or
//! reach each of five hours gets the **jewel** there, one cell of glass, and places it at once.
//! The first to fill some 7 x 7 square gets 7 points. The day ends at hour 53, for each player
//! apart. Then every coin is a point and every open cell costs 2. A tie goes to whoever
//! finished the day first.
//!
//! A pane that doesn't fit can't be bought. A jewel for a full window is lost. After the rack
//! is shuffled nothing is random and nothing is secret.
//!
//! Buying is two actions, first which pane and then where. **Actions**: 0 waits, 1 to 3 buy
//! that pane of the rack, and `FIRST_PLACE + i` puts the piece at hand in its `i`-th place
//! (`glass::Pane::places`).

use crate::glass::{bit, CELLS, GLASS, JEWEL, MOST_PLACES, PANES, SIDE, SMALLEST, WINDOW};
use crate::rng::Rng;

pub const END: u8 = 53;
pub const BELLS: [u8; 9] = [5, 11, 17, 23, 29, 35, 41, 47, 53];
pub const JEWELS: [u8; 5] = [20, 26, 32, 44, 50];
pub const START_COINS: i16 = 5;
pub const SQUARE: usize = 7;
pub const SQUARE_POINTS: i16 = 7;
pub const OPEN_COST: i16 = 2;
/// How many panes of the rack are within reach.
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
    pub coins: [i16; 2],
    pub suns: [u8; 2],
    pub hour: [u8; 2],
    pub turn: u8,
    /// The piece the seat to act has to place, or `NOTHING`.
    pub hand: u8,
    /// Who has the points for the square.
    pub square: u8,
    /// Who finished the day first.
    pub first: u8,
    /// Jewels that are gone.
    pub jewels: u8,
    pub on_rack: u8,
    rack: [u8; PANES],
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Event {
    Wait { seat: u8, hours: u8 },
    Buy { seat: u8, pane: u8, slot: u8 },
    Place { seat: u8, piece: u8, place: u16 },
    Bell { seat: u8, coins: u8 },
    Jewel { seat: u8, lost: bool },
    Square { seat: u8 },
    End { seat: u8 },
}

impl State {
    pub fn new(seed: u64) -> Self {
        let mut rng = Rng(seed);
        let mut rack: [u8; PANES] = std::array::from_fn(|i| i as u8);
        // the smallest pane is the last of the ring
        rack.swap(SMALLEST, PANES - 1);
        for i in (1..PANES - 1).rev() {
            rack.swap(i, rng.below(i + 1));
        }
        State {
            filled: [!WINDOW; 2], coins: [START_COINS; 2], suns: [0; 2], hour: [0; 2], turn: 0, hand: NOTHING,
            square: NOBODY, first: NOBODY, jewels: 0, on_rack: PANES as u8, rack,
        }
    }

    pub fn rack(&self) -> &[u8] {
        &self.rack[..self.on_rack as usize]
    }

    pub fn seat(&self) -> usize {
        self.turn as usize
    }

    pub fn is_over(&self) -> bool {
        self.hour == [END; 2] && self.hand == NOTHING
    }

    pub fn open(&self, p: usize) -> i16 {
        CELLS as i16 - (self.filled[p] & WINDOW).count_ones() as i16
    }

    pub fn bells_left(&self, p: usize) -> usize {
        bells_after(self.hour[p])
    }

    /// Points if the game ended now.
    pub fn score(&self, p: usize) -> i16 {
        self.coins[p] - OPEN_COST * self.open(p) + if self.square == p as u8 { SQUARE_POINTS } else { 0 }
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
        GLASS[piece].places.iter().any(|x| x.mask & self.filled[p] == 0)
    }

    pub fn each_legal(&self, mut f: impl FnMut(usize)) {
        if self.is_over() {
            return;
        }
        let p = self.seat();
        if self.hand != NOTHING {
            for (i, x) in GLASS[self.hand as usize].places.iter().enumerate() {
                if x.mask & self.filled[p] == 0 {
                    f(FIRST_PLACE + i);
                }
            }
            return;
        }
        f(0);
        for (i, &k) in self.rack().iter().take(REACH).enumerate() {
            if i16::from(GLASS[k as usize].cost) <= self.coins[p] && self.fits(p, k as usize) {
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
            let to = (self.hour[1 - p] + 1).min(END);
            let hours = to - self.hour[p];
            self.coins[p] += i16::from(hours);
            log(Event::Wait { seat, hours });
            self.pass(hours, log);
        } else if a < FIRST_PLACE {
            let (slot, n) = (a - 1, self.on_rack as usize);
            let pane = self.rack[slot];
            self.coins[p] -= i16::from(GLASS[pane as usize].cost);
            self.rack[..n].rotate_left(slot + 1);           // the bought pane is the last now
            self.on_rack -= 1;
            self.hand = pane;
            log(Event::Buy { seat, pane, slot: slot as u8 });
        } else {
            let piece = std::mem::replace(&mut self.hand, NOTHING);
            let glass = &GLASS[piece as usize];
            self.filled[p] |= glass.places[a - FIRST_PLACE].mask;
            self.suns[p] += glass.suns;
            log(Event::Place { seat, piece, place: (a - FIRST_PLACE) as u16 });
            if self.square == NOBODY && SQUARES.iter().any(|&m| m & !self.filled[p] == 0) {
                self.square = seat;
                log(Event::Square { seat });
            }
            self.pass(glass.time, log);
        }
    }

    /// Move the marker of the seat to act, and see who is next.
    fn pass(&mut self, hours: u8, log: &mut impl FnMut(Event)) {
        let (p, seat) = (self.seat(), self.turn);
        let from = self.hour[p];
        let to = (from + hours).min(END);
        self.hour[p] = to;
        for _ in 0..bells_after(from) - bells_after(to) {
            self.coins[p] += i16::from(self.suns[p]);
            log(Event::Bell { seat, coins: self.suns[p] });
        }
        if to == END && from < END {
            if self.first == NOBODY {
                self.first = seat;
            }
            log(Event::End { seat });
        }
        // no move is long enough to get two
        if JEWELS.get(self.jewels as usize).is_some_and(|&h| h <= to) {
            self.jewels += 1;
            let lost = self.filled[p] == u128::MAX;
            if !lost {
                self.hand = JEWEL as u8;
            }
            log(Event::Jewel { seat, lost });
        }
        if self.hand == NOTHING && to > self.hour[1 - p] {
            self.turn = 1 - seat;
        }
    }
}

/// Bells still to come at this hour.
pub fn bells_after(hour: u8) -> usize {
    BELLS.iter().filter(|&&b| b > hour).count()
}
