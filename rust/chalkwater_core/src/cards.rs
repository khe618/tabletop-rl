//! The cards: 144 projects, one of each, and 12 founders, who players start as. They are this
//! game's own. What a card does is all in its fields, and `text` puts it in words, which the
//! site shows, so the two can't disagree.

pub const PROJECTS: usize = 144;
pub const FOUNDERS: usize = 12;
/// Founders come after the projects.
pub const KINDS: usize = PROJECTS + FOUNDERS;

pub const COIN: usize = 0;
pub const STONE: usize = 1;
pub const IRON: usize = 2;
pub const SEED: usize = 3;
pub const POWER: usize = 4;
pub const HEAT: usize = 5;
pub const GOODS: [&str; 6] = ["coins", "stone", "iron", "seedlings", "power", "heat"];
const ONE: [&str; 6] = ["coin", "stone", "iron", "seedling", "power", "heat"];

pub const WORKS: usize = 0;
pub const RAIL: usize = 1;
pub const ENERGY: usize = 2;
pub const STUDY: usize = 3;
pub const PLANT: usize = 4;
pub const ANIMAL: usize = 5;
pub const WETLAND: usize = 6;
pub const VILLAGE: usize = 7;
pub const TAGS: [&str; 8] = ["Works", "Rail", "Power", "Study", "Plant", "Animal", "Wetland", "Village"];

pub type Goods = [i8; 6];
const O: Goods = [0; 6];
const fn g(what: usize, n: i8) -> Goods {
    let mut x = O;
    x[what] = n;
    x
}
const fn gg(a: usize, n: i8, b: usize, m: i8) -> Goods {
    let mut x = g(a, n);
    x[b] = m;
    x
}

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum Gauge {
    Warmth,
    Cover,
    Pools,
}

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum Need {
    None,
    AtLeast(Gauge, u8),
    AtMost(Gauge, u8),
    Tags(usize, u8),
}

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum Tile {
    Pool,
    Grove,
    Village,
}

/// What makes a card in play answer.
#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum When {
    Never,
    /// Its owner plays another card with this tag (jobs too).
    Play(usize),
    /// Its owner places this tile, or anyone does.
    Mine(Tile),
    Any(Tile),
}

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum End {
    None,
    Tag(usize, u8),
    Markers(u8),
}

/// What a card does when it is played, or each time it is used.
#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub struct Do {
    pub get: Goods,
    pub yields: Goods,
    pub warmth: u8,
    pub tiles: &'static [Tile],
    pub standing: u8,
    pub draw: u8,
    pub mark: u8,
}
pub const D: Do = Do { get: O, yields: O, warmth: 0, tiles: &[], standing: 0, draw: 0, mark: 0 };

pub struct Card {
    pub name: &'static str,
    pub cost: u8,
    pub tags: &'static [usize],
    /// Done at once and turned face down: its tags count only while it is played.
    pub job: bool,
    pub need: Need,
    pub now: Do,
    /// The other player loses up to this much.
    pub hit: Option<(usize, u8)>,
    /// Markers for one of the owner's Animal cards that takes them.
    pub feed: u8,
    pub points: i8,
    /// One more of a good every year for every so many tags its owner has now: (tag, how many, good).
    pub per: Option<(usize, u8, usize)>,
    /// Its owner's stone and iron are worth this much more.
    pub metal: Option<[i16; 2]>,
    /// Once a year: pay, then do.
    pub ability: Option<(Goods, Do)>,
    pub marker: [&'static str; 2],
    pub when: When,
    pub answer: Do,
    /// Cards with this tag (None: all) cost this much less.
    pub cheaper: Option<(Option<usize>, u8)>,
    pub end: End,
}
const C: Card = Card {
    name: "", cost: 0, tags: &[], job: false, need: Need::None, now: D, hit: None, feed: 0, points: 0, per: None, metal: None, ability: None,
    marker: ["", ""], when: When::Never, answer: D, cheaper: None, end: End::None,
};
const fn get(x: Goods) -> Do {
    Do { get: x, ..D }
}
const fn yields(x: Goods) -> Do {
    Do { yields: x, ..D }
}
const fn tiles(x: &'static [Tile]) -> Do {
    Do { tiles: x, ..D }
}
const MARK: Do = Do { mark: 1, ..D };
use Gauge::*;
use Need::{AtLeast, AtMost};

#[rustfmt::skip]
pub static CARDS: [Card; KINDS] = [
    Card { name: "Site Hut", cost: 5, tags: &[WORKS], now: yields(g(COIN, 1)), ..C },
    Card { name: "Rope Crane", cost: 11, tags: &[WORKS], now: Do { get: g(STONE, 2), yields: g(STONE, 1), ..D }, ..C },
    Card { name: "Stonecutters", cost: 7, tags: &[WORKS], ability: Some((g(POWER, 1), get(g(STONE, 3)))), ..C },
    Card { name: "Wind Pump", cost: 9, tags: &[WORKS, ENERGY], now: yields(g(POWER, 1)), points: 1, ..C },
    Card { name: "Rain Barrels", cost: 12, tags: &[WORKS, WETLAND], need: AtMost(Pools, 3), now: yields(g(SEED, 1)), ..C },
    Card { name: "Seed Library", cost: 9, tags: &[STUDY, PLANT], now: Do { get: g(SEED, 2), draw: 2, ..D }, ..C },
    Card { name: "Glasshouse", cost: 20, tags: &[WORKS, PLANT], now: yields(gg(SEED, 2, POWER, -1)), ..C },
    Card { name: "Sluice Gate", cost: 8, tags: &[WORKS, WETLAND], when: When::Any(Tile::Pool), answer: get(g(COIN, 4)), ..C },
    Card { name: "Footpath", cost: 8, tags: &[WORKS], now: yields(g(COIN, 1)), points: 1, ..C },
    Card { name: "Bird Hide", cost: 7, tags: &[STUDY], now: Do { draw: 1, ..D }, end: End::Tag(ANIMAL, 2), ..C },
    Card { name: "Quarry Railway", cost: 13, tags: &[RAIL, WORKS], now: yields(g(COIN, 1)), cheaper: Some((Some(RAIL), 3)), ..C },
    Card { name: "Warden's Lodge", cost: 10, tags: &[STUDY], ability: Some((g(COIN, 2), Do { draw: 1, ..D })), ..C },
    Card { name: "Drystone Wall", cost: 8, tags: &[WORKS], points: 2, ..C },
    Card { name: "Lime Kiln", cost: 17, tags: &[WORKS, ENERGY], now: yields(gg(COIN, 1, HEAT, 2)), ..C },
    Card { name: "Footbridge", cost: 13, tags: &[WORKS, WETLAND], need: AtLeast(Pools, 3), now: yields(g(COIN, 1)), points: 2, ..C },
    Card { name: "Field School", cost: 11, tags: &[STUDY], cheaper: Some((None, 1)), points: 1, ..C },
    Card { name: "Hillside Spring", cost: 13, tags: &[WETLAND], now: tiles(&[Tile::Pool]), ..C },
    Card { name: "Duckweed", cost: 8, tags: &[WETLAND, PLANT], need: AtLeast(Pools, 2), now: yields(g(SEED, 1)), ..C },
    Card { name: "Reed Bed", cost: 17, tags: &[WETLAND, PLANT], need: AtLeast(Pools, 4), now: yields(g(SEED, 2)), points: 1, ..C },
    Card { name: "Water Lilies", cost: 12, tags: &[WETLAND, PLANT], need: AtLeast(Pools, 6), now: get(g(SEED, 3)), points: 2, ..C },
    Card { name: "Crested Newts", cost: 8, tags: &[WETLAND, ANIMAL], need: AtLeast(Pools, 3), ability: Some((O, MARK)), marker: ["newt", "newts"], end: End::Markers(2), ..C },
    Card { name: "Dragonflies", cost: 8, tags: &[WETLAND, ANIMAL], when: When::Any(Tile::Pool), answer: MARK, marker: ["dragonfly", "dragonflies"], end: End::Markers(2), ..C },
    Card { name: "Kingfisher", cost: 11, tags: &[WETLAND, ANIMAL], need: AtLeast(Pools, 6), points: 3, ..C },
    Card { name: "Otter Holt", cost: 12, tags: &[WETLAND, ANIMAL], need: AtLeast(Pools, 5), ability: Some((O, MARK)), marker: ["otter", "otters"], end: End::Markers(1), ..C },
    Card { name: "Tufa Cascade", cost: 25, tags: &[WETLAND], now: tiles(&[Tile::Pool, Tile::Pool]), ..C },
    Card { name: "Deep Well", cost: 20, tags: &[WORKS, WETLAND], now: Do { yields: g(COIN, 1), tiles: &[Tile::Pool], ..D }, ..C },
    Card { name: "Heronry", cost: 10, tags: &[WETLAND, ANIMAL], need: AtLeast(Cover, 5), when: When::Mine(Tile::Grove), answer: MARK, marker: ["nest", "nests"], points: 1, end: End::Markers(2), ..C },
    Card { name: "Star Moss", cost: 8, tags: &[PLANT], need: AtLeast(Warmth, 3), now: yields(g(SEED, 1)), ..C },
    Card { name: "Bee Orchids", cost: 9, tags: &[PLANT], need: AtLeast(Warmth, 10), now: get(g(SEED, 2)), points: 2, ..C },
    Card { name: "Birch Scrub", cost: 18, tags: &[PLANT], need: AtLeast(Warmth, 6), now: yields(g(SEED, 2)), ..C },
    Card { name: "Wildflower Strip", cost: 20, tags: &[PLANT], need: AtLeast(Warmth, 8), now: tiles(&[Tile::Grove]), ..C },
    Card { name: "Old Oak", cost: 10, tags: &[PLANT], need: AtLeast(Cover, 4), ability: Some((O, MARK)), marker: ["ring", "rings"], points: 1, end: End::Markers(3), ..C },
    Card { name: "Fern Gully", cost: 8, tags: &[PLANT], now: get(g(SEED, 2)), cheaper: Some((Some(PLANT), 2)), ..C },
    Card { name: "Ivy Wall", cost: 8, tags: &[WORKS, PLANT], when: When::Mine(Tile::Grove), answer: get(g(COIN, 2)), points: 1, ..C },
    Card { name: "Orchard", cost: 16, tags: &[PLANT], need: AtLeast(Warmth, 9), now: yields(gg(COIN, 2, SEED, 1)), ..C },
    Card { name: "Hazel Coppice", cost: 8, tags: &[PLANT], ability: Some((g(SEED, 1), get(g(COIN, 5)))), ..C },
    Card { name: "Fungus Threads", cost: 12, tags: &[PLANT, STUDY], when: When::Play(PLANT), answer: get(g(SEED, 2)), ..C },
    Card { name: "Weeping Willow", cost: 17, tags: &[WETLAND, PLANT], need: AtLeast(Pools, 5), now: Do { get: g(SEED, 6), ..D }, points: 1, ..C },
    Card { name: "Grazing Sheep", cost: 12, tags: &[ANIMAL], need: AtLeast(Cover, 3), now: yields(g(COIN, 1)), ability: Some((O, MARK)), marker: ["lamb", "lambs"], end: End::Markers(2), ..C },
    Card { name: "Bumblebees", cost: 7, tags: &[ANIMAL], when: When::Play(PLANT), answer: MARK, marker: ["nest", "nests"], end: End::Markers(2), ..C },
    Card { name: "Peregrines", cost: 15, tags: &[ANIMAL], need: AtLeast(Cover, 7), ability: Some((O, MARK)), marker: ["chick", "chicks"], end: End::Markers(1), ..C },
    Card { name: "Bat Roost", cost: 7, tags: &[ANIMAL], hit: Some((SEED, 2)), points: 1, ..C },
    Card { name: "Badger Sett", cost: 8, tags: &[ANIMAL], need: AtLeast(Cover, 2), now: yields(g(HEAT, 1)), points: 1, ..C },
    Card { name: "Chalkhill Blues", cost: 8, tags: &[PLANT, ANIMAL], need: AtLeast(Warmth, 12), end: End::Tag(PLANT, 2), ..C },
    Card { name: "Volunteer Day", cost: 3, tags: &[WORKS], job: true, now: get(g(STONE, 4)), ..C },
    Card { name: "Cloudburst", cost: 12, tags: &[WETLAND], job: true, now: tiles(&[Tile::Pool]), ..C },
    Card { name: "Last Blast", cost: 12, tags: &[], job: true, now: Do { get: g(STONE, 2), warmth: 1, ..D }, hit: Some((SEED, 3)), ..C },
    Card { name: "Open Day", cost: 9, tags: &[VILLAGE], job: true, now: yields(g(COIN, 2)), ..C },
    Card { name: "Solar Roofs", cost: 14, tags: &[WORKS, ENERGY], now: yields(gg(COIN, 1, POWER, 1)), ..C },
    Card { name: "Hilltop Turbines", cost: 12, tags: &[ENERGY], need: AtLeast(Cover, 3), now: yields(g(POWER, 2)), points: 1, ..C },
    Card { name: "Waterwheel", cost: 10, tags: &[WORKS, ENERGY, WETLAND], need: AtLeast(Pools, 3), now: yields(g(POWER, 2)), ..C },
    Card { name: "Heat Pumps", cost: 16, tags: &[WORKS, ENERGY], now: yields(gg(POWER, -1, HEAT, 4)), ..C },
    Card { name: "Iron Siding", cost: 8, tags: &[RAIL], now: yields(g(IRON, 1)), ..C },
    Card { name: "Night Freight", cost: 5, tags: &[RAIL], job: true, now: get(g(IRON, 4)), ..C },
    Card { name: "Compost Train", cost: 19, tags: &[RAIL], job: true, now: Do { get: g(SEED, 1), warmth: 2, ..D }, hit: Some((SEED, 2)), ..C },
    Card { name: "Water Train", cost: 16, tags: &[RAIL, WETLAND], job: true, now: Do { tiles: &[Tile::Pool], draw: 2, ..D }, ..C },
    Card { name: "Dining Car", cost: 13, tags: &[RAIL], now: yields(g(COIN, 2)), points: 1, ..C },
    Card { name: "Viaduct", cost: 20, tags: &[RAIL, WORKS], points: 2, end: End::Tag(RAIL, 1), ..C },
    Card { name: "Weather Station", cost: 7, tags: &[STUDY], now: Do { draw: 1, ..D }, points: 1, ..C },
    Card { name: "Soil Lab", cost: 11, tags: &[STUDY, WORKS], ability: Some((g(POWER, 1), Do { draw: 1, ..D })), points: 1, ..C },
    Card { name: "Animal Survey", cost: 7, tags: &[STUDY], job: true, need: Need::Tags(ANIMAL, 1), feed: 2, now: Do { draw: 1, ..D }, ..C },
    Card { name: "Old Maps", cost: 7, tags: &[STUDY], job: true, now: Do { draw: 3, ..D }, ..C },
    Card { name: "Winter Lectures", cost: 11, tags: &[STUDY], need: Need::Tags(STUDY, 2), when: When::Play(STUDY), answer: Do { draw: 1, ..D }, points: 2, ..C },
    Card { name: "Chalk Cottages", cost: 23, tags: &[WORKS, VILLAGE], now: Do { yields: gg(COIN, 3, POWER, -1), tiles: &[Tile::Village], ..D }, ..C },
    Card { name: "Terrace Houses", cost: 24, tags: &[WORKS, VILLAGE], need: AtLeast(Cover, 4), now: Do { yields: g(COIN, 3), tiles: &[Tile::Village], ..D }, ..C },
    Card { name: "Market Square", cost: 13, tags: &[WORKS, VILLAGE], now: yields(g(COIN, 1)), when: When::Any(Tile::Village), answer: get(g(COIN, 2)), ..C },
    Card { name: "Quarry Inn", cost: 14, tags: &[WORKS, VILLAGE], need: Need::Tags(VILLAGE, 1), now: yields(g(COIN, 3)), ..C },
    Card { name: "Compost Heaps", cost: 13, tags: &[PLANT, ENERGY], now: Do { get: g(SEED, 1), yields: g(HEAT, 2), ..D }, ..C },
    Card { name: "Hedge Planting", cost: 21, tags: &[PLANT], job: true, now: tiles(&[Tile::Grove]), ..C },
    Card { name: "Beavers", cost: 10, tags: &[WETLAND, ANIMAL], need: AtLeast(Pools, 4), ability: Some((g(COIN, 11), tiles(&[Tile::Pool]))), points: 1, ..C },
    Card { name: "Charcoal Burners", cost: 5, tags: &[ENERGY], ability: Some((g(SEED, 1), get(g(HEAT, 5)))), ..C },
    Card { name: "Bell Foundry", cost: 14, tags: &[WORKS, ENERGY], ability: Some((g(POWER, 2), Do { standing: 1, ..D })), ..C },
    // the second half
    Card { name: "Scaffolding", cost: 10, tags: &[WORKS], metal: Some([1, 0]), ..C },
    Card { name: "Brickworks", cost: 13, tags: &[WORKS, ENERGY], now: yields(gg(STONE, 2, POWER, -1)), ..C },
    Card { name: "Gravel Delivery", cost: 6, tags: &[WORKS], job: true, now: get(g(STONE, 6)), ..C },
    Card { name: "Tower Crane", cost: 17, tags: &[WORKS], now: yields(g(STONE, 2)), points: 1, ..C },
    Card { name: "Roof Tilers", cost: 12, tags: &[WORKS, VILLAGE], now: yields(g(COIN, 2)), ..C },
    Card { name: "Hill Figure", cost: 12, tags: &[WORKS], points: 3, ..C },
    Card { name: "Clock Tower", cost: 15, tags: &[WORKS, VILLAGE], now: yields(g(COIN, 1)), points: 2, ..C },
    Card { name: "Tool Shed", cost: 7, tags: &[WORKS], cheaper: Some((Some(WORKS), 2)), ..C },
    Card { name: "Night Shift", cost: 5, tags: &[WORKS], job: true, now: Do { get: g(STONE, 2), draw: 1, ..D }, ..C },
    Card { name: "Retaining Wall", cost: 12, tags: &[WORKS], need: Need::Tags(WORKS, 3), end: End::Tag(WORKS, 3), ..C },
    Card { name: "Narrow Gauge", cost: 13, tags: &[RAIL], now: yields(g(IRON, 1)), points: 1, ..C },
    Card { name: "Signal Box", cost: 8, tags: &[RAIL, STUDY], when: When::Play(RAIL), answer: get(g(COIN, 4)), ..C },
    Card { name: "Freight Yard", cost: 9, tags: &[RAIL], now: get(g(IRON, 1)), metal: Some([0, 1]), ..C },
    Card { name: "Sleeper Train", cost: 10, tags: &[RAIL], job: true, now: yields(g(COIN, 2)), ..C },
    Card { name: "Handcar", cost: 5, tags: &[RAIL], now: Do { draw: 1, ..D }, ..C },
    Card { name: "Railway Museum", cost: 12, tags: &[RAIL, STUDY], now: Do { draw: 1, ..D }, points: 2, ..C },
    Card { name: "Timber Train", cost: 21, tags: &[RAIL, PLANT], job: true, need: AtLeast(Cover, 3), now: Do { get: g(SEED, 2), tiles: &[Tile::Grove], ..D }, ..C },
    Card { name: "Scrap Dealer", cost: 7, tags: &[RAIL, WORKS], ability: Some((g(IRON, 1), get(g(COIN, 6)))), ..C },
    Card { name: "Pylons", cost: 12, tags: &[WORKS, ENERGY], per: Some((ENERGY, 2, POWER)), points: 1, ..C },
    Card { name: "Battery Shed", cost: 9, tags: &[ENERGY], now: Do { get: g(POWER, 3), yields: g(POWER, 1), ..D }, ..C },
    Card { name: "Biogas Plant", cost: 14, tags: &[ENERGY, PLANT], now: yields(gg(POWER, 1, HEAT, 1)), end: End::Tag(PLANT, 4), ..C },
    Card { name: "Warm Borehole", cost: 14, tags: &[ENERGY, WETLAND], need: AtMost(Pools, 4), now: yields(g(POWER, 2)), ..C },
    Card { name: "Kite Generator", cost: 6, tags: &[ENERGY], now: yields(g(POWER, 1)), ..C },
    Card { name: "Steam Engine", cost: 10, tags: &[RAIL, ENERGY], ability: Some((g(HEAT, 3), get(g(COIN, 6)))), points: 1, ..C },
    Card { name: "Hot Spring", cost: 13, tags: &[WETLAND, ENERGY], need: AtLeast(Pools, 3), now: yields(g(HEAT, 2)), points: 1, ..C },
    Card { name: "Grow Lamps", cost: 15, tags: &[ENERGY, PLANT], now: yields([1, 0, 0, 1, -1, 0]), ..C },
    Card { name: "Bonfire Night", cost: 13, tags: &[ENERGY], job: true, now: Do { get: g(HEAT, 4), warmth: 1, ..D }, ..C },
    Card { name: "Power House", cost: 25, tags: &[WORKS, ENERGY], now: yields(gg(COIN, 1, POWER, 3)), ..C },
    Card { name: "Microscope Club", cost: 9, tags: &[STUDY], end: End::Tag(STUDY, 2), points: 1, ..C },
    Card { name: "University Visit", cost: 9, tags: &[STUDY], job: true, now: Do { get: g(COIN, 3), draw: 2, ..D }, ..C },
    Card { name: "Field Notes", cost: 2, tags: &[STUDY], job: true, now: Do { draw: 1, ..D }, ..C },
    Card { name: "Observatory", cost: 14, tags: &[STUDY, WORKS], need: Need::Tags(STUDY, 3), now: yields(g(COIN, 2)), points: 2, ..C },
    Card { name: "Archive", cost: 10, tags: &[STUDY, WORKS], ability: Some((g(STONE, 1), Do { draw: 1, ..D })), points: 1, ..C },
    Card { name: "Seed Bank", cost: 13, tags: &[STUDY, PLANT], need: Need::Tags(PLANT, 2), now: yields(g(SEED, 1)), points: 1, ..C },
    Card { name: "Engineering Prize", cost: 14, tags: &[STUDY], job: true, need: Need::Tags(STUDY, 2), now: Do { standing: 2, ..D }, ..C },
    Card { name: "Valley Assembly", cost: 11, tags: &[VILLAGE, STUDY], job: true, now: Do { standing: 1, draw: 1, ..D }, ..C },
    Card { name: "Geologist", cost: 10, tags: &[STUDY], when: When::Play(WORKS), answer: get(g(STONE, 1)), ..C },
    Card { name: "Cowslip Meadow", cost: 12, tags: &[PLANT], need: AtLeast(Warmth, 4), now: yields(g(SEED, 1)), points: 1, ..C },
    Card { name: "Juniper", cost: 9, tags: &[PLANT], need: AtMost(Warmth, 8), now: yields(g(SEED, 1)), ..C },
    Card { name: "Beech Wood", cost: 30, tags: &[PLANT], need: AtLeast(Cover, 6), now: Do { yields: g(SEED, 1), tiles: &[Tile::Grove], ..D }, ..C },
    Card { name: "Allotments", cost: 15, tags: &[PLANT, VILLAGE], need: AtLeast(Cover, 2), now: yields(gg(COIN, 1, SEED, 1)), ..C },
    Card { name: "Mistletoe", cost: 6, tags: &[PLANT], need: AtLeast(Cover, 5), now: get(g(SEED, 1)), hit: Some((SEED, 1)), points: 1, ..C },
    Card { name: "Herb Spiral", cost: 11, tags: &[PLANT], per: Some((PLANT, 3, SEED)), points: 1, ..C },
    Card { name: "Compost Tea", cost: 8, tags: &[PLANT], job: true, now: get(g(SEED, 5)), ..C },
    Card { name: "Hop Garden", cost: 11, tags: &[PLANT], need: AtLeast(Warmth, 7), now: yields(g(COIN, 2)), ..C },
    Card { name: "Tree Nursery", cost: 11, tags: &[PLANT, WORKS], ability: Some((g(COIN, 3), get(g(SEED, 2)))), ..C },
    Card { name: "Yew Avenue", cost: 13, tags: &[PLANT], need: AtLeast(Cover, 8), points: 3, ..C },
    Card { name: "Lavender Rows", cost: 12, tags: &[PLANT], need: AtLeast(Warmth, 5), when: When::Mine(Tile::Grove), answer: get(g(SEED, 1)), points: 1, ..C },
    Card { name: "Moss Carpet", cost: 7, tags: &[PLANT, WETLAND], need: AtMost(Cover, 4), now: get(g(SEED, 5)), ..C },
    Card { name: "Vineyard", cost: 17, tags: &[PLANT], need: AtLeast(Warmth, 13), now: yields(g(COIN, 2)), points: 2, ..C },
    Card { name: "Hares", cost: 8, tags: &[ANIMAL], need: AtLeast(Cover, 2), hit: Some((SEED, 2)), ability: Some((O, MARK)), marker: ["hare", "hares"], end: End::Markers(3), ..C },
    Card { name: "Barn Owls", cost: 12, tags: &[ANIMAL], need: AtLeast(Cover, 4), end: End::Tag(ANIMAL, 1), ..C },
    Card { name: "Ponies", cost: 14, tags: &[ANIMAL], need: AtLeast(Cover, 5), now: yields(g(COIN, 2)), points: 1, ..C },
    Card { name: "Hedgehogs", cost: 7, tags: &[ANIMAL], when: When::Mine(Tile::Grove), answer: MARK, marker: ["hedgehog", "hedgehogs"], end: End::Markers(2), ..C },
    Card { name: "Swallows", cost: 9, tags: &[ANIMAL, VILLAGE], when: When::Any(Tile::Village), answer: MARK, marker: ["nest", "nests"], end: End::Markers(2), ..C },
    Card { name: "Red Kites", cost: 9, tags: &[ANIMAL], need: Need::Tags(ANIMAL, 2), feed: 2, points: 1, ..C },
    Card { name: "Toads", cost: 5, tags: &[WETLAND, ANIMAL], need: AtLeast(Pools, 2), points: 1, ..C },
    Card { name: "Beekeeper", cost: 10, tags: &[ANIMAL, PLANT], now: yields(g(COIN, 1)), when: When::Play(PLANT), answer: get(g(COIN, 1)), ..C },
    Card { name: "Goat Herd", cost: 9, tags: &[ANIMAL], need: AtMost(Cover, 6), now: yields(g(COIN, 1)), hit: Some((SEED, 3)), ..C },
    Card { name: "Pike", cost: 9, tags: &[WETLAND, ANIMAL], need: AtLeast(Pools, 5), ability: Some((O, MARK)), marker: ["pike", "pike"], end: End::Markers(2), ..C },
    Card { name: "Stag Beetles", cost: 8, tags: &[ANIMAL], need: AtLeast(Cover, 6), points: 2, ..C },
    Card { name: "Water Tower", cost: 13, tags: &[WORKS, WETLAND], when: When::Any(Tile::Pool), answer: get(g(SEED, 1)), points: 1, ..C },
    Card { name: "Boathouse", cost: 11, tags: &[WETLAND, VILLAGE], need: AtLeast(Pools, 4), now: yields(g(COIN, 2)), ..C },
    Card { name: "Flood Meadow", cost: 26, tags: &[WETLAND, PLANT], need: AtLeast(Warmth, 5), now: Do { yields: g(SEED, 1), tiles: &[Tile::Pool], ..D }, ..C },
    Card { name: "Canal Lock", cost: 15, tags: &[WETLAND, WORKS], need: AtLeast(Pools, 2), now: Do { get: g(STONE, 1), tiles: &[Tile::Pool], ..D }, ..C },
    Card { name: "Ice House", cost: 9, tags: &[WETLAND, WORKS], need: AtMost(Warmth, 6), now: yields(g(COIN, 2)), ..C },
    Card { name: "Fish Ladder", cost: 9, tags: &[WETLAND], now: get(g(COIN, 2)), end: End::Tag(WETLAND, 2), ..C },
    Card { name: "Bakery", cost: 9, tags: &[VILLAGE, ENERGY], ability: Some((g(POWER, 1), get(g(COIN, 4)))), ..C },
    Card { name: "School Bus", cost: 9, tags: &[VILLAGE, STUDY], now: Do { yields: g(COIN, 1), draw: 1, ..D }, ..C },
    Card { name: "Old Hillfort", cost: 9, tags: &[VILLAGE], points: 2, ..C },
    Card { name: "Farmstead", cost: 27, tags: &[VILLAGE, PLANT], need: AtLeast(Warmth, 6), now: Do { yields: gg(COIN, 1, SEED, 1), tiles: &[Tile::Village], ..D }, ..C },
    Card { name: "Town Charter", cost: 13, tags: &[VILLAGE], per: Some((VILLAGE, 1, COIN)), points: 1, ..C },
    // founders: `cost` is unused
    Card { name: "The Stoneyard", tags: &[WORKS], now: Do { get: gg(COIN, 40, STONE, 4), yields: g(STONE, 1), ..D }, ..C },
    Card { name: "Branch Line Company", tags: &[RAIL], now: Do { get: gg(COIN, 45, IRON, 3), yields: g(IRON, 1), ..D }, ..C },
    Card { name: "Seed Merchants", tags: &[PLANT], now: Do { get: gg(COIN, 30, SEED, 3), yields: g(SEED, 1), ..D }, cheaper: Some((Some(PLANT), 2)), ..C },
    Card { name: "Power Cooperative", tags: &[ENERGY], now: Do { get: g(COIN, 44), yields: g(POWER, 1), ..D }, when: When::Play(ENERGY), answer: get(g(COIN, 4)), ..C },
    Card { name: "Natural History Society", tags: &[STUDY], now: Do { get: g(COIN, 46), draw: 3, ..D }, when: When::Play(ANIMAL), answer: get(g(COIN, 3)), ..C },
    Card { name: "Parish Council", tags: &[VILLAGE], now: Do { get: g(COIN, 35), yields: g(COIN, 2), ..D }, when: When::Any(Tile::Village), answer: get(g(COIN, 2)), ..C },
    Card { name: "Bathing Club", tags: &[WETLAND], now: Do { get: gg(COIN, 50, HEAT, 2), ..D }, when: When::Any(Tile::Pool), answer: get(g(COIN, 3)), ..C },
    Card { name: "The Benefactor", tags: &[], now: get(g(COIN, 60)), ..C },
    Card { name: "Canal Trust", tags: &[WETLAND], now: get(g(COIN, 46)), cheaper: Some((Some(WETLAND), 3)), ..C },
    Card { name: "Railway Enthusiasts", tags: &[RAIL], now: Do { get: g(COIN, 46), draw: 1, ..D }, cheaper: Some((Some(RAIL), 4)), ..C },
    Card { name: "Evening Institute", tags: &[STUDY], now: get(g(COIN, 42)), when: When::Play(STUDY), answer: Do { draw: 1, ..D }, ..C },
    Card { name: "Nursery Garden", tags: &[PLANT], now: get(g(COIN, 44)), ability: Some((g(COIN, 3), get(g(SEED, 2)))), ..C },
];

impl Card {
    pub fn has(&self, tag: usize) -> bool {
        self.tags.contains(&tag)
    }
    /// Whether it can hold markers.
    pub fn holds(&self) -> bool {
        matches!(self.end, End::Markers(_))
    }
}

/// Before the numbers a player sees: the ground starts frozen.
pub fn degrees(step: u8) -> i32 {
    2 * i32::from(step) - 20
}

fn listed(mut x: Vec<String>) -> String {
    let Some(last) = x.pop() else { return String::new() };
    if x.is_empty() { last } else { format!("{} and {last}", x.join(", ")) }
}
fn count(n: i8, i: usize) -> String {
    format!("{n} {}", if n == 1 { ONE[i] } else { GOODS[i] })
}
fn goods(x: &Goods) -> String {
    listed((0..6).filter(|&i| x[i] > 0).map(|i| count(x[i], i)).collect())
}
fn tile_name(t: Tile) -> &'static str {
    match t {
        Tile::Pool => "pool",
        Tile::Grove => "grove",
        Tile::Village => "village",
    }
}
fn a_tag(t: usize) -> String {
    match t {
        ANIMAL => "an Animal card".into(),
        _ => format!("a {} card", TAGS[t]),
    }
}
fn some(x: &Goods) -> bool {
    x.iter().any(|&n| n > 0)
}

/// "get 2 stone, draw a card"
fn doing(d: &Do, marker: &str) -> String {
    let mut out = Vec::new();
    if some(&d.get) {
        out.push(format!("get {}", goods(&d.get)));
    }
    if d.warmth > 0 {
        out.push(format!("raise the warmth {}", if d.warmth == 1 { "a step".into() } else { format!("{} steps", d.warmth) }));
    }
    if let Some(&t) = d.tiles.first() {
        out.push(if d.tiles.len() == 1 { format!("place a {}", tile_name(t)) } else { format!("place {} {}s", d.tiles.len(), tile_name(t)) });
    }
    if d.standing > 0 {
        out.push(format!("raise your standing by {}", d.standing));
    }
    if d.draw > 0 {
        out.push(if d.draw == 1 { "draw a card".into() } else { format!("draw {} cards", d.draw) });
    }
    if d.mark > 0 {
        out.push(format!("add {} {marker}", if marker.starts_with(['o', 'e']) { "an" } else { "a" }));
    }
    listed(out)
}
fn sentence(s: &str) -> String {
    s[..1].to_uppercase() + &s[1..] + "."
}

pub fn need_text(k: usize) -> String {
    let show = |w: Gauge, n: u8| match w {
        Warmth => format!("Warmth {}°", degrees(n)).replace('-', "−"),
        Cover => format!("Cover {n}%"),
        Pools => format!("{n} pools"),
    };
    match CARDS[k].need {
        Need::None => String::new(),
        AtLeast(w, n) => format!("{} or more", show(w, n)),
        AtMost(w, n) => format!("{} or fewer", show(w, n)),
        Need::Tags(t, n) => format!("{n} {} tag{}", TAGS[t], if n == 1 { "" } else { "s" }),
    }
}

/// What the card does, in words.
pub fn text(k: usize) -> String {
    let (c, mut out) = (&CARDS[k], Vec::new());
    let y = &c.now.yields;
    if some(y) {
        out.push(format!("{} more every year.", goods(y)));
    }
    for i in (0..6).filter(|&i| y[i] < 0) {
        out.push(format!("{} less every year.", count(-y[i], i)));
    }
    if let Some((t, n, i)) = c.per {
        out.push(format!("{} more every year for every {} you have{}.", count(1, i), if n == 1 { format!("{} tag", TAGS[t]) } else { format!("{n} {} tags", TAGS[t]) }, if c.has(t) { ", this one included" } else { "" }));
    }
    if let Some(m) = c.metal {
        let (i, n) = if m[0] > 0 { (STONE, m[0]) } else { (IRON, m[1]) };
        out.push(format!("Your {} is worth {n} coin more.", GOODS[i]));
    }
    let now = doing(&c.now, "");
    if !now.is_empty() {
        out.push(if k < PROJECTS { sentence(&now) } else { sentence(&now.replacen("get", "start with", 1)) });
    }
    if let Some((i, n)) = c.hit {
        out.push(format!("Another player loses up to {}.", count(n as i8, i)));
    }
    if c.feed > 0 {
        out.push(format!("Add {} markers to one of your cards that collects animals or nests.", c.feed));
    }
    if let Some((pay, d)) = &c.ability {
        let pay = if some(pay) { format!("pay {}, then ", goods(pay)) } else { String::new() };
        out.push(format!("Once a year: {pay}{}.", doing(d, c.marker[0])));
    }
    let answer = doing(&c.answer, c.marker[0]);
    match c.when {
        When::Never => {}
        When::Play(t) => out.push(format!("When you play {}{}, {answer}.", if c.has(t) { "another " } else { "" }, if c.has(t) { a_tag(t).split_once(' ').unwrap().1.to_string() } else { a_tag(t) })),
        When::Mine(t) => out.push(format!("When you place a {}, {answer}.", tile_name(t))),
        When::Any(t) => out.push(format!("When anyone places a {}, {answer}.", tile_name(t))),
    }
    match c.cheaper {
        None => {}
        Some((None, n)) => out.push(format!("Your cards cost {n} less.")),
        Some((Some(t), n)) => out.push(format!("Your {} cards cost {n} less.", TAGS[t])),
    }
    if c.points != 0 {
        out.push(format!("{} point{}.", c.points, if c.points == 1 { "" } else { "s" }));
    }
    match c.end {
        End::None => {}
        End::Tag(t, n) => out.push(format!("1 point for every {} you have{}.", if n == 1 { format!("{} tag", TAGS[t]) } else { format!("{n} {} tags", TAGS[t]) }, if c.has(t) { ", this one included" } else { "" })),
        End::Markers(n) => out.push(format!("1 point for every {}.", if n == 1 { c.marker[0].to_string() } else { format!("{n} {}", c.marker[1]) })),
    }
    out.join(" ")
}
