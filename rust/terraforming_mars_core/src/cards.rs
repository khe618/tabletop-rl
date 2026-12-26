//! The cards of Terraforming Mars: the 208 projects of the base game with its Corporate Era, in the
//! order of their numbers, and the 12 corporations. What a card does is all in its fields, and
//! `text` puts it in words of our own, which the site shows, so the two can't disagree.

pub const PROJECTS: usize = 208;
pub const CORPORATIONS: usize = 12;
/// Corporations come after the projects.
pub const KINDS: usize = PROJECTS + CORPORATIONS;

pub const MC: usize = 0;
pub const STEEL: usize = 1;
pub const TITANIUM: usize = 2;
pub const PLANTS: usize = 3;
pub const ENERGY: usize = 4;
pub const HEAT: usize = 5;
pub const GOODS: [&str; 6] = ["M€", "steel", "titanium", "plants", "energy", "heat"];
const ONE: [&str; 6] = ["M€", "steel", "titanium", "plant", "energy", "heat"];

pub const BUILDING: usize = 0;
pub const SPACE: usize = 1;
pub const POWER: usize = 2;
pub const SCIENCE: usize = 3;
pub const JOVIAN: usize = 4;
pub const EARTH: usize = 5;
pub const PLANT: usize = 6;
pub const MICROBE: usize = 7;
pub const ANIMAL: usize = 8;
pub const CITY: usize = 9;
pub const TAGS: [&str; 10] = ["Building", "Space", "Power", "Science", "Jovian", "Earth", "Plant", "Microbe", "Animal", "City"];

pub type Goods = [i8; 6];
const O: Goods = [0; 6];

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum Gauge {
    Temperature,
    Oxygen,
    Oceans,
}

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum Need {
    AtLeast(Gauge, u8),
    AtMost(Gauge, u8),
    Tags(usize, u8),
    /// Production of this good.
    Makes(usize),
    OwnGreenery,
    CitiesInPlay(usize),
}

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum Tile {
    Ocean,
    Greenery,
    City,
    /// The brown tiles of single cards.
    Special,
}

/// Where a tile may go.
#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum Spot {
    /// By the usual rules of the tile.
    Free,
    /// A spot reserved for oceans, though it isn't one.
    OnOcean,
    /// Not on a spot reserved for oceans, though it is one.
    OnLand,
    /// With no tile beside it.
    Alone,
    /// Beside two cities or more.
    ByCities,
    ByCity,
    ByGreenery,
    Volcano,
    /// Where the map gives steel or titanium.
    Metal,
    MetalByOwn,
    Noctis,
    /// Not on Mars: Phobos or Ganymede.
    Off(u8),
}

/// Resources that lie on cards.
#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum Holds {
    Microbe,
    Animal,
    Science,
    Fighter,
}

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum Count {
    /// Every so many tags of the player's own, this card's included.
    Tag(usize, u8),
    OthersTag(usize),
    Cities,
    CitiesOnMars,
    /// Events that anyone has played.
    Events,
}

/// One thing that a card does.
#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum Fx {
    Prod(Goods),
    /// Goods; those below 0 are paid.
    Get(Goods),
    ProdPer(usize, Count),
    GetPer(usize, Count),
    RatingPer(usize),
    /// Somebody's production goes down.
    Cut(usize, u8),
    /// Somebody may lose up to so many goods.
    Hit(usize, u8),
    /// Somebody loses one of these; if true, the player gets it.
    Rob(bool, &'static [(usize, u8)]),
    Virus,
    /// Steps of temperature.
    Heat(u8),
    /// Steps of oxygen.
    Air(u8),
    Rating(u8),
    Lay(Tile, Spot),
    Draw(u8),
    /// Resources for this card.
    Mark(u8),
    /// Plants, or microbes or animals for another card: one of those that aren't 0.
    Gift(u8, u8, u8),
    /// A resource for a card that has some.
    Favorite,
    /// An animal or microbe from any card for this one.
    Prey,
    Choice(&'static [&'static [Fx]]),
    /// Look at the top card and buy it or not.
    Inspect,
    /// Look at so many cards, take so many.
    Pick(u8, u8),
    /// Turn the top card over: a Microbe tag brings a resource.
    Search,
    Claim,
    /// The production of one of the player's Building cards again.
    Copy,
    Insulate,
    SellPower,
    NextOff(i16),
    NextFlex(u8),
    NitrogenRich,
    /// An owner of a tile beside the ocean just placed loses 4 M€.
    Flood,
    /// Discard a card to draw one.
    Swap,
    /// A plant, or a resource for the card just played.
    Enhance,
    /// A resource, or one spent to draw a card.
    Confer,
}

/// What makes a card in play answer.
#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum When {
    /// Its owner plays one of these tags, this card's own included: once for each.
    Tags(&'static [usize]),
    /// Anyone plays this tag, this card's own included.
    AnyTag(usize),
    /// Its owner plays an event (with this tag).
    Event(Option<usize>),
    AnyOcean,
    AnyCity,
    CityOnMars,
    OwnCity,
    OwnGreenery,
    Project,
    /// Its owner gets steel or titanium from the map.
    Metal,
    /// Its owner pays for a card or a standard project with a price of 20 or more.
    Big,
}

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum End {
    None,
    Tag(usize),
    /// For every so many resources on it.
    Marks(u8),
    /// 2 for each resource.
    Double,
    /// So many if there is any resource on it.
    Found(i32),
    OceansBeside,
    CitiesBeside,
    Cities(usize),
}

/// Once a generation: pay, then do.
pub struct Ability {
    pub pay: Goods,
    /// This metal can pay too.
    pub metal: Option<usize>,
    /// Energy production to give up.
    pub energy: u8,
    /// Resources to take off this card.
    pub marks: u8,
    pub fx: &'static [Fx],
}
const A: Ability = Ability { pay: O, metal: None, energy: 0, marks: 0, fx: &[] };

pub struct Card {
    pub name: &'static str,
    pub cost: u8,
    pub tags: &'static [usize],
    /// Done at once and turned face down: its tags count only while it is played.
    pub event: bool,
    pub need: &'static [Need],
    pub now: &'static [Fx],
    /// One of these once a generation.
    pub abilities: &'static [Ability],
    pub when: Option<(When, &'static [Fx])>,
    /// A second answer, which only corporations have.
    pub also: Option<(When, &'static [Fx])>,
    /// Cards with this tag (None: all) cost this much less.
    pub cheaper: Option<(Option<usize>, u8)>,
    /// Its owner's steel and titanium are worth this much more.
    pub metal: [i16; 2],
    /// Its owner can miss what cards ask of the gauges by so many steps.
    pub flex: u8,
    pub holds: Option<Holds>,
    /// Nobody can take its animals.
    pub safe: bool,
    /// The others can't take its owner's plants, animals and microbes.
    pub habitats: bool,
    /// Its owner can pay with heat.
    pub hot: bool,
    /// What its owner has to do first in the game.
    pub first: Option<Fx>,
    pub points: i8,
    pub end: End,
}
const C: Card = Card {
    name: "", cost: 0, tags: &[], event: false, need: &[], now: &[], abilities: &[], when: None, also: None, cheaper: None, metal: [0, 0], flex: 0,
    holds: None, safe: false, habitats: false, hot: false, first: None, points: 0, end: End::None,
};
use Fx::*;
use Gauge::*;
use Holds::*;
use Need::*;
use Spot::{Alone, ByCities, ByCity, ByGreenery, Metal, MetalByOwn, Noctis, Off, OnLand, OnOcean, Volcano};
use Spot::Free;
use Tile::{City, Greenery, Ocean, Special};

#[rustfmt::skip]
pub static CARDS: [Card; KINDS] = [
    Card { name: "Colonizer Training Camp", cost: 8, tags: &[JOVIAN, BUILDING], need: &[AtMost(Oxygen, 5)], points: 2, ..C },
    Card { name: "Asteroid Mining Consortium", cost: 13, tags: &[JOVIAN], need: &[Makes(TITANIUM)], now: &[Cut(TITANIUM, 1), Prod([0, 0, 1, 0, 0, 0])], points: 1, ..C },
    Card { name: "Deep Well Heating", cost: 13, tags: &[POWER, BUILDING], now: &[Prod([0, 0, 0, 0, 1, 0]), Heat(1)], ..C },
    Card { name: "Cloud Seeding", cost: 11, tags: &[], need: &[AtLeast(Oceans, 3)], now: &[Prod([-1, 0, 0, 2, 0, 0]), Cut(HEAT, 1)], ..C },
    Card { name: "Search for Life", cost: 3, tags: &[SCIENCE], need: &[AtMost(Oxygen, 6)], holds: Some(Science), abilities: &[Ability { pay: [1, 0, 0, 0, 0, 0], fx: &[Search], ..A }], end: End::Found(3), ..C },
    Card { name: "Inventors' Guild", cost: 9, tags: &[SCIENCE], abilities: &[Ability { fx: &[Inspect], ..A }], ..C },
    Card { name: "Martian Rails", cost: 13, tags: &[BUILDING], abilities: &[Ability { pay: [0, 0, 0, 0, 1, 0], fx: &[GetPer(MC, Count::CitiesOnMars)], ..A }], ..C },
    Card { name: "Capital", cost: 26, tags: &[CITY, BUILDING], need: &[AtLeast(Oceans, 4)], now: &[Prod([5, 0, 0, 0, -2, 0]), Lay(City, Free)], end: End::OceansBeside, ..C },
    Card { name: "Asteroid", cost: 14, tags: &[SPACE], event: true, now: &[Heat(1), Get([0, 0, 2, 0, 0, 0]), Hit(PLANTS, 3)], ..C },
    Card { name: "Comet", cost: 21, tags: &[SPACE], event: true, now: &[Heat(1), Lay(Ocean, Free), Hit(PLANTS, 3)], ..C },
    Card { name: "Big Asteroid", cost: 27, tags: &[SPACE], event: true, now: &[Heat(2), Get([0, 0, 4, 0, 0, 0]), Hit(PLANTS, 4)], ..C },
    Card { name: "Water Import from Europa", cost: 25, tags: &[JOVIAN, SPACE], abilities: &[Ability { metal: Some(TITANIUM), pay: [12, 0, 0, 0, 0, 0], fx: &[Lay(Ocean, Free)], ..A }], end: End::Tag(JOVIAN), ..C },
    Card { name: "Space Elevator", cost: 27, tags: &[SPACE, BUILDING], now: &[Prod([0, 0, 1, 0, 0, 0])], abilities: &[Ability { pay: [0, 1, 0, 0, 0, 0], fx: &[Get([5, 0, 0, 0, 0, 0])], ..A }], points: 2, ..C },
    Card { name: "Development Center", cost: 11, tags: &[SCIENCE, BUILDING], abilities: &[Ability { pay: [0, 0, 0, 0, 1, 0], fx: &[Draw(1)], ..A }], ..C },
    Card { name: "Equatorial Magnetizer", cost: 11, tags: &[BUILDING], abilities: &[Ability { energy: 1, fx: &[Rating(1)], ..A }], ..C },
    Card { name: "Domed Crater", cost: 24, tags: &[CITY, BUILDING], need: &[AtMost(Oxygen, 7)], now: &[Prod([3, 0, 0, 0, -1, 0]), Get([0, 0, 0, 3, 0, 0]), Lay(City, Free)], points: 1, ..C },
    Card { name: "Noctis City", cost: 18, tags: &[CITY, BUILDING], now: &[Prod([3, 0, 0, 0, -1, 0]), Lay(City, Noctis)], ..C },
    Card { name: "Methane from Titan", cost: 28, tags: &[JOVIAN, SPACE], need: &[AtLeast(Oxygen, 2)], now: &[Prod([0, 0, 0, 2, 0, 2])], points: 2, ..C },
    Card { name: "Imported Hydrogen", cost: 16, tags: &[EARTH, SPACE], event: true, now: &[Gift(3, 3, 2), Lay(Ocean, Free)], ..C },
    Card { name: "Research Outpost", cost: 18, tags: &[SCIENCE, CITY, BUILDING], now: &[Lay(City, Alone)], cheaper: Some((None, 1)), ..C },
    Card { name: "Phobos Space Haven", cost: 25, tags: &[SPACE, CITY], now: &[Prod([0, 0, 1, 0, 0, 0]), Lay(City, Off(0))], points: 3, ..C },
    Card { name: "Black Polar Dust", cost: 15, tags: &[], now: &[Prod([-2, 0, 0, 0, 0, 3]), Lay(Ocean, Free)], ..C },
    Card { name: "Arctic Algae", cost: 12, tags: &[PLANT], need: &[AtMost(Temperature, 9)], now: &[Get([0, 0, 0, 1, 0, 0])], when: Some((When::AnyOcean, &[Get([0, 0, 0, 2, 0, 0])])), ..C },
    Card { name: "Predators", cost: 14, tags: &[ANIMAL], need: &[AtLeast(Oxygen, 11)], abilities: &[Ability { fx: &[Prey], ..A }], end: End::Marks(1), holds: Some(Animal), ..C },
    Card { name: "Space Station", cost: 10, tags: &[SPACE], points: 1, cheaper: Some((Some(SPACE), 2)), ..C },
    Card { name: "Eos Chasma National Park", cost: 16, tags: &[PLANT, BUILDING], need: &[AtLeast(Temperature, 9)], now: &[Prod([2, 0, 0, 0, 0, 0]), Get([0, 0, 0, 3, 0, 0]), Gift(0, 0, 1)], points: 1, ..C },
    Card { name: "Interstellar Colony Ship", cost: 24, tags: &[EARTH, SPACE], event: true, need: &[Tags(SCIENCE, 5)], points: 4, ..C },
    Card { name: "Security Fleet", cost: 12, tags: &[SPACE], abilities: &[Ability { pay: [0, 0, 1, 0, 0, 0], fx: &[Mark(1)], ..A }], end: End::Marks(1), holds: Some(Fighter), ..C },
    Card { name: "Cupola City", cost: 16, tags: &[CITY, BUILDING], need: &[AtMost(Oxygen, 9)], now: &[Prod([3, 0, 0, 0, -1, 0]), Lay(City, Free)], ..C },
    Card { name: "Lunar Beam", cost: 13, tags: &[EARTH, POWER], now: &[Prod([-2, 0, 0, 0, 2, 2])], ..C },
    Card { name: "Optimal Aerobraking", cost: 7, tags: &[SPACE], when: Some((When::Event(Some(SPACE)), &[Get([3, 0, 0, 0, 0, 3])])), ..C },
    Card { name: "Underground City", cost: 18, tags: &[CITY, BUILDING], now: &[Prod([0, 2, 0, 0, -2, 0]), Lay(City, Free)], ..C },
    Card { name: "Regolith Eaters", cost: 13, tags: &[SCIENCE, MICROBE], abilities: &[Ability { fx: &[Mark(1)], ..A }, Ability { marks: 2, fx: &[Air(1)], ..A }], holds: Some(Microbe), ..C },
    Card { name: "GHG Producing Bacteria", cost: 8, tags: &[SCIENCE, MICROBE], need: &[AtLeast(Oxygen, 4)], abilities: &[Ability { fx: &[Mark(1)], ..A }, Ability { marks: 2, fx: &[Heat(1)], ..A }], holds: Some(Microbe), ..C },
    Card { name: "Ants", cost: 9, tags: &[MICROBE], need: &[AtLeast(Oxygen, 4)], abilities: &[Ability { fx: &[Prey], ..A }], end: End::Marks(2), holds: Some(Microbe), ..C },
    Card { name: "Release of Inert Gases", cost: 14, tags: &[], event: true, now: &[Rating(2)], ..C },
    Card { name: "Nitrogen-Rich Asteroid", cost: 31, tags: &[SPACE], event: true, now: &[NitrogenRich, Rating(2), Heat(1)], ..C },
    Card { name: "Rover Construction", cost: 8, tags: &[BUILDING], points: 1, when: Some((When::AnyCity, &[Get([2, 0, 0, 0, 0, 0])])), ..C },
    Card { name: "Deimos Down", cost: 31, tags: &[SPACE], event: true, now: &[Heat(3), Get([0, 4, 0, 0, 0, 0]), Hit(PLANTS, 8)], ..C },
    Card { name: "Asteroid Mining", cost: 30, tags: &[JOVIAN, SPACE], now: &[Prod([0, 0, 2, 0, 0, 0])], points: 2, ..C },
    Card { name: "Food Factory", cost: 12, tags: &[BUILDING], now: &[Prod([4, 0, 0, -1, 0, 0])], points: 1, ..C },
    Card { name: "Archaebacteria", cost: 6, tags: &[MICROBE], need: &[AtMost(Temperature, 6)], now: &[Prod([0, 0, 0, 1, 0, 0])], ..C },
    Card { name: "Carbonate Processing", cost: 6, tags: &[BUILDING], now: &[Prod([0, 0, 0, 0, -1, 3])], ..C },
    Card { name: "Natural Preserve", cost: 9, tags: &[SCIENCE, BUILDING], need: &[AtMost(Oxygen, 4)], now: &[Prod([1, 0, 0, 0, 0, 0]), Lay(Special, Alone)], points: 1, ..C },
    Card { name: "Nuclear Power", cost: 10, tags: &[POWER, BUILDING], now: &[Prod([-2, 0, 0, 0, 3, 0])], ..C },
    Card { name: "Lightning Harvest", cost: 8, tags: &[POWER], need: &[Tags(SCIENCE, 3)], now: &[Prod([1, 0, 0, 0, 1, 0])], points: 1, ..C },
    Card { name: "Algae", cost: 10, tags: &[PLANT], need: &[AtLeast(Oceans, 5)], now: &[Prod([0, 0, 0, 2, 0, 0]), Get([0, 0, 0, 1, 0, 0])], ..C },
    Card { name: "Adapted Lichen", cost: 9, tags: &[PLANT], now: &[Prod([0, 0, 0, 1, 0, 0])], ..C },
    Card { name: "Tardigrades", cost: 4, tags: &[MICROBE], abilities: &[Ability { fx: &[Mark(1)], ..A }], end: End::Marks(4), holds: Some(Microbe), ..C },
    Card { name: "Virus", cost: 1, tags: &[MICROBE], event: true, now: &[Virus], ..C },
    Card { name: "Miranda Resort", cost: 12, tags: &[JOVIAN, SPACE], now: &[ProdPer(MC, Count::Tag(EARTH, 1))], points: 1, ..C },
    Card { name: "Fish", cost: 9, tags: &[ANIMAL], need: &[AtLeast(Temperature, 16)], now: &[Cut(PLANTS, 1)], abilities: &[Ability { fx: &[Mark(1)], ..A }], end: End::Marks(1), holds: Some(Animal), ..C },
    Card { name: "Lake Marineris", cost: 18, tags: &[], need: &[AtLeast(Temperature, 15)], now: &[Lay(Ocean, Free), Lay(Ocean, Free)], points: 2, ..C },
    Card { name: "Small Animals", cost: 6, tags: &[ANIMAL], need: &[AtLeast(Oxygen, 6)], now: &[Cut(PLANTS, 1)], abilities: &[Ability { fx: &[Mark(1)], ..A }], end: End::Marks(2), holds: Some(Animal), ..C },
    Card { name: "Kelp Farming", cost: 17, tags: &[PLANT], need: &[AtLeast(Oceans, 6)], now: &[Prod([2, 0, 0, 3, 0, 0]), Get([0, 0, 0, 2, 0, 0])], points: 1, ..C },
    Card { name: "Mine", cost: 4, tags: &[BUILDING], now: &[Prod([0, 1, 0, 0, 0, 0])], ..C },
    Card { name: "Vesta Shipyard", cost: 15, tags: &[JOVIAN, SPACE], now: &[Prod([0, 0, 1, 0, 0, 0])], points: 1, ..C },
    Card { name: "Beam from a Thorium Asteroid", cost: 32, tags: &[JOVIAN, SPACE, POWER], need: &[Tags(JOVIAN, 1)], now: &[Prod([0, 0, 0, 0, 3, 3])], points: 1, ..C },
    Card { name: "Mangrove", cost: 12, tags: &[PLANT], need: &[AtLeast(Temperature, 17)], now: &[Lay(Greenery, OnOcean)], points: 1, ..C },
    Card { name: "Trees", cost: 13, tags: &[PLANT], need: &[AtLeast(Temperature, 13)], now: &[Prod([0, 0, 0, 3, 0, 0]), Get([0, 0, 0, 1, 0, 0])], points: 1, ..C },
    Card { name: "Great Escarpment Consortium", cost: 6, tags: &[], need: &[Makes(STEEL)], now: &[Cut(STEEL, 1), Prod([0, 1, 0, 0, 0, 0])], ..C },
    Card { name: "Mineral Deposit", cost: 5, tags: &[], event: true, now: &[Get([0, 5, 0, 0, 0, 0])], ..C },
    Card { name: "Mining Expedition", cost: 12, tags: &[], event: true, now: &[Air(1), Get([0, 2, 0, 0, 0, 0]), Hit(PLANTS, 2)], ..C },
    Card { name: "Mining Area", cost: 4, tags: &[BUILDING], now: &[Lay(Special, MetalByOwn)], ..C },
    Card { name: "Building Industries", cost: 6, tags: &[BUILDING], now: &[Prod([0, 2, 0, 0, -1, 0])], ..C },
    Card { name: "Land Claim", cost: 1, tags: &[], event: true, now: &[Claim], ..C },
    Card { name: "Mining Rights", cost: 9, tags: &[BUILDING], now: &[Lay(Special, Metal)], ..C },
    Card { name: "Sponsors", cost: 6, tags: &[EARTH], now: &[Prod([2, 0, 0, 0, 0, 0])], ..C },
    Card { name: "Electro Catapult", cost: 17, tags: &[BUILDING], need: &[AtMost(Oxygen, 8)], now: &[Prod([0, 0, 0, 0, -1, 0])], abilities: &[Ability { pay: [0, 0, 0, 1, 0, 0], fx: &[Get([7, 0, 0, 0, 0, 0])], ..A }, Ability { pay: [0, 1, 0, 0, 0, 0], fx: &[Get([7, 0, 0, 0, 0, 0])], ..A }], points: 1, ..C },
    Card { name: "Earth Catapult", cost: 23, tags: &[EARTH], points: 2, cheaper: Some((None, 2)), ..C },
    Card { name: "Advanced Alloys", cost: 9, tags: &[SCIENCE], metal: [1, 1], ..C },
    Card { name: "Birds", cost: 10, tags: &[ANIMAL], need: &[AtLeast(Oxygen, 13)], now: &[Cut(PLANTS, 2)], abilities: &[Ability { fx: &[Mark(1)], ..A }], end: End::Marks(1), holds: Some(Animal), ..C },
    Card { name: "Mars University", cost: 8, tags: &[SCIENCE, BUILDING], points: 1, when: Some((When::Tags(&[SCIENCE]), &[Swap])), ..C },
    Card { name: "Viral Enhancers", cost: 9, tags: &[SCIENCE, MICROBE], when: Some((When::Tags(&[PLANT, MICROBE, ANIMAL]), &[Enhance])), ..C },
    Card { name: "Towing a Comet", cost: 23, tags: &[SPACE], event: true, now: &[Get([0, 0, 0, 2, 0, 0]), Air(1), Lay(Ocean, Free)], ..C },
    Card { name: "Space Mirrors", cost: 3, tags: &[POWER, SPACE], abilities: &[Ability { pay: [7, 0, 0, 0, 0, 0], fx: &[Prod([0, 0, 0, 0, 1, 0])], ..A }], ..C },
    Card { name: "Solar Wind Power", cost: 11, tags: &[SCIENCE, SPACE, POWER], now: &[Prod([0, 0, 0, 0, 1, 0]), Get([0, 0, 2, 0, 0, 0])], ..C },
    Card { name: "Ice Asteroid", cost: 23, tags: &[SPACE], event: true, now: &[Lay(Ocean, Free), Lay(Ocean, Free)], ..C },
    Card { name: "Quantum Extractor", cost: 13, tags: &[SCIENCE, POWER], need: &[Tags(SCIENCE, 4)], now: &[Prod([0, 0, 0, 0, 4, 0])], cheaper: Some((Some(SPACE), 2)), ..C },
    Card { name: "Giant Ice Asteroid", cost: 36, tags: &[SPACE], event: true, now: &[Heat(2), Lay(Ocean, Free), Lay(Ocean, Free), Hit(PLANTS, 6)], ..C },
    Card { name: "Ganymede Colony", cost: 20, tags: &[JOVIAN, SPACE, CITY], now: &[Lay(City, Off(1))], end: End::Tag(JOVIAN), ..C },
    Card { name: "Callisto Penal Mines", cost: 24, tags: &[JOVIAN, SPACE], now: &[Prod([3, 0, 0, 0, 0, 0])], points: 2, ..C },
    Card { name: "Giant Space Mirror", cost: 17, tags: &[POWER, SPACE], now: &[Prod([0, 0, 0, 0, 3, 0])], ..C },
    Card { name: "Trans-Neptune Probe", cost: 6, tags: &[SCIENCE, SPACE], points: 1, ..C },
    Card { name: "Commercial District", cost: 16, tags: &[BUILDING], now: &[Prod([4, 0, 0, 0, -1, 0]), Lay(Special, Free)], end: End::CitiesBeside, ..C },
    Card { name: "Robotic Workforce", cost: 9, tags: &[SCIENCE], now: &[Copy], ..C },
    Card { name: "Grass", cost: 11, tags: &[PLANT], need: &[AtLeast(Temperature, 7)], now: &[Prod([0, 0, 0, 1, 0, 0]), Get([0, 0, 0, 3, 0, 0])], ..C },
    Card { name: "Heather", cost: 6, tags: &[PLANT], need: &[AtLeast(Temperature, 8)], now: &[Prod([0, 0, 0, 1, 0, 0]), Get([0, 0, 0, 1, 0, 0])], ..C },
    Card { name: "Peroxide Power", cost: 7, tags: &[POWER, BUILDING], now: &[Prod([-1, 0, 0, 0, 2, 0])], ..C },
    Card { name: "Research", cost: 11, tags: &[SCIENCE, SCIENCE], now: &[Draw(2)], points: 1, ..C },
    Card { name: "Gene Repair", cost: 12, tags: &[SCIENCE], need: &[Tags(SCIENCE, 3)], now: &[Prod([2, 0, 0, 0, 0, 0])], points: 2, ..C },
    Card { name: "Io Mining Industries", cost: 41, tags: &[JOVIAN, SPACE], now: &[Prod([2, 0, 2, 0, 0, 0])], end: End::Tag(JOVIAN), ..C },
    Card { name: "Bushes", cost: 10, tags: &[PLANT], need: &[AtLeast(Temperature, 10)], now: &[Prod([0, 0, 0, 2, 0, 0]), Get([0, 0, 0, 2, 0, 0])], ..C },
    Card { name: "Mass Converter", cost: 8, tags: &[SCIENCE, POWER], need: &[Tags(SCIENCE, 5)], now: &[Prod([0, 0, 0, 0, 6, 0])], cheaper: Some((Some(SPACE), 2)), ..C },
    Card { name: "Physics Complex", cost: 12, tags: &[SCIENCE, BUILDING], abilities: &[Ability { pay: [0, 0, 0, 0, 6, 0], fx: &[Mark(1)], ..A }], end: End::Double, holds: Some(Science), ..C },
    Card { name: "Greenhouses", cost: 6, tags: &[PLANT, BUILDING], now: &[GetPer(PLANTS, Count::Cities)], ..C },
    Card { name: "Nuclear Zone", cost: 10, tags: &[EARTH], now: &[Lay(Special, Free), Heat(2)], points: -2, ..C },
    Card { name: "Tropical Resort", cost: 13, tags: &[BUILDING], now: &[Prod([3, 0, 0, 0, 0, -2])], points: 2, ..C },
    Card { name: "Toll Station", cost: 12, tags: &[SPACE], now: &[ProdPer(MC, Count::OthersTag(SPACE))], ..C },
    Card { name: "Fueled Generators", cost: 1, tags: &[POWER, BUILDING], now: &[Prod([-1, 0, 0, 0, 1, 0])], ..C },
    Card { name: "Ironworks", cost: 11, tags: &[BUILDING], abilities: &[Ability { pay: [0, 0, 0, 0, 4, 0], fx: &[Get([0, 1, 0, 0, 0, 0]), Air(1)], ..A }], ..C },
    Card { name: "Power Grid", cost: 18, tags: &[POWER], now: &[ProdPer(ENERGY, Count::Tag(POWER, 1))], ..C },
    Card { name: "Steelworks", cost: 15, tags: &[BUILDING], abilities: &[Ability { pay: [0, 0, 0, 0, 4, 0], fx: &[Get([0, 2, 0, 0, 0, 0]), Air(1)], ..A }], ..C },
    Card { name: "Ore Processor", cost: 13, tags: &[BUILDING], abilities: &[Ability { pay: [0, 0, 0, 0, 4, 0], fx: &[Get([0, 0, 1, 0, 0, 0]), Air(1)], ..A }], ..C },
    Card { name: "Earth Office", cost: 1, tags: &[EARTH], cheaper: Some((Some(EARTH), 3)), ..C },
    Card { name: "Acquired Company", cost: 10, tags: &[EARTH], now: &[Prod([3, 0, 0, 0, 0, 0])], ..C },
    Card { name: "Media Archives", cost: 8, tags: &[EARTH], now: &[GetPer(MC, Count::Events)], ..C },
    Card { name: "Open City", cost: 23, tags: &[CITY, BUILDING], need: &[AtLeast(Oxygen, 12)], now: &[Prod([4, 0, 0, 0, -1, 0]), Get([0, 0, 0, 2, 0, 0]), Lay(City, Free)], points: 1, ..C },
    Card { name: "Media Group", cost: 6, tags: &[EARTH], when: Some((When::Event(None), &[Get([3, 0, 0, 0, 0, 0])])), ..C },
    Card { name: "Business Network", cost: 4, tags: &[EARTH], now: &[Prod([-1, 0, 0, 0, 0, 0])], abilities: &[Ability { fx: &[Inspect], ..A }], ..C },
    Card { name: "Business Contacts", cost: 7, tags: &[EARTH], event: true, now: &[Pick(4, 2)], ..C },
    Card { name: "Bribed Committee", cost: 7, tags: &[EARTH], event: true, now: &[Rating(2)], points: -2, ..C },
    Card { name: "Solar Power", cost: 11, tags: &[POWER, BUILDING], now: &[Prod([0, 0, 0, 0, 1, 0])], points: 1, ..C },
    Card { name: "Breathing Filters", cost: 11, tags: &[SCIENCE], need: &[AtLeast(Oxygen, 7)], points: 2, ..C },
    Card { name: "Artificial Photosynthesis", cost: 12, tags: &[SCIENCE], now: &[Choice(&[&[Prod([0, 0, 0, 1, 0, 0])], &[Prod([0, 0, 0, 0, 2, 0])]])], ..C },
    Card { name: "Artificial Lake", cost: 15, tags: &[BUILDING], need: &[AtLeast(Temperature, 12)], now: &[Lay(Ocean, OnLand)], points: 1, ..C },
    Card { name: "Geothermal Power", cost: 11, tags: &[POWER, BUILDING], now: &[Prod([0, 0, 0, 0, 2, 0])], ..C },
    Card { name: "Farming", cost: 16, tags: &[PLANT], need: &[AtLeast(Temperature, 17)], now: &[Prod([2, 0, 0, 2, 0, 0]), Get([0, 0, 0, 2, 0, 0])], points: 2, ..C },
    Card { name: "Dust Seals", cost: 2, tags: &[], need: &[AtMost(Oceans, 3)], points: 1, ..C },
    Card { name: "Urbanized Area", cost: 10, tags: &[CITY, BUILDING], now: &[Prod([2, 0, 0, 0, -1, 0]), Lay(City, ByCities)], ..C },
    Card { name: "Sabotage", cost: 1, tags: &[], event: true, now: &[Rob(false, &[(TITANIUM, 3), (STEEL, 4), (MC, 7)])], ..C },
    Card { name: "Moss", cost: 4, tags: &[PLANT], need: &[AtLeast(Oceans, 3)], now: &[Get([0, 0, 0, -1, 0, 0]), Prod([0, 0, 0, 1, 0, 0])], ..C },
    Card { name: "Industrial Center", cost: 4, tags: &[BUILDING], now: &[Lay(Special, ByCity)], abilities: &[Ability { pay: [7, 0, 0, 0, 0, 0], fx: &[Prod([0, 1, 0, 0, 0, 0])], ..A }], ..C },
    Card { name: "Hired Raiders", cost: 1, tags: &[], event: true, now: &[Rob(true, &[(STEEL, 2), (MC, 3)])], ..C },
    Card { name: "Hackers", cost: 3, tags: &[], now: &[Prod([2, 0, 0, 0, -1, 0]), Cut(MC, 2)], points: -1, ..C },
    Card { name: "GHG Factories", cost: 11, tags: &[BUILDING], now: &[Prod([0, 0, 0, 0, -1, 4])], ..C },
    Card { name: "Subterranean Reservoir", cost: 11, tags: &[], event: true, now: &[Lay(Ocean, Free)], ..C },
    Card { name: "Ecological Zone", cost: 12, tags: &[ANIMAL, PLANT], need: &[OwnGreenery], now: &[Lay(Special, ByGreenery)], end: End::Marks(2), holds: Some(Animal), when: Some((When::Tags(&[PLANT, ANIMAL]), &[Mark(1)])), ..C },
    Card { name: "Zeppelins", cost: 13, tags: &[], need: &[AtLeast(Oxygen, 5)], now: &[ProdPer(MC, Count::CitiesOnMars)], points: 1, ..C },
    Card { name: "Worms", cost: 8, tags: &[MICROBE], need: &[AtLeast(Oxygen, 4)], now: &[ProdPer(PLANTS, Count::Tag(MICROBE, 2))], ..C },
    Card { name: "Decomposers", cost: 5, tags: &[MICROBE], need: &[AtLeast(Oxygen, 3)], end: End::Marks(3), holds: Some(Microbe), when: Some((When::Tags(&[PLANT, MICROBE, ANIMAL]), &[Mark(1)])), ..C },
    Card { name: "Fusion Power", cost: 14, tags: &[SCIENCE, POWER, BUILDING], need: &[Tags(POWER, 2)], now: &[Prod([0, 0, 0, 0, 3, 0])], ..C },
    Card { name: "Symbiotic Fungus", cost: 4, tags: &[MICROBE], need: &[AtLeast(Temperature, 8)], abilities: &[Ability { fx: &[Gift(0, 1, 0)], ..A }], ..C },
    Card { name: "Extreme-Cold Fungus", cost: 13, tags: &[MICROBE], need: &[AtMost(Temperature, 10)], abilities: &[Ability { fx: &[Gift(1, 2, 0)], ..A }], ..C },
    Card { name: "Advanced Ecosystems", cost: 11, tags: &[PLANT, MICROBE, ANIMAL], need: &[Tags(PLANT, 1), Tags(MICROBE, 1), Tags(ANIMAL, 1)], points: 3, ..C },
    Card { name: "Great Dam", cost: 12, tags: &[POWER, BUILDING], need: &[AtLeast(Oceans, 4)], now: &[Prod([0, 0, 0, 0, 2, 0])], points: 1, ..C },
    Card { name: "Cartel", cost: 8, tags: &[EARTH], now: &[ProdPer(MC, Count::Tag(EARTH, 1))], ..C },
    Card { name: "Strip Mine", cost: 25, tags: &[BUILDING], now: &[Prod([0, 2, 1, 0, -2, 0]), Air(2)], ..C },
    Card { name: "Wave Power", cost: 8, tags: &[POWER], need: &[AtLeast(Oceans, 3)], now: &[Prod([0, 0, 0, 0, 1, 0])], points: 1, ..C },
    Card { name: "Lava Flows", cost: 18, tags: &[], event: true, now: &[Heat(2), Lay(Special, Volcano)], ..C },
    Card { name: "Power Plant", cost: 4, tags: &[POWER, BUILDING], now: &[Prod([0, 0, 0, 0, 1, 0])], ..C },
    Card { name: "Mohole Area", cost: 20, tags: &[BUILDING], now: &[Prod([0, 0, 0, 0, 0, 4]), Lay(Special, OnOcean)], ..C },
    Card { name: "Large Convoy", cost: 36, tags: &[EARTH, SPACE], event: true, now: &[Draw(2), Lay(Ocean, Free), Gift(5, 0, 4)], points: 2, ..C },
    Card { name: "Titanium Mine", cost: 7, tags: &[BUILDING], now: &[Prod([0, 0, 1, 0, 0, 0])], ..C },
    Card { name: "Tectonic Stress Power", cost: 18, tags: &[POWER, BUILDING], need: &[Tags(SCIENCE, 2)], now: &[Prod([0, 0, 0, 0, 3, 0])], points: 1, ..C },
    Card { name: "Nitrophilic Moss", cost: 8, tags: &[PLANT], need: &[AtLeast(Oceans, 3)], now: &[Get([0, 0, 0, -2, 0, 0]), Prod([0, 0, 0, 2, 0, 0])], ..C },
    Card { name: "Herbivores", cost: 12, tags: &[ANIMAL], need: &[AtLeast(Oxygen, 8)], now: &[Mark(1), Cut(PLANTS, 1)], end: End::Marks(2), holds: Some(Animal), when: Some((When::OwnGreenery, &[Mark(1)])), ..C },
    Card { name: "Insects", cost: 9, tags: &[MICROBE], need: &[AtLeast(Oxygen, 6)], now: &[ProdPer(PLANTS, Count::Tag(PLANT, 1))], ..C },
    Card { name: "CEO's Favorite Project", cost: 1, tags: &[], event: true, now: &[Favorite], ..C },
    Card { name: "Anti-Gravity Technology", cost: 14, tags: &[SCIENCE], need: &[Tags(SCIENCE, 7)], points: 3, cheaper: Some((None, 2)), ..C },
    Card { name: "Investment Loan", cost: 3, tags: &[EARTH], event: true, now: &[Prod([-1, 0, 0, 0, 0, 0]), Get([10, 0, 0, 0, 0, 0])], ..C },
    Card { name: "Insulation", cost: 2, tags: &[], now: &[Insulate], ..C },
    Card { name: "Adaptation Technology", cost: 12, tags: &[SCIENCE], points: 1, flex: 2, ..C },
    Card { name: "Caretaker Contract", cost: 3, tags: &[], need: &[AtLeast(Temperature, 15)], abilities: &[Ability { pay: [0, 0, 0, 0, 0, 8], fx: &[Rating(1)], ..A }], ..C },
    Card { name: "Designed Microorganisms", cost: 16, tags: &[SCIENCE, MICROBE], need: &[AtMost(Temperature, 8)], now: &[Prod([0, 0, 0, 2, 0, 0])], ..C },
    Card { name: "Standard Technology", cost: 6, tags: &[SCIENCE], when: Some((When::Project, &[Get([3, 0, 0, 0, 0, 0])])), ..C },
    Card { name: "Nitrite Reducing Bacteria", cost: 11, tags: &[MICROBE], now: &[Mark(3)], abilities: &[Ability { fx: &[Mark(1)], ..A }, Ability { marks: 3, fx: &[Rating(1)], ..A }], holds: Some(Microbe), ..C },
    Card { name: "Industrial Microbes", cost: 12, tags: &[MICROBE, BUILDING], now: &[Prod([0, 1, 0, 0, 1, 0])], ..C },
    Card { name: "Lichen", cost: 7, tags: &[PLANT], need: &[AtLeast(Temperature, 3)], now: &[Prod([0, 0, 0, 1, 0, 0])], ..C },
    Card { name: "Power Supply Consortium", cost: 5, tags: &[POWER], need: &[Tags(POWER, 2)], now: &[Cut(ENERGY, 1), Prod([0, 0, 0, 0, 1, 0])], ..C },
    Card { name: "Convoy from Europa", cost: 15, tags: &[SPACE], event: true, now: &[Draw(1), Lay(Ocean, Free)], ..C },
    Card { name: "Imported GHG", cost: 7, tags: &[EARTH, SPACE], event: true, now: &[Prod([0, 0, 0, 0, 0, 1]), Get([0, 0, 0, 0, 0, 3])], ..C },
    Card { name: "Imported Nitrogen", cost: 23, tags: &[EARTH, SPACE], event: true, now: &[Rating(1), Get([0, 0, 0, 4, 0, 0]), Gift(0, 3, 0), Gift(0, 0, 2)], ..C },
    Card { name: "Micro-Mills", cost: 3, tags: &[], now: &[Prod([0, 0, 0, 0, 0, 1])], ..C },
    Card { name: "Magnetic Field Generators", cost: 20, tags: &[BUILDING], now: &[Prod([0, 0, 0, 2, -4, 0]), Rating(3)], ..C },
    Card { name: "Shuttles", cost: 10, tags: &[SPACE], need: &[AtLeast(Oxygen, 5)], now: &[Prod([2, 0, 0, 0, -1, 0])], points: 1, cheaper: Some((Some(SPACE), 2)), ..C },
    Card { name: "Import of Advanced GHG", cost: 9, tags: &[EARTH, SPACE], event: true, now: &[Prod([0, 0, 0, 0, 0, 2])], ..C },
    Card { name: "Windmills", cost: 6, tags: &[POWER, BUILDING], need: &[AtLeast(Oxygen, 7)], now: &[Prod([0, 0, 0, 0, 1, 0])], points: 1, ..C },
    Card { name: "Tundra Farming", cost: 16, tags: &[PLANT], need: &[AtLeast(Temperature, 12)], now: &[Prod([2, 0, 0, 1, 0, 0]), Get([0, 0, 0, 1, 0, 0])], points: 2, ..C },
    Card { name: "Aerobraked Ammonia Asteroid", cost: 26, tags: &[SPACE], event: true, now: &[Prod([0, 0, 0, 1, 0, 3]), Gift(0, 2, 0)], ..C },
    Card { name: "Magnetic Field Dome", cost: 5, tags: &[BUILDING], now: &[Prod([0, 0, 0, 1, -2, 0]), Rating(1)], ..C },
    Card { name: "Pets", cost: 10, tags: &[EARTH, ANIMAL], now: &[Mark(1)], end: End::Marks(2), holds: Some(Animal), when: Some((When::AnyCity, &[Mark(1)])), safe: true, ..C },
    Card { name: "Protected Habitats", cost: 5, tags: &[], habitats: true, ..C },
    Card { name: "Protected Valley", cost: 23, tags: &[PLANT, BUILDING], now: &[Prod([2, 0, 0, 0, 0, 0]), Lay(Greenery, OnOcean)], ..C },
    Card { name: "Satellites", cost: 10, tags: &[SPACE], now: &[ProdPer(MC, Count::Tag(SPACE, 1))], ..C },
    Card { name: "Noctis Farming", cost: 10, tags: &[PLANT, BUILDING], need: &[AtLeast(Temperature, 5)], now: &[Prod([1, 0, 0, 0, 0, 0]), Get([0, 0, 0, 2, 0, 0])], points: 1, ..C },
    Card { name: "Water Splitting Plant", cost: 12, tags: &[BUILDING], need: &[AtLeast(Oceans, 2)], abilities: &[Ability { pay: [0, 0, 0, 0, 3, 0], fx: &[Air(1)], ..A }], ..C },
    Card { name: "Heat Trappers", cost: 6, tags: &[POWER, BUILDING], now: &[Cut(HEAT, 2), Prod([0, 0, 0, 0, 1, 0])], points: -1, ..C },
    Card { name: "Soil Factory", cost: 9, tags: &[BUILDING], now: &[Prod([0, 0, 0, 1, -1, 0])], points: 1, ..C },
    Card { name: "Fuel Factory", cost: 6, tags: &[BUILDING], now: &[Prod([1, 0, 1, 0, -1, 0])], ..C },
    Card { name: "Ice Cap Melting", cost: 5, tags: &[], event: true, need: &[AtLeast(Temperature, 16)], now: &[Lay(Ocean, Free)], ..C },
    Card { name: "Corporate Stronghold", cost: 11, tags: &[CITY, BUILDING], now: &[Prod([3, 0, 0, 0, -1, 0]), Lay(City, Free)], points: -2, ..C },
    Card { name: "Biomass Combustors", cost: 4, tags: &[POWER, BUILDING], need: &[AtLeast(Oxygen, 6)], now: &[Cut(PLANTS, 1), Prod([0, 0, 0, 0, 2, 0])], points: -1, ..C },
    Card { name: "Livestock", cost: 13, tags: &[ANIMAL], need: &[AtLeast(Oxygen, 9)], now: &[Prod([2, 0, 0, -1, 0, 0])], abilities: &[Ability { fx: &[Mark(1)], ..A }], end: End::Marks(1), holds: Some(Animal), ..C },
    Card { name: "Olympus Conference", cost: 10, tags: &[SCIENCE, EARTH, BUILDING], points: 1, holds: Some(Science), when: Some((When::Tags(&[SCIENCE]), &[Confer])), ..C },
    Card { name: "Rad-Suits", cost: 6, tags: &[], need: &[CitiesInPlay(2)], now: &[Prod([1, 0, 0, 0, 0, 0])], points: 1, ..C },
    Card { name: "Aquifer Pumping", cost: 18, tags: &[BUILDING], abilities: &[Ability { metal: Some(STEEL), pay: [8, 0, 0, 0, 0, 0], fx: &[Lay(Ocean, Free)], ..A }], ..C },
    Card { name: "Flooding", cost: 7, tags: &[], event: true, now: &[Lay(Ocean, Free), Flood], points: -1, ..C },
    Card { name: "Energy Saving", cost: 15, tags: &[POWER], now: &[ProdPer(ENERGY, Count::Cities)], ..C },
    Card { name: "Local Heat Trapping", cost: 1, tags: &[], event: true, now: &[Get([0, 0, 0, 0, 0, -5]), Gift(4, 0, 2)], ..C },
    Card { name: "Permafrost Extraction", cost: 8, tags: &[], event: true, need: &[AtLeast(Temperature, 11)], now: &[Lay(Ocean, Free)], ..C },
    Card { name: "Invention Contest", cost: 2, tags: &[SCIENCE], event: true, now: &[Pick(3, 1)], ..C },
    Card { name: "Plantation", cost: 15, tags: &[PLANT], need: &[Tags(SCIENCE, 2)], now: &[Lay(Greenery, Free)], ..C },
    Card { name: "Power Infrastructure", cost: 4, tags: &[POWER, BUILDING], abilities: &[Ability { pay: [0, 0, 0, 0, 1, 0], fx: &[SellPower], ..A }], ..C },
    Card { name: "Indentured Workers", cost: 0, tags: &[], event: true, now: &[NextOff(8)], points: -1, ..C },
    Card { name: "Lagrange Observatory", cost: 9, tags: &[SCIENCE, SPACE], now: &[Draw(1)], points: 1, ..C },
    Card { name: "Terraforming Ganymede", cost: 33, tags: &[JOVIAN, SPACE], now: &[RatingPer(JOVIAN)], points: 2, ..C },
    Card { name: "Immigration Shuttles", cost: 31, tags: &[EARTH, SPACE], now: &[Prod([5, 0, 0, 0, 0, 0])], end: End::Cities(3), ..C },
    Card { name: "Restricted Area", cost: 11, tags: &[SCIENCE], now: &[Lay(Special, Free)], abilities: &[Ability { pay: [2, 0, 0, 0, 0, 0], fx: &[Draw(1)], ..A }], ..C },
    Card { name: "Immigrant City", cost: 13, tags: &[CITY, BUILDING], now: &[Prod([-2, 0, 0, 0, -1, 0]), Lay(City, Free)], when: Some((When::AnyCity, &[Prod([1, 0, 0, 0, 0, 0])])), ..C },
    Card { name: "Energy Tapping", cost: 3, tags: &[POWER], now: &[Cut(ENERGY, 1), Prod([0, 0, 0, 0, 1, 0])], points: -1, ..C },
    Card { name: "Underground Detonations", cost: 6, tags: &[BUILDING], abilities: &[Ability { pay: [10, 0, 0, 0, 0, 0], fx: &[Prod([0, 0, 0, 0, 0, 2])], ..A }], ..C },
    Card { name: "Soletta", cost: 35, tags: &[SPACE], now: &[Prod([0, 0, 0, 0, 0, 7])], ..C },
    Card { name: "Technology Demonstration", cost: 5, tags: &[SCIENCE, SPACE], event: true, now: &[Draw(2)], ..C },
    Card { name: "Rad-Chem Factory", cost: 8, tags: &[BUILDING], now: &[Prod([0, 0, 0, 0, -1, 0]), Rating(2)], ..C },
    Card { name: "Special Design", cost: 4, tags: &[SCIENCE], event: true, now: &[NextFlex(2)], ..C },
    Card { name: "Medical Lab", cost: 13, tags: &[SCIENCE, BUILDING], now: &[ProdPer(MC, Count::Tag(BUILDING, 2))], points: 1, ..C },
    Card { name: "AI Central", cost: 21, tags: &[SCIENCE, BUILDING], need: &[Tags(SCIENCE, 3)], now: &[Prod([0, 0, 0, 0, -1, 0])], abilities: &[Ability { fx: &[Draw(2)], ..A }], points: 1, ..C },    // the corporations: `cost` is unused
    Card { name: "CrediCor", now: &[Get([57, 0, 0, 0, 0, 0])], when: Some((When::Big, &[Get([4, 0, 0, 0, 0, 0])])), ..C },
    Card { name: "EcoLine", tags: &[PLANT], now: &[Get([36, 0, 0, 3, 0, 0]), Prod([0, 0, 0, 2, 0, 0])], ..C },
    Card { name: "Helion", tags: &[SPACE], now: &[Get([42, 0, 0, 0, 0, 0]), Prod([0, 0, 0, 0, 0, 3])], hot: true, ..C },
    Card { name: "Mining Guild", tags: &[BUILDING, BUILDING], now: &[Get([30, 5, 0, 0, 0, 0]), Prod([0, 1, 0, 0, 0, 0])], when: Some((When::Metal, &[Prod([0, 1, 0, 0, 0, 0])])), ..C },
    Card { name: "Interplanetary Cinematics", tags: &[BUILDING], now: &[Get([30, 20, 0, 0, 0, 0])], when: Some((When::Event(None), &[Get([2, 0, 0, 0, 0, 0])])), ..C },
    Card { name: "Inventrix", tags: &[SCIENCE], now: &[Get([45, 0, 0, 0, 0, 0])], first: Some(Draw(3)), flex: 2, ..C },
    Card { name: "PhoboLog", tags: &[SPACE], now: &[Get([23, 0, 10, 0, 0, 0])], metal: [0, 1], ..C },
    Card { name: "Tharsis Republic", tags: &[BUILDING], now: &[Get([40, 0, 0, 0, 0, 0])], first: Some(Lay(City, Free)), when: Some((When::CityOnMars, &[Prod([1, 0, 0, 0, 0, 0])])), also: Some((When::OwnCity, &[Get([3, 0, 0, 0, 0, 0])])), ..C },
    Card { name: "ThorGate", tags: &[POWER], now: &[Get([48, 0, 0, 0, 0, 0]), Prod([0, 0, 0, 0, 1, 0])], cheaper: Some((Some(POWER), 3)), ..C },
    Card { name: "United Nations Mars Initiative", tags: &[EARTH], now: &[Get([40, 0, 0, 0, 0, 0])], abilities: &[Ability { pay: [3, 0, 0, 0, 0, 0], fx: &[Rating(1)], ..A }], ..C },
    Card { name: "Teractor", tags: &[EARTH], now: &[Get([60, 0, 0, 0, 0, 0])], cheaper: Some((Some(EARTH), 3)), ..C },
    Card { name: "Saturn Systems", tags: &[JOVIAN], now: &[Get([42, 0, 0, 0, 0, 0]), Prod([0, 0, 1, 0, 0, 0])], when: Some((When::AnyTag(JOVIAN), &[Prod([1, 0, 0, 0, 0, 0])])), ..C },
];
pub const ECOLINE: usize = PROJECTS + 1;
pub const THORGATE: usize = PROJECTS + 8;
/// Its action needs a terraform rating that went up in this generation.
pub const INITIATIVE: usize = PROJECTS + 9;

impl Card {
    pub fn has(&self, tag: usize) -> bool {
        self.tags.contains(&tag)
    }
    /// How many of its tags are among these.
    pub fn tags_in(&self, tags: &[usize]) -> usize {
        self.tags.iter().filter(|t| tags.contains(t)).count()
    }
    /// What it changes in its owner's production, apart from what depends on the table.
    pub fn production(&self) -> Goods {
        let mut out = O;
        for x in self.now {
            if let Prod(g) = x {
                (0..6).for_each(|i| out[i] += g[i]);
            }
        }
        out
    }
}

/// What a player sees: Mars starts at −30 °C.
pub fn degrees(step: u8) -> i32 {
    2 * i32::from(step) - 30
}

fn listed(mut x: Vec<String>, and: &str) -> String {
    let Some(last) = x.pop() else { return String::new() };
    if x.is_empty() { last } else { format!("{} {and} {last}", x.join(", ")) }
}
fn count(n: i8, i: usize) -> String {
    format!("{n} {}", if n == 1 { ONE[i] } else { GOODS[i] })
}
pub fn amount(n: u8, i: usize) -> String {
    count(n as i8, i)
}
fn goods(x: &Goods, sign: i8) -> String {
    listed((0..6).filter(|&i| x[i] * sign > 0).map(|i| count(x[i] * sign, i)).collect(), "and")
}
fn production(x: &Goods, sign: i8) -> String {
    listed((0..6).filter(|&i| x[i] * sign > 0).map(|i| format!("{} {}", x[i] * sign, ONE[i])).collect(), "and")
}
fn a_tile(t: Tile) -> &'static str {
    match t {
        Ocean => "an ocean",
        Greenery => "a greenery",
        City => "a city",
        Special => "this card's tile",
    }
}
fn a_tag(t: usize) -> String {
    format!("{} {} tag", if TAGS[t].starts_with(['A', 'E']) { "an" } else { "a" }, TAGS[t])
}
pub fn resource(h: Holds, n: u8) -> String {
    let one = match h {
        Microbe => "microbe",
        Animal => "animal",
        Science => "science resource",
        Fighter => "fighter",
    };
    if n == 1 { format!("{} {one}", if h == Animal { "an" } else { "a" }) } else { format!("{n} {one}s") }
}
fn steps(n: u8, what: &str, one: &str) -> String {
    format!("raise the {what} {}", if n == 1 { one.into() } else { format!("{n} steps") })
}
fn each(c: Count) -> String {
    match c {
        Count::Tag(t, 1) => format!("each {} tag you have", TAGS[t]),
        Count::Tag(t, n) => format!("every {n} {} tags you have", TAGS[t]),
        Count::OthersTag(t) => format!("each {} tag the other players have", TAGS[t]),
        Count::Cities => "each city in play".into(),
        Count::CitiesOnMars => "each city on Mars".into(),
        Count::Events => "each event anyone has played".into(),
    }
}

/// One thing a card does, as part of a sentence.
fn doing(x: &Fx, c: &Card) -> String {
    let both = |x: &Goods, more: &str, less: &str, words: fn(&Goods, i8) -> String, after: &str| {
        let part = |sign: i8, verb: &str| { let g = words(x, sign); (!g.is_empty()).then(|| format!("{verb} {g}{after}")) };
        listed([part(-1, less), part(1, more)].into_iter().flatten().collect(), "and")
    };
    match *x {
        Prod(g) => both(&g, "gain", "lose", production, " production"),
        Get(g) => both(&g, "get", "pay", goods, ""),
        ProdPer(i, n) => format!("gain {} production for {}", count(1, i), each(n)),
        GetPer(i, n) => format!("get {} for {}", count(1, i), each(n)),
        RatingPer(t) => format!("raise your terraform rating 1 step for each {} tag you have", TAGS[t]),
        Cut(i, n) => format!("choose a player who loses {n} {} production", ONE[i]),
        Hit(i, n) => format!("another player loses up to {}", count(n as i8, i)),
        Rob(steal, list) => format!("{} up to {}", if steal { "take from another player" } else { "another player loses" }, listed(list.iter().map(|&(i, n)| count(n as i8, i)).collect(), "or")),
        Virus => "another player loses up to 2 animals from a card, or up to 5 plants".into(),
        Heat(n) => steps(n, "temperature", "a step"),
        Air(n) => steps(n, "oxygen", "a step"),
        Rating(n) => format!("raise your terraform rating {n} step{}", if n == 1 { "" } else { "s" }),
        Lay(t, spot) => format!("place {}{}", a_tile(t), match spot {
            Free => "",
            OnOcean => " on a spot reserved for oceans",
            OnLand => " on a spot not reserved for oceans",
            Alone => " with no tile beside it",
            ByCities => " beside two or more cities",
            ByCity => " beside a city",
            ByGreenery => " beside a greenery",
            Volcano => " on one of the four volcanoes",
            Metal => " where the map gives steel or titanium, and gain 1 production of that",
            MetalByOwn => " beside a tile of yours, where the map gives steel or titanium, and gain 1 production of that",
            Noctis => " on the spot of Noctis City",
            Off(_) => " away from the map",
        }),
        Draw(1) => "draw a card".into(),
        Draw(n) => format!("draw {n} cards"),
        Mark(n) => format!("add {} here", resource(c.holds.unwrap(), n)),
        Gift(p, m, a) => {
            let other = if c.holds.is_some() || m > 0 || p > 0 { "another card" } else { "a card" };
            let mut parts = Vec::new();
            if p > 0 { parts.push(format!("get {}", count(p as i8, PLANTS))); }
            if m > 0 { parts.push(format!("add {} to {other}", resource(Microbe, m))); }
            if a > 0 { parts.push(format!("add {} to {other}", resource(Animal, a))); }
            listed(parts, "or")
        }
        Favorite => "add a resource to a card that already has one".into(),
        Prey => format!("move {} from any card to this one", resource(c.holds.unwrap(), 1)),
        Choice(list) => listed(list.iter().map(|x| does(x, c)).collect(), "or"),
        Inspect => "look at the top card, then buy it or discard it".into(),
        Pick(n, m) => format!("look at {n} cards and keep {m}"),
        Search => "turn over the top card and discard it; if it has a Microbe tag, add a science resource here".into(),
        Claim => "mark a free spot that isn't reserved: only you can place a tile there".into(),
        Copy => "gain what one of your Building cards changed in production once more".into(),
        Insulate => "turn any amount of your heat production into M€ production".into(),
        SellPower => "sell any amount of energy for 1 M€ each".into(),
        NextOff(n) => format!("the next card you play this generation costs {n} M€ less"),
        NextFlex(n) => format!("the next card you play this generation can miss its limits by {n} steps"),
        NitrogenRich => "gain 1 plant production, or 4 if you have 3 Plant tags".into(),
        Flood => "an owner of a tile beside it may lose 4 M€".into(),
        Swap => "you may discard a card to draw one".into(),
        Enhance => "get a plant or add a resource to that card".into(),
        Confer => "add a science resource here, or spend one to draw a card".into(),
    }
}
pub fn does(list: &[Fx], c: &Card) -> String {
    listed(list.iter().map(|x| doing(x, c)).collect(), "and")
}
fn sentence(s: &str) -> String {
    s[..1].to_uppercase() + &s[1..] + "."
}

pub fn need_text(k: usize) -> String {
    let show = |w: Gauge, n: u8| match w {
        Temperature => format!("{} °C", degrees(n)).replace('-', "−"),
        Oxygen => format!("{n}% oxygen"),
        Oceans => format!("{n} oceans"),
    };
    let one = |x: &Need| match *x {
        AtLeast(w, n) => format!("{} or more", show(w, n)),
        AtMost(w, n) => format!("{} or less", show(w, n)),
        Tags(t, 1) => a_tag(t),
        Tags(t, n) => format!("{n} {} tags", TAGS[t]),
        Makes(i) => format!("{} production", GOODS[i]),
        OwnGreenery => "a greenery of yours".into(),
        CitiesInPlay(n) => format!("{n} cities in play"),
    };
    listed(CARDS[k].need.iter().map(one).collect(), "and")
}

/// What an ability does, for its button.
pub fn ability_text(k: usize, i: usize) -> String {
    let (c, a) = (&CARDS[k], &CARDS[k].abilities[i]);
    let mut pay = Vec::new();
    if a.fx == [SellPower] {
        return doing(&SellPower, c);
    }
    if a.pay != O {
        pay.push(format!("pay {}{}", goods(&a.pay, 1), a.metal.map_or(String::new(), |m| format!(" ({} can be used)", GOODS[m]))));
    }
    if a.energy > 0 {
        pay.push(format!("lose {} production", count(a.energy as i8, ENERGY)));
    }
    if a.marks > 0 {
        pay.push(format!("remove {} from here", resource(c.holds.unwrap(), a.marks)));
    }
    let pay = listed(pay, "and");
    format!("{pay}{}{}", if pay.is_empty() { "" } else { ", then " }, does(a.fx, c))
}

/// What the card does, in words.
pub fn text(k: usize) -> String {
    let (c, mut out) = (&CARDS[k], Vec::new());
    for (i, x) in c.now.iter().enumerate() {
        let t = match c.now.get(i + 1) {
            Some(y) if x == y => "place 2 oceans".into(),
            _ if i > 0 && *x == c.now[i - 1] => continue,
            _ => doing(x, c),
        };
        out.push(sentence(&if k >= PROJECTS { t.replacen("get", "start with", 1) } else { t }));
    }
    if let Some(x) = &c.first {
        out.push(format!("Your first action in the game: {}.", doing(x, c)));
    }
    if !c.abilities.is_empty() {
        let list: Vec<String> = (0..c.abilities.len()).map(|i| ability_text(k, i)).collect();
        let raised = if k == INITIATIVE { ", if your rating went up in this generation" } else { "" };
        out.push(format!("Action: {}{raised}.", list.join("; or ")));
    }
    for (w, fx) in c.when.iter().chain(&c.also) {
        let any = |t: &[usize]| format!("{}{}", listed(t.iter().map(|&t| a_tag(t)).collect(), "or"), if t.iter().any(|&t| c.has(t)) { ", this included" } else { "" });
        let when = match *w {
            When::Tags(t) => format!("you play {}", any(t)),
            When::AnyTag(t) => format!("anyone plays {}", any(&[t])),
            When::Event(None) => "you play an event".into(),
            When::Event(Some(t)) => format!("you play an event with {}", a_tag(t)),
            When::AnyOcean => "anyone places an ocean".into(),
            When::AnyCity => format!("anyone places a city{}", if c.has(CITY) { ", this one included" } else { "" }),
            When::CityOnMars => "anyone places a city on Mars".into(),
            When::OwnCity => "you place a city".into(),
            When::OwnGreenery => "you place a greenery".into(),
            When::Project => "you pay for a standard project".into(),
            When::Metal => "a tile of yours gets steel or titanium from the map".into(),
            When::Big => "you play a card or a standard project with a price of 20 M€ or more".into(),
        };
        out.push(format!("When {when}, {}.", does(fx, c)));
    }
    match c.cheaper {
        None => {}
        Some((None, n)) => out.push(format!("Your cards cost {n} M€ less.")),
        Some((Some(t), n)) => out.push(format!("Your cards with {} cost {n} M€ less{}.", a_tag(t), if k == THORGATE { ", and so does the standard project Power plant" } else { "" })),
    }
    match c.metal {
        [0, 0] => {}
        [_, 0] => out.push("Your steel is worth 1 M€ more.".into()),
        [0, _] => out.push("Your titanium is worth 1 M€ more.".into()),
        _ => out.push("Your steel and titanium are worth 1 M€ more.".into()),
    }
    if c.flex > 0 {
        out.push(format!("You can miss what your cards ask of temperature, oxygen and oceans by {} steps.", c.flex));
    }
    if c.safe {
        out.push("Nobody can take animals from here.".into());
    }
    if c.habitats {
        out.push("The others can't take your plants, animals or microbes.".into());
    }
    if c.hot {
        out.push("You can pay with heat as if it were M€.".into());
    }
    if k == ECOLINE {
        out.push("A greenery costs you 7 plants instead of 8.".into());
    }
    if c.points != 0 {
        out.push(format!("{} VP.", c.points).replace('-', "−"));
    }
    match c.end {
        End::None => {}
        End::Tag(t) => out.push(format!("1 VP for each {} tag you have.", TAGS[t])),
        End::Marks(1) => out.push("1 VP for each resource here.".into()),
        End::Marks(n) => out.push(format!("1 VP for every {n} resources here.")),
        End::Double => out.push("2 VP for each resource here.".into()),
        End::Found(n) => out.push(format!("{n} VP if there is any resource here.")),
        End::OceansBeside => out.push("1 VP for each ocean beside this city.".into()),
        End::CitiesBeside => out.push("1 VP for each city beside the tile.".into()),
        End::Cities(n) => out.push(format!("1 VP for every {n} cities in play.")),
    }
    out.join(" ")
}
