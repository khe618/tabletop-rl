//! The cards of the base game (second edition). Every game uses the first seven kinds (`BASIC`)
//! and `KINGDOM` of the others, drawn at random. The plain gifts of an action card (cards,
//! actions, buys, coins) are here, and what else it does in `state.rs` (`State::effect`). The
//! words are our own, and are what the site shows.

pub const BASIC: usize = 7;
pub const KINDS: usize = BASIC + 26;
/// Kinds of kingdom card in a game.
pub const KINGDOM: usize = 10;

pub const COPPER: usize = 0;
pub const SILVER: usize = 1;
pub const GOLD: usize = 2;
pub const ESTATE: usize = 3;
pub const DUCHY: usize = 4;
pub const PROVINCE: usize = 5;
pub const CURSE: usize = 6;
pub const CELLAR: usize = 7;
pub const CHAPEL: usize = 8;
pub const MOAT: usize = 9;
pub const HARBINGER: usize = 10;
pub const MERCHANT: usize = 11;
pub const VASSAL: usize = 12;
pub const VILLAGE: usize = 13;
pub const WORKSHOP: usize = 14;
pub const BUREAUCRAT: usize = 15;
pub const GARDENS: usize = 16;
pub const MILITIA: usize = 17;
pub const MONEYLENDER: usize = 18;
pub const POACHER: usize = 19;
pub const REMODEL: usize = 20;
pub const SMITHY: usize = 21;
pub const THRONE_ROOM: usize = 22;
pub const BANDIT: usize = 23;
pub const COUNCIL_ROOM: usize = 24;
pub const FESTIVAL: usize = 25;
pub const LABORATORY: usize = 26;
pub const LIBRARY: usize = 27;
pub const MARKET: usize = 28;
pub const MINE: usize = 29;
pub const SENTRY: usize = 30;
pub const WITCH: usize = 31;
pub const ARTISAN: usize = 32;

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum Type {
    Treasure,
    Victory,
    Curse,
    Action,
}

pub struct Card {
    pub name: &'static str,
    pub typ: Type,
    pub cost: u8,
    /// Copies in the supply at the start of a game for two.
    pub pile: u8,
    /// What a treasure is worth, and what an action gives.
    pub coins: u8,
    pub cards: u8,
    pub actions: u8,
    pub buys: u8,
    /// Victory points; the Gardens' are counted in `state::points`.
    pub vp: i8,
    pub attack: bool,
    pub text: &'static str,
}

const PLAIN: Card = Card { name: "", typ: Type::Action, cost: 0, pile: 10, coins: 0, cards: 0, actions: 0, buys: 0, vp: 0, attack: false, text: "" };

const fn treasure(name: &'static str, cost: u8, pile: u8, coins: u8, text: &'static str) -> Card {
    Card { name, typ: Type::Treasure, cost, pile, coins, text, ..PLAIN }
}
const fn victory(name: &'static str, cost: u8, vp: i8, text: &'static str) -> Card {
    Card { name, typ: Type::Victory, cost, pile: 8, vp, text, ..PLAIN }
}
/// `plus`: cards, actions, buys, coins.
const fn action(name: &'static str, cost: u8, plus: [u8; 4], text: &'static str) -> Card {
    Card { name, cost, cards: plus[0], actions: plus[1], buys: plus[2], coins: plus[3], text, ..PLAIN }
}
const fn attack(name: &'static str, cost: u8, plus: [u8; 4], text: &'static str) -> Card {
    Card { attack: true, ..action(name, cost, plus, text) }
}

pub static CARDS: [Card; KINDS] = [
    treasure("Copper", 0, 60, 1, "Worth 1 coin."),
    treasure("Silver", 3, 40, 2, "Worth 2 coins."),
    treasure("Gold", 6, 30, 3, "Worth 3 coins."),
    victory("Estate", 2, 1, "1 point."),
    victory("Duchy", 5, 3, "3 points."),
    victory("Province", 8, 6, "6 points. The game ends when they run out."),
    Card { name: "Curse", typ: Type::Curse, vp: -1, text: "Costs you 1 point.", ..PLAIN },
    action("Cellar", 2, [0, 1, 0, 0], "+1 action. Discard as many cards as you like, then draw that many."),
    action("Chapel", 2, [0; 4], "Trash up to 4 cards from your hand."),
    action("Moat", 2, [2, 0, 0, 0], "+2 cards. When another player plays an attack, you can show this from your hand, and the attack doesn't touch you."),
    action("Harbinger", 3, [1, 1, 0, 0], "+1 card, +1 action. You can put a card from your discard pile on top of your deck."),
    action("Merchant", 3, [1, 1, 0, 0], "+1 card, +1 action. Your first Silver this turn is worth 1 coin more."),
    action("Vassal", 3, [0, 0, 0, 2], "+2 coins. Discard the top card of your deck. If it is an action, you can play it."),
    action("Village", 3, [1, 2, 0, 0], "+1 card, +2 actions."),
    action("Workshop", 3, [0; 4], "Gain a card that costs 4 or less."),
    attack("Bureaucrat", 4, [0; 4], "Gain a Silver onto your deck. Each other player puts a victory card from their hand on their deck, or shows a hand without one."),
    Card { name: "Gardens", typ: Type::Victory, cost: 4, pile: 8, text: "1 point for every 10 cards you own, rounded down.", ..PLAIN },
    attack("Militia", 4, [0, 0, 0, 2], "+2 coins. Each other player discards down to 3 cards in hand."),
    action("Moneylender", 4, [0; 4], "You can trash a Copper from your hand for +3 coins."),
    action("Poacher", 4, [1, 1, 0, 1], "+1 card, +1 action, +1 coin. Discard a card for every empty pile in the supply."),
    action("Remodel", 4, [0; 4], "Trash a card from your hand. Gain a card that costs up to 2 more than it."),
    action("Smithy", 4, [3, 0, 0, 0], "+3 cards."),
    action("Throne Room", 4, [0; 4], "You can play an action card from your hand twice."),
    attack("Bandit", 5, [0; 4], "Gain a Gold. Each other player turns up the top 2 cards of their deck, trashes a treasure among them other than Copper, and discards the rest."),
    action("Council Room", 5, [4, 0, 1, 0], "+4 cards, +1 buy. Each other player draws a card."),
    action("Festival", 5, [0, 2, 1, 2], "+2 actions, +1 buy, +2 coins."),
    action("Laboratory", 5, [2, 1, 0, 0], "+2 cards, +1 action."),
    action("Library", 5, [0; 4], "Draw until you have 7 cards in hand. You can skip action cards as you draw them: they are discarded afterwards."),
    action("Market", 5, [1, 1, 1, 1], "+1 card, +1 action, +1 buy, +1 coin."),
    action("Mine", 5, [0; 4], "You can trash a treasure from your hand, to gain a treasure into your hand that costs up to 3 more."),
    action("Sentry", 5, [1, 1, 0, 0], "+1 card, +1 action. Look at the top 2 cards of your deck. Trash or discard any of them, and put the rest back in any order."),
    attack("Witch", 5, [2, 0, 0, 0], "+2 cards. Each other player gains a Curse."),
    action("Artisan", 6, [0; 4], "Gain a card that costs 5 or less into your hand. Then put a card from your hand on your deck."),
];

pub fn is(k: usize, t: Type) -> bool {
    CARDS[k].typ == t
}
