//! The 24 kinds of land tile and the tables made from them.
//!
//! Sides are 0 north, 1 east, 2 south, 3 west. A side has two halves, numbered
//! clockwise from the north-west corner: side `s` has `2s` and `2s + 1`. Fields are
//! told apart by halves, because a road that leaves a side splits its field in two.

use std::sync::OnceLock;

pub const N_KINDS: usize = 24;
pub const N_TILES: usize = 72;
/// The most parts a tile has (a crossroads: four roads, four fields).
pub const MAX_SEGS: usize = 8;
/// The kind that starts on the table.
pub const START: u8 = 3;

pub const FIELD: u8 = 0;
pub const ROAD: u8 = 1;
pub const CITY: u8 = 2;
pub const MONASTERY: u8 = 3;
/// In a pattern: nothing beside this side yet.
pub const OPEN: u8 = 3;
pub const NO_SEG: u8 = 255;

/// Copies of each kind, the starting tile included.
pub const COUNTS: [u8; N_KINDS] = [2, 4, 1, 4, 5, 2, 1, 3, 2, 3, 3, 3, 2, 3, 2, 3, 1, 3, 2, 1, 8, 9, 4, 1];

/// Parts of a tile: `T` city (sides), `M` city with a pennant, `L` road (sides),
/// `F` field (halves, then after `/` the city parts it touches), `W` monastery.
const LAYOUT: [&str; N_KINDS] = [
    "W L2 F01234567",
    "W F01234567",
    "M0123",
    "T0 L13 F27/0 F3456",
    "T0 F234567/0",
    "M13 F01/0 F45/0",
    "T13 F01/0 F45/0",
    "T0 T2 F2367/01",
    "T0 T1 F4567/01",
    "T0 L12 F2567/0 F34",
    "T0 L23 F2347/0 F56",
    "T0 L1 L2 L3 F27/0 F34 F56",
    "M03 F2345/0",
    "T03 F2345/0",
    "M03 L12 F25/0 F34",
    "T03 L12 F25/0 F34",
    "M013 F45/0",
    "T013 F45/0",
    "M013 L2 F4/0 F5/0",
    "T013 L2 F4/0 F5/0",
    "L02 F1234 F0567",
    "L23 F56 F012347",
    "L1 L2 L3 F0127 F34 F56",
    "L0 L1 L2 L3 F12 F34 F56 F07",
];

#[derive(Clone, Copy, Default, PartialEq, Eq, Debug)]
pub struct Seg {
    pub kind: u8,
    /// Bit `s`: a city or road that leaves by side `s`.
    pub sides: u8,
    /// Bit `h`: a field that reaches half side `h`.
    pub halves: u8,
    pub pennant: bool,
    /// Bit `i`: a field that touches city part `i` of the same tile.
    pub cities: u8,
}

/// A kind of tile, turned.
#[derive(Clone, Copy, Debug)]
pub struct Tile {
    pub edge: [u8; 4],
    pub n: usize,
    pub segs: [Seg; MAX_SEGS],
    /// The city or road part at each side.
    pub at_side: [u8; 4],
    /// The field part at each half side.
    pub at_half: [u8; 8],
}

impl Tile {
    pub fn parts(&self) -> &[Seg] {
        &self.segs[..self.n]
    }

    fn parse(text: &str, turn: u8) -> Tile {
        let mut t = Tile { edge: [FIELD; 4], n: 0, segs: [Seg::default(); MAX_SEGS], at_side: [NO_SEG; 4],
                           at_half: [NO_SEG; 8] };
        for word in text.split(' ') {
            let (body, cities) = word[1..].split_once('/').unwrap_or((&word[1..], ""));
            let bits = |s: &str, by: u8, of: u8| s.bytes().fold(0u8, |m, c| m | 1 << ((c - b'0' + by) % of));
            let mut g = Seg { cities: bits(cities, 0, 8), ..Seg::default() };
            match &word[..1] {
                "W" => g.kind = MONASTERY,
                "F" => (g.kind, g.halves) = (FIELD, bits(body, 2 * turn, 8)),
                "L" => (g.kind, g.sides) = (ROAD, bits(body, turn, 4)),
                k => (g.kind, g.sides, g.pennant) = (CITY, bits(body, turn, 4), k == "M"),
            }
            for s in (0..4).filter(|s| g.sides >> s & 1 == 1) {
                t.edge[s] = g.kind;
                t.at_side[s] = t.n as u8;
            }
            for h in (0..8).filter(|h| g.halves >> h & 1 == 1) {
                t.at_half[h] = t.n as u8;
            }
            t.segs[t.n] = g;
            t.n += 1;
        }
        t
    }

    /// The same land, whatever order its parts are listed in.
    fn same(&self, o: &Tile) -> bool {
        let key = |t: &Tile| {
            let mut v: Vec<_> = t.parts().iter().map(|g| (g.kind, g.sides, g.halves, g.pennant)).collect();
            v.sort_unstable();
            v
        };
        key(self) == key(o)
    }

    /// Whether the tile can lie where the neighbours show `pattern`.
    pub fn fits(&self, pattern: u8) -> bool {
        (0..4).all(|s| {
            let want = pattern >> (2 * s) & 3;
            want == OPEN || want == self.edge[s]
        })
    }
}

pub struct Tables {
    /// `tile[kind][turn]`, turned clockwise by quarter turns.
    pub tile: Vec<[Tile; 4]>,
    /// The quarter turns that make a difference.
    pub turns: Vec<Vec<u8>>,
    /// By pattern: the kinds that fit there some way round (a bit each).
    pub fit: Vec<u32>,
    /// By pattern and side: the kinds that fit there so that the city or road coming
    /// in by that side goes nowhere new.
    pub close: Vec<[u32; 4]>,
}

pub fn tables() -> &'static Tables {
    static T: OnceLock<Tables> = OnceLock::new();
    T.get_or_init(|| {
        let tile: Vec<[Tile; 4]> =
            LAYOUT.iter().map(|s| std::array::from_fn(|r| Tile::parse(s, r as u8))).collect();
        let turns: Vec<Vec<u8>> = tile
            .iter()
            .map(|t| (0..4u8).filter(|&r| (0..r).all(|q| !t[q as usize].same(&t[r as usize]))).collect())
            .collect();
        let (mut fit, mut close) = (vec![0u32; 256], vec![[0u32; 4]; 256]);
        for pat in 0..256usize {
            for (k, t) in tile.iter().enumerate() {
                for v in t.iter().filter(|v| v.fits(pat as u8)) {
                    fit[pat] |= 1 << k;
                    for s in 0..4 {
                        let shut = v.at_side[s] != NO_SEG && {
                            let out = v.segs[v.at_side[s] as usize].sides;
                            (0..4).all(|q| q == s || out >> q & 1 == 0 || pat >> (2 * q) & 3 != OPEN as usize)
                        };
                        if shut {
                            close[pat][s] |= 1 << k;
                        }
                    }
                }
            }
        }
        Tables { tile, turns, fit, close }
    })
}
