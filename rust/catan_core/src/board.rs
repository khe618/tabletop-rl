//! The island: 19 hexes, the 54 corners where settlements go and the 72 sides where roads go.
//!
//! Hexes stand on a point, in rows of 3, 4, 5, 4 and 3, and are numbered row by row. A corner's
//! place is (x, y) in half widths and half sides of a hex, so whole numbers are enough.

use std::sync::OnceLock;

use crate::rng::Rng;

pub const HEXES: usize = 19;
pub const NODES: usize = 54;
pub const EDGES: usize = 72;
pub const HARBORS: usize = 9;
pub const RES: usize = 5;
pub const NONE: u8 = 255;

/// Resources, and the terrain that produces them, in this order; then the desert.
pub const RES_NAMES: [&str; RES] = ["Brick", "Lumber", "Wool", "Grain", "Ore"];
pub const DESERT: u8 = 5;
/// Hexes of each terrain.
const TERRAIN: [usize; RES + 1] = [3, 4, 4, 4, 3, 1];
/// The number tokens in the order of their letters, A to R.
pub const TOKENS: [u8; HEXES - 1] = [5, 2, 6, 3, 8, 10, 9, 12, 11, 4, 8, 10, 9, 4, 5, 6, 3, 11];
/// A harbor for any resource, 3 for 1. The others are 2 for 1 for their own.
pub const ANY: u8 = 5;

pub type Cards = [u8; RES];

pub struct Geo {
    /// Axial coordinates.
    pub hex: [(i32, i32); HEXES],
    /// Its corners, clockwise from the top.
    pub hex_nodes: [[usize; 6]; HEXES],
    pub node: [(i32, i32); NODES],
    pub node_hexes: Vec<Vec<usize>>,
    /// (side, corner at its other end)
    pub node_edges: Vec<Vec<(usize, usize)>>,
    pub edge: [(usize, usize); EDGES],
    /// The harbors' sides, clockwise from the top left, and which harbor each corner has.
    pub harbor: [usize; HARBORS],
    pub node_harbor: [u8; NODES],
}

const CORNER: [(i32, i32); 6] = [(0, -2), (1, -1), (1, 1), (0, 2), (-1, 1), (-1, -1)];
/// Neighbors, counterclockwise from the east.
const DIR: [(i32, i32); 6] = [(1, 0), (1, -1), (0, -1), (-1, 0), (-1, 1), (0, 1)];
/// Hex and side (0 is the upper right one, then clockwise) of each harbor, as on the frame.
const HARBOR: [((i32, i32), usize); HARBORS] = [
    ((0, -2), 5), ((1, -2), 0), ((2, -1), 0), ((2, 0), 1), ((1, 1), 2), ((-1, 2), 2), ((-2, 2), 3), ((-2, 1), 4), ((-1, -1), 4),
];

pub fn geo() -> &'static Geo {
    static GEO: OnceLock<Geo> = OnceLock::new();
    GEO.get_or_init(|| {
        let mut hexes: Vec<(i32, i32)> = (-2..=2i32).flat_map(|r| (-2..=2i32).map(move |q| (q, r))).filter(|(q, r)| (q + r).abs() <= 2).collect();
        hexes.sort_by_key(|&(q, r)| (r, q));
        let corners = |(q, r): (i32, i32)| CORNER.map(|(x, y)| (2 * q + r + x, 3 * r + y));
        let mut nodes: Vec<(i32, i32)> = hexes.iter().flat_map(|&h| corners(h)).collect();
        nodes.sort_by_key(|&(x, y)| (y, x));
        nodes.dedup();
        let id = |c: (i32, i32)| nodes.iter().position(|&n| n == c).unwrap();
        let hex_nodes: Vec<[usize; 6]> = hexes.iter().map(|&h| corners(h).map(id)).collect();
        let side = |c: &[usize; 6], s: usize| (c[s].min(c[(s + 1) % 6]), c[s].max(c[(s + 1) % 6]));
        let mut edges: Vec<(usize, usize)> = hex_nodes.iter().flat_map(|c| (0..6).map(move |s| side(c, s))).collect();
        edges.sort();
        edges.dedup();
        let harbor = HARBOR.map(|(h, s)| {
            let e = side(&hex_nodes[hexes.iter().position(|&x| x == h).unwrap()], s);
            edges.iter().position(|&x| x == e).unwrap()
        });
        let mut node_harbor = [NONE; NODES];
        for (k, &e) in harbor.iter().enumerate() {
            node_harbor[edges[e].0] = k as u8;
            node_harbor[edges[e].1] = k as u8;
        }
        Geo {
            node_hexes: (0..NODES).map(|n| (0..HEXES).filter(|&h| hex_nodes[h].contains(&n)).collect()).collect(),
            node_edges: (0..NODES).map(|n| edges.iter().enumerate().filter_map(|(e, &(a, b))| {
                if a == n { Some((e, b)) } else if b == n { Some((e, a)) } else { None }
            }).collect()).collect(),
            hex: hexes.try_into().unwrap(),
            hex_nodes: hex_nodes.try_into().unwrap(),
            node: nodes.try_into().unwrap(),
            edge: edges.try_into().unwrap(),
            harbor,
            node_harbor,
        }
    })
}

#[derive(Clone)]
pub struct Board {
    pub terrain: [u8; HEXES],
    /// 0 on the desert.
    pub token: [u8; HEXES],
    /// What each harbor trades: a resource, or `ANY`.
    pub harbor: [u8; HARBORS],
    /// Rolls, of 36, that bring a settlement on each corner each resource.
    pub yields: [Cards; NODES],
}

/// Rolls of two dice, of 36, that give a number.
pub fn pips(token: u8) -> u8 {
    if token == 0 { 0 } else { 6 - token.abs_diff(7) }
}

pub fn shuffle<T>(x: &mut [T], rng: &mut Rng) {
    (1..x.len()).rev().for_each(|i| x.swap(i, rng.below(i + 1)));
}

/// The hexes from one at a corner of the island counterclockwise and inwards.
fn spiral(corner: usize) -> Vec<usize> {
    let mut out = Vec::new();
    for ring in [2, 1] {
        let (mut q, mut r) = (DIR[corner].0 * ring, DIR[corner].1 * ring);
        for side in 0..6 {
            for _ in 0..ring {
                out.push((q, r));
                let d = DIR[(corner + 2 + side) % 6];
                (q, r) = (q + d.0, r + d.1);
            }
        }
    }
    out.push((0, 0));
    out.into_iter().map(|h| geo().hex.iter().position(|&x| x == h).unwrap()).collect()
}

impl Board {
    /// The variable setup: terrain and harbors shuffled, and the number tokens laid in the order
    /// of their letters from a corner, counterclockwise, passing over the desert. The red numbers,
    /// 6 and 8, must not be neighbors: a deal in which they are is dealt again.
    pub fn deal(rng: &mut Rng) -> Self {
        loop {
            let mut land: Vec<u8> = (0..=RES).flat_map(|t| vec![t as u8; TERRAIN[t]]).collect();
            shuffle(&mut land, rng);
            let mut harbor = [0, 1, 2, 3, 4, ANY, ANY, ANY, ANY];
            shuffle(&mut harbor, rng);
            let mut token = [0; HEXES];
            let places = spiral(rng.below(6)).into_iter().filter(|&h| land[h] != DESERT);
            places.zip(TOKENS).for_each(|(h, t)| token[h] = t);
            let red = |h: usize| token[h] == 6 || token[h] == 8;
            let near = |a: usize, b: usize| geo().hex_nodes[a].iter().filter(|n| geo().hex_nodes[b].contains(n)).count() == 2;
            if !(0..HEXES).any(|a| (0..a).any(|b| red(a) && red(b) && near(a, b))) {
                let mut yields = [[0; RES]; NODES];
                for h in (0..HEXES).filter(|&h| land[h] != DESERT) {
                    geo().hex_nodes[h].iter().for_each(|&i| yields[i][land[h] as usize] += pips(token[h]));
                }
                return Board { terrain: land.try_into().unwrap(), token, harbor, yields };
            }
        }
    }
}
