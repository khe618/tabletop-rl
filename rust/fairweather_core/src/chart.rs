//! The chart: 15 islands and the 27 lanes between them, always the same. What an island
//! yields, and in which weather, is dealt anew for every game (`State::deal`). Also what
//! everything costs, and the orders.

pub const ISLES: usize = 15;
pub const LANES: usize = 27;
pub const GOODS: usize = 5;
pub const SIGNS: usize = 6;
pub const ORDERS: usize = 20;

pub const GOOD_NAMES: [&str; GOODS] = ["Driftwood", "Kelp", "Slate", "Honey", "Pearls"];
pub const SIGN_NAMES: [&str; SIGNS] = ["Sun", "Rain", "Wind", "Fog", "Frost", "Thunder"];
/// How many cards of each sign the weather deck has: 20 in all.
pub const SIGN_CARDS: [u8; SIGNS] = [5, 4, 4, 3, 2, 2];

pub type Goods = [u8; GOODS];

pub const FERRY_COST: Goods = [0, 2, 0, 0, 0];
pub const HOUSE_COST: Goods = [2, 0, 1, 1, 0];
pub const LIGHT_COST: Goods = [0, 0, 2, 0, 2];

/// Names and places on a chart 1200 wide and 760 high.
pub const ISLE: [(&str, i32, i32); ISLES] = [
    ("Teasel", 249, 154), ("Outer Mop", 1011, 545), ("Bramble", 358, 340), ("Candlewick", 495, 415), ("Old Anchor", 998, 182),
    ("Sorrel", 184, 577), ("Thimble", 844, 395), ("Wether", 160, 333), ("Lark", 506, 199), ("Hobnail", 413, 589),
    ("Kettle", 630, 334), ("Farthing", 1022, 362), ("Mossback", 834, 584), ("Gull’s Table", 770, 197), ("Button", 605, 534),
];

pub const LANE: [(usize, usize); LANES] = [
    (0, 2), (0, 7), (0, 8), (1, 6), (1, 11), (1, 12), (2, 3), (2, 5), (2, 7), (2, 8), (3, 8), (3, 9), (3, 10), (3, 14),
    (4, 6), (4, 11), (4, 13), (5, 7), (5, 9), (6, 11), (6, 12), (6, 13), (8, 10), (9, 14), (10, 13), (10, 14), (12, 14),
];

pub struct Order {
    pub name: &'static str,
    pub needs: Goods,
    pub worth: u8,
}

const fn order(name: &'static str, needs: Goods, worth: u8) -> Order {
    Order { name, needs, worth }
}

/// 2 renown for four goods, 3 for five and 4 for six.
pub const ORDER: [Order; ORDERS] = [
    order("Harbour inn", [0, 2, 0, 2, 0], 2),
    order("Net loft", [1, 3, 0, 0, 0], 2),
    order("Button maker", [2, 0, 0, 0, 2], 2),
    order("Chapel roof", [1, 0, 3, 0, 0], 2),
    order("Apothecary", [0, 1, 0, 2, 1], 2),
    order("Schoolhouse", [0, 0, 2, 2, 0], 2),
    order("Toy maker", [3, 0, 0, 0, 1], 2),
    order("Jeweller", [0, 0, 2, 0, 3], 3),
    order("Wedding feast", [0, 0, 0, 3, 2], 3),
    order("Boatyard", [3, 2, 0, 0, 0], 3),
    order("Bathhouse", [0, 2, 3, 0, 0], 3),
    order("Candle works", [2, 0, 0, 3, 0], 3),
    order("Puppet theatre", [2, 1, 0, 0, 2], 3),
    order("Clockmaker", [0, 0, 2, 1, 2], 3),
    order("Governor’s house", [2, 0, 3, 0, 1], 4),
    order("Opera gown", [0, 2, 0, 0, 4], 4),
    order("Winter stores", [0, 3, 0, 3, 0], 4),
    order("Long pier", [4, 0, 2, 0, 0], 4),
    order("Midsummer fair", [0, 2, 0, 2, 2], 4),
    order("Museum", [1, 1, 2, 1, 1], 4),
];

/// The lanes at an island: (lane, the island at the other end).
pub fn lanes_of(i: usize) -> impl Iterator<Item = (usize, usize)> {
    LANE.iter().enumerate().filter_map(move |(l, &(a, b))| {
        if a == i { Some((l, b)) } else if b == i { Some((l, a)) } else { None }
    })
}
