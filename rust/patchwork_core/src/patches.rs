//! The 33 patches, the leather patch, and every way to put them in a quilt.
//!
//! A quilt's 9 x 9 cells are bits of a `u128`, in rows of 11 so that there is a border all
//! around. The border counts as filled, so neighbors need no special cases.

use std::sync::LazyLock;

pub const SIDE: usize = 9;
pub const CELLS: usize = SIDE * SIDE;
pub const STRIDE: usize = SIDE + 2;
pub const PATCHES: usize = 33;
/// The 1 x 1 piece that some spaces give, after the patches.
pub const LEATHER: usize = PATCHES;
/// The two-cell patch, behind which a game starts.
pub const SMALLEST: usize = 0;

pub struct Patch {
    pub cost: u8,
    pub time: u8,
    /// Buttons sewn on it: what it pays at every income space.
    pub income: u8,
    pub size: u8,
    /// Rows of the picture, `#` for its cells.
    pub shape: &'static [&'static str],
    pub places: Vec<Place>,
}

/// One way to put a piece in a quilt.
pub struct Place {
    pub mask: u128,
    /// Cells next to it (inside the quilt).
    pub rim: u128,
    pub cells: Vec<u8>,
    pub rim_cells: Vec<u8>,
    /// Sides that its cells share.
    pub inner: u8,
}

type Raw = (u8, u8, u8, &'static [&'static str]);

/// Cost, time, income, shape.
const RAW: [Raw; PATCHES + 1] = [
    (2, 1, 0, &["##"]),
    (2, 2, 0, &["###"]),
    (1, 3, 0, &[".#", "##"]),
    (3, 1, 0, &[".#", "##"]),
    (3, 3, 1, &["####"]),
    (6, 5, 2, &["##", "##"]),
    (2, 2, 0, &["###", ".#."]),
    (4, 2, 1, &["#.", "#.", "##"]),
    (4, 6, 2, &["#.", "#.", "##"]),
    (3, 2, 1, &[".#", "##", "#."]),
    (7, 6, 3, &[".#", "##", "#."]),
    (7, 1, 1, &["#####"]),
    (2, 2, 0, &["##.", "###"]),
    (1, 2, 0, &["#.#", "###"]),
    (5, 5, 2, &["###", ".#.", ".#."]),
    (5, 4, 2, &[".#.", "###", ".#."]),
    (10, 3, 2, &["#.", "#.", "#.", "##"]),
    (3, 4, 1, &["#.", "#.", "##", "#."]),
    (2, 3, 1, &[".#", ".#", "##", "#."]),
    (10, 4, 3, &["..#", ".##", "##."]),
    (10, 5, 3, &["##..", "####"]),
    (7, 4, 2, &[".##.", "####"]),
    (4, 2, 0, &["###.", ".###"]),
    (8, 6, 3, &[".##", ".##", "##."]),
    (1, 5, 1, &["#..#", "####"]),
    (3, 6, 2, &["#.#", "###", ".#."]),
    (7, 2, 2, &["###", ".#.", ".#.", ".#."]),
    (0, 3, 1, &[".#.", "###", ".#.", ".#."]),
    (1, 2, 0, &["...#", "####", "#..."]),
    (2, 1, 0, &["..#.", "####", ".#.."]),
    (1, 4, 1, &[".#.", ".#.", "###", ".#.", ".#."]),
    (2, 3, 0, &["#.#", "###", "#.#"]),
    (5, 3, 1, &[".##.", "####", ".##."]),
    (0, 0, 0, &["#"]),
];

pub const fn bit(cell: usize) -> u128 {
    1 << ((cell / SIDE + 1) * STRIDE + cell % SIDE + 1)
}

const fn inside() -> u128 {
    let (mut m, mut i) = (0, 0);
    while i < CELLS {
        m |= bit(i);
        i += 1;
    }
    m
}

/// All cells of a quilt.
pub const QUILT: u128 = inside();

pub fn cells_of(mask: u128) -> Vec<u8> {
    (0..CELLS).filter(|&c| mask & bit(c) != 0).map(|c| c as u8).collect()
}

/// Where cell `c` goes under one of the eight turns and mirrorings of a quilt.
pub fn turned(c: usize, sym: usize) -> usize {
    let (mut r, mut k) = (c / SIDE, c % SIDE);
    if sym & 4 != 0 {
        k = SIDE - 1 - k;
    }
    for _ in 0..sym & 3 {
        (r, k) = (k, SIDE - 1 - r);
    }
    r * SIDE + k
}

fn places(shape: &[&str]) -> Vec<Place> {
    let base: Vec<usize> = shape.iter().enumerate()
        .flat_map(|(r, row)| row.bytes().enumerate().filter(|x| x.1 == b'#').map(move |(k, _)| r * SIDE + k))
        .collect();
    let mut seen: Vec<Vec<(usize, usize)>> = Vec::new();
    let mut out = Vec::new();
    for sym in 0..8 {
        let at: Vec<(usize, usize)> = base.iter().map(|&c| turned(c, sym)).map(|c| (c / SIDE, c % SIDE)).collect();
        let top = at.iter().map(|x| x.0).min().unwrap();
        let left = at.iter().map(|x| x.1).min().unwrap();
        let mut at: Vec<_> = at.iter().map(|x| (x.0 - top, x.1 - left)).collect();
        at.sort_unstable();
        if seen.contains(&at) {
            continue;
        }
        let high = at.iter().map(|x| x.0).max().unwrap();
        let wide = at.iter().map(|x| x.1).max().unwrap();
        for r in 0..SIDE - high {
            for k in 0..SIDE - wide {
                let mask = at.iter().fold(0, |m, x| m | bit((r + x.0) * SIDE + k + x.1));
                let rim = (mask << 1 | mask >> 1 | mask << STRIDE | mask >> STRIDE) & !mask & QUILT;
                let inner = (mask & mask << 1).count_ones() + (mask & mask << STRIDE).count_ones();
                out.push(Place { mask, rim, cells: cells_of(mask), rim_cells: cells_of(rim), inner: inner as u8 });
            }
        }
        seen.push(at);
    }
    out
}

/// The patches, then the leather patch.
pub static PIECES: LazyLock<Vec<Patch>> = LazyLock::new(|| {
    let one = |&(cost, time, income, shape): &Raw| {
        let places = places(shape);
        Patch { cost, time, income, size: places[0].cells.len() as u8, shape, places }
    };
    RAW.iter().map(one).collect()
});

pub static MOST_PLACES: LazyLock<usize> = LazyLock::new(|| PIECES.iter().map(|p| p.places.len()).max().unwrap());
