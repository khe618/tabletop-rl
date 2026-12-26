//! The fixed vocabulary of answers. Every decision is answered with one number
//! below `N_ANSWERS`, which means the same thing whatever the question:
//!
//! | From | Count | Meaning |
//! |---|---|---|
//! | 0   | 3   | turn action: gain food, lay eggs, draw cards (playing a bird is its card, below) |
//! | 3   | 3   | habitat |
//! | 6   | 5   | food |
//! | 11  | 7   | die: a face with one food, then the two-food face taken as invertebrate, as seed |
//! | 18  | 1   | reroll the birdfeeder |
//! | 19  | 15  | place on your mat, habitat * 5 + column |
//! | 34  | 4   | tray places, then the deck |
//! | 38  | 3   | yes, no, done (stop or decline) |
//! | 41  | 2   | you first, the opponent to the left first |
//! | 43  | 26  | bonus card |
//! | 69  | 180 | bird card |
//! | 249 | 3   | the second, third and fourth opponent to the left first (with more players) |
//!
//! So games of `n` players use the first `answers_for(n)`, and two players' answers
//! mean the same at every table.

use crate::data::{data, BirdSet, FOODS, HABITATS};
#[cfg(test)]
use crate::data::N_BIRDS;
use crate::state::MAX_PLAYERS;

pub const GAIN: u8 = 0;
pub const LAY: u8 = 1;
pub const DRAW: u8 = 2;
pub const HABITAT: u8 = 3;
pub const FOOD: u8 = 6;
pub const DIE: u8 = 11;
pub const REROLL: u8 = 18;
pub const PLACE: u8 = 19;
pub const TRAY: u8 = 34;
pub const DECK: u8 = 37;
pub const YES: u8 = 38;
pub const NO: u8 = 39;
pub const DONE: u8 = 40;
pub const ME_FIRST: u8 = 41;
pub const OPPONENT_FIRST: u8 = 42;
pub const BONUS: u8 = 43;
pub const BIRD: u8 = 69;
pub const FURTHER_FIRST: u8 = 249;
pub const N_ANSWERS: usize = FURTHER_FIRST as usize + MAX_PLAYERS - 2;

pub fn answers_for(n: u8) -> usize {
    FURTHER_FIRST as usize + n as usize - 2
}

/// "The player `k` places to the left goes first."
#[inline]
pub fn goes_first(k: u8) -> u8 {
    if k < 2 { ME_FIRST + k } else { FURTHER_FIRST + k - 2 }
}

/// The `k` of `goes_first`.
#[inline]
pub fn first_of(a: u8) -> u8 {
    if a >= FURTHER_FIRST { a - FURTHER_FIRST + 2 } else { a - ME_FIRST }
}

/// A set of answers.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct Mask(pub [u64; 4]);

impl Mask {
    #[inline]
    pub fn add(&mut self, a: u8) {
        self.0[a as usize >> 6] |= 1 << (a & 63);
    }
    /// The answers `base + i` for every bit i of `bits`.
    #[inline]
    pub fn add_bits(&mut self, base: u8, bits: u32) {
        let wide = (bits as u128) << (base & 63);
        self.0[base as usize >> 6] |= wide as u64;
        if wide >> 64 != 0 {
            self.0[(base as usize >> 6) + 1] |= (wide >> 64) as u64;
        }
    }
    #[inline]
    pub fn add_birds(&mut self, s: &BirdSet) {
        const SHIFT: u32 = (BIRD & 63) as u32;
        for i in 0..3 {
            self.0[i + 1] |= s.0[i] << SHIFT;
            if i < 2 {
                self.0[i + 2] |= s.0[i] >> (64 - SHIFT);
            }
        }
    }
    #[inline]
    pub fn has(&self, a: u8) -> bool {
        self.0[a as usize >> 6] >> (a & 63) & 1 == 1
    }
    #[inline]
    pub fn count(&self) -> u32 {
        self.0.iter().map(|w| w.count_ones()).sum()
    }
    /// The `i`-th answer, lowest first.
    pub fn nth(&self, mut i: u32) -> Option<u8> {
        for (k, &word) in self.0.iter().enumerate() {
            let n = word.count_ones();
            if i < n {
                let mut w = word;
                for _ in 0..i {
                    w &= w - 1;
                }
                return Some(w.trailing_zeros() as u8 + 64 * k as u8);
            }
            i -= n;
        }
        None
    }
    pub fn iter(&self) -> impl Iterator<Item = u8> + '_ {
        (0..self.count()).filter_map(|i| self.nth(i))
    }
}

/// "gain_food", "habitat:forest", "food:fish", "die:invertebrate_or_seed:seed",
/// "place:wetland:0", "tray:2", "deck", "bonus:ecologist", "bird:mallard"...
pub fn name(a: u8) -> String {
    let i = a as usize;
    let at = |base: u8| i - base as usize;
    match a {
        GAIN => "gain_food".into(),
        LAY => "lay_eggs".into(),
        DRAW => "draw_cards".into(),
        3..=5 => format!("habitat:{}", HABITATS[at(HABITAT)]),
        6..=10 => format!("food:{}", FOODS[at(FOOD)]),
        11..=15 => format!("die:{}", FOODS[at(DIE)]),
        16..=17 => format!("die:invertebrate_or_seed:{}", FOODS[at(DIE) - 5]),
        REROLL => "reroll".into(),
        19..=33 => format!("place:{}:{}", HABITATS[at(PLACE) / 5], at(PLACE) % 5),
        34..=36 => format!("tray:{}", at(TRAY)),
        DECK => "deck".into(),
        YES => "yes".into(),
        NO => "no".into(),
        DONE => "done".into(),
        ME_FIRST => "me_first".into(),
        OPPONENT_FIRST => "opponent_first".into(),
        43..=68 => format!("bonus:{}", data().bonus[at(BONUS)].id),
        69..=248 => format!("bird:{}", data().birds[at(BIRD)].id),
        _ if i < N_ANSWERS => format!("opponent{}_first", at(FURTHER_FIRST) + 2),
        _ => format!("unknown:{a}"),
    }
}

pub fn parse(s: &str) -> Option<u8> {
    (0..N_ANSWERS as u8).find(|&a| name(a) == s)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::data::N_BONUS;

    #[test]
    fn layout_has_no_gaps_or_overlaps() {
        assert_eq!(BONUS as usize + N_BONUS, BIRD as usize);
        assert_eq!(BIRD as usize + N_BIRDS, FURTHER_FIRST as usize);
        assert_eq!([2, 3, 4, 5].map(answers_for), [249, 250, 251, N_ANSWERS]);
        assert!((0..5).all(|k| first_of(goes_first(k)) == k));
        for a in 0..N_ANSWERS as u8 {
            assert_eq!(parse(&name(a)), Some(a));
        }
    }

    #[test]
    fn masks() {
        let mut m = Mask::default();
        let mut s = BirdSet::default();
        [0, 58, 59, 122, 123, 179].iter().for_each(|&b| s.add(b));
        m.add_birds(&s);
        m.add_bits(BONUS, 1 << 25 | 1);
        m.add(GAIN);
        let want = [0, 43, 68, 69, 127, 128, 191, 192, 248];
        assert_eq!(m.iter().collect::<Vec<_>>(), want);
        assert!(m.has(127) && !m.has(126));
        assert_eq!(m.nth(9), None);
    }
}
