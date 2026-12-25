//! The valley: 61 hexagons in rows of 5 to 9 and back to 5. `~` is a hollow, where only pools
//! go. The letters are what a tile placed there brings: s a seedling, r a stone, i an iron, c a
//! card.

use crate::state::Bonus;

pub const CELLS: usize = 61;
pub const NONE: u8 = 255;
const ROWS: [&str; 9] = [
    "r ~rr . ~c ~",
    ". r . . ~s .",
    "c . . s . . ~cc",
    ". rr . s . s s i",
    "s s ~ss ~s ~ss s s . .",
    "i s s s ~s s . rr",
    ". . s ~s . . r",
    "r . ~s . . c",
    "~ii . r . i",
];

pub struct Map {
    pub hollow: [bool; CELLS],
    pub bonus: [Bonus; CELLS],
    pub next: [[u8; 6]; CELLS],
    /// Row and place in it, for drawing.
    pub at: [(u8, u8); CELLS],
}

pub fn map() -> &'static Map {
    static MAP: std::sync::OnceLock<Map> = std::sync::OnceLock::new();
    MAP.get_or_init(|| {
        let mut m = Map { hollow: [false; CELLS], bonus: [Bonus::default(); CELLS], next: [[NONE; 6]; CELLS], at: [(0, 0); CELLS] };
        let mut i = 0;
        for (r, row) in ROWS.iter().enumerate() {
            for (q, s) in row.split(' ').enumerate() {
                m.hollow[i] = s.starts_with('~');
                let n = |c: char| s.matches(c).count() as u8;
                m.bonus[i] = Bonus { stone: n('r'), iron: n('i'), seed: n('s'), card: n('c') };
                m.at[i] = (r as u8, q as u8);
                i += 1;
            }
        }
        assert_eq!(i, CELLS);
        // twice the distance from the left: rows are centred
        let x = |i: usize| i32::from(m.at[i].1) * 2 + (i32::from(m.at[i].0) - 4).abs();
        for a in 0..CELLS {
            let near = (0..CELLS).filter(|&b| {
                let (dx, dy) = ((x(a) - x(b)).abs(), (i32::from(m.at[a].0) - i32::from(m.at[b].0)).abs());
                (dy == 0 && dx == 2) || (dy == 1 && dx == 1)
            });
            for (slot, b) in near.enumerate() {
                m.next[a][slot] = b as u8;
            }
        }
        m
    })
}

pub fn near(cell: usize) -> impl Iterator<Item = usize> {
    map().next[cell].iter().filter(|&&b| b != NONE).map(|&b| b as usize)
}
