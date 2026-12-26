//! The rules, for two to four players.
//!
//! Each has a deck of their own, at first 7 Coppers and 3 Estates, and a hand of five. A turn:
//!
//! 1. **Actions.** You have 1 action. Playing an action card uses one and does what it says.
//! 2. **Buys.** Your treasures turn into coins. You have 1 buy: a card from the supply that you
//!    can pay for, which goes to your discard pile. Coins don't keep.
//! 3. **Clean-up.** Discard your hand and what you played, and draw five cards. An empty deck is
//!    made anew from the discard pile, whenever a card is needed from it.
//!
//! The game ends after a turn that leaves no Province, or three piles of the supply empty. Most
//! points win; if even, whoever had fewer turns, and otherwise those players share the win.
//!
//! Three things are done for the player, as they are never worth deciding: all treasures are
//! played, the action phase ends when nothing can be played, and a choice with one answer is made.
//! In training, a game that goes on for `TURNS` turns each is stopped and counted, so that every
//! game ends. A game on the site (`endless`) has no such limit, as the real one has none.
//!
//! What anyone gains, plays, trashes or shows is open. Hands and decks aren't, and neither are
//! the cards someone still held at clean-up (`Seat::unseen`). As nobody knows the order of a
//! deck, it is kept as counts and a card is drawn at random when it is needed, apart from the
//! cards that were put on top (`Seat::top`).
//!
//! A card that makes somebody choose sets the `phase` and who is `asked`. What is still to be
//! done after that waits in `todo`, the next last: with a Throne Room that can be a whole pile.
//! An attack first asks everyone else who holds a Moat, and then hits the others one by one,
//! both in turn order.

use crate::cards::*;
use crate::rng::Rng;

/// Players: from two to this many.
pub const MOST: usize = 4;
pub const HAND: usize = 5;
pub const TURNS: u16 = 80;

pub const PLAY: usize = 0;
pub const BUY: usize = KINDS;
/// The answer to what a card asks (every phase but `Action` and `Buy`).
pub const CHOOSE: usize = 2 * KINDS;
/// End the phase, or choose nothing (more).
pub const DONE: usize = 3 * KINDS;
pub const N_ACTIONS: usize = DONE + 1;

pub type Pile = [u8; KINDS];

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum Phase {
    Action,
    Buy,
    /// Discard any number, one by one.
    Cellar,
    /// Trash up to `left` more.
    Chapel,
    /// Another player: show a Moat?
    React,
    Harbinger,
    /// Play the card it turned up?
    Vassal,
    /// Workshop and Remodel: gain a card up to `limit`.
    Gain,
    /// Another player: which victory card to put back.
    Bureaucrat,
    /// Another player: discard `left` more.
    Militia,
    Moneylender,
    /// Discard `left` more.
    Poacher,
    /// Which card to trash.
    Remodel,
    Throne,
    /// Another player: which treasure to lose.
    Bandit,
    /// Keep the action just drawn (or DONE: set it aside)?
    Library,
    /// Which treasure to trash.
    Mine,
    /// Gain a treasure up to `limit` into the hand.
    MineGain,
    SentryTrash,
    SentryDiscard,
    /// Which of the two goes on top.
    SentryOrder,
    /// Gain a card up to `limit` into the hand.
    ArtisanGain,
    /// Which card goes on the deck.
    ArtisanPut,
}
pub const PHASES: usize = 23;

/// Something still to be done.
#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum Task {
    /// Play a card that is already on the table.
    Play(u8),
    /// Ask this seat whether to show a Moat against it.
    React(u8, u8),
    /// What it does, once Moats were shown or not.
    Effect(u8),
    /// What an attack does to this seat.
    Hit(u8, u8),
    Library,
    Artisan,
    /// This seat discards the cards that a Bandit turned up and that weren't trashed.
    Bandit(u8),
}

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum What {
    Turn,
    Play,
    Draw,
    Actions,
    Buys,
    Coins,
    /// A treasure played.
    Pay,
    Buy,
    Gain,
    /// Gained into the hand, and onto the deck.
    Fetch,
    Ontop,
    Trash,
    Discard,
    /// From the hand, or back, onto the deck.
    Topdeck,
    /// From the discard pile onto the deck.
    Recall,
    Reveal,
    Moat,
    Aside,
    Look,
    Cleanup,
    Shuffle,
}

#[derive(Clone, Copy, Debug)]
pub struct Event {
    pub what: What,
    pub p: u8,
    pub card: Option<u8>,
    pub n: u8,
    /// The others know that it happened, but not which card.
    pub secret: bool,
}

#[derive(Clone)]
pub struct Seat {
    pub hand: Pile,
    /// The draw pile, without `top`.
    pub deck: Pile,
    /// Put on the draw pile, the last one is drawn first; and whether everyone saw it.
    pub top: Vec<(u8, bool)>,
    pub discard: Pile,
    /// Those in the discard pile that nobody else has seen go there.
    pub unseen: Pile,
    pub played: Pile,
    /// Set aside while drawing with a Library.
    pub aside: Pile,
    pub turns: u16,
}

impl Seat {
    pub fn new() -> Self {
        let none = [0; KINDS];
        Seat { hand: none, deck: none, top: Vec::new(), discard: none, unseen: none, played: none, aside: none, turns: 0 }
    }
    pub fn deck_size(&self) -> usize {
        size(&self.deck) + self.top.len()
    }
}

pub fn size(p: &Pile) -> usize {
    p.iter().map(|&n| n as usize).sum()
}

#[derive(Clone)]
pub struct State {
    pub seats: Vec<Seat>,
    pub supply: Pile,
    /// The kinds that are in this game.
    pub kinds: [bool; KINDS],
    pub trash: Pile,
    /// Whose turn it is, and who decides now.
    pub turn: usize,
    pub asked: usize,
    pub phase: Phase,
    pub actions: u8,
    pub buys: u8,
    pub coins: u8,
    /// Merchants played this turn.
    pub merchants: u8,
    pub left: u8,
    pub limit: u8,
    /// Cards turned up by the last effect: a Sentry's, a Library's, a Bandit's victim's, or a
    /// Vassal's (which is in the discard pile already, so it isn't counted again).
    pub look: Pile,
    /// Who showed a Moat against the attack going on, a bit for each seat.
    pub shielded: u8,
    pub todo: Vec<Task>,
    pub over: bool,
    /// What the last action did, unless `quiet`.
    pub events: Vec<Event>,
    pub quiet: bool,
    /// Not stopped after `TURNS` turns.
    pub endless: bool,
    rng: Rng,
}

/// Points of everything somebody owns: (printed on cards, from Gardens).
pub fn points(all: &Pile) -> (i32, i32) {
    let plain = (0..KINDS).map(|k| i32::from(all[k]) * i32::from(CARDS[k].vp)).sum();
    (plain, i32::from(all[GARDENS]) * (size(all) as i32 / 10))
}

impl State {
    pub fn deal(seed: u64, players: usize) -> Self {
        let mut rng = Rng(seed);
        let mut pool: Vec<usize> = (BASIC..KINDS).collect();
        let picked = (0..KINGDOM).map(|_| pool.swap_remove(rng.below(pool.len()))).collect::<Vec<_>>();
        Self::with_kingdom(&picked, players, rng)
    }

    /// A deal for training that starts later in the story: the players already own a few more
    /// cards, about as many each, and may lack some Coppers and Estates. In a third of these deals they
    /// have the same ones. In the others they differ, and that is how self-play finds out which
    /// cards are worth having; without it, it settles on a few kinds and never learns the rest.
    pub fn deal_varied(seed: u64, players: usize) -> Self {
        let mut s = Self::deal(seed, players);
        let offer: Vec<usize> = (BASIC..KINDS).filter(|&k| s.kinds[k] && k != GARDENS).collect();
        let same = s.rng.below(3) == 0;
        let (n, gone) = (1 + s.rng.below(6), s.rng.below(6));
        for p in 0..players {
            s.seats[p] = if p > 0 && same { s.seats[0].clone() } else { Seat::new() };
            let mut deck: Pile = [0; KINDS];
            if p == 0 || !same {
                (deck[COPPER], deck[ESTATE]) = (7, 3);
                // a deck that somebody has trashed from
                for _ in 0..gone {
                    let k = if s.rng.below(2) == 0 { ESTATE } else { COPPER };
                    deck[k] = deck[k].saturating_sub(1);
                }
                for _ in 0..n {
                    let k = match s.rng.below(10) {
                        0..=1 => SILVER,
                        2 => GOLD,
                        _ => offer[s.rng.below(offer.len())],
                    };
                    deck[k] += 1;
                }
                s.seats[p].deck = deck;
            }
        }
        for k in SILVER..KINDS {
            let used: u8 = s.seats.iter().map(|q| q.deck[k]).sum();
            if k != ESTATE {
                s.supply[k] = s.supply[k].saturating_sub(used);
            }
        }
        s.begin()
    }

    pub fn with_kingdom(kingdom: &[usize], players: usize, rng: Rng) -> Self {
        let kinds: [bool; KINDS] = std::array::from_fn(|k| k < BASIC || kingdom.contains(&k));
        let supply = std::array::from_fn(|k| match k {
            _ if !kinds[k] => 0,
            COPPER => CARDS[k].pile - 7 * players as u8,        // those in the first decks
            CURSE => CARDS[k].pile * (players as u8 - 1),
            _ if is(k, Type::Victory) && players > 2 => 12,
            _ => CARDS[k].pile,
        });
        let mut seat = Seat::new();
        (seat.deck[COPPER], seat.deck[ESTATE]) = (7, 3);
        State {
            seats: vec![seat; players], supply, kinds, trash: [0; KINDS], turn: 0, asked: 0, phase: Phase::Action, actions: 1, buys: 1,
            coins: 0, merchants: 0, left: 0, limit: 0, look: [0; KINDS], shielded: 0, todo: Vec::new(), over: false,
            events: Vec::new(), quiet: true, endless: false, rng,
        }.begin()
    }

    /// Everyone draws a hand, and the first turn starts.
    fn begin(mut self) -> Self {
        self.quiet = true;
        (self.phase, self.coins, self.turn, self.asked) = (Phase::Action, 0, 0, 0);
        (0..self.seats.len()).for_each(|p| self.draw(p, HAND));
        self.settle();
        self.quiet = false;
        self
    }

    /// Everyone but `p`, in turn order.
    pub fn others(&self, p: usize) -> impl DoubleEndedIterator<Item = usize> + use<> {
        let n = self.seats.len();
        (1..n).map(move |i| (p + i) % n)
    }

    pub fn empty_piles(&self) -> usize {
        (0..KINDS).filter(|&k| self.kinds[k] && self.supply[k] == 0).count()
    }

    /// Coins that the treasures in a seat's hand are worth.
    pub fn treasure(&self, p: usize) -> u8 {
        (0..KINDS).filter(|&k| is(k, Type::Treasure)).map(|k| self.seats[p].hand[k] * CARDS[k].coins).sum()
    }

    fn in_supply(&self, k: usize, most: u8) -> bool {
        self.supply[k] > 0 && CARDS[k].cost <= most
    }

    pub fn is_legal(&self, a: usize) -> bool {
        if self.over || a >= N_ACTIONS {
            return false;
        }
        let hand = &self.seats[self.asked].hand;
        if a == DONE {
            // the cards that say "you can", and any number
            return match self.phase {
                Phase::Action | Phase::Buy | Phase::Cellar | Phase::Chapel | Phase::React | Phase::Harbinger | Phase::Vassal
                | Phase::Moneylender | Phase::Throne | Phase::Library | Phase::Mine | Phase::SentryTrash | Phase::SentryDiscard => true,
                // nothing there to choose
                _ => !(CHOOSE..DONE).any(|a| self.is_legal(a)),
            };
        }
        let (group, k) = (a / KINDS * KINDS, a % KINDS);
        match self.phase {
            Phase::Action => group == PLAY && self.actions > 0 && hand[k] > 0 && is(k, Type::Action),
            Phase::Buy => group == BUY && self.buys > 0 && self.in_supply(k, self.coins),
            _ if group != CHOOSE => false,
            Phase::Cellar | Phase::Chapel | Phase::Militia | Phase::Poacher | Phase::Remodel | Phase::ArtisanPut => hand[k] > 0,
            Phase::React => k == MOAT,
            Phase::Harbinger => self.seats[self.asked].discard[k] > 0,
            Phase::Gain | Phase::ArtisanGain => self.in_supply(k, self.limit),
            Phase::MineGain => is(k, Type::Treasure) && self.in_supply(k, self.limit),
            Phase::Bureaucrat => hand[k] > 0 && is(k, Type::Victory),
            Phase::Moneylender => k == COPPER && hand[k] > 0,
            Phase::Throne => hand[k] > 0 && is(k, Type::Action),
            Phase::Mine => hand[k] > 0 && is(k, Type::Treasure),
            Phase::Bandit => self.look[k] > 0 && is(k, Type::Treasure) && k != COPPER,
            Phase::Vassal | Phase::Library | Phase::SentryTrash | Phase::SentryDiscard | Phase::SentryOrder => self.look[k] > 0,
        }
    }

    pub fn legal(&self) -> Vec<usize> {
        (0..N_ACTIONS).filter(|&a| self.is_legal(a)).collect()
    }

    fn say(&mut self, what: What, p: usize, card: Option<usize>, n: usize, secret: bool) {
        if !self.quiet {
            self.events.push(Event { what, p: p as u8, card: card.map(|k| k as u8), n: n as u8, secret });
        }
    }

    /// The next card of a deck, or None if deck and discard pile are both empty.
    fn next_card(&mut self, p: usize) -> Option<usize> {
        if let Some((k, _)) = self.seats[p].top.pop() {
            return Some(k as usize);
        }
        if size(&self.seats[p].deck) == 0 {
            if size(&self.seats[p].discard) == 0 {
                return None;
            }
            self.seats[p].deck = take(&mut self.seats[p].discard);
            self.seats[p].unseen = [0; KINDS];
            self.say(What::Shuffle, p, None, 1, false);
        }
        let k = pick(&self.seats[p].deck, &mut self.rng);
        self.seats[p].deck[k] -= 1;
        Some(k)
    }

    fn draw(&mut self, p: usize, n: usize) {
        for _ in 0..n {
            let Some(k) = self.next_card(p) else { return };
            self.seats[p].hand[k] += 1;
            self.say(What::Draw, p, Some(k), 1, true);
        }
    }

    fn earn(&mut self, n: u8) {
        self.coins = self.coins.saturating_add(n);
        self.say(What::Coins, self.turn, None, n as usize, false);
    }

    /// A card from the supply, if there is one: to the discard pile, into the hand or onto the deck.
    fn gain(&mut self, p: usize, k: usize, to: What) {
        if self.supply[k] == 0 {
            return;
        }
        self.supply[k] -= 1;
        let q = &mut self.seats[p];
        match to {
            What::Fetch => q.hand[k] += 1,
            What::Ontop => q.top.push((k as u8, true)),
            _ => q.discard[k] += 1,
        }
        self.say(to, p, Some(k), 1, false);
    }

    fn discard(&mut self, p: usize, k: usize, n: u8) {
        self.seats[p].discard[k] += n;
        self.say(What::Discard, p, Some(k), n as usize, false);
    }

    fn trash(&mut self, p: usize, k: usize) {
        self.trash[k] += 1;
        self.say(What::Trash, p, Some(k), 1, false);
    }

    fn ask(&mut self, phase: Phase, who: usize) {
        (self.phase, self.asked) = (phase, who);
    }

    pub fn step(&mut self, a: usize) -> Result<(), String> {
        if !self.is_legal(a) {
            return Err(format!("illegal action {a} in phase {:?}", self.phase));
        }
        self.events.clear();
        self.apply(a);
        self.settle();
        Ok(())
    }

    /// Go on while there is nothing to decide.
    fn settle(&mut self) {
        while !self.over {
            let mut all = (0..N_ACTIONS).filter(|&a| self.is_legal(a));
            let (Some(a), None) = (all.next(), all.next()) else { return };
            self.apply(a);
        }
    }

    fn apply(&mut self, a: usize) {
        let (p, q) = (self.turn, self.asked);
        let (k, done) = (a % KINDS, a == DONE);
        match self.phase {
            Phase::Action if done => return self.pay(),
            Phase::Action => {
                self.actions -= 1;
                self.put_down(k);
                self.todo.push(Task::Play(k as u8));
            }
            Phase::Buy if done => return self.clean_up(),
            Phase::Buy => {
                self.coins -= CARDS[k].cost;
                self.buys -= 1;
                return self.gain(p, k, What::Buy);
            }
            Phase::Cellar if done => self.draw(p, self.left as usize),
            Phase::Cellar => {
                self.seats[p].hand[k] -= 1;
                self.discard(p, k, 1);
                self.left += 1;
                return;                        // `settle` ends it when the hand is empty
            }
            Phase::Chapel if !done => {
                self.seats[p].hand[k] -= 1;
                self.trash(p, k);
                self.left -= 1;
                if self.left > 0 {
                    return;
                }
            }
            Phase::React => {
                if !done {
                    self.shielded |= 1 << q;
                    self.say(What::Moat, q, Some(MOAT), 1, false);
                }
            }
            Phase::Harbinger if !done => {
                let me = &mut self.seats[p];
                me.discard[k] -= 1;
                me.unseen[k] = me.unseen[k].min(me.discard[k]);
                me.top.push((k as u8, true));
                self.say(What::Recall, p, Some(k), 1, false);
            }
            Phase::Vassal => {
                self.look = [0; KINDS];
                if !done {
                    self.seats[p].discard[k] -= 1;
                    self.seats[p].hand[k] += 1;
                    self.put_down(k);
                    self.todo.push(Task::Play(k as u8));
                }
            }
            Phase::Gain if !done => self.gain(p, k, What::Gain),
            Phase::MineGain | Phase::ArtisanGain if !done => self.gain(p, k, What::Fetch),
            Phase::Bureaucrat if !done => {
                self.seats[q].hand[k] -= 1;
                self.seats[q].top.push((k as u8, true));
                self.say(What::Topdeck, q, Some(k), 1, false);
            }
            Phase::Militia | Phase::Poacher if !done => {
                self.seats[q].hand[k] -= 1;
                self.discard(q, k, 1);
                self.left -= 1;
                if self.left > 0 {
                    return;
                }
            }
            Phase::Moneylender if !done => {
                self.seats[p].hand[k] -= 1;
                self.trash(p, k);
                self.earn(3);
            }
            Phase::Remodel | Phase::Mine if !done => {
                self.seats[p].hand[k] -= 1;
                self.trash(p, k);
                let mine = self.phase == Phase::Mine;
                self.limit = CARDS[k].cost + if mine { 3 } else { 2 };
                return self.ask(if mine { Phase::MineGain } else { Phase::Gain }, p);
            }
            Phase::Throne if !done => {
                self.put_down(k);
                self.todo.extend([Task::Play(k as u8); 2]);
            }
            Phase::Bandit if !done => {
                self.look[k] -= 1;
                self.trash(q, k);
            }
            Phase::Library => {
                let k = first(&self.look);
                self.look = [0; KINDS];
                if done {
                    self.seats[p].aside[k] += 1;
                    self.say(What::Aside, p, Some(k), 1, false);
                } else {
                    self.seats[p].hand[k] += 1;
                    self.say(What::Draw, p, Some(k), 1, true);
                }
            }
            Phase::SentryTrash | Phase::SentryDiscard if !done => {
                self.look[k] -= 1;
                if self.phase == Phase::SentryTrash { self.trash(p, k) } else { self.discard(p, k, 1) }
                if size(&self.look) > 0 {
                    return;
                }
            }
            Phase::SentryTrash => return self.ask(Phase::SentryDiscard, p),
            Phase::SentryDiscard if self.look.iter().filter(|&&n| n > 0).count() > 1 => return self.ask(Phase::SentryOrder, p),
            Phase::SentryDiscard | Phase::SentryOrder => {
                // the chosen one last, so that it is drawn first
                let top = if done { first(&self.look) } else { k };
                self.look[top] -= 1;
                let mut back: Vec<usize> = (0..KINDS).filter(|&k| self.look[k] > 0).collect();
                back.push(top);
                self.look = [0; KINDS];
                for k in back {
                    self.seats[p].top.push((k as u8, false));
                    self.say(What::Topdeck, p, Some(k), 1, true);
                }
            }
            Phase::ArtisanPut if !done => {
                self.seats[p].hand[k] -= 1;
                self.seats[p].top.push((k as u8, false));
                self.say(What::Topdeck, p, Some(k), 1, true);
            }
            _ => {}                            // chose nothing
        }
        self.run();
    }

    /// Do what is left to do, until somebody has to choose or nothing is left.
    fn run(&mut self) {
        let p = self.turn;
        self.ask(Phase::Action, p);
        (self.left, self.limit) = (0, 0);
        while self.phase == Phase::Action {
            let Some(task) = self.todo.pop() else { return };
            match task {
                Task::Play(k) => {
                    self.shielded = 0;
                    self.say(What::Play, p, Some(k as usize), 1, false);
                    if CARDS[k as usize].attack {
                        self.todo.push(Task::Effect(k));
                        for q in self.others(p).rev().filter(|&q| self.seats[q].hand[MOAT] > 0) {
                            self.todo.push(Task::React(k, q as u8));
                        }
                    } else {
                        self.effect(k as usize);
                    }
                }
                Task::React(_, q) => self.ask(Phase::React, q as usize),
                Task::Effect(k) => self.effect(k as usize),
                Task::Hit(k, q) => self.hit(k as usize, q as usize),
                Task::Library => self.library(),
                Task::Artisan => {
                    if size(&self.seats[p].hand) > 0 {
                        self.ask(Phase::ArtisanPut, p);
                    }
                }
                Task::Bandit(q) => {
                    let rest = take(&mut self.look);
                    (0..KINDS).filter(|&k| rest[k] > 0).for_each(|k| self.discard(q as usize, k, rest[k]));
                }
            }
        }
    }

    /// An action card from the hand to the table.
    fn put_down(&mut self, k: usize) {
        let p = self.turn;
        self.seats[p].hand[k] -= 1;
        self.seats[p].played[k] += 1;
    }

    fn effect(&mut self, k: usize) {
        let (p, c) = (self.turn, &CARDS[k]);
        self.draw(p, c.cards as usize);
        for (what, n) in [(What::Actions, c.actions), (What::Buys, c.buys)] {
            if n > 0 {
                self.say(what, p, None, n as usize, false);
            }
        }
        self.actions += c.actions;
        self.buys += c.buys;
        if c.coins > 0 {
            self.earn(c.coins);
        }
        let hand = size(&self.seats[p].hand);
        match k {
            CELLAR if hand > 0 => self.ask(Phase::Cellar, p),
            CHAPEL if hand > 0 => {
                self.left = 4;
                self.ask(Phase::Chapel, p);
            }
            HARBINGER if size(&self.seats[p].discard) > 0 => self.ask(Phase::Harbinger, p),
            MERCHANT => self.merchants += 1,
            VASSAL => {
                if let Some(b) = self.next_card(p) {
                    self.discard(p, b, 1);
                    if is(b, Type::Action) {
                        self.look[b] = 1;
                        self.ask(Phase::Vassal, p);
                    }
                }
            }
            WORKSHOP => {
                self.limit = 4;
                self.ask(Phase::Gain, p);
            }
            BUREAUCRAT => self.gain(p, SILVER, What::Ontop),
            MONEYLENDER if self.seats[p].hand[COPPER] > 0 => self.ask(Phase::Moneylender, p),
            POACHER => {
                let n = self.empty_piles().min(hand);
                if n > 0 {
                    self.left = n as u8;
                    self.ask(Phase::Poacher, p);
                }
            }
            REMODEL if hand > 0 => self.ask(Phase::Remodel, p),
            THRONE_ROOM => self.ask(Phase::Throne, p),
            BANDIT => self.gain(p, GOLD, What::Gain),
            COUNCIL_ROOM => self.others(p).for_each(|q| self.draw(q, 1)),
            LIBRARY => self.library(),
            MINE => self.ask(Phase::Mine, p),
            SENTRY => {
                for _ in 0..2 {
                    if let Some(b) = self.next_card(p) {
                        self.look[b] += 1;
                        self.say(What::Look, p, Some(b), 1, true);
                    }
                }
                if size(&self.look) > 0 {
                    self.ask(Phase::SentryTrash, p);
                }
            }
            ARTISAN => {
                self.limit = 5;
                self.todo.push(Task::Artisan);
                self.ask(Phase::ArtisanGain, p);
            }
            _ => {}
        }
        if c.attack {
            for q in self.others(p).rev().filter(|&q| self.shielded & 1 << q == 0) {
                self.todo.push(Task::Hit(k as u8, q as u8));
            }
        }
    }

    /// What an attack does to a seat.
    fn hit(&mut self, k: usize, q: usize) {
        let hand = self.seats[q].hand;
        match k {
            BUREAUCRAT if (0..KINDS).any(|b| hand[b] > 0 && is(b, Type::Victory)) => self.ask(Phase::Bureaucrat, q),
            BUREAUCRAT => (0..KINDS).filter(|&b| hand[b] > 0).for_each(|b| self.say(What::Reveal, q, Some(b), hand[b] as usize, false)),
            MILITIA if size(&hand) > 3 => {
                self.left = size(&hand) as u8 - 3;
                self.ask(Phase::Militia, q);
            }
            BANDIT => {
                for _ in 0..2 {
                    if let Some(b) = self.next_card(q) {
                        self.look[b] += 1;
                        self.say(What::Reveal, q, Some(b), 1, false);
                    }
                }
                self.todo.push(Task::Bandit(q as u8));
                if self.look[SILVER] + self.look[GOLD] > 0 {
                    self.ask(Phase::Bandit, q);
                }
            }
            WITCH => self.gain(q, CURSE, What::Gain),
            _ => {}
        }
    }

    fn library(&mut self) {
        let p = self.turn;
        while size(&self.seats[p].hand) < 7 {
            let Some(k) = self.next_card(p) else { break };
            if is(k, Type::Action) {
                self.look[k] = 1;
                self.todo.push(Task::Library);
                return self.ask(Phase::Library, p);
            }
            self.seats[p].hand[k] += 1;
            self.say(What::Draw, p, Some(k), 1, true);
        }
        let aside = take(&mut self.seats[p].aside);
        (0..KINDS).filter(|&k| aside[k] > 0).for_each(|k| self.discard(p, k, aside[k]));
    }

    /// The buy phase starts: play all treasures.
    fn pay(&mut self) {
        let p = self.turn;
        self.phase = Phase::Buy;
        let mut coins = self.treasure(p);
        if self.seats[p].hand[SILVER] > 0 {
            coins += self.merchants;
        }
        for k in (0..KINDS).filter(|&k| is(k, Type::Treasure)) {
            let n = std::mem::take(&mut self.seats[p].hand[k]);
            self.seats[p].played[k] += n;
            if n > 0 {
                self.say(What::Pay, p, Some(k), n as usize, false);
            }
        }
        self.coins = self.coins.saturating_add(coins);
    }

    /// The end of a turn, and the start of the next player's.
    fn clean_up(&mut self) {
        let p = self.turn;
        let me = &mut self.seats[p];
        let (hand, played) = (take(&mut me.hand), take(&mut me.played));
        for k in 0..KINDS {
            me.discard[k] += hand[k] + played[k];
            me.unseen[k] += hand[k];
        }
        me.turns += 1;
        self.say(What::Cleanup, p, None, 1, false);
        self.draw(p, HAND);
        (self.actions, self.buys, self.coins, self.merchants) = (1, 1, 0, 0);
        if self.supply[PROVINCE] == 0 || self.empty_piles() >= 3 || (!self.endless && self.seats.iter().all(|q| q.turns >= TURNS)) {
            self.over = true;
            return;
        }
        self.turn = (p + 1) % self.seats.len();
        self.ask(Phase::Action, self.turn);
        self.say(What::Turn, self.turn, None, self.seats[self.turn].turns as usize + 1, false);
    }

    /// The attack that somebody may answer with a Moat.
    pub fn attack(&self) -> Option<u8> {
        match self.todo.last() {
            Some(&Task::Effect(k) | &Task::React(k, _)) if self.phase == Phase::React => Some(k),
            _ => None,
        }
    }

    /// Whose the cards in `look` are, and whether they are nowhere else (a Vassal's are).
    pub fn looked_at(&self) -> Option<usize> {
        match self.phase {
            Phase::Bandit => Some(self.asked),
            Phase::Vassal => None,
            _ => Some(self.turn),
        }
    }

    /// All cards somebody owns, those being looked at included: if they went missing from the
    /// totals, which everyone can keep count of, the others could tell what they are.
    pub fn owned(&self, p: usize) -> Pile {
        let q = &self.seats[p];
        let look = self.looked_at() == Some(p);
        let mut all: Pile = std::array::from_fn(|k| {
            q.hand[k] + q.deck[k] + q.discard[k] + q.played[k] + q.aside[k] + if look { self.look[k] } else { 0 }
        });
        q.top.iter().for_each(|&(k, _)| all[k as usize] += 1);
        all
    }

    pub fn score(&self, p: usize) -> i32 {
        let (a, b) = points(&self.owned(p));
        a + b
    }

    /// The seats that win, or would if the game were over now: several if they share it.
    pub fn winners(&self) -> Vec<usize> {
        let key = |p: usize| (self.score(p), std::cmp::Reverse(self.seats[p].turns));
        let best = (0..self.seats.len()).map(key).max();
        (0..self.seats.len()).filter(|&p| Some(key(p)) == best).collect()
    }

    /// The only winner; None if the win is shared.
    pub fn leader(&self) -> Option<usize> {
        match self.winners()[..] {
            [p] => Some(p),
            _ => None,
        }
    }

    /// +1 for winning and as much less for the others that it adds up to 0 (-1 between two), or in
    /// between for a shared win; and `coef` for every point ahead of the best of the others, up
    /// to `clip`.
    pub fn rewards(&self, coef: f64, clip: f64) -> Vec<f32> {
        let (n, won) = (self.seats.len() as f64, self.winners());
        let score: Vec<f64> = (0..self.seats.len()).map(|p| f64::from(self.score(p))).collect();
        let one = |p: usize| {
            let share = if won.contains(&p) { 1.0 / won.len() as f64 } else { 0.0 };
            let best = self.others(p).map(|q| score[q]).fold(f64::NEG_INFINITY, f64::max);
            ((n * share - 1.0) / (n - 1.0) + coef * (score[p] - best).clamp(-clip, clip)) as f32
        };
        (0..self.seats.len()).map(one).collect()
    }

    /// Who is looking at cards that nobody else sees.
    fn looking(&self) -> Option<usize> {
        let alone = matches!(self.phase, Phase::Library | Phase::SentryTrash | Phase::SentryDiscard | Phase::SentryOrder);
        alone.then_some(self.turn)
    }

    /// Cards of `p` that the others can't place: in the hand, the deck or the discard pile.
    pub fn hidden(&self, p: usize) -> Pile {
        let q = &self.seats[p];
        let mut x: Pile = std::array::from_fn(|k| q.hand[k] + q.deck[k] + q.unseen[k]);
        q.top.iter().filter(|t| !t.1).for_each(|&(k, _)| x[k as usize] += 1);
        if self.looking() == Some(p) {
            (0..KINDS).for_each(|k| x[k] += self.look[k]);
        }
        x
    }

    /// Deal anew what `seat` doesn't know: where the others' hidden cards are, and all luck to
    /// come. (Cards that another player is looking at right now stay the same.)
    pub fn redeal(&mut self, seat: usize, rng: Rng) {
        self.rng = rng;
        self.quiet = true;
        for p in self.others(seat) {
            self.redeal_one(p);
        }
    }

    fn redeal_one(&mut self, p: usize) {
        let mut pool = self.hidden(p);
        if self.looking() == Some(p) {
            (0..KINDS).for_each(|k| pool[k] -= self.look[k]);
        }
        let q = &mut self.seats[p];
        let (hand, unseen) = (size(&q.hand), size(&q.unseen));
        let mut some = |n: usize| {
            let mut x = [0; KINDS];
            for _ in 0..n {
                let k = pick(&pool, &mut self.rng);
                pool[k] -= 1;
                x[k] += 1;
            }
            x
        };
        q.hand = some(hand);
        let fresh = some(unseen);
        for k in 0..KINDS {
            q.discard[k] = q.discard[k] - q.unseen[k] + fresh[k];
        }
        q.unseen = fresh;
        for t in q.top.iter_mut().filter(|t| !t.1) {
            t.0 = first(&some(1)) as u8;
        }
        q.deck = pool;
    }
}

/// Empty a pile, and what was in it.
fn take(p: &mut Pile) -> Pile {
    std::mem::replace(p, [0; KINDS])
}

/// The first kind in a pile that isn't empty.
fn first(p: &Pile) -> usize {
    p.iter().position(|&n| n > 0).unwrap()
}

/// A card of a pile that isn't empty, at random.
fn pick(p: &Pile, rng: &mut Rng) -> usize {
    let mut i = rng.below(size(p));
    for (k, &n) in p.iter().enumerate() {
        if i < n as usize {
            return k;
        }
        i -= n as usize;
    }
    unreachable!()
}
