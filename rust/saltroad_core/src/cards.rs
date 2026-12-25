//! The cards. Every game uses the first eight kinds (`BASIC`) and `MARKET` kinds of company
//! drawn at random. What a company card does is in `state.rs` (`State::play`); the words
//! here are what the site shows.

pub const BASIC: usize = 8;
pub const COMPANY: usize = 18;
pub const KINDS: usize = BASIC + COMPANY;
/// Kinds of company for sale in a game.
pub const MARKET: usize = 8;

pub const PINCH: usize = 0;
pub const SAND: usize = 1;
pub const MULE: usize = 2;
pub const SACK: usize = 3;
pub const SLAB: usize = 4;
pub const TRINKET: usize = 5;
pub const IDOL: usize = 6;
pub const COLOSSUS: usize = 7;
pub const DAWN_SINGER: usize = 8;
pub const PATHFINDER: usize = 9;
pub const CAMEL_TRAIN: usize = 10;
pub const WATER_SELLER: usize = 11;
pub const RELIC_BEARER: usize = 12;
pub const SAND_SWEEPER: usize = 13;
pub const PILGRIM: usize = 14;
pub const RAIDER: usize = 15;
pub const DUSK_PROPHET: usize = 16;
pub const QUARTERMASTER: usize = 17;
pub const RECRUITER: usize = 18;
pub const SALT_DIGGER: usize = 19;
pub const GLASSBLOWER: usize = 20;
pub const BACKTRACKER: usize = 21;
pub const CARAVAN_MASTER: usize = 22;
pub const SMUGGLER: usize = 23;
pub const CHRONICLER: usize = 24;
pub const WATCHDOG: usize = 25;

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum Type {
    Goods,
    Burden,
    Relic,
    Company,
}

pub struct Card {
    pub name: &'static str,
    pub typ: Type,
    pub cost: u8,
    /// Copies in the market at the start (0: never for sale).
    pub pile: u8,
    /// Salt it is worth in the market.
    pub salt: u8,
    pub prestige: u8,
    pub text: &'static str,
}

const fn goods(name: &'static str, cost: u8, pile: u8, salt: u8, text: &'static str) -> Card {
    Card { name, typ: Type::Goods, cost, pile, salt, prestige: 0, text }
}
const fn relic(name: &'static str, cost: u8, prestige: u8, text: &'static str) -> Card {
    Card { name, typ: Type::Relic, cost, pile: 8, salt: 0, prestige, text }
}
const fn company(name: &'static str, cost: u8, text: &'static str) -> Card {
    Card { name, typ: Type::Company, cost, pile: 8, salt: 0, prestige: 0, text }
}

/// Copies of Sand that cards can hand out.
pub const SAND_PILE: u8 = 14;

pub static CARDS: [Card; KINDS] = [
    goods("Pinch of Salt", 0, 0, 1, "Worth 1 salt at the market."),
    Card { name: "Sand", typ: Type::Burden, cost: 0, pile: 0, salt: 0, prestige: 0, text: "Does nothing but weigh you down." },
    Card { name: "Old Mule", typ: Type::Company, cost: 0, pile: 0, salt: 0, prestige: 0, text: "Draw 1 card. +1 salt." },
    goods("Sack of Salt", 3, 20, 2, "Worth 2 salt at the market."),
    goods("Salt Slab", 7, 12, 4, "Worth 4 salt at the market."),
    relic("Trinket", 3, 2, "2 prestige at the end."),
    relic("Idol", 6, 4, "4 prestige at the end."),
    relic("Colossus", 9, 8, "8 prestige at the end. The game ends when the last one is taken."),
    company("Dawn Singer", 3, "+1 daylight. If this is the first card you play today, draw 2 cards and get 1 more daylight."),
    company("Pathfinder", 4, "+1 daylight. Look at the next 3 cards of your deck. Take one into your hand and discard the others."),
    company("Camel Train", 5, "Draw 3 cards. Then put a card from your hand on top of your deck."),
    company("Water Seller", 4, "+1 daylight. +1 salt, and 1 more for every card you have played today, this one included."),
    company("Relic Bearer", 4, "+2 salt, and 2 more for every relic in your hand."),
    company("Sand Sweeper", 4, "Remove up to 2 cards in your hand from the game."),
    company("Pilgrim", 5, "+1 salt. You may trade a card in your hand for the next larger one: Sand for a Trinket, a Trinket for an Idol, an Idol for a Colossus."),
    company("Raider", 5, "+1 salt. The other player's saddlebag is emptied onto their discard pile. If it was empty, they get a Sand."),
    company("Dusk Prophet", 4, "Draw 2 cards. The other player has 1 daylight less tomorrow."),
    company("Quartermaster", 4, "+1 daylight. +1 salt. Draw 1 card. You may pack one more card today."),
    company("Recruiter", 4, "+1 daylight. +2 salt. Company costs 2 less today, but at least 1. A second Recruiter doesn't lower it further."),
    company("Salt Digger", 4, "Take a Sack of Salt from the market into your hand."),
    company("Glassblower", 3, "+1 daylight. Remove every Sand in your hand from the game, for 2 salt each."),
    company("Backtracker", 4, "+1 daylight. Take a card from your discard pile into your hand."),
    company("Caravan Master", 6, "+1 daylight. Draw a card for every card you have played today, this one included: at least 2 and at most 4."),
    company("Smuggler", 5, "+5 salt. Get a Sand."),
    company("Chronicler", 5, "Draw 2 cards. At the end, 1 prestige for every 5 different kinds of card you own."),
    company("Watchdog", 2, "+1 daylight. Draw 1 card. While it is in your saddlebag, Raiders and Dusk Prophets don't affect you."),
];

pub fn is(k: usize, t: Type) -> bool {
    CARDS[k].typ == t
}
