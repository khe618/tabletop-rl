//! The rules of Terraforming Mars with its Corporate Era, for one to five players.
//!
//! Players start with a terraform rating of 20, a corporation (one of two) and any of ten cards at
//! 3 M€ each. A generation:
//!
//! 1. **Research** (not in the first generation). Look at four cards and buy any at 3 M€ each.
//! 2. **Actions.** In turn, one or two actions, until all have passed. The next player starts the
//!    next generation.
//! 3. **Production.** Energy left over turns into heat. Then everyone gets M€ equal to their
//!    rating, and what they produce.
//!
//! Actions: play a card; use a card in play, once a generation each; a standard project (`Order`);
//! turn 8 plants into a greenery, or 8 heat into a step of temperature; claim a milestone for 8 M€;
//! fund an award for 8, 14, then 20.
//!
//! Mars has three gauges: temperature (19 steps), oxygen (14, one with every greenery) and oceans
//! (9). Raising one adds 1 to the player's rating. Once all three are full, the generation is
//! finished, players may plant their last greeneries, and the points are counted: rating,
//! milestones, awards, greeneries, cities and cards. M€ break a tie.
//!
//! Of an award, the first gets 5 points and, with three or more players, the second 2.
//!
//! **Alone**, one starts with a rating of 14 and two cities and two greeneries that are nobody's.
//! There are no milestones or awards. The game lasts 14 generations, and is won if the gauges are full.
//!
//! What cards do waits in `todo` and is carried out one thing at a time. If one needs a choice, the
//! phase says which, and `go_on` continues after it.
//!
//! Hands and cards looked at are secret. The deck is kept as a set, and a card is drawn at
//! random when it is needed.

use crate::cards::*;
use crate::map::{map, near, CELLS, NOCTIS};
use crate::rng::Rng;

/// The most players there can be.
pub const N: usize = 5;
/// Owner of the tiles that lie there from the start when one plays alone.
pub const NOBODY: u8 = N as u8;
/// For `State::spot` and `State::by`: no cell, no card.
pub const NOWHERE: u8 = 255;
pub const TEMPERATURE: u8 = 19;
pub const OXYGEN: u8 = 14;
pub const OCEANS: u8 = 9;
pub const START: i16 = 20;
pub const ALONE: i16 = 14;
pub const ALONE_GENERATIONS: u8 = 14;
pub const CARD: i16 = 3;
pub const PLANTING: i16 = 8;
pub const HEATING: i16 = 8;
pub const WORTH_STEEL: i16 = 2;
pub const WORTH_TITANIUM: i16 = 3;
/// A game that nobody finishes is stopped after this generation.
pub const GENERATIONS: u8 = 40;

// Four actions for every card, corporations too, so that a network can read them alike.
pub const PLAY: usize = 0;
pub const USES: usize = PLAY + KINDS;
/// Take a corporation, buy a card, or choose the card that something happens to.
pub const TAKE: usize = USES + KINDS;
/// Sell or discard a card.
pub const SELL: usize = TAKE + KINDS;
pub const PLACE: usize = SELL + KINDS;
pub const ORDER: usize = PLACE + CELLS;
pub const ORDERS: usize = 4;
/// Prices of the standard projects: energy production, temperature, an ocean, a greenery; and a city.
pub const PRICES: [i16; ORDERS + 1] = [11, 14, 18, 23, 25];
pub const PLANT_GREENERY: usize = ORDER + ORDERS + 1;
pub const WARM_UP: usize = PLANT_GREENERY + 1;
pub const MILESTONE: usize = WARM_UP + 1;
pub const MILESTONES: usize = 5;
pub const AWARD: usize = MILESTONE + MILESTONES;
pub const AWARDS: usize = 5;
/// Buy, sell or change no more, end the turn after one action, pass for the generation, or do
/// without what a card offers.
pub const DONE: usize = AWARD + AWARDS;
/// While paying: one steel or titanium less than proposed, or one more, though part of it is
/// wasted. Also one more heat, production or energy to change.
pub const LESS: usize = DONE + 1;
pub const MORE: usize = DONE + 2;
/// As much heat, production or energy as possible.
pub const ALL: usize = DONE + 3;
/// One of the ways that a card offers.
pub const OPTION: usize = DONE + 4;
pub const OPTIONS: usize = 3;
/// Choose a player: oneself, the next one, and so on.
pub const TARGET: usize = OPTION + OPTIONS;
pub const N_ACTIONS: usize = TARGET + N;
pub const MILESTONE_PRICE: i16 = 8;
pub const AWARD_PRICES: [i16; 3] = [8, 14, 20];
pub const PRIZE: i32 = 5;
pub const SECOND: i32 = 2;
pub const MILESTONE_NAMES: [&str; MILESTONES] = ["Terraformer", "Mayor", "Gardener", "Builder", "Planner"];
pub const MILESTONE_NEEDS: [u8; MILESTONES] = [35, 3, 3, 8, 16];
pub const AWARD_NAMES: [&str; AWARDS] = ["Landlord", "Banker", "Scientist", "Thermalist", "Miner"];

#[derive(Clone, Copy, Default, PartialEq, Eq, Debug)]
pub struct Bonus {
    pub steel: u8,
    pub titanium: u8,
    pub plant: u8,
    pub card: u8,
}

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum Place {
    Deck,
    Discard,
    Hand(u8),
    Look(u8),
    Built(u8),
    /// An event that has been done.
    Done(u8),
    Out,
}

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum Phase {
    Corporation,
    Research,
    Work,
    /// How to pay, when there is a choice.
    Pay(Pay),
    /// Selling cards from the hand: any number is one action.
    Sale,
    Tile(Tile, Spot),
    /// Which of a card's abilities to use.
    Which,
    Choice(&'static [&'static [Fx]]),
    Gift(u8, u8, u8),
    Favorite,
    Prey,
    /// Whose production goes down.
    Cut(u8, u8),
    /// Who loses goods, and whether the player gets them.
    Hit(u8, u8, bool),
    /// Which goods somebody loses.
    Rob(bool, &'static [(usize, u8)]),
    Virus,
    /// Buy the card on top, or not.
    Inspect,
    Pick(u8),
    Claim,
    Copy,
    Insulate,
    SellPower,
    Flood,
    Swap,
    Enhance(u8),
    Confer,
    /// After the last generation: greeneries for plants.
    Last,
}

/// What is being paid for.
#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum Bill {
    Card(u8),
    /// A card's ability, the first or the second.
    Use(u8, u8),
    Order(u8),
    Milestone(u8),
    Award(u8),
    /// A card looked at in research, or (true) through a card.
    Buy(u8, bool),
}

/// A payment being made: first how much titanium, then how much steel, then how much heat (for
/// Helion); M€ make up the rest.
#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub struct Pay {
    pub bill: Bill,
    pub cost: i16,
    pub titanium: i16,
    pub steel: i16,
    pub heat: i16,
    /// `TITANIUM`, `STEEL` or `HEAT`: which is being chosen.
    pub of: u8,
    /// One more than makes sense has been chosen: that is final.
    pub more: bool,
}

/// Something still to do.
#[derive(Clone, Copy, Debug)]
enum Task {
    /// For this seat, by this card, about that other card.
    Do(u8, u8, Fx, u8),
    Last,
}

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum What {
    Generation,
    Corporation,
    Buy,
    Reject,
    Play,
    Use,
    Sell,
    Order,
    Plant,
    WarmUp,
    Milestone,
    Award,
    Get,
    Lose,
    Production,
    Less,
    Draw,
    Mark,
    Unmark,
    Reveal,
    Temperature,
    Oxygen,
    Tile,
    Claim,
    Rating,
    Pass,
    Shuffle,
}

#[derive(Clone, Copy, Debug)]
pub struct Event {
    pub what: What,
    pub p: u8,
    pub card: Option<u8>,
    /// Which good, cell, tile, milestone or award.
    pub x: u8,
    pub n: i16,
    /// The other player knows that it happened, but not which card.
    pub secret: bool,
}

#[derive(Clone, Default)]
pub struct Seat {
    pub goods: [i16; 6],
    pub production: [i16; 6],
    pub rating: i16,
    pub passed: bool,
    /// The cards in play, corporation first, and how many of each tag they have.
    pub built: Vec<u8>,
    pub tags: [u8; TAGS.len()],
    /// For the next card this generation: cheaper by so much, and by so many steps past its limits.
    pub next_off: i16,
    pub next_flex: u8,
    /// The rating went up this generation.
    pub raised: bool,
    /// What the corporation does first is still to come.
    pub first: bool,
}

#[derive(Clone)]
pub struct State {
    /// How many play; the seats after them are empty.
    pub n: usize,
    pub seats: [Seat; N],
    pub place: [Place; KINDS],
    pub used: [bool; KINDS],
    pub markers: [u8; KINDS],
    /// Where the tile lies that a card placed.
    pub spot: [u8; KINDS],
    pub temperature: u8,
    pub oxygen: u8,
    pub oceans: u8,
    /// What lies on each cell, and whose it is (oceans are nobody's).
    pub tiles: [Option<(Tile, u8)>; CELLS],
    pub claims: [Option<u8>; CELLS],
    /// Who has the cities on Phobos and Ganymede.
    pub off: [Option<u8>; 2],
    pub milestones: [Option<u8>; MILESTONES],
    pub awards: [Option<u8>; AWARDS],
    pub generation: u8,
    pub first: usize,
    pub turn: usize,
    pub phase: Phase,
    /// The card that the phase is about.
    pub by: u8,
    /// Actions done this turn.
    pub acted: u8,
    /// What is still to do, the last first.
    todo: Vec<Task>,
    pub over: bool,
    /// What the last action did, unless `quiet`.
    pub events: Vec<Event>,
    pub quiet: bool,
    rng: Rng,
}

#[derive(Clone, Copy, Default, PartialEq, Eq, Debug)]
pub struct Score {
    pub rating: i32,
    pub milestones: i32,
    pub awards: i32,
    pub greeneries: i32,
    pub cities: i32,
    pub cards: i32,
}

impl Score {
    pub fn total(&self) -> i32 {
        self.rating + self.milestones + self.awards + self.greeneries + self.cities + self.cards
    }
}

fn is_metal(b: &Bonus) -> bool {
    b.steel + b.titanium > 0
}

/// What a beginner corporation starts with, in M€.
pub const BEGINNER: i16 = 42;

impl State {
    pub fn deal(seed: u64, n: usize) -> Self {
        assert!((1..=N).contains(&n));
        let seat = Seat { rating: if n == 1 { ALONE } else { START }, ..Seat::default() };
        let mut s = State {
            n, seats: std::array::from_fn(|_| seat.clone()), place: std::array::from_fn(|k| if k < PROJECTS { Place::Deck } else { Place::Out }), used: [false; KINDS],
            markers: [0; KINDS], spot: [NOWHERE; KINDS], temperature: 0, oxygen: 0, oceans: 0, tiles: [None; CELLS], claims: [None; CELLS], off: [None; 2],
            milestones: [None; MILESTONES], awards: [None; AWARDS], generation: 1, first: 0, turn: 0, phase: Phase::Corporation, by: NOWHERE, acted: 0, todo: Vec::new(),
            over: false, events: Vec::new(), quiet: true, rng: Rng(seed),
        };
        let mut pool: Vec<usize> = (PROJECTS..KINDS).collect();
        for p in 0..n {
            for _ in 0..2 {
                let k = pool.swap_remove(s.rng.below(pool.len()));
                s.place[k] = Place::Look(p as u8);
            }
            for _ in 0..10 {
                s.deal_to(Place::Look(p as u8));
            }
        }
        if n == 1 {
            s.settle();
        }
        s.quiet = false;
        s
    }

    /// A game in which everyone plays a beginner corporation: 42 M€ and all of the first ten cards,
    /// with nothing to choose. Such a corporation does nothing more, so it is no card here.
    pub fn deal_beginners(seed: u64, n: usize) -> Self {
        let mut s = Self::deal(seed, n);
        for k in 0..KINDS {
            if let Place::Look(p) = s.place[k] {
                s.place[k] = if k < PROJECTS { Place::Hand(p) } else { Place::Out };
            }
        }
        for q in &mut s.seats[..n] {
            q.goods[MC] = BEGINNER;
        }
        s.phase = Phase::Work;
        s
    }

    /// Two cities with a greenery beside each, for a game alone. They raise nothing.
    fn settle(&mut self) {
        for _ in 0..2 {
            let spots: Vec<usize> = (0..CELLS).filter(|&c| self.can_place(NOBODY as usize, Tile::City, Spot::Free, c) && near(c).any(|b| self.free(NOBODY as usize, b))).collect();
            let c = spots[self.rng.below(spots.len())];
            self.tiles[c] = Some((Tile::City, NOBODY));
            let spots: Vec<usize> = near(c).filter(|&b| self.free(NOBODY as usize, b)).collect();
            self.tiles[spots[self.rng.below(spots.len())]] = Some((Tile::Greenery, NOBODY));
        }
    }

    /// The other players, the next one first.
    pub fn others(&self, p: usize) -> impl Iterator<Item = usize> + use<> {
        let n = self.n;
        (1..n).map(move |i| (p + i) % n)
    }

    pub fn at(&self, place: Place) -> impl Iterator<Item = usize> + '_ {
        (0..KINDS).filter(move |&k| self.place[k] == place)
    }
    pub fn count(&self, place: Place) -> usize {
        self.at(place).count()
    }
    pub fn built(&self, p: usize) -> impl Iterator<Item = usize> + '_ {
        self.seats[p].built.iter().map(|&k| k as usize)
    }
    pub fn has_built(&self, p: usize, k: usize) -> bool {
        self.place[k] == Place::Built(p as u8)
    }
    pub fn tagged(&self, p: usize, tag: usize) -> usize {
        self.seats[p].tags[tag] as usize
    }
    /// Tiles of a kind that a seat has, those away from the map too.
    pub fn tiles_of(&self, p: usize, tile: Tile) -> usize {
        let off = if tile == Tile::City { self.off.iter().filter(|x| **x == Some(p as u8)).count() } else { 0 };
        off + self.tiles.iter().filter(|x| **x == Some((tile, p as u8))).count()
    }
    fn cities_on_mars(&self) -> usize {
        self.tiles.iter().filter(|x| matches!(x, Some((Tile::City, _)))).count()
    }
    pub fn cities(&self) -> usize {
        self.cities_on_mars() + self.off.iter().flatten().count()
    }

    // ------------------------------------------------------------------ prices and paying
    pub fn cost(&self, p: usize, k: usize) -> i16 {
        let off: i16 = self.built(p).filter_map(|b| CARDS[b].cheaper).filter(|x| x.0.is_none_or(|t| CARDS[k].has(t))).map(|x| i16::from(x.1)).sum();
        (i16::from(CARDS[k].cost) - off - self.seats[p].next_off).max(0)
    }
    pub fn order_price(&self, p: usize, o: usize) -> i16 {
        PRICES[o] - if o == 0 && self.has_built(p, THORGATE) { 3 } else { 0 }
    }
    pub fn planting(&self, p: usize) -> i16 {
        PLANTING - i16::from(self.has_built(p, ECOLINE))
    }

    /// What a steel and a titanium are worth to a seat.
    pub fn worth(&self, p: usize) -> [i16; 2] {
        self.built(p).map(|k| CARDS[k].metal).fold([WORTH_STEEL, WORTH_TITANIUM], |w, m| [w[0] + m[0], w[1] + m[1]])
    }

    fn price(&self, p: usize, bill: Bill) -> i16 {
        match bill {
            Bill::Card(k) => self.cost(p, k as usize),
            Bill::Use(k, i) => i16::from(CARDS[k as usize].abilities[i as usize].pay[MC]),
            Bill::Order(o) => self.order_price(p, o as usize),
            Bill::Milestone(_) => MILESTONE_PRICE,
            Bill::Award(_) => self.award_price().unwrap_or(i16::MAX),
            Bill::Buy(..) => CARD,
        }
    }
    /// How much steel and titanium a bill can be paid with, and heat.
    fn purse(&self, p: usize, bill: Bill) -> [i16; 3] {
        let have = &self.seats[p].goods;
        let (steel, titanium, kept) = match bill {
            Bill::Card(k) => {
                let c = &CARDS[k as usize];
                // heat that the card itself asks for can't pay for it
                let kept = c.now.iter().map(|x| if let Fx::Get(g) = x { i16::from(-g[HEAT].min(0)) } else { 0 }).sum();
                (c.has(BUILDING), c.has(SPACE), kept)
            }
            Bill::Use(k, i) => {
                let a = &CARDS[k as usize].abilities[i as usize];
                (a.metal == Some(STEEL), a.metal == Some(TITANIUM), 0)
            }
            _ => (false, false, 0),
        };
        let hot = self.seats[p].built.first().is_some_and(|&k| CARDS[k as usize].hot);
        [if steel { have[STEEL] } else { 0 }, if titanium { have[TITANIUM] } else { 0 }, if hot { (have[HEAT] - kept).max(0) } else { 0 }]
    }

    /// The payment that is proposed once `titanium` is set (or None: as much as isn't wasted), or
    /// None if it can't be paid. Steel and titanium go first, as far as none of their worth is
    /// wasted; more only if there isn't enough money. Heat only fills up what M€ can't.
    fn propose(&self, p: usize, bill: Bill, titanium: Option<i16>, steel: Option<i16>) -> Option<Pay> {
        let ([ws, wt], [has_steel, has_titanium, heat]) = (self.worth(p), self.purse(p, bill));
        let (cost, mc) = (self.price(p, bill), self.seats[p].goods[MC].max(0));
        let money = mc + heat;
        let mut t = titanium.unwrap_or(has_titanium.min(cost / wt));
        let left = (cost - t * wt).max(0);
        let mut s = steel.unwrap_or(has_steel.min(left / ws));
        let mut left = (left - s * ws).max(0);
        if left > money && steel.is_none() && has_steel > s {
            s += 1;
            left = (left - ws).max(0);
        }
        if left > money && titanium.is_none() && has_titanium > t {
            t += 1;
            left = (left - wt).max(0);
        }
        (left <= money).then_some(Pay { bill, cost, titanium: t, steel: s, heat: (left - mc).max(0), of: TITANIUM as u8, more: false })
    }
    /// How paying for a card starts: (M€, steel, titanium, heat), or None if it can't be paid.
    pub fn payment(&self, p: usize, k: usize) -> Option<(i16, i16, i16, i16)> {
        self.propose(p, Bill::Card(k as u8), None, None).map(|x| (self.money_for(p, &x), x.steel, x.titanium, x.heat))
    }
    fn affords(&self, p: usize, bill: Bill) -> bool {
        self.propose(p, bill, None, None).is_some()
    }
    fn after_metal(&self, p: usize, x: &Pay) -> i16 {
        let [ws, wt] = self.worth(p);
        (x.cost - x.titanium * wt - x.steel * ws).max(0)
    }
    /// The M€ that a payment leaves to pay.
    pub fn money_for(&self, p: usize, x: &Pay) -> i16 {
        self.after_metal(p, x) - x.heat
    }

    /// Whether one less, one more, and all of what is being chosen is possible.
    fn pay_choices(&self, x: &Pay) -> [bool; 3] {
        let p = self.turn;
        let ([ws, wt], [steel, titanium, heat]) = (self.worth(p), self.purse(p, x.bill));
        if x.more {
            [false; 3]
        } else if x.of as usize == TITANIUM {
            [x.titanium > 0 && self.propose(p, x.bill, Some(x.titanium - 1), None).is_some(), titanium > x.titanium && x.titanium == x.cost / wt && x.titanium * wt < x.cost, false]
        } else if x.of as usize == STEEL {
            let left = (x.cost - x.titanium * wt).max(0);
            [x.steel > 0 && self.propose(p, x.bill, Some(x.titanium), Some(x.steel - 1)).is_some(), steel > x.steel && x.steel == left / ws && x.steel * ws < left, false]
        } else {
            let most = heat.min(self.after_metal(p, x));
            [false, x.heat < most, x.heat + 1 < most]
        }
    }

    /// Ask what there is to choose about a payment, then pay.
    fn pay(&mut self, x: Pay, asked: bool) {
        let p = self.turn;
        if !asked && self.pay_choices(&x) != [false; 3] {
            self.phase = Phase::Pay(x);
            return;
        }
        let next = match x.of as usize {
            TITANIUM => Pay { of: STEEL as u8, ..self.propose(p, x.bill, Some(x.titanium), None).unwrap() },
            STEEL => Pay { of: HEAT as u8, ..self.propose(p, x.bill, Some(x.titanium), Some(x.steel)).unwrap() },
            _ => {
                self.settle_bill(p, &x);
                return;
            }
        };
        self.pay(next, false);
    }
    fn charge(&mut self, p: usize, bill: Bill) {
        let x = self.propose(p, bill, None, None).unwrap();
        self.pay(x, false);
    }

    /// Take the money, and do what it is for.
    fn settle_bill(&mut self, p: usize, x: &Pay) {
        let money = self.money_for(p, x);
        for (i, n) in [(MC, money), (STEEL, x.steel), (TITANIUM, x.titanium), (HEAT, x.heat)] {
            self.seats[p].goods[i] -= n;
        }
        self.phase = Phase::Work;
        match x.bill {
            Bill::Card(k) => {
                self.say(What::Play, p, Some(k as usize), 0, money, false);
                self.play(p, k as usize);
            }
            Bill::Use(k, i) => self.do_use(p, k as usize, i as usize),
            Bill::Order(o) => {
                self.say(What::Order, p, None, o as usize, money, false);
                let fx = match o {
                    0 => Fx::Prod([0, 0, 0, 0, 1, 0]),
                    1 => Fx::Heat(1),
                    2 => Fx::Lay(Tile::Ocean, Spot::Free),
                    3 => Fx::Lay(Tile::Greenery, Spot::Free),
                    _ => Fx::Lay(Tile::City, Spot::Free),
                };
                self.fire(p, |q, w| q == p && (w == When::Project || (w == When::Big && PRICES[o as usize] >= 20)));
                self.push(p, NOWHERE, &[fx], NOWHERE);
                if o == 4 {
                    self.push(p, NOWHERE, &[Fx::Prod([1, 0, 0, 0, 0, 0])], NOWHERE);
                }
            }
            Bill::Milestone(h) => {
                self.milestones[h as usize] = Some(p as u8);
                self.say(What::Milestone, p, None, h as usize, x.cost, false);
            }
            Bill::Award(c) => {
                self.awards[c as usize] = Some(p as u8);
                self.say(What::Award, p, None, c as usize, x.cost, false);
            }
            Bill::Buy(k, through_a_card) => {
                self.place[k as usize] = Place::Hand(p as u8);
                self.say(What::Buy, p, Some(k as usize), 0, 1, true);
                if !through_a_card {
                    self.phase = Phase::Research;
                    if !self.at(Place::Look(p as u8)).any(|k| k < PROJECTS) {
                        self.research_done(p);
                    }
                    return;
                }
            }
        }
        self.go_on(p);
    }

    // ------------------------------------------------------------------ what is possible
    pub fn gauge(&self, w: Gauge) -> u8 {
        match w {
            Gauge::Temperature => self.temperature,
            Gauge::Oxygen => self.oxygen,
            Gauge::Oceans => self.oceans,
        }
    }
    /// By how many steps a seat can miss what its next card asks of the gauges.
    pub fn flex(&self, p: usize) -> u8 {
        self.built(p).map(|k| CARDS[k].flex).sum::<u8>() + self.seats[p].next_flex
    }

    pub fn needs_met(&self, p: usize, k: usize) -> bool {
        let flex = self.flex(p);
        CARDS[k].need.iter().all(|x| match *x {
            Need::AtLeast(w, n) => self.gauge(w) + flex >= n,
            Need::AtMost(w, n) => self.gauge(w) <= n + flex,
            Need::Tags(t, n) => self.tagged(p, t) >= n as usize,
            Need::Makes(i) => self.seats[p].production[i] > 0,
            Need::OwnGreenery => self.tiles_of(p, Tile::Greenery) > 0,
            Need::CitiesInPlay(n) => self.cities() >= n,
        })
    }

    /// Whether the seat's production allows the change: only M€ may go below 0, down to -5.
    fn bears(&self, p: usize, x: &Goods) -> bool {
        (0..6).all(|i| x[i] >= 0 || self.seats[p].production[i] + i16::from(x[i]) >= if i == MC { -5 } else { 0 })
    }
    pub fn can_cut(&self, q: usize, i: usize, n: u8) -> bool {
        self.seats[q].production[i] - i16::from(n) >= if i == MC { -5 } else { 0 }
    }
    /// Whether the others can't take this seat's plants, animals and microbes.
    pub fn protected(&self, q: usize) -> bool {
        self.built(q).any(|k| CARDS[k].habitats)
    }
    fn can_hit(&self, p: usize, q: usize, i: usize) -> bool {
        q != p && self.seats[q].goods[i] > 0 && !(i == PLANTS && self.protected(q))
    }
    /// Whether a seat can take an animal or microbe off a card.
    fn can_prey(&self, p: usize, what: Holds, k: usize) -> bool {
        let Place::Built(q) = self.place[k] else { return false };
        self.markers[k] > 0 && CARDS[k].holds == Some(what) && !CARDS[k].safe && (q as usize == p || !self.protected(q as usize))
    }
    fn can_copy(&self, p: usize, k: usize) -> bool {
        let (c, makes) = (&CARDS[k], |x: &Fx| matches!(x, Fx::Prod(_) | Fx::ProdPer(..) | Fx::Lay(_, Spot::Metal | Spot::MetalByOwn)));
        self.has_built(p, k) && c.has(BUILDING) && c.now.iter().any(makes) && self.bears(p, &c.production())
            && c.now.iter().all(|x| if let Fx::Cut(i, n) = x { self.n == 1 || (0..self.n).any(|q| self.can_cut(q, *i, *n)) } else { true })
    }

    /// A spot on land that this seat could use.
    fn free(&self, p: usize, cell: usize) -> bool {
        self.tiles[cell].is_none() && !map().reserved[cell] && cell != NOCTIS && self.claims[cell].is_none_or(|q| q as usize == p)
    }
    pub fn can_place(&self, p: usize, t: Tile, spot: Spot, cell: usize) -> bool {
        let m = map();
        let beside = |t: Tile| near(cell).filter(|&b| matches!(self.tiles[b], Some((x, _)) if x == t)).count();
        match spot {
            Spot::Off(_) => return false,
            Spot::Noctis => return cell == NOCTIS && self.tiles[cell].is_none(),
            Spot::OnOcean => return self.tiles[cell].is_none() && m.reserved[cell],
            Spot::Free if t == Tile::Ocean => return self.tiles[cell].is_none() && m.reserved[cell],
            _ if !self.free(p, cell) => return false,
            _ => {}
        }
        match spot {
            Spot::Free => match t {
                Tile::City => beside(Tile::City) == 0,
                Tile::Greenery => self.beside_own(p, cell) || !(0..CELLS).any(|c| self.free(p, c) && self.beside_own(p, c)),
                _ => true,
            },
            Spot::Alone => near(cell).all(|b| self.tiles[b].is_none()),
            Spot::ByCities => beside(Tile::City) > 1,
            Spot::ByCity => beside(Tile::City) > 0,
            Spot::ByGreenery => beside(Tile::Greenery) > 0,
            Spot::Volcano => m.volcano[cell],
            Spot::Metal => is_metal(&m.bonus[cell]),
            Spot::MetalByOwn => is_metal(&m.bonus[cell]) && self.beside_own(p, cell),
            _ => true,
        }
    }
    fn beside_own(&self, p: usize, cell: usize) -> bool {
        near(cell).any(|b| matches!(self.tiles[b], Some((t, q)) if t != Tile::Ocean && q as usize == p))
    }
    fn room(&self, p: usize, t: Tile, spot: Spot) -> bool {
        matches!(spot, Spot::Off(_)) || (0..CELLS).any(|c| self.can_place(p, t, spot, c))
    }

    /// Whether what a card must do can be done.
    fn possible(&self, p: usize, fx: &[Fx]) -> bool {
        let mut production = [0; 6];
        fx.iter().all(|x| match x {
            Fx::Prod(g) => {
                (0..6).for_each(|i| production[i] += g[i]);
                true
            }
            Fx::Get(g) => (0..6).all(|i| self.seats[p].goods[i] >= i16::from(-g[i].min(0))),
            Fx::Cut(i, n) => self.n == 1 || (0..self.n).any(|q| self.can_cut(q, *i, *n)),
            Fx::Lay(Tile::Ocean, spot) => self.oceans == OCEANS || self.room(p, Tile::Ocean, *spot),
            Fx::Lay(t, spot) => self.room(p, *t, *spot),
            Fx::Choice(list) => list.iter().any(|x| self.possible(p, x)),
            Fx::Copy => self.built(p).any(|k| self.can_copy(p, k)),
            _ => true,
        }) && self.bears(p, &production)
    }

    pub fn can_play(&self, p: usize, k: usize) -> bool {
        self.place[k] == Place::Hand(p as u8) && self.needs_met(p, k) && self.affords(p, Bill::Card(k as u8)) && self.possible(p, CARDS[k].now)
    }

    /// Whether this ability of a card in play could be used now.
    pub fn can_use(&self, p: usize, k: usize, i: usize) -> bool {
        let a = &CARDS[k].abilities[i];
        !self.used[k] && self.affords(p, Bill::Use(k as u8, i as u8)) && (1..6).all(|g| self.seats[p].goods[g] >= i16::from(a.pay[g]))
            && self.seats[p].production[ENERGY] >= i16::from(a.energy) && self.markers[k] >= a.marks && (k != INITIATIVE || self.seats[p].raised)
            && a.fx.iter().all(|x| match x {
                Fx::Lay(Tile::Ocean, _) => self.oceans < OCEANS,
                Fx::Prey => self.n == 1 || (0..KINDS).any(|b| b != k && self.can_prey(p, CARDS[k].holds.unwrap(), b)),
                _ => true,
            })
    }
    pub fn usable(&self, p: usize, k: usize) -> bool {
        self.has_built(p, k) && (0..CARDS[k].abilities.len()).any(|i| self.can_use(p, k, i))
    }

    pub fn reached(&self, p: usize, h: usize) -> i16 {
        match h {
            0 => self.seats[p].rating,
            1 => self.tiles_of(p, Tile::City) as i16,
            2 => self.tiles_of(p, Tile::Greenery) as i16,
            3 => self.tagged(p, BUILDING) as i16,
            _ => self.count(Place::Hand(p as u8)) as i16,
        }
    }
    pub fn rating_in(&self, p: usize, c: usize) -> i16 {
        let q = &self.seats[p];
        match c {
            0 => (self.tiles_of(p, Tile::City) + self.tiles_of(p, Tile::Greenery) + self.tiles_of(p, Tile::Special)) as i16,
            1 => q.production[MC],
            2 => self.tagged(p, SCIENCE) as i16,
            3 => q.goods[HEAT],
            _ => q.goods[STEEL] + q.goods[TITANIUM],
        }
    }
    pub fn award_price(&self) -> Option<i16> {
        AWARD_PRICES.get(self.awards.iter().flatten().count()).copied()
    }

    /// Whether a card in play can get what a gift brings; `by` is the card that gives.
    fn takes(&self, p: usize, k: usize, by: u8, microbes: u8, animals: u8) -> bool {
        k != by as usize && self.has_built(p, k) && match CARDS[k].holds {
            Some(Holds::Microbe) => microbes > 0,
            Some(Holds::Animal) => animals > 0,
            _ => false,
        }
    }

    pub fn is_legal(&self, a: usize) -> bool {
        if self.over || a >= N_ACTIONS {
            return false;
        }
        let p = self.turn;
        let (me, i, by) = (&self.seats[p], p as u8, self.by as usize);
        let taking = (TAKE..SELL).contains(&a).then(|| a - TAKE);
        let whom = (TARGET..TARGET + self.n).contains(&a).then(|| (p + a - TARGET) % self.n);
        let option = (OPTION..OPTION + OPTIONS).contains(&a).then(|| a - OPTION);
        let cell = (PLACE..ORDER).contains(&a).then(|| a - PLACE);
        let looked = |k: usize| k < PROJECTS && self.place[k] == Place::Look(i);
        match self.phase {
            Phase::Corporation => taking.is_some_and(|k| k >= PROJECTS && self.place[k] == Place::Look(i)),
            Phase::Research => a == DONE || taking.is_some_and(|k| looked(k) && self.affords(p, Bill::Buy(k as u8, false))),
            Phase::Inspect => a == DONE || taking.is_some_and(|k| looked(k) && self.affords(p, Bill::Buy(k as u8, true))),
            Phase::Pick(_) => taking.is_some_and(looked),
            Phase::Pay(x) => a == DONE || ((LESS..=ALL).contains(&a) && self.pay_choices(&x)[a - LESS]),
            Phase::Sale => a == DONE || ((SELL..PLACE).contains(&a) && self.place[a - SELL] == Place::Hand(i)),
            Phase::Swap => a == DONE || ((SELL..PLACE).contains(&a) && self.place[a - SELL] == Place::Hand(i)),
            Phase::Tile(t, spot) => cell.is_some_and(|c| self.can_place(p, t, spot, c)),
            Phase::Claim => cell.is_some_and(|c| self.free(p, c) && self.claims[c].is_none()),
            Phase::Which => option.is_some_and(|o| o < CARDS[by].abilities.len() && self.can_use(p, by, o)),
            Phase::Choice(list) => option.is_some_and(|o| o < list.len() && self.possible(p, list[o])),
            Phase::Gift(plants, m, n) => (plants > 0 && option == Some(0)) || taking.is_some_and(|k| self.takes(p, k, self.by, m, n)),
            Phase::Favorite => taking.is_some_and(|k| self.has_built(p, k) && self.markers[k] > 0),
            Phase::Prey => taking.is_some_and(|k| k != by && self.can_prey(p, CARDS[by].holds.unwrap(), k)),
            Phase::Cut(g, n) => whom.is_some_and(|q| self.can_cut(q, g as usize, n)),
            Phase::Hit(g, ..) => a == DONE || whom.is_some_and(|q| self.can_hit(p, q, g as usize)),
            Phase::Rob(_, list) => a == DONE || option.is_some_and(|o| o < list.len() && self.others(p).any(|q| self.can_hit(p, q, list[o].0))),
            Phase::Virus => a == DONE || whom.is_some_and(|q| self.can_hit(p, q, PLANTS)) || taking.is_some_and(|k| !self.has_built(p, k) && self.can_prey(p, Holds::Animal, k)),
            Phase::Copy => taking.is_some_and(|k| self.can_copy(p, k)),
            Phase::Insulate => a == DONE || ((a == MORE || a == ALL) && me.production[HEAT] > i16::from(a == ALL)),
            Phase::SellPower => a == DONE || ((a == MORE || a == ALL) && me.goods[ENERGY] > i16::from(a == ALL)),
            Phase::Flood => a == DONE || whom.is_some_and(|q| self.flooded(p, q)),
            Phase::Enhance(_) | Phase::Confer => option.is_some_and(|o| o < 2),
            Phase::Last => a == DONE || (a == PLANT_GREENERY && me.goods[PLANTS] >= self.planting(p) && self.room(p, Tile::Greenery, Spot::Free)),
            Phase::Work => match a {
                _ if a < USES => self.can_play(p, a),
                _ if a < TAKE => self.usable(p, a - USES),
                _ if a < SELL => false,
                _ if a < PLACE => self.place[a - SELL] == Place::Hand(i),
                _ if a < ORDER => false,
                _ if a < PLANT_GREENERY => {
                    let o = a - ORDER;
                    self.affords(p, Bill::Order(o as u8)) && match o {
                        0 => true,
                        1 => self.temperature < TEMPERATURE,
                        2 => self.oceans < OCEANS && self.room(p, Tile::Ocean, Spot::Free),
                        3 => self.room(p, Tile::Greenery, Spot::Free),
                        _ => self.room(p, Tile::City, Spot::Free),
                    }
                }
                PLANT_GREENERY => me.goods[PLANTS] >= self.planting(p) && self.room(p, Tile::Greenery, Spot::Free),
                WARM_UP => me.goods[HEAT] >= HEATING && self.temperature < TEMPERATURE,
                _ if a < AWARD => {
                    let h = a - MILESTONE;
                    self.n > 1 && self.milestones[h].is_none() && self.milestones.iter().flatten().count() < 3 && self.reached(p, h) >= i16::from(MILESTONE_NEEDS[h])
                        && self.affords(p, Bill::Milestone(h as u8))
                }
                _ if a < DONE => self.n > 1 && self.awards[a - AWARD].is_none() && self.award_price().is_some() && self.affords(p, Bill::Award((a - AWARD) as u8)),
                _ => a == DONE,
            },
        }
    }

    pub fn legal(&self) -> Vec<usize> {
        (0..N_ACTIONS).filter(|&a| self.is_legal(a)).collect()
    }

    // ------------------------------------------------------------------ small changes
    fn say(&mut self, what: What, p: usize, card: Option<usize>, x: usize, n: i16, secret: bool) {
        if !self.quiet {
            self.events.push(Event { what, p: p as u8, card: card.map(|k| k as u8), x: x as u8, n, secret });
        }
    }

    /// Move a random card of the deck, made anew from the discards if it is empty.
    fn deal_to(&mut self, to: Place) -> Option<usize> {
        if self.count(Place::Deck) == 0 {
            self.place.iter_mut().filter(|x| **x == Place::Discard).for_each(|x| *x = Place::Deck);
            self.say(What::Shuffle, 0, None, 0, 1, false);
        }
        let n = self.count(Place::Deck);
        if n == 0 {
            return None;
        }
        let i = self.rng.below(n);
        let k = self.at(Place::Deck).nth(i).unwrap();
        self.place[k] = to;
        Some(k)
    }
    fn draw(&mut self, p: usize, n: u8) {
        for _ in 0..n {
            if let Some(k) = self.deal_to(Place::Hand(p as u8)) {
                self.say(What::Draw, p, Some(k), 0, 1, true);
            }
        }
    }
    fn get(&mut self, p: usize, i: usize, n: i16) {
        if n != 0 {
            self.seats[p].goods[i] += n;
            self.say(if n > 0 { What::Get } else { What::Lose }, p, None, i, n.abs(), false);
        }
    }
    fn lose(&mut self, q: usize, i: usize, n: u8) -> i16 {
        let n = self.seats[q].goods[i].min(i16::from(n));
        self.get(q, i, -n);
        n
    }
    fn rating(&mut self, p: usize, n: i16) {
        self.seats[p].rating += n;
        self.seats[p].raised |= n > 0;
        self.say(What::Rating, p, None, 0, self.seats[p].rating, false);
    }
    fn produce(&mut self, p: usize, i: usize, n: i16) {
        if n != 0 {
            self.seats[p].production[i] += n;
            self.say(if n > 0 { What::Production } else { What::Less }, p, None, i, n.abs(), false);
        }
    }
    fn mark(&mut self, p: usize, k: usize, n: u8) {
        self.markers[k] += n;
        self.say(What::Mark, p, Some(k), 0, i16::from(n), false);
    }
    fn unmark(&mut self, k: usize, n: u8) {
        let (n, Place::Built(q)) = (n.min(self.markers[k]), self.place[k]) else { return };
        self.markers[k] -= n;
        self.say(What::Unmark, q as usize, Some(k), 0, i16::from(n), false);
    }

    fn warm(&mut self, p: usize) {
        if self.temperature == TEMPERATURE {
            return;
        }
        self.temperature += 1;
        self.say(What::Temperature, p, None, 0, degrees(self.temperature) as i16, false);
        self.rating(p, 1);
        match self.temperature {
            3 | 5 => self.produce(p, HEAT, 1),
            15 => self.push(p, NOWHERE, &[Fx::Lay(Tile::Ocean, Spot::Free)], NOWHERE),
            _ => {}
        }
    }
    fn air(&mut self, p: usize) {
        if self.oxygen == OXYGEN {
            return;
        }
        self.oxygen += 1;
        self.say(What::Oxygen, p, None, 0, i16::from(self.oxygen), false);
        self.rating(p, 1);
        if self.oxygen == 8 {
            self.warm(p);
        }
    }

    // ------------------------------------------------------------------ things to do
    /// Do these next, the first of them first.
    fn push(&mut self, p: usize, k: u8, fx: &[Fx], about: u8) {
        self.todo.extend(fx.iter().rev().map(|x| Task::Do(p as u8, k, *x, about)));
    }

    /// Answers of the cards in play: `is` says for whose cards and to what. The player to act first.
    fn fire(&mut self, p: usize, is: impl Fn(usize, When) -> bool) {
        for i in (0..self.n).rev() {
            let q = (p + i) % self.n;
            for j in (0..self.seats[q].built.len()).rev() {
                let k = self.seats[q].built[j];
                for (w, fx) in CARDS[k as usize].when.iter().chain(&CARDS[k as usize].also) {
                    if is(q, *w) {
                        self.push(q, k, fx, NOWHERE);
                    }
                }
            }
        }
    }

    fn number(&self, p: usize, c: Count) -> i16 {
        (match c {
            Count::Tag(t, n) => self.tagged(p, t) / n as usize,
            Count::OthersTag(t) => self.others(p).map(|q| self.tagged(q, t)).sum(),
            Count::Cities => self.cities(),
            Count::CitiesOnMars => self.cities_on_mars(),
            Count::Events => self.place.iter().filter(|x| matches!(x, Place::Done(_))).count(),
        }) as i16
    }

    /// Whether an owner of a tile beside the ocean that Flooding placed can lose M€.
    fn flooded(&self, p: usize, q: usize) -> bool {
        let c = self.spot[self.by as usize];
        q != p && c != NOWHERE && self.seats[q].goods[MC] > 0 && near(c as usize).any(|b| matches!(self.tiles[b], Some((t, o)) if t != Tile::Ocean && o as usize == q))
    }

    /// Wait for a choice, if there is one to make.
    fn ask(&mut self, k: u8, phase: Phase) -> bool {
        (self.phase, self.by) = (phase, k);
        let some = (TAKE..N_ACTIONS).any(|a| a != DONE && self.is_legal(a));
        if !some {
            self.phase = Phase::Work;
        }
        some
    }
    /// The same, but if a single thing can and must be chosen, do it.
    fn ask_or_do(&mut self, k: u8, phase: Phase) -> bool {
        if !self.ask(k, phase) {
            return false;
        }
        let list: Vec<usize> = (TAKE..N_ACTIONS).filter(|&a| self.is_legal(a)).collect();
        if let [a] = list[..] {
            self.choose(self.turn, a);
            self.phase = Phase::Work;
            return false;
        }
        true
    }

    /// Do one thing. True if it waits for a choice of the player to act.
    fn carry_out(&mut self, p: usize, k: u8, x: Fx, about: u8) -> bool {
        let c = k as usize;
        match x {
            Fx::Prod(g) => (0..6).for_each(|i| self.produce(p, i, i16::from(g[i]))),
            Fx::Get(g) => (0..6).for_each(|i| self.get(p, i, i16::from(g[i]))),
            Fx::ProdPer(i, n) => self.produce(p, i, self.number(p, n)),
            Fx::GetPer(i, n) => self.get(p, i, self.number(p, n)),
            Fx::RatingPer(t) => self.rating(p, self.tagged(p, t) as i16),
            Fx::Heat(n) => (0..n).for_each(|_| self.warm(p)),
            Fx::Air(n) => (0..n).for_each(|_| self.air(p)),
            Fx::Rating(n) => self.rating(p, i16::from(n)),
            Fx::Draw(n) => self.draw(p, n),
            Fx::Mark(n) => self.mark(p, c, n),
            Fx::NextOff(n) => self.seats[p].next_off += n,
            Fx::NextFlex(n) => self.seats[p].next_flex += n,
            Fx::NitrogenRich => self.produce(p, PLANTS, if self.tagged(p, PLANT) >= 3 { 4 } else { 1 }),
            Fx::Search => {
                if let Some(b) = self.deal_to(Place::Discard) {
                    self.say(What::Reveal, p, Some(b), 0, 1, false);
                    if CARDS[b].has(MICROBE) {
                        self.mark(p, c, 1);
                    }
                }
            }
            Fx::Lay(Tile::City, Spot::Off(i)) => {
                self.off[i as usize] = Some(p as u8);
                self.say(What::Tile, p, None, CELLS + i as usize, Tile::City as i16, false);
                self.city(p, false);
            }
            Fx::Lay(t, spot) => {
                if t == Tile::Ocean && self.oceans == OCEANS {
                    return false;
                }
                return self.ask(k, Phase::Tile(t, spot));
            }
            Fx::Cut(i, n) => return self.n > 1 && self.ask_or_do(k, Phase::Cut(i as u8, n)),
            // with two players there is nobody else to choose
            Fx::Hit(i, n) if self.n == 2 => {
                let q = 1 - p;
                if self.can_hit(p, q, i) {
                    self.lose(q, i, n);
                }
            }
            Fx::Hit(i, n) => return self.ask(k, Phase::Hit(i as u8, n, false)),
            Fx::Rob(steal, list) => return self.ask(k, Phase::Rob(steal, list)),
            Fx::Virus => return self.ask(k, Phase::Virus),
            Fx::Gift(plants, m, n) => {
                if plants > 0 && !(0..KINDS).any(|b| self.takes(p, b, k, m, n)) {
                    self.get(p, PLANTS, i16::from(plants));
                } else {
                    return self.ask_or_do(k, Phase::Gift(plants, m, n));
                }
            }
            Fx::Favorite => return self.ask_or_do(k, Phase::Favorite),
            // the neutral opponent of a game alone has all it takes
            Fx::Prey if self.n == 1 => self.mark(p, c, 1),
            Fx::Prey => return self.ask_or_do(k, Phase::Prey),
            Fx::Choice(list) => return self.ask_or_do(k, Phase::Choice(list)),
            Fx::Inspect => {
                self.deal_to(Place::Look(p as u8));
                (self.phase, self.by) = (Phase::Inspect, k);
                return true;
            }
            Fx::Pick(n, m) => {
                for _ in 0..n {
                    self.deal_to(Place::Look(p as u8));
                }
                return self.ask(k, Phase::Pick(m));
            }
            Fx::Claim => return self.ask(k, Phase::Claim),
            Fx::Copy => return self.ask_or_do(k, Phase::Copy),
            Fx::Insulate => return self.ask(k, Phase::Insulate),
            Fx::SellPower => {
                self.get(p, MC, 1);         // for the energy that the action asked for
                return self.ask(k, Phase::SellPower);
            }
            Fx::Flood => return self.ask(k, Phase::Flood),
            Fx::Swap => return self.ask(k, Phase::Swap),
            Fx::Enhance => {
                if about != NOWHERE && CARDS[about as usize].holds.is_some() {
                    return self.ask(k, Phase::Enhance(about));
                }
                self.get(p, PLANTS, 1);
            }
            Fx::Confer => {
                if self.markers[c] > 0 {
                    return self.ask(k, Phase::Confer);
                }
                self.mark(p, c, 1);
            }
        }
        false
    }

    /// The next thing left to do, or the end of the action.
    fn go_on(&mut self, p: usize) {
        while let Some(x) = self.todo.pop() {
            match x {
                Task::Do(q, k, x, about) => {
                    if self.carry_out(q as usize, k, x, about) {
                        return;
                    }
                }
                Task::Last => {
                    self.phase = Phase::Last;
                    return;
                }
            }
        }
        self.by = NOWHERE;
        self.acted(p);
    }

    pub fn step(&mut self, a: usize) -> Result<(), String> {
        if !self.is_legal(a) {
            return Err(format!("illegal action {a} in phase {:?}", self.phase));
        }
        self.events.clear();
        let p = self.turn;
        match self.phase {
            Phase::Corporation => self.incorporate(p, a - TAKE),
            Phase::Research if a == DONE => self.research_done(p),
            Phase::Research => self.charge(p, Bill::Buy((a - TAKE) as u8, false)),
            Phase::Inspect if a != DONE => self.charge(p, Bill::Buy((a - TAKE) as u8, true)),
            Phase::Pay(mut x) => {
                match (a, x.of as usize) {
                    (DONE, _) => {}
                    (LESS, STEEL) => x.steel -= 1,
                    (LESS, _) => x.titanium -= 1,
                    (MORE, HEAT) => x.heat += 1,
                    (MORE, STEEL) => (x.steel, x.more) = (x.steel + 1, true),
                    (MORE, _) => (x.titanium, x.more) = (x.titanium + 1, true),
                    _ => (x.heat, x.more) = (self.purse(p, x.bill)[2].min(self.after_metal(p, &x)), true),
                }
                // after one less, one more would only undo it
                let again = match a {
                    LESS => self.pay_choices(&x)[0],
                    MORE => self.pay_choices(&x)[1],
                    _ => false,
                };
                if again {
                    self.phase = Phase::Pay(x);
                } else {
                    self.pay(x, true);
                }
            }
            Phase::Sale if a == DONE => self.acted(p),
            Phase::Sale => self.sell(p, a - SELL),
            Phase::Pick(n) => {
                let k = a - TAKE;
                self.place[k] = Place::Hand(p as u8);
                self.say(What::Draw, p, Some(k), 0, 1, true);
                if n > 1 && self.ask(self.by, Phase::Pick(n - 1)) {
                    return Ok(());
                }
                self.put_back(p);
                self.go_on(p);
            }
            Phase::Insulate | Phase::SellPower if a != DONE => {
                let heat = self.phase == Phase::Insulate;
                let n = match (a, heat) {
                    (MORE, _) => 1,
                    (_, true) => self.seats[p].production[HEAT],
                    _ => self.seats[p].goods[ENERGY],
                };
                if heat {
                    self.produce(p, HEAT, -n);
                    self.produce(p, MC, n);
                } else {
                    self.get(p, ENERGY, -n);
                    self.get(p, MC, n);
                }
                if !self.ask(self.by, self.phase) {
                    self.go_on(p);
                }
            }
            Phase::Last if a == DONE => {
                self.turn = (p + 1) % self.n;
                self.over = self.turn == self.first;
            }
            Phase::Last => self.plant(p),
            Phase::Work => self.work(p, a),
            _ => {
                self.choose(p, a);
                if self.phase == Phase::Work {
                    self.go_on(p);
                }
            }
        }
        Ok(())
    }

    /// Carry out what was chosen in the middle of a card.
    fn choose(&mut self, p: usize, a: usize) {
        let (phase, by) = (self.phase, self.by);
        let whom = (p + a.saturating_sub(TARGET)) % self.n;
        self.phase = Phase::Work;
        match phase {
            Phase::Inspect => self.put_back(p),
            _ if a == DONE => {}
            Phase::Tile(t, spot) => self.lay(p, t, spot, a - PLACE, by),
            Phase::Claim => {
                self.claims[a - PLACE] = Some(p as u8);
                self.say(What::Claim, p, None, a - PLACE, 1, false);
            }
            Phase::Which => self.do_use(p, by as usize, a - OPTION),
            Phase::Choice(list) => self.push(p, by, list[a - OPTION], NOWHERE),
            Phase::Gift(plants, _, _) if a == OPTION => self.get(p, PLANTS, i16::from(plants)),
            Phase::Gift(_, m, n) => {
                let k = a - TAKE;
                self.mark(p, k, if CARDS[k].holds == Some(Holds::Microbe) { m } else { n });
            }
            Phase::Favorite => self.mark(p, a - TAKE, 1),
            Phase::Prey => {
                self.unmark(a - TAKE, 1);
                self.mark(p, by as usize, 1);
            }
            Phase::Cut(i, n) => self.produce(whom, i as usize, -i16::from(n)),
            Phase::Hit(i, n, steal) => {
                let n = self.lose(whom, i as usize, n);
                if steal {
                    self.get(p, i as usize, n);
                }
            }
            Phase::Rob(steal, list) => {
                let (i, n) = list[a - OPTION];
                let who: Vec<usize> = self.others(p).filter(|&q| self.can_hit(p, q, i)).collect();
                self.phase = Phase::Hit(i as u8, n, steal);
                if let [q] = who[..] {
                    self.choose(p, TARGET + (q + self.n - p) % self.n);
                }
            }
            Phase::Virus if a < SELL => self.unmark(a - TAKE, 2),
            Phase::Virus => _ = self.lose(whom, PLANTS, 5),
            Phase::Copy => {
                let k = a - TAKE;
                let c = &CARDS[k];
                for x in c.now.iter().rev().filter(|x| matches!(x, Fx::Prod(_) | Fx::ProdPer(..) | Fx::Cut(..))) {
                    self.push(p, by, &[*x], NOWHERE);
                }
                if c.now.iter().any(|x| matches!(x, Fx::Lay(_, Spot::Metal | Spot::MetalByOwn))) && self.spot[k] != NOWHERE {
                    self.mine(p, self.spot[k] as usize);
                }
            }
            Phase::Flood => _ = self.lose(whom, MC, 4),
            Phase::Swap => {
                self.place[a - SELL] = Place::Discard;
                self.say(What::Reject, p, Some(a - SELL), 1, 1, true);
                self.draw(p, 1);
            }
            Phase::Enhance(_) if a == OPTION => self.get(p, PLANTS, 1),
            Phase::Enhance(k) => self.mark(p, k as usize, 1),
            Phase::Confer if a == OPTION => self.mark(p, by as usize, 1),
            Phase::Confer => {
                self.unmark(by as usize, 1);
                self.draw(p, 1);
            }
            _ => unreachable!(),
        }
    }

    fn put_back(&mut self, p: usize) {
        for b in 0..PROJECTS {
            if self.place[b] == Place::Look(p as u8) {
                self.place[b] = Place::Discard;
            }
        }
    }

    fn incorporate(&mut self, p: usize, k: usize) {
        let other = self.at(Place::Look(p as u8)).find(|&b| b >= PROJECTS && b != k).unwrap();
        self.place[other] = Place::Out;
        self.build(p, k);
        self.say(What::Corporation, p, Some(k), 0, 1, false);
        self.seats[p].first = CARDS[k].first.is_some();
        if let Some((w, fx)) = &CARDS[k].when {
            match w {
                When::AnyTag(t) => (0..CARDS[k].tags_in(&[*t])).for_each(|_| self.push(p, k as u8, fx, NOWHERE)),
                // the neutral cities of a game alone
                When::CityOnMars => (0..self.cities_on_mars()).for_each(|_| self.push(p, k as u8, fx, NOWHERE)),
                _ => {}
            }
        }
        self.push(p, k as u8, CARDS[k].now, NOWHERE);
        // no corporation asks anything here
        while let Some(Task::Do(q, k, x, about)) = self.todo.pop() {
            self.carry_out(q as usize, k, x, about);
        }
        self.seats[p].raised = false;
        self.phase = Phase::Research;
    }
    fn build(&mut self, p: usize, k: usize) {
        self.place[k] = Place::Built(p as u8);
        (self.used[k], self.markers[k], self.spot[k]) = (false, 0, NOWHERE);
        self.seats[p].built.push(k as u8);
        CARDS[k].tags.iter().for_each(|&t| self.seats[p].tags[t] += 1);
    }

    fn work(&mut self, p: usize, a: usize) {
        match a {
            _ if a < USES => self.charge(p, Bill::Card(a as u8)),
            _ if a < TAKE => {
                let k = a - USES;
                let ways: Vec<usize> = (0..CARDS[k].abilities.len()).filter(|&i| self.can_use(p, k, i)).collect();
                if let [i] = ways[..] {
                    self.charge(p, Bill::Use(k as u8, i as u8));
                } else {
                    (self.phase, self.by) = (Phase::Which, k as u8);
                }
            }
            _ if a < PLACE => self.sell(p, a - SELL),
            _ if a < PLANT_GREENERY => self.charge(p, Bill::Order((a - ORDER) as u8)),
            PLANT_GREENERY => self.plant(p),
            WARM_UP => {
                self.seats[p].goods[HEAT] -= HEATING;
                self.say(What::WarmUp, p, None, 0, HEATING, false);
                self.warm(p);
                self.go_on(p);
            }
            _ if a < AWARD => self.charge(p, Bill::Milestone((a - MILESTONE) as u8)),
            _ if a < DONE => self.charge(p, Bill::Award((a - AWARD) as u8)),
            _ => {
                if self.acted == 0 {
                    self.seats[p].passed = true;
                    self.say(What::Pass, p, None, 0, 1, false);
                }
                self.end_turn(p);
            }
        }
    }

    /// Pay what isn't M€, and do it. (Where there are two abilities to choose from, none costs M€.)
    fn do_use(&mut self, p: usize, k: usize, i: usize) {
        let a = &CARDS[k].abilities[i];
        self.used[k] = true;
        self.say(What::Use, p, Some(k), i, 1, false);
        (1..6).for_each(|g| self.seats[p].goods[g] -= i16::from(a.pay[g]));
        self.produce(p, ENERGY, -i16::from(a.energy));
        if a.marks > 0 {
            self.unmark(k, a.marks);
        }
        self.push(p, k as u8, a.fx, NOWHERE);
    }

    fn plant(&mut self, p: usize) {
        let n = self.planting(p);
        self.seats[p].goods[PLANTS] -= n;
        self.say(What::Plant, p, None, 0, n, false);
        if self.phase == Phase::Last {
            self.todo.push(Task::Last);
        }
        (self.phase, self.by) = (Phase::Tile(Tile::Greenery, Spot::Free), NOWHERE);
    }

    fn sell(&mut self, p: usize, k: usize) {
        self.place[k] = Place::Discard;
        self.seats[p].goods[MC] += 1;
        self.say(What::Sell, p, Some(k), 0, 1, true);
        if self.count(Place::Hand(p as u8)) == 0 {
            self.acted(p);
        } else {
            self.phase = Phase::Sale;
        }
    }

    /// Put a card that is paid for into play: what it does itself comes first, then what others answer.
    fn play(&mut self, p: usize, k: usize) {
        let c = &CARDS[k];
        (self.seats[p].next_off, self.seats[p].next_flex) = (0, 0);
        if c.event {
            self.place[k] = Place::Done(p as u8);
            self.spot[k] = NOWHERE;
        } else {
            self.build(p, k);
        }
        for i in (0..self.n).rev() {
            let q = (p + i) % self.n;
            for j in (0..self.seats[q].built.len()).rev() {
                let b = self.seats[q].built[j];
                for (w, fx) in CARDS[b as usize].when.iter().chain(&CARDS[b as usize].also) {
                    let times = match *w {
                        When::Tags(t) if q == p => c.tags_in(t),
                        When::AnyTag(t) => c.tags_in(&[t]),
                        When::Event(t) if q == p => usize::from(c.event && t.is_none_or(|t| c.has(t))),
                        When::Big if q == p => usize::from(c.cost >= 20),
                        _ => 0,
                    };
                    (0..times).for_each(|_| self.push(q, b, fx, k as u8));
                }
            }
        }
        self.push(p, k as u8, c.now, k as u8);
    }

    /// One production of the metal that the map gives here.
    fn mine(&mut self, p: usize, cell: usize) {
        self.produce(p, if map().bonus[cell].steel > 0 { STEEL } else { TITANIUM }, 1);
    }
    fn city(&mut self, p: usize, on_mars: bool) {
        self.fire(p, |q, w| w == When::AnyCity || (on_mars && w == When::CityOnMars) || (q == p && w == When::OwnCity));
    }

    fn lay(&mut self, p: usize, t: Tile, spot: Spot, cell: usize, by: u8) {
        self.tiles[cell] = Some((t, p as u8));
        self.claims[cell] = None;
        if by != NOWHERE {
            self.spot[by as usize] = cell as u8;
        }
        self.say(What::Tile, p, None, cell, t as i16, false);
        let b = map().bonus[cell];
        for (i, n) in [(STEEL, b.steel), (TITANIUM, b.titanium), (PLANTS, b.plant)] {
            self.get(p, i, i16::from(n));
        }
        if is_metal(&b) {
            self.fire(p, |q, w| q == p && w == When::Metal);
        }
        if matches!(spot, Spot::Metal | Spot::MetalByOwn) {
            self.mine(p, cell);
        }
        let beside = near(cell).filter(|&c| matches!(self.tiles[c], Some((Tile::Ocean, _)))).count() as i16;
        self.get(p, MC, 2 * beside);
        self.draw(p, b.card);
        match t {
            Tile::Ocean => {
                self.oceans += 1;
                self.rating(p, 1);
                self.fire(p, |_, w| w == When::AnyOcean);
            }
            Tile::Greenery => {
                self.air(p);
                self.fire(p, |q, w| q == p && w == When::OwnGreenery);
            }
            Tile::City => self.city(p, true),
            Tile::Special => {}
        }
    }

    // ------------------------------------------------------------------ turns and generations
    fn acted(&mut self, p: usize) {
        self.phase = Phase::Work;
        self.acted += 1;
        if self.acted == 2 {
            self.end_turn(p);
        }
    }

    fn end_turn(&mut self, p: usize) {
        self.acted = 0;
        self.phase = Phase::Work;
        let next = self.others(p).chain(std::iter::once(p)).find(|&q| !self.seats[q].passed);
        match next {
            Some(q) => self.start_turn(q),
            None => self.end_generation(),
        }
    }
    /// Some corporations say what the first action of the game is.
    fn start_turn(&mut self, p: usize) {
        self.turn = p;
        if self.seats[p].first {
            self.seats[p].first = false;
            let k = self.seats[p].built[0];
            self.push(p, k, &[CARDS[k as usize].first.unwrap()], NOWHERE);
            self.go_on(p);
        }
    }

    fn research_done(&mut self, p: usize) {
        self.put_back(p);
        self.say(What::Reject, p, None, 0, 1, false);
        let next = (p + 1) % self.n;
        self.turn = next;
        if next == self.first {
            self.phase = Phase::Work;
            self.start_turn(next);
        } else {
            self.phase = if self.generation == 1 { Phase::Corporation } else { Phase::Research };
        }
    }

    pub fn full(&self) -> bool {
        self.temperature == TEMPERATURE && self.oxygen == OXYGEN && self.oceans == OCEANS
    }

    fn end_generation(&mut self) {
        let done = if self.n == 1 { self.generation == ALONE_GENERATIONS } else { self.full() || self.generation == GENERATIONS };
        if !done {
            self.generation += 1;
            self.first = (self.first + 1) % self.n;
        }
        self.say(What::Generation, self.first, None, 0, i16::from(self.generation), false);
        for p in 0..self.n {
            let q = &mut self.seats[p];
            (q.passed, q.raised, q.next_off, q.next_flex) = (false, false, 0, 0);
            q.goods[HEAT] += std::mem::take(&mut q.goods[ENERGY]);
            let (y, money) = (q.production, q.rating + q.production[MC]);
            self.get(p, MC, money);
            (1..6).for_each(|i| self.get(p, i, y[i]));
        }
        self.used = [false; KINDS];
        self.turn = self.first;
        if done {
            self.phase = Phase::Last;
            return;
        }
        let (first, n) = (self.first, self.n);
        for p in (0..n).map(|i| (first + i) % n) {
            for _ in 0..4 {
                self.deal_to(Place::Look(p as u8));
            }
        }
        self.phase = Phase::Research;
    }

    // ------------------------------------------------------------------ points
    /// Points a card is worth to a seat now, if it is or were in play.
    pub fn card_points(&self, p: usize, k: usize) -> i32 {
        let (c, built) = (&CARDS[k], self.has_built(p, k));
        let beside = |t: Tile| if self.spot[k] == NOWHERE || !built { 0 } else { near(self.spot[k] as usize).filter(|&b| matches!(self.tiles[b], Some((x, _)) if x == t)).count() as i32 };
        let marks = if built { i32::from(self.markers[k]) } else { 0 };
        i32::from(c.points) + match c.end {
            End::None => 0,
            End::Tag(t) => (self.tagged(p, t) + if built { 0 } else { c.tags_in(&[t]) }) as i32,
            End::Marks(n) => marks / i32::from(n),
            End::Double => 2 * marks,
            End::Found(n) => if marks > 0 { n } else { 0 },
            End::OceansBeside => beside(Tile::Ocean),
            End::CitiesBeside => beside(Tile::City),
            End::Cities(n) => (self.cities() / n) as i32,
        }
    }

    pub fn points(&self, p: usize) -> Score {
        let i = p as u8;
        let cities = (0..CELLS).filter(|&c| self.tiles[c] == Some((Tile::City, i)));
        Score {
            rating: i32::from(self.seats[p].rating),
            milestones: PRIZE * self.milestones.iter().filter(|x| **x == Some(i)).count() as i32,
            awards: (0..AWARDS).filter(|&c| self.awards[c].is_some()).map(|c| self.prize(p, c)).sum(),
            greeneries: self.tiles_of(p, Tile::Greenery) as i32,
            cities: cities.map(|c| near(c).filter(|&b| matches!(self.tiles[b], Some((Tile::Greenery, _)))).count() as i32).sum(),
            cards: self.built(p).chain(self.at(Place::Done(i))).map(|k| self.card_points(p, k)).sum(),
        }
    }
    /// What an award brings a seat. Level players share a place, and if the first is shared there
    /// is no second. With two players there never is.
    pub fn prize(&self, p: usize, c: usize) -> i32 {
        let mine = self.rating_in(p, c);
        match self.others(p).filter(|&q| self.rating_in(q, c) > mine).count() {
            0 => PRIZE,
            1 if self.n > 2 => SECOND,
            _ => 0,
        }
    }

    pub fn score(&self, p: usize) -> i32 {
        self.points(p).total()
    }

    /// The seat that wins, or would if the game were over now. (Still level: the later seat.)
    pub fn leader(&self) -> usize {
        (0..self.n).max_by_key(|&p| (self.score(p), self.seats[p].goods[MC], p)).unwrap()
    }

    /// The winner gets 1, the others share -1, and everyone gets `coef` for every point that
    /// they are ahead of the best of the others, up to `clip` points. Alone, winning is filling the gauges.
    pub fn rewards(&self, coef: f64, clip: f64) -> [f32; N] {
        if self.n == 1 {
            let left = f64::from(TEMPERATURE + OXYGEN + OCEANS - self.temperature - self.oxygen - self.oceans);
            let x = if left == 0.0 { 1.0 + coef * f64::from(self.score(0) - 60).clamp(-clip, clip) } else { -1.0 - coef * left.min(clip) };
            return std::array::from_fn(|p| if p == 0 { x as f32 } else { 0.0 });
        }
        let (w, m) = (self.leader(), (self.n - 1) as f64);
        let all: Vec<i32> = (0..self.n).map(|p| self.score(p)).collect();
        std::array::from_fn(|p| {
            if p >= self.n {
                return 0.0;
            }
            let best = self.others(p).map(|q| all[q]).max().unwrap();
            let ahead = f64::from(all[p] - best).clamp(-clip, clip);
            (if p == w { 1.0 } else { -1.0 / m } + coef * ahead) as f32
        })
    }

    /// Deal anew what `seat` doesn't know: the others' hands and looks, what they left, and
    /// all luck to come. (Rejected cards lie face down, but which ones is only their
    /// secret; the seat is taken to have forgotten its own.)
    pub fn redeal(&mut self, seat: usize, rng: Rng) {
        self.rng = rng;
        self.quiet = true;
        let mine = seat as u8;
        let hidden = |k: usize, x: Place| match x {
            Place::Deck | Place::Discard => true,
            Place::Hand(i) | Place::Look(i) => i != mine && k < PROJECTS,
            _ => false,
        };
        let mut pool: Vec<usize> = (0..PROJECTS).filter(|&k| hidden(k, self.place[k])).collect();
        let places: Vec<Place> = pool.iter().map(|&k| self.place[k]).collect();
        for x in places {
            let k = pool.swap_remove(self.rng.below(pool.len()));
            self.place[k] = x;
        }
        // corporations the others are choosing from: any that are left
        let mut pool: Vec<usize> = (PROJECTS..KINDS).filter(|&k| matches!(self.place[k], Place::Look(i) if i != mine) || (self.place[k] == Place::Out && self.phase == Phase::Corporation)).collect();
        let places: Vec<Place> = pool.iter().map(|&k| self.place[k]).collect();
        for x in places {
            let k = pool.swap_remove(self.rng.below(pool.len()));
            self.place[k] = x;
        }
    }
}
