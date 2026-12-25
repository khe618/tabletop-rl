//! The cards: 48, one of each. What a card does is all in its fields, and `text` puts it in
//! words, which the site shows, so the two can't disagree.

pub const KINDS: usize = 48;

pub const STONE: usize = 0;
pub const WATER: usize = 1;
pub const SEED: usize = 2;
pub const GOODS: [&str; 3] = ["stone", "water", "seed"];

/// Raised with stone, water and seed, in this order.
pub const TERRACES: usize = 0;
pub const POND: usize = 1;
pub const MEADOW: usize = 2;
pub const TRACKS: [&str; 3] = ["terraces", "pond", "meadow"];

pub const WORKS: usize = 0;
pub const WETLAND: usize = 1;
pub const PLANT: usize = 2;
pub const ANIMAL: usize = 3;
pub const TAGS: [&str; 4] = ["Works", "Wetland", "Plant", "Animal"];
const TAGGED: [[&str; 2]; 4] = [["Works card", "Works cards"], ["Wetland card", "Wetland cards"], ["Plant", "Plants"], ["Animal", "Animals"]];

pub type Three = [u8; 3];

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum Need {
    None,
    AtLeast(usize, u8),
    AtMost(usize, u8),
}

/// What makes a card that has been built pay out.
#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum When {
    Never,
    /// Its owner builds another card with this tag.
    Build(usize),
    /// Its owner raises this track.
    Raise(usize),
    /// Either player does.
    AnyoneRaises(usize),
}

/// Points at the end.
#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum End {
    None,
    /// One for this many of the owner's cards with the tag, this one included.
    Tag(usize, u8),
    /// One for this many markers on the card.
    Markers(u8),
}

/// Once a season, for its owner.
#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub struct Use {
    pub pay: Three,
    pub get: Three,
    pub raise: Three,
    pub draw: u8,
    pub mark: u8,
}
const USE: Use = Use { pay: [0; 3], get: [0; 3], raise: [0; 3], draw: 0, mark: 0 };

#[derive(Debug)]
pub struct Card {
    pub name: &'static str,
    pub tags: &'static [usize],
    /// Done at once and discarded, not kept.
    pub job: bool,
    pub cost: Three,
    pub need: Need,
    // when it is built
    pub yields: Three,
    pub get: Three,
    pub raise: Three,
    pub draw: u8,
    pub points: i8,
    // from then on
    pub ability: Option<Use>,
    /// One marker, and several.
    pub marker: [&'static str; 2],
    pub when: When,
    pub pays: Three,
    /// Cards with this tag cost this much less stone.
    pub cheaper: Option<(usize, u8)>,
    pub end: End,
}
const C: Card = Card {
    name: "", tags: &[], job: false, cost: [0; 3], need: Need::None, yields: [0; 3], get: [0; 3], raise: [0; 3], draw: 0, points: 0,
    ability: None, marker: ["", ""], when: When::Never, pays: [0; 3], cheaper: None, end: End::None,
};

pub static CARDS: [Card; KINDS] = [
    // works
    Card { name: "Site Hut", tags: &[WORKS], cost: [4, 0, 0], yields: [1, 0, 0], ..C },
    Card { name: "Rope Crane", tags: &[WORKS], cost: [9, 0, 0], yields: [2, 0, 0], ..C },
    Card { name: "Stonecutters", tags: &[WORKS], cost: [7, 0, 0], ability: Some(Use { pay: [0, 1, 0], get: [3, 0, 0], ..USE }), ..C },
    Card { name: "Wind Pump", tags: &[WORKS, WETLAND], cost: [8, 0, 0], yields: [0, 1, 0], get: [0, 1, 0], ..C },
    Card { name: "Rain Barrels", tags: &[WORKS], cost: [5, 0, 0], need: Need::AtMost(POND, 2), yields: [0, 1, 0], ..C },
    Card { name: "Seed Library", tags: &[WORKS, PLANT], cost: [9, 0, 0], yields: [0, 0, 1], draw: 1, ..C },
    Card { name: "Glasshouse", tags: &[WORKS], cost: [7, 0, 0], ability: Some(Use { pay: [0, 1, 0], get: [0, 0, 3], ..USE }), ..C },
    Card { name: "Sluice Gate", tags: &[WORKS, WETLAND], cost: [5, 0, 0], when: When::AnyoneRaises(POND), pays: [0, 1, 0], points: 1, ..C },
    Card { name: "Footpath", tags: &[WORKS], cost: [8, 0, 0], yields: [1, 0, 0], end: End::Tag(WORKS, 2), ..C },
    Card { name: "Bird Hide", tags: &[WORKS], cost: [6, 0, 0], end: End::Tag(ANIMAL, 1), ..C },
    Card { name: "Quarry Railway", tags: &[WORKS], cost: [8, 0, 0], yields: [1, 0, 0], cheaper: Some((WORKS, 2)), ..C },
    Card { name: "Warden's Lodge", tags: &[WORKS], cost: [7, 0, 0], ability: Some(Use { pay: [1, 0, 0], draw: 1, ..USE }), points: 1, ..C },
    Card { name: "Drystone Wall", tags: &[WORKS], cost: [8, 0, 0], raise: [1, 0, 0], points: 1, ..C },
    Card { name: "Lime Kiln", tags: &[WORKS], cost: [10, 0, 0], yields: [3, 0, 0], points: -4, ..C },
    Card { name: "Footbridge", tags: &[WORKS, WETLAND], cost: [9, 0, 0], need: Need::AtLeast(POND, 3), points: 4, ..C },
    Card { name: "Field School", tags: &[WORKS], cost: [5, 0, 0], when: When::Build(ANIMAL), pays: [3, 0, 0], points: 1, ..C },
    // wetland
    Card { name: "Hillside Spring", tags: &[WETLAND], cost: [8, 0, 0], get: [0, 2, 0], raise: [0, 1, 0], ..C },
    Card { name: "Duckweed", tags: &[WETLAND, PLANT], cost: [4, 0, 0], need: Need::AtLeast(POND, 1), get: [0, 0, 2], end: End::Tag(WETLAND, 3), ..C },
    Card { name: "Reed Bed", tags: &[WETLAND, PLANT], cost: [10, 0, 0], need: Need::AtLeast(POND, 2), yields: [0, 1, 1], ..C },
    Card { name: "Water Lilies", tags: &[WETLAND, PLANT], cost: [6, 1, 0], need: Need::AtLeast(POND, 4), yields: [0, 0, 1], points: 2, ..C },
    Card { name: "Crested Newts", tags: &[WETLAND, ANIMAL], cost: [5, 0, 0], need: Need::AtLeast(POND, 2), ability: Some(Use { mark: 1, ..USE }), marker: ["newt", "newts"], end: End::Markers(2), ..C },
    Card { name: "Dragonflies", tags: &[WETLAND, ANIMAL], cost: [6, 0, 0], when: When::Raise(POND), pays: [0, 0, 2], points: 1, ..C },
    Card { name: "Kingfisher", tags: &[WETLAND, ANIMAL], cost: [9, 1, 0], need: Need::AtLeast(POND, 5), points: 5, ..C },
    Card { name: "Otter Holt", tags: &[WETLAND, ANIMAL], cost: [8, 0, 0], need: Need::AtLeast(POND, 6), end: End::Tag(WETLAND, 1), ..C },
    Card { name: "Tufa Cascade", tags: &[WETLAND], cost: [7, 3, 0], raise: [1, 1, 0], ..C },
    Card { name: "Deep Well", tags: &[WETLAND, WORKS], cost: [12, 0, 0], yields: [0, 2, 0], ..C },
    Card { name: "Heronry", tags: &[WETLAND, ANIMAL], cost: [8, 0, 0], need: Need::AtLeast(POND, 3), ability: Some(Use { pay: [0, 1, 0], mark: 1, ..USE }), marker: ["nest", "nests"], end: End::Markers(1), ..C },
    // plants
    Card { name: "Star Moss", tags: &[PLANT], cost: [5, 0, 0], need: Need::AtMost(TERRACES, 2), yields: [0, 0, 1], ..C },
    Card { name: "Bee Orchids", tags: &[PLANT], cost: [6, 0, 2], need: Need::AtLeast(MEADOW, 3), points: 4, ..C },
    Card { name: "Birch Scrub", tags: &[PLANT], cost: [6, 0, 0], need: Need::AtLeast(TERRACES, 1), yields: [0, 0, 1], get: [0, 0, 1], ..C },
    Card { name: "Wildflower Strip", tags: &[PLANT], cost: [7, 0, 0], get: [0, 0, 2], raise: [0, 0, 1], ..C },
    Card { name: "Old Oak", tags: &[PLANT], cost: [6, 0, 1], need: Need::AtLeast(TERRACES, 3), ability: Some(Use { pay: [0, 1, 0], mark: 1, ..USE }), marker: ["ring", "rings"], end: End::Markers(1), ..C },
    Card { name: "Fern Gully", tags: &[PLANT, WETLAND], cost: [6, 0, 0], cheaper: Some((PLANT, 2)), end: End::Tag(PLANT, 3), ..C },
    Card { name: "Ivy Wall", tags: &[PLANT], cost: [5, 0, 0], when: When::AnyoneRaises(TERRACES), pays: [0, 0, 1], points: 1, ..C },
    Card { name: "Orchard", tags: &[PLANT], cost: [10, 0, 0], yields: [1, 0, 1], ..C },
    Card { name: "Hazel Coppice", tags: &[PLANT], cost: [7, 0, 0], ability: Some(Use { pay: [0, 0, 1], get: [3, 0, 0], ..USE }), ..C },
    Card { name: "Fungus Threads", tags: &[PLANT], cost: [7, 0, 0], need: Need::AtLeast(TERRACES, 2), ability: Some(Use { pay: [0, 0, 3], raise: [0, 0, 1], ..USE }), ..C },
    Card { name: "Weeping Willow", tags: &[PLANT, WETLAND], cost: [8, 0, 0], need: Need::AtLeast(MEADOW, 2), ability: Some(Use { pay: [0, 3, 0], raise: [0, 1, 0], ..USE }), ..C },
    // animals
    Card { name: "Grazing Sheep", tags: &[ANIMAL], cost: [7, 0, 0], need: Need::AtLeast(MEADOW, 2), yields: [2, 0, 0], ..C },
    Card { name: "Bumblebees", tags: &[ANIMAL], cost: [5, 0, 0], when: When::Build(PLANT), pays: [0, 0, 2], points: 1, ..C },
    Card { name: "Peregrines", tags: &[ANIMAL], cost: [9, 0, 0], need: Need::AtLeast(TERRACES, 5), points: 5, ..C },
    Card { name: "Bat Roost", tags: &[ANIMAL], cost: [6, 0, 0], ability: Some(Use { pay: [1, 0, 0], mark: 1, ..USE }), marker: ["bat", "bats"], end: End::Markers(2), points: 1, ..C },
    Card { name: "Badger Sett", tags: &[ANIMAL], cost: [7, 0, 0], ability: Some(Use { pay: [4, 0, 0], raise: [1, 0, 0], ..USE }), ..C },
    Card { name: "Chalkhill Blues", tags: &[ANIMAL], cost: [6, 0, 1], need: Need::AtLeast(MEADOW, 4), end: End::Tag(PLANT, 1), ..C },
    // jobs
    Card { name: "Volunteer Day", job: true, cost: [1, 0, 0], get: [5, 0, 0], ..C },
    Card { name: "Cloudburst", job: true, cost: [5, 0, 0], get: [0, 1, 0], raise: [0, 1, 0], ..C },
    Card { name: "Last Blast", job: true, cost: [3, 0, 0], raise: [1, 0, 0], ..C },
    Card { name: "Open Day", job: true, cost: [4, 0, 0], get: [0, 1, 1], draw: 2, ..C },
];

impl Card {
    pub fn has(&self, tag: usize) -> bool {
        self.tags.contains(&tag)
    }
}

/// "2 stone and 1 water"
fn goods(x: &Three) -> String {
    listed((0..3).filter(|&i| x[i] > 0).map(|i| format!("{} {}", x[i], GOODS[i])).collect())
}

fn listed(mut x: Vec<String>) -> String {
    let Some(last) = x.pop() else { return String::new() };
    if x.is_empty() { last } else { format!("{} and {last}", x.join(", ")) }
}

fn raising(x: &Three) -> String {
    let one = |i: usize| format!("the {}{}", TRACKS[i], if x[i] > 1 { format!(" {} steps", x[i]) } else { String::new() });
    format!("raise {}", listed((0..3).filter(|&i| x[i] > 0).map(one).collect()))
}

fn drawing(n: u8) -> String {
    if n == 1 { "draw a card".into() } else { format!("draw {n} cards") }
}

fn some(x: &Three) -> bool {
    x.iter().any(|&n| n > 0)
}

fn sentence(s: &str) -> String {
    s[..1].to_uppercase() + &s[1..] + "."
}

pub fn need_text(k: usize) -> String {
    let is = |t: usize| if t == TERRACES { "Terraces" } else if t == POND { "Pond" } else { "Meadow" };
    match CARDS[k].need {
        Need::None => String::new(),
        Need::AtLeast(t, n) => format!("{} at {n} or higher", is(t)),
        Need::AtMost(t, n) => format!("{} at {n} or lower", is(t)),
    }
}

/// What the card does, in words.
pub fn text(k: usize) -> String {
    let c = &CARDS[k];
    let mut out = Vec::new();
    if some(&c.yields) {
        let more: Vec<String> = (0..3).filter(|&i| c.yields[i] > 0).map(|i| format!("{} {}", c.yields[i], GOODS[i])).collect();
        out.push(format!("{} more every season.", listed(more)));
    }
    let mut now = Vec::new();
    if some(&c.raise) {
        now.push(raising(&c.raise));
    }
    if some(&c.get) {
        now.push(format!("get {}", goods(&c.get)));
    }
    if c.draw > 0 {
        now.push(drawing(c.draw));
    }
    if !now.is_empty() {
        out.push(sentence(&listed(now)));
    }
    if let Some(u) = &c.ability {
        let mut does = Vec::new();
        if some(&u.pay) {
            does.push(format!("pay {}", goods(&u.pay)));
        }
        if some(&u.get) {
            does.push(format!("get {}", goods(&u.get)));
        }
        if some(&u.raise) {
            does.push(raising(&u.raise));
        }
        if u.draw > 0 {
            does.push(drawing(u.draw));
        }
        if u.mark > 0 {
            does.push(format!("add a {}", c.marker[0]));
        }
        out.push(format!("Once a season: {}.", does.join(", ")));
    }
    let gets = goods(&c.pays);
    match c.when {
        When::Never => {}
        When::Build(t) => out.push(format!("When you build {} {}, get {gets}.", if c.has(t) { "another" } else if t == ANIMAL { "an" } else { "a" }, TAGGED[t][0])),
        When::Raise(t) => out.push(format!("When you raise the {}, get {gets}.", TRACKS[t])),
        When::AnyoneRaises(t) => out.push(format!("When either player raises the {}, get {gets}.", TRACKS[t])),
    }
    if let Some((t, n)) = c.cheaper {
        out.push(format!("Your other {} cost {n} less stone.", TAGGED[t][1]));
    }
    if c.points != 0 {
        out.push(if c.points < 0 { format!("Lose {} points.", -c.points) } else { format!("{} point{}.", c.points, if c.points == 1 { "" } else { "s" }) });
    }
    let every = |n: u8, one: &str, more: &str| if n == 1 { one.to_string() } else { format!("{n} {more}") };
    match c.end {
        End::None => {}
        End::Tag(t, n) => out.push(format!("At the end, 1 point for every {} you have{}.", every(n, TAGGED[t][0], TAGGED[t][1]), if c.has(t) { ", this one included" } else { "" })),
        End::Markers(n) => out.push(format!("1 point for every {}.", every(n, c.marker[0], c.marker[1]))),
    }
    out.join(" ")
}
