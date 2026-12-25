//! The rules: the base game for three or four, with the variable setup and trading and
//! building combined, as the rulebook allows experienced players.
//!
//! **Setup.** In order and then in reverse, everyone places a settlement and a road next to it.
//! The second settlement brings a card from each hex around it.
//!
//! **A turn.**
//! 1. Roll. Every settlement on a hex with that number gets a card and every city two. If the bank
//!    can't give everybody all of a resource, nobody gets any of it, unless only one player would:
//!    that player gets what is left. On a 7, whoever holds more than seven cards discards half,
//!    and the player moves the robber, which stops its hex, and steals a card from someone there.
//! 2. Trade and build, in any order: with the bank (four alike for one, three with a harbor, two
//!    with a harbor for that resource), with the other players, and roads, settlements, cities
//!    and development cards.
//! 3. One development card may be played, at any time in the turn, even before the roll, but not
//!    one bought in the same turn. Victory points stay hidden until they win the game.
//!
//! **Winning:** ten points, on one's own turn: 1 for a settlement, 2 for a city, 1 for a victory
//! point card, 2 for the longest road (five or more) and 2 for the largest army (three or more).
//!
//! Two things that the rulebook doesn't say, so that a game on a screen gets on:
//! - Only the player whose turn it is makes offers, and not the same one twice in a turn. The others
//!   say yes or no.
//! - After `TURNS` turns the game ends and the most points win.
//!
//! **What is known.** Cards that come from the bank or go to it are seen by all, and so are trades.
//! Only the card that a robber steals and the development cards are secret. `sure` keeps, for each
//! seat, what it can know of the others' hands.

use crate::board::*;
use crate::rng::Rng;

/// Seats at most.
pub const N: usize = 4;
pub const WIN: u8 = 10;
pub const TURNS: u16 = 300;
/// A bot's offers in a turn. People have no limit.
pub const OFFERS: u8 = 3;
/// Cards at most on each side of an offer.
pub const SIDE: u8 = 6;
pub const EACH: u8 = 19;

pub const ROADS: u8 = 15;
pub const SETTLEMENTS: u8 = 5;
pub const CITIES: u8 = 4;

pub const ROAD_COST: Cards = [1, 1, 0, 0, 0];
pub const SETTLEMENT_COST: Cards = [1, 1, 1, 1, 0];
pub const CITY_COST: Cards = [0, 0, 0, 2, 3];
pub const DEV_COST: Cards = [0, 0, 1, 1, 1];

pub const KNIGHT: usize = 0;
pub const ROAD_BUILDING: usize = 1;
pub const PLENTY: usize = 2;
pub const MONOPOLY: usize = 3;
pub const POINT: usize = 4;
pub const DEVS: usize = 5;
pub const DEV_NAMES: [&str; DEVS] = ["Knight", "Road Building", "Year of Plenty", "Monopoly", "Victory Point"];
pub const DEV_CARDS: [u8; DEVS] = [14, 2, 2, 2, 5];

pub const PAIRS: usize = RES * (RES - 1);
pub const A_HOUSE: usize = 0;
pub const A_CITY: usize = A_HOUSE + NODES;
pub const A_ROAD: usize = A_CITY + NODES;
pub const A_ROBBER: usize = A_ROAD + EDGES;
/// Steal from the next player, or the one after, ...
pub const A_STEAL: usize = A_ROBBER + HEXES;
/// A resource: to discard, to take, or to name.
pub const A_RES: usize = A_STEAL + N - 1;
pub const A_ROLL: usize = A_RES + RES;
pub const A_BUY: usize = A_ROLL + 1;
/// Knight, Road Building, Year of Plenty, Monopoly.
pub const A_PLAY: usize = A_BUY + 1;
pub const A_BANK: usize = A_PLAY + 4;
/// An offer, card by card: first all that is given, then all that is asked for, then `A_PROPOSE`.
pub const A_GIVE: usize = A_BANK + PAIRS;
pub const A_GET: usize = A_GIVE + RES;
pub const A_PROPOSE: usize = A_GET + RES;
pub const A_CANCEL: usize = A_PROPOSE + 1;
pub const A_YES: usize = A_CANCEL + 1;
pub const A_NO: usize = A_YES + 1;
pub const A_PICK: usize = A_NO + 1;
pub const A_END: usize = A_PICK + N - 1;
/// The simplest offers in one go: a pair of resources, one for one, two for one, and one for two.
/// Bots make only these (`State::for_bots`), as putting an offer together takes many decisions.
pub const A_QUICK: usize = A_END + 1;
pub const QUICK: [(u8, u8); 3] = [(1, 1), (2, 1), (1, 2)];
pub const N_ACTIONS: usize = A_QUICK + QUICK.len() * PAIRS;

pub fn pair(i: usize) -> (usize, usize) {
    let (give, get) = (i / (RES - 1), i % (RES - 1));
    (give, get + usize::from(get >= give))
}
/// What a quick offer gives and asks for.
pub fn quick(a: usize) -> (Cards, Cards) {
    let ((give, get), (n, m)) = (pair((a - A_QUICK) % PAIRS), QUICK[(a - A_QUICK) / PAIRS]);
    let mut o = ([0; RES], [0; RES]);
    o.0[give] = n;
    o.1[get] = m;
    o
}
pub fn pair_index(give: usize, get: usize) -> usize {
    give * (RES - 1) + get - usize::from(get > give)
}

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum Phase {
    /// Setup: a settlement, and the road next to it.
    Place,
    Lay,
    /// Before the roll.
    Roll,
    Main,
    Discard,
    Robber,
    Steal,
    /// Road Building: a free road.
    Free,
    Plenty,
    Monopoly,
    /// Putting an offer together.
    Offer,
    Answer,
    Pick,
}
pub const PHASES: usize = 13;

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum What {
    /// Rolled `a` and `b`.
    Roll,
    /// Got `n` of `a` from the bank.
    Gain,
    /// The bank ran short of `a`.
    Short,
    House,
    City,
    Road,
    Discard,
    /// The robber goes to hex `a`.
    Robber,
    /// Stole an `a` from seat `b`; only those two know what it was.
    Steal,
    /// Bought development card `a`; only the player knows which.
    Buy,
    Play,
    /// Took `n` of `a` from seat `b`.
    Monopoly,
    Bank,
    Offer,
    Yes,
    No,
    /// The offer went through with seat `a`.
    Deal,
    LongestRoad,
    LargestArmy,
    /// Nobody has the longest road any more.
    RoadLost,
    Win,
}

#[derive(Clone, Copy, Debug)]
pub struct Event {
    pub what: What,
    pub p: u8,
    pub a: u8,
    pub b: u8,
    pub n: u8,
}

#[derive(Clone)]
pub struct State {
    pub n: usize,
    pub board: Board,
    pub house: [u8; NODES],
    pub city: [bool; NODES],
    pub road: [u8; EDGES],
    pub robber: usize,
    pub hand: [Cards; N],
    pub bank: Cards,
    pub dev: [[u8; DEVS]; N],
    /// Bought this turn, so not to be played yet.
    pub fresh: [u8; DEVS],
    pub played: [[u8; DEVS]; N],
    pub deck: [u8; DEVS],
    pub road_len: [u8; N],
    pub longest: u8,
    pub army: u8,
    pub phase: Phase,
    pub turn: usize,
    pub actor: usize,
    /// From 1; 0 during the setup.
    pub turns: u16,
    pub placed: usize,
    pub dice: [u8; 2],
    pub rolled: bool,
    pub dev_played: bool,
    /// Free roads, or cards from Year of Plenty, still to come.
    pub more: u8,
    pub discard: [u8; N],
    pub give: Cards,
    pub get: Cards,
    pub yes: [bool; N],
    /// Offers of each seat, in the whole game, that nobody took.
    pub vain: [u16; N],
    /// An offer was turned down by everybody this turn.
    pub refused: bool,
    pub made: Vec<(Cards, Cards)>,
    /// `sure[v][q]`: cards that seat v knows seat q has. The rest of q's hand is a guess.
    pub sure: [[Cards; N]; N],
    pub over: bool,
    /// What the last action did, unless `quiet`.
    pub events: Vec<Event>,
    pub quiet: bool,
    last_house: usize,
    rng: Rng,
}

/// Just what counts for the length of a road.
pub struct Roads {
    road: [u8; EDGES],
    house: [u8; NODES],
}

impl Roads {
    pub fn longest(&self, p: usize) -> u8 {
        fn walk(s: &Roads, p: u8, i: usize, used: &mut u128) -> u8 {
            let mut best = 0;
            for &(e, j) in &geo().node_edges[i] {
                if s.road[e] == p && *used >> e & 1 == 0 {
                    *used |= 1 << e;
                    let on = s.house[j] == NONE || s.house[j] == p;
                    best = best.max(1 + if on { walk(s, p, j, used) } else { 0 });
                    *used &= !(1 << e);
                }
            }
            best
        }
        let mine = |i: usize| geo().node_edges[i].iter().any(|&(e, _)| self.road[e] == p as u8);
        (0..NODES).filter(|&i| mine(i)).map(|i| walk(self, p as u8, i, &mut 0)).max().unwrap_or(0)
    }
    /// The same with one more road, on `e`.
    pub fn with(&mut self, p: usize, e: usize) -> u8 {
        self.road[e] = p as u8;
        let n = self.longest(p);
        self.road[e] = NONE;
        n
    }
}

pub fn count(c: &Cards) -> u8 {
    c.iter().sum()
}
pub fn covers(have: &Cards, cost: &Cards) -> bool {
    have.iter().zip(cost).all(|(h, c)| h >= c)
}

impl State {
    pub fn deal(seed: u64, n: usize) -> Self {
        assert!(n == 3 || n == 4);
        let mut rng = Rng(seed);
        let board = Board::deal(&mut rng);
        let robber = board.terrain.iter().position(|&t| t == DESERT).unwrap();
        State {
            n, board, robber, house: [NONE; NODES], city: [false; NODES], road: [NONE; EDGES], hand: [[0; RES]; N],
            bank: [EACH; RES], dev: [[0; DEVS]; N], fresh: [0; DEVS], played: [[0; DEVS]; N], deck: DEV_CARDS,
            road_len: [0; N], longest: NONE, army: NONE, phase: Phase::Place, turn: 0, actor: 0, turns: 0, placed: 0,
            dice: [0; 2], rolled: false, dev_played: false, more: 0, discard: [0; N], give: [0; RES], get: [0; RES],
            yes: [false; N], vain: [0; N], refused: false, made: Vec::new(), sure: [[[0; RES]; N]; N], over: false, events: Vec::new(),
            quiet: false, last_house: 0, rng,
        }
    }

    /// What `seat` can't know, dealt anew: stolen cards, development cards, and all luck to come.
    pub fn redeal(&mut self, seat: usize, mut rng: Rng) {
        let mut pool: Vec<u8> = Vec::new();
        for r in 0..RES {
            let known: u8 = (0..self.n).filter(|&q| q != seat).map(|q| self.sure[seat][q][r]).sum();
            pool.extend(vec![r as u8; (EACH - self.bank[r] - self.hand[seat][r] - known) as usize]);
        }
        shuffle(&mut pool, &mut rng);
        for q in (0..self.n).filter(|&q| q != seat) {
            let (all, known) = (count(&self.hand[q]), self.sure[seat][q]);
            self.hand[q] = known;
            for _ in count(&known)..all {
                self.hand[q][pool.pop().unwrap() as usize] += 1;
            }
        }
        debug_assert!(pool.is_empty());
        // the others may have been sure of cards that this deal put elsewhere
        for (v, q) in (0..self.n).filter(|&v| v != seat).flat_map(|v| (0..self.n).map(move |q| (v, q))) {
            (0..RES).for_each(|r| self.sure[v][q][r] = self.sure[v][q][r].min(self.hand[q][r]));
        }
        let others: Vec<usize> = (0..self.n).filter(|&q| q != seat).collect();
        let sizes: Vec<(usize, u8, u8)> = others.iter().map(|&q| {
            let new = if q == self.turn { self.fresh.iter().sum() } else { 0 };
            (q, self.dev[q].iter().sum(), new)
        }).collect();
        let mut all: Vec<u8> = Vec::new();
        for k in 0..DEVS {
            let held: u8 = others.iter().map(|&q| self.dev[q][k] + if q == self.turn { self.fresh[k] } else { 0 }).sum();
            all.extend(vec![k as u8; (self.deck[k] + held) as usize]);
        }
        // nobody sits on a won game: draw again if the guess says so
        for _ in 0..50 {
            shuffle(&mut all, &mut rng);
            let mut cards = all.iter();
            for &(q, old, new) in &sizes {
                self.dev[q] = [0; DEVS];
                cards.by_ref().take(old as usize).for_each(|&k| self.dev[q][k as usize] += 1);
                if q == self.turn {
                    self.fresh = [0; DEVS];
                    cards.by_ref().take(new as usize).for_each(|&k| self.fresh[k as usize] += 1);
                }
            }
            self.deck = [0; DEVS];
            cards.for_each(|&k| self.deck[k as usize] += 1);
            if others.iter().all(|&q| self.points(q) < WIN) {
                break;
            }
        }
        self.rng = rng;
    }

    /// Other dice, and other cards from the deck, from here on.
    pub fn reseed(&mut self, rng: Rng) {
        self.rng = rng;
    }

    // ------------------------------------------------------------ questions
    /// Points that everybody sees.
    pub fn open_points(&self, p: usize) -> u8 {
        let mine = |i: usize| self.house[i] == p as u8;
        let built: u8 = (0..NODES).filter(|&i| mine(i)).map(|i| 1 + u8::from(self.city[i])).sum();
        built + 2 * u8::from(self.longest == p as u8) + 2 * u8::from(self.army == p as u8)
    }
    pub fn points(&self, p: usize) -> u8 {
        self.open_points(p) + self.dev[p][POINT] + if p == self.turn { self.fresh[POINT] } else { 0 }
    }
    pub fn built(&self, p: usize) -> (u8, u8, u8) {
        let mut b = (0, 0, 0);
        for i in (0..NODES).filter(|&i| self.house[i] == p as u8) {
            if self.city[i] { b.1 += 1 } else { b.0 += 1 }
        }
        b.2 = self.road.iter().filter(|&&q| q == p as u8).count() as u8;
        b
    }
    /// Cards for one from the bank.
    pub fn rate(&self, p: usize, r: usize) -> u8 {
        let mut best = 4;
        for (k, &e) in geo().harbor.iter().enumerate() {
            let (a, b) = geo().edge[e];
            if self.house[a] == p as u8 || self.house[b] == p as u8 {
                if self.board.harbor[k] as usize == r {
                    return 2;
                }
                if self.board.harbor[k] == ANY {
                    best = 3;
                }
            }
        }
        best
    }
    /// Empty, and so are the corners next to it.
    pub fn is_open(&self, i: usize) -> bool {
        self.house[i] == NONE && geo().node_edges[i].iter().all(|&(_, j)| self.house[j] == NONE)
    }
    pub fn has_road_at(&self, p: usize, i: usize) -> bool {
        geo().node_edges[i].iter().any(|&(e, _)| self.road[e] == p as u8)
    }
    /// Whether a road of `p` may go here: next to a building of theirs, or to a road of theirs that
    /// nobody else's building cuts off.
    pub fn road_fits(&self, p: usize, e: usize) -> bool {
        let (a, b) = geo().edge[e];
        let from = |i: usize| self.house[i] == p as u8 || (self.house[i] == NONE && self.has_road_at(p, i));
        self.road[e] == NONE && (from(a) || from(b))
    }

    /// The longest unbroken road of `p`, forks not counted.
    pub fn longest_of(&self, p: usize) -> u8 {
        self.roads().longest(p)
    }
    pub fn roads(&self) -> Roads {
        Roads { road: self.road, house: self.house }
    }

    fn can_road(&self, p: usize) -> bool {
        self.built(p).2 < ROADS && (0..EDGES).any(|e| self.road_fits(p, e))
    }

    /// Points at the end, and rank: 0 is first, players with the same share it.
    pub fn ranks(&self) -> [f64; N] {
        std::array::from_fn(|p| {
            if p >= self.n {
                return 0.0;
            }
            let key = |q: usize| (self.over && self.points(q) >= WIN && q == self.turn, self.points(q));
            let others = (0..self.n).filter(|&q| q != p);
            others.map(|q| if key(q) > key(p) { 1.0 } else if key(q) == key(p) { 0.5 } else { 0.0 }).sum()
        })
    }
    /// The win, shared by the leaders if the turn limit ends the game with several of them.
    pub fn wins(&self) -> [f64; N] {
        let ranks = self.ranks();
        let best = ranks[..self.n].iter().copied().fold(f64::MAX, f64::min);
        std::array::from_fn(|p| if p < self.n && ranks[p] == best { 1.0 / (2.0 * best + 1.0) } else { 0.0 })
    }
    /// Mostly for winning (1, and -1/(n-1) for the others), and 30% for the place, from 1 to -1, so
    /// that a player who can't win any more still has something to play for.
    /// The margin over the best of the others adds `coef` a point, for at most `clip` points.
    pub fn rewards(&self, coef: f64, clip: f64) -> [f32; N] {
        let points: [f64; N] = std::array::from_fn(|q| if q < self.n { f64::from(self.points(q)) } else { 0.0 });
        let margin = |p: usize| points[p] - (0..self.n).filter(|&q| q != p).map(|q| points[q]).fold(0.0, f64::max);
        let (ranks, wins) = (self.ranks(), self.wins());
        let last = (self.n - 1) as f64;
        std::array::from_fn(|p| {
            let win = if wins[p] == 1.0 { 1.0 } else { ((last + 1.0) * wins[p] - 1.0) / last };
            (0.7 * win + 0.3 * (1.0 - 2.0 * ranks[p] / last) + coef * margin(p).clamp(-clip, clip)) as f32
        })
    }

    pub fn is_legal(&self, a: usize) -> bool {
        if self.over {
            return false;
        }
        let p = self.actor;
        let hand = &self.hand[p];
        match self.phase {
            Phase::Place => a < A_CITY && self.is_open(a),
            Phase::Lay => (A_ROAD..A_ROBBER).contains(&a) && self.road[a - A_ROAD] == NONE && {
                let (i, j) = geo().edge[a - A_ROAD];
                i == self.last_house || j == self.last_house
            },
            Phase::Free => (A_ROAD..A_ROBBER).contains(&a) && self.road_fits(p, a - A_ROAD),
            Phase::Roll => a == A_ROLL || self.can_play(a),
            Phase::Main => {
                if a < A_CITY {
                    covers(hand, &SETTLEMENT_COST) && self.is_open(a) && self.has_road_at(p, a) && self.built(p).0 < SETTLEMENTS
                } else if a < A_ROAD {
                    covers(hand, &CITY_COST) && self.house[a - A_CITY] == p as u8 && !self.city[a - A_CITY] && self.built(p).1 < CITIES
                } else if a < A_ROBBER {
                    covers(hand, &ROAD_COST) && self.road_fits(p, a - A_ROAD) && self.built(p).2 < ROADS
                } else if a == A_BUY {
                    covers(hand, &DEV_COST) && self.deck.iter().any(|&n| n > 0)
                } else if (A_BANK..A_GIVE).contains(&a) {
                    let (give, get) = pair(a - A_BANK);
                    self.bank[get] > 0 && hand[give] >= 2 && hand[give] >= self.rate(p, give)
                } else if (A_GIVE..A_GET).contains(&a) {
                    hand[a - A_GIVE] > 0 && (0..self.n).any(|q| q != p && count(&self.hand[q]) > 0)
                } else if a >= A_QUICK {
                    let (give, get) = quick(a);
                    covers(hand, &give) && self.may_get(&get) && !self.made.contains(&(give, get))
                } else {
                    a == A_END || self.can_play(a)
                }
            }
            Phase::Discard => (A_RES..A_ROLL).contains(&a) && hand[a - A_RES] > 0,
            Phase::Robber => (A_ROBBER..A_STEAL).contains(&a) && a - A_ROBBER != self.robber,
            Phase::Steal => (A_STEAL..A_RES).contains(&a) && self.victims()[(p + 1 + a - A_STEAL) % self.n] && a - A_STEAL < self.n - 1,
            Phase::Plenty => (A_RES..A_ROLL).contains(&a) && self.bank[a - A_RES] > 0,
            Phase::Monopoly => (A_RES..A_ROLL).contains(&a),
            Phase::Offer => {
                if (A_GIVE..A_GET).contains(&a) {
                    let r = a - A_GIVE;
                    // in the order of the resources, so that there is one way to say it
                    count(&self.get) == 0 && self.give[r + 1..].iter().all(|&x| x == 0) && hand[r] > self.give[r] && count(&self.give) < SIDE
                } else if (A_GET..A_PROPOSE).contains(&a) {
                    let r = a - A_GET;
                    // everybody can work out how many of each the others hold together
                    self.give[r] == 0 && self.get[r + 1..].iter().all(|&x| x == 0) && count(&self.get) < SIDE
                        && self.get[r] < EACH - self.bank[r] - hand[r]
                } else {
                    a == A_CANCEL || (a == A_PROPOSE && count(&self.get) > 0 && !self.made.contains(&(self.give, self.get)))
                }
            }
            Phase::Answer => a == A_YES || a == A_NO,
            Phase::Pick => (A_PICK..A_END).contains(&a) && a - A_PICK < self.n - 1 && self.yes[(p + 1 + a - A_PICK) % self.n],
        }
    }
    /// Whether the others hold this much together, which everybody can work out.
    fn may_get(&self, get: &Cards) -> bool {
        (0..RES).all(|r| get[r] <= EACH - self.bank[r] - self.hand[self.actor][r])
    }
    /// What a bot may choose from: all legal actions but the long way to an offer. At most
    /// `OFFERS` a turn, and none once everybody has turned one down, so that nobody gets pestered.
    pub fn for_bots(&self, a: usize) -> bool {
        !(a >= A_QUICK && (self.refused || self.offers() == 0)) && !(self.phase == Phase::Main && (A_GIVE..A_GET).contains(&a)) && self.is_legal(a)
    }
    /// Offers that a bot may still make this turn.
    pub fn offers(&self) -> u8 {
        OFFERS.saturating_sub(self.made.len().min(255) as u8)
    }
    pub fn legal(&self) -> Vec<usize> {
        (0..N_ACTIONS).filter(|&a| self.is_legal(a)).collect()
    }

    /// The only legal action, if there is just one.
    pub fn only(&self) -> Option<usize> {
        let mut all = (0..N_ACTIONS).filter(|&a| self.is_legal(a));
        all.next().filter(|_| all.next().is_none())
    }
    /// The settlement that the next road of the setup starts from.
    pub fn last_house(&self) -> usize {
        self.last_house
    }

    fn can_play(&self, a: usize) -> bool {
        if !(A_PLAY..A_BANK).contains(&a) || self.dev_played {
            return false;
        }
        let k = a - A_PLAY;
        self.dev[self.turn][k] > 0 && match k {
            ROAD_BUILDING => self.can_road(self.turn),
            PLENTY => count(&self.bank) > 0,
            _ => true,
        }
    }

    /// Who the player can steal from, by seat.
    fn victims(&self) -> [bool; N] {
        let at = &geo().hex_nodes[self.robber];
        std::array::from_fn(|q| q < self.n && q != self.turn && count(&self.hand[q]) > 0 && at.iter().any(|&i| self.house[i] == q as u8))
    }

    // ------------------------------------------------------------ cards
    fn tell(&mut self, what: What, p: usize, a: usize, b: usize, n: u8) {
        if !self.quiet {
            self.events.push(Event { what, p: p as u8, a: a as u8, b: b as u8, n });
        }
    }

    /// `n` of resource `r` for `p`, from the bank or a player, for all to see.
    fn gain(&mut self, p: usize, r: usize, n: u8) {
        self.hand[p][r] += n;
        (0..self.n).for_each(|v| self.sure[v][p][r] += n);
    }
    fn lose(&mut self, p: usize, r: usize, n: u8) {
        self.hand[p][r] -= n;
        (0..self.n).for_each(|v| self.sure[v][p][r] = self.sure[v][p][r].saturating_sub(n));
    }
    fn from_bank(&mut self, p: usize, r: usize, n: u8) {
        self.bank[r] -= n;
        self.gain(p, r, n);
        self.tell(What::Gain, p, r, 0, n);
    }
    fn to_bank(&mut self, p: usize, r: usize, n: u8) {
        self.bank[r] += n;
        self.lose(p, r, n);
    }
    /// Everybody can tell now that `p` has these.
    fn show(&mut self, p: usize, cards: Cards) {
        for v in 0..self.n {
            (0..RES).for_each(|r| self.sure[v][p][r] = self.sure[v][p][r].max(cards[r]));
        }
    }
    fn pay(&mut self, p: usize, cost: &Cards) {
        (0..RES).for_each(|r| self.to_bank(p, r, cost[r]));
    }

    fn steal(&mut self, q: usize) {
        let p = self.turn;
        let mut k = self.rng.below(count(&self.hand[q]) as usize) as u8;
        let r = (0..RES).find(|&r| {
            let here = k < self.hand[q][r];
            k = k.wrapping_sub(self.hand[q][r]);
            here
        }).unwrap();
        for v in 0..self.n {
            let known = self.sure[v][q];
            let all = count(&known) == count(&self.hand[q]);
            let one = known.iter().filter(|&&n| n > 0).count() == 1;
            if v == p || v == q || (all && one) {
                self.sure[v][q][r] = known[r].saturating_sub(1);
                self.sure[v][p][r] += 1;
            } else {
                // it could have been any of them
                self.sure[v][q] = known.map(|n| n.saturating_sub(1));
            }
        }
        self.hand[q][r] -= 1;
        self.hand[p][r] += 1;
        self.tell(What::Steal, p, r, q, 1);
    }

    // ------------------------------------------------------------ playing
    pub fn step(&mut self, a: usize) -> Result<(), String> {
        if !self.is_legal(a) {
            return Err(format!("action {a} is illegal now ({:?})", self.phase));
        }
        self.events.clear();
        let p = self.actor;
        match self.phase {
            Phase::Place => {
                self.house[a] = p as u8;
                self.last_house = a;
                self.tell(What::House, p, a, 0, 0);
                if self.placed >= self.n {
                    let mut got = [0; RES];
                    geo().node_hexes[a].iter().filter(|&&h| self.board.terrain[h] != DESERT).for_each(|&h| got[self.board.terrain[h] as usize] += 1);
                    (0..RES).filter(|&r| got[r] > 0).for_each(|r| self.from_bank(p, r, got[r]));
                }
                self.phase = Phase::Lay;
            }
            Phase::Lay => {
                self.lay(p, a - A_ROAD);
                self.placed += 1;
                if self.placed == 2 * self.n {
                    self.begin(0);
                } else {
                    let k = self.placed;
                    self.turn = if k < self.n { k } else { 2 * self.n - 1 - k };
                    self.actor = self.turn;
                    self.phase = Phase::Place;
                }
            }
            Phase::Free => {
                self.lay(p, a - A_ROAD);
                self.more -= 1;
                if self.more == 0 || !self.can_road(p) {
                    self.resume();
                }
            }
            Phase::Roll if a == A_ROLL => self.roll(),
            Phase::Roll | Phase::Main => self.act(p, a),
            Phase::Discard => {
                self.to_bank(p, a - A_RES, 1);
                self.tell(What::Discard, p, a - A_RES, 0, 1);
                self.discard[p] -= 1;
                self.ask_discard();
            }
            Phase::Robber => {
                self.robber = a - A_ROBBER;
                self.tell(What::Robber, p, self.robber, 0, 0);
                let who: Vec<usize> = (0..self.n).filter(|&q| self.victims()[q]).collect();
                match who[..] {
                    [] => self.resume(),
                    [q] => {
                        self.steal(q);
                        self.resume();
                    }
                    _ => self.phase = Phase::Steal,
                }
            }
            Phase::Steal => {
                self.steal((p + 1 + a - A_STEAL) % self.n);
                self.resume();
            }
            Phase::Plenty => {
                self.from_bank(p, a - A_RES, 1);
                self.more -= 1;
                if self.more == 0 || count(&self.bank) == 0 {
                    self.resume();
                }
            }
            Phase::Monopoly => {
                let r = a - A_RES;
                for q in (0..self.n).filter(|&q| q != p) {
                    let n = self.hand[q][r];
                    self.lose(q, r, n);
                    self.gain(p, r, n);
                    self.tell(What::Monopoly, p, r, q, n);
                }
                self.resume();
            }
            Phase::Offer => match a {
                A_CANCEL => {
                    self.phase = Phase::Main;
                }
                A_PROPOSE => self.propose(p),
                _ if a < A_GET => self.give[a - A_GIVE] += 1,
                _ => self.get[a - A_GET] += 1,
            },
            Phase::Answer => {
                self.yes[p] = a == A_YES;
                if a == A_YES {
                    self.show(p, self.get);
                }
                self.tell(if a == A_YES { What::Yes } else { What::No }, p, 0, 0, 0);
                self.ask_next();
            }
            Phase::Pick => self.swap((p + 1 + a - A_PICK) % self.n),
        }
        // on one's own turn only, whenever it happens
        if self.turns > 0 && !self.over && self.points(self.turn) >= WIN {
            self.over = true;
            self.tell(What::Win, self.turn, 0, 0, self.points(self.turn));
        }
        Ok(())
    }

    fn act(&mut self, p: usize, a: usize) {
        if a < A_CITY {
            self.pay(p, &SETTLEMENT_COST);
            self.house[a] = p as u8;
            self.tell(What::House, p, a, 0, 0);
            // it may cut somebody's road
            for q in 0..self.n {
                self.road_len[q] = self.longest_of(q);
            }
            self.award_road();
        } else if a < A_ROAD {
            self.pay(p, &CITY_COST);
            self.city[a - A_CITY] = true;
            self.tell(What::City, p, a - A_CITY, 0, 0);
        } else if a < A_ROBBER {
            self.pay(p, &ROAD_COST);
            self.lay(p, a - A_ROAD);
        } else if a == A_BUY {
            self.pay(p, &DEV_COST);
            let mut n = self.rng.below(self.deck.iter().map(|&n| n as usize).sum());
            let k = (0..DEVS).find(|&k| {
                let here = n < self.deck[k] as usize;
                n = n.wrapping_sub(self.deck[k] as usize);
                here
            }).unwrap();
            self.deck[k] -= 1;
            self.fresh[k] += 1;
            self.tell(What::Buy, p, k, 0, 1);
        } else if a < A_BANK {
            let k = a - A_PLAY;
            self.dev[p][k] -= 1;
            self.played[p][k] += 1;
            self.dev_played = true;
            self.tell(What::Play, p, k, 0, 1);
            self.phase = match k {
                KNIGHT => {
                    let most = if self.army == NONE { 2 } else { self.played[self.army as usize][KNIGHT] };
                    if self.played[p][KNIGHT] > most && self.army != p as u8 {
                        self.army = p as u8;
                        self.tell(What::LargestArmy, p, 0, 0, self.played[p][KNIGHT]);
                    }
                    Phase::Robber
                }
                ROAD_BUILDING => Phase::Free,
                PLENTY => Phase::Plenty,
                _ => Phase::Monopoly,
            };
            self.more = 2;
        } else if a < A_GIVE {
            let (give, get) = pair(a - A_BANK);
            let n = self.rate(p, give);
            self.to_bank(p, give, n);
            self.bank[get] -= 1;
            self.gain(p, get, 1);
            self.tell(What::Bank, p, give, get, n);
        } else if a < A_GET {
            (self.give, self.get) = ([0; RES], [0; RES]);
            self.give[a - A_GIVE] = 1;
            self.phase = Phase::Offer;
        } else if a >= A_QUICK {
            (self.give, self.get) = quick(a);
            self.propose(p);
        } else {
            for k in 0..DEVS {
                self.dev[p][k] += std::mem::take(&mut self.fresh[k]);
            }
            if self.turns == TURNS {
                self.over = true;
            } else {
                self.begin((p + 1) % self.n);
            }
        }
    }

    fn begin(&mut self, p: usize) {
        self.turns += 1;
        (self.turn, self.actor, self.phase) = (p, p, Phase::Roll);
        (self.rolled, self.dev_played) = (false, false);
        self.made.clear();
        self.refused = false;
    }

    /// Back to where the turn was.
    fn resume(&mut self) {
        self.actor = self.turn;
        self.more = 0;
        self.phase = if self.rolled { Phase::Main } else { Phase::Roll };
    }

    fn lay(&mut self, p: usize, e: usize) {
        self.road[e] = p as u8;
        self.tell(What::Road, p, e, 0, 0);
        self.road_len[p] = self.longest_of(p);
        self.award_road();
    }

    /// Who has the longest road now: its holder on a tie, and nobody if others tie for it.
    fn award_road(&mut self) {
        let most = *self.road_len[..self.n].iter().max().unwrap();
        let first: Vec<usize> = (0..self.n).filter(|&q| self.road_len[q] == most).collect();
        if self.longest != NONE && most >= 5 && first.contains(&(self.longest as usize)) {
            return;
        }
        let now = if most >= 5 && first.len() == 1 { first[0] as u8 } else { NONE };
        if now != self.longest {
            let was = std::mem::replace(&mut self.longest, now);
            if now != NONE {
                self.tell(What::LongestRoad, now as usize, 0, 0, most);
            } else {
                self.tell(What::RoadLost, was as usize, 0, 0, 0);
            }
        }
    }

    fn roll(&mut self) {
        self.dice = [0; 2].map(|_| 1 + self.rng.below(6) as u8);
        self.rolled = true;
        let sum = self.dice[0] + self.dice[1];
        self.tell(What::Roll, self.turn, self.dice[0] as usize, self.dice[1] as usize, sum);
        if sum == 7 {
            self.discard = std::array::from_fn(|q| {
                let n = count(&self.hand[q]);
                if n > 7 { n / 2 } else { 0 }
            });
            self.ask_discard();
            return;
        }
        let mut due = [[0u8; RES]; N];
        for h in (0..HEXES).filter(|&h| self.board.token[h] == sum && h != self.robber) {
            for &i in geo().hex_nodes[h].iter().filter(|&&i| self.house[i] != NONE) {
                due[self.house[i] as usize][self.board.terrain[h] as usize] += 1 + u8::from(self.city[i]);
            }
        }
        for r in 0..RES {
            let who: Vec<usize> = (0..self.n).filter(|&q| due[q][r] > 0).collect();
            let all: u8 = who.iter().map(|&q| due[q][r]).sum();
            if all > self.bank[r] {
                self.tell(What::Short, self.turn, r, 0, 0);
                if who.len() > 1 {
                    continue;
                }
            }
            for q in who {
                let n = due[q][r].min(self.bank[r]);
                if n > 0 {
                    self.from_bank(q, r, n);
                }
            }
        }
        self.phase = Phase::Main;
    }

    /// The next player with cards to discard, from the one whose turn it is; then the robber.
    fn ask_discard(&mut self) {
        let next = (0..self.n).map(|k| (self.turn + k) % self.n).find(|&q| self.discard[q] > 0);
        self.actor = next.unwrap_or(self.turn);
        self.phase = if next.is_some() { Phase::Discard } else { Phase::Robber };
    }

    /// The offer goes to the next player, and those who can't pay say no by themselves; after the
    /// last one, it is settled.
    fn ask_next(&mut self) {
        let next = (self.actor + self.n - self.turn) % self.n + 1;
        for k in next..self.n {
            let q = (self.turn + k) % self.n;
            if covers(&self.hand[q], &self.get) {
                self.actor = q;
                self.phase = Phase::Answer;
                return;
            }
            self.tell(What::No, q, 0, 0, 0);
        }
        self.actor = self.turn;
        let said: Vec<usize> = (0..self.n).filter(|&q| self.yes[q]).collect();
        match said[..] {
            [] => {
                self.vain[self.turn] += 1;
                self.refused = true;
                self.phase = Phase::Main;
            }
            [q] => self.swap(q),
            _ => self.phase = Phase::Pick,
        }
    }

    fn propose(&mut self, p: usize) {
        self.made.push((self.give, self.get));
        self.show(p, self.give);
        self.yes = [false; N];
        self.tell(What::Offer, p, 0, 0, 0);
        self.ask_next();
    }

    fn swap(&mut self, q: usize) {
        let (p, give, get) = (self.turn, self.give, self.get);
        for r in 0..RES {
            self.lose(p, r, give[r]);
            self.lose(q, r, get[r]);
            self.gain(q, r, give[r]);
            self.gain(p, r, get[r]);
        }
        self.tell(What::Deal, p, q, 0, 0);
        self.phase = Phase::Main;
    }

    #[cfg(test)]
    pub fn lay_for_test(&mut self, p: usize, e: usize) {
        self.lay(p, e);
    }
    #[cfg(test)]
    pub fn award_for_test(&mut self) {
        self.award_road();
    }
}
