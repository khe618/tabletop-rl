//! The whole state of a game: plain numbers in fixed-size arrays, so that a
//! copy is one `memcpy`. The rules are in `turn.rs` (flow and questions),
//! `power.rs` (bird powers) and `score.rs`.
//!
//! **Hidden cards.** Which sets a seat may look into:
//!
//! | Cards | Seen by |
//! |---|---|
//! | tray, `discard`, birds on mats, `tucked_seen` | all |
//! | `hand[p]`, `tucked_hand[p]` | p; the other seats only those also in `shown[p]` |
//! | `tucked_deck[p]`, the deck | nobody |
//! | `draft` | the active player and those who have picked or are picking; the others only those in `draft_seen` |
//! | `dealt`, `dealt_bonus`, `setup`, and in setup also `hand`, `food`, `bonus` | that player alone, until all have finished |
//! | `bonus[p]`, `bonus_seen[p]` | p |
//!
//! `unseen_by(p)` puts these together. `shown[p]` holds cards the other seats
//! know went to p's hand and haven't seen again: after a hidden tuck they may
//! be in the hand or under a bird. `flow[p]` is what the other seats saw of the
//! order of draws and tucks, which limits where they can be (`redeal.rs`).
//!
//! With three or more players a card can be known to some of the others only: one
//! picked from a draft that those who picked before saw lying there. It counts as
//! unseen for all of them, so a bot forgets that much, and never knows too much.

use crate::answer::Mask;
use crate::data::{bird, data, Bird, BirdSet, Color, Effect, Power, N_BIRDS, N_BONUS, N_FOODS, OPTIONAL};
use crate::rng::Rng;

/// No bird, no place.
pub const NONE: u8 = 255;
pub const N_PLACES: usize = 15;
pub const COLUMNS: u8 = 5;
/// Eggs to discard for a bird in each column.
pub const EGG_COST: [u8; 5] = [0, 1, 1, 2, 2];
/// Turns per player in each round.
pub const TURNS: [u8; 4] = [8, 7, 6, 5];
pub const MIN_PLAYERS: usize = 2;
pub const MAX_PLAYERS: usize = 5;
/// The deepest a game gets is 5 with two players and 9 with five, each of whom
/// may have to react or pick: powers follow one another, they don't nest.
pub const MAX_STACK: usize = 12;

/// One place of a mat. Cached food is a number: each caching bird takes one type.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Place {
    pub bird: u8,
    pub eggs: u8,
    pub cached: u8,
    pub tucked: u8,
    /// A pink power used since its owner's last turn began.
    pub used: bool,
}

pub const EMPTY: Place = Place { bird: NONE, eggs: 0, cached: 0, tucked: 0, used: false };

/// Food still to pay for a bird. `half`: the first of two foods standing in for
/// one has been paid; the foods that one could have been. `paid`: spent on this
/// bird so far, so that nothing more is spent than some way to pay needs.
#[derive(Clone, Copy, Debug, Default, PartialEq)]
pub struct Due {
    pub need: [u8; N_FOODS],
    pub wild: u8,
    pub any: u8,
    pub half: u8,
    pub paid: [u8; N_FOODS],
}

impl Due {
    pub fn is_paid(&self) -> bool {
        self.need == [0; N_FOODS] && self.wild == 0 && self.any == 0 && self.half == 0
    }
}

/// What sets off a pink power.
#[derive(Clone, Copy, Debug, PartialEq)]
pub enum Event {
    Predator,
    LayEggs,
    GainFood,
    Played(u8),
}

/// Why dice are being taken.
#[derive(Clone, Copy, Debug, PartialEq)]
pub enum Source {
    Mat,
    Power,
    Pink,
}

/// Work still to do, the next on top of `State::stack`. `p` is who does it,
/// `slot` the place of the bird whose power it is (or `NONE`), `may` that it can
/// be declined.
#[derive(Clone, Copy, Debug, PartialEq)]
pub enum Step {
    Nop,
    // done by the engine
    EndTurn { p: u8 },
    Refill { p: u8 },
    Row { p: u8, h: u8, col: u8 },
    /// `chosen`: the owner has already said yes to it.
    Power { p: u8, slot: u8, chosen: bool },
    Pink { p: u8, slot: u8, event: Event },
    PutDown { p: u8, bird: u8, h: u8 },
    DraftRest { p: u8 },
    // questions
    Turn { p: u8 },
    Habitat { p: u8, bird: u8, habitats: u8 },
    PayEggs { p: u8, bird: u8, n: u8 },
    PayFood { p: u8, bird: u8, due: Due },
    TakeDie { p: u8, slot: u8, foods: u8, n: u8, cache: bool, may: bool, from: Source },
    TakeAll { p: u8, slot: u8, foods: u8, may: bool },
    CacheIt { p: u8, slot: u8, food: u8 },
    Lay { p: u8, slot: u8, nest: u8, n: u8, exclude: u16, spread: bool },
    Draw { p: u8, slot: u8, n: u8, discard: u8, draft: bool },
    CardForDie { p: u8 },
    FoodForEgg { p: u8 },
    EggForCard { p: u8 },
    UsePower { p: u8, slot: u8 },
    WhoFirst { p: u8, slot: u8, may: bool },
    Tuck { p: u8, slot: u8, may: bool },
    GainFood { p: u8, slot: u8, foods: u8, n: u8 },
    GiveFood { p: u8, slot: u8, may: bool },
    DiscardEgg { p: u8, slot: u8, may: bool },
    DraftPick { p: u8, slot: u8 },
    KeepBonus { p: u8, slot: u8, n: u8 },
    PlayAnother { p: u8, slot: u8, h: u8 },
    Repeat { p: u8, slot: u8, may: bool },
    Move { p: u8, slot: u8, may: bool },
    DiscardCard { p: u8, n: u8 },
}

/// Entries of `State::flow` that aren't a card's id: a card the other seats didn't
/// see came to the hand, one was tucked unseen, and one of the unseen was shown.
pub const FLOW_CARD: u8 = 200;
pub const FLOW_TUCK: u8 = 201;
pub const FLOW_SHOW: u8 = 202;
pub const MAX_FLOW: usize = 160;

pub const MAX_ROUNDS: u8 = 4;
/// `State::setup` when a player has finished setting up.
pub const SET_UP: u8 = 3;

#[derive(Clone, Debug, PartialEq)]
pub struct State {
    pub rng: Rng,
    /// Players, 2 to 5. Seats from here on hold nothing in the arrays below.
    pub n: u8,
    pub strong_birds: bool,
    /// 0 to 3; 4 when the game is over.
    pub round: u8,
    pub first: u8,
    /// Whose turn it is.
    pub active: u8,
    /// Turns each player has left this round.
    pub cubes: [u8; MAX_PLAYERS],
    /// 0 choosing birds, 1 food, 2 a bonus card, `SET_UP`.
    pub setup: [u8; MAX_PLAYERS],
    pub dealt: [BirdSet; MAX_PLAYERS],
    pub dealt_bonus: [u32; MAX_PLAYERS],
    /// Food still to discard in setup.
    pub owed: [u8; MAX_PLAYERS],

    pub hand: [BirdSet; MAX_PLAYERS],
    pub shown: [BirdSet; MAX_PLAYERS],
    /// Each hand as the other seats follow it: cards in (by id if seen), and tucks.
    /// Without a hidden tuck it is just the cards now in the hand.
    pub flow: [[u8; MAX_FLOW]; MAX_PLAYERS],
    pub flow_len: [u8; MAX_PLAYERS],
    pub food: [[u8; N_FOODS]; MAX_PLAYERS],
    pub board: [[Place; N_PLACES]; MAX_PLAYERS],
    /// Birds in each habitat.
    pub count: [[u8; 3]; MAX_PLAYERS],
    /// Tucked cards all players saw (hunting), from the hand, unseen from the deck.
    pub tucked_seen: [BirdSet; MAX_PLAYERS],
    pub tucked_hand: [BirdSet; MAX_PLAYERS],
    pub tucked_deck: [BirdSet; MAX_PLAYERS],

    /// The top card is `deck[deck_len - 1]`; places past the end hold `NONE`.
    pub deck: [u8; N_BIRDS],
    pub deck_len: u8,
    pub tray: [u8; 3],
    pub discard: BirdSet,
    /// Not in this game.
    pub out: BirdSet,
    pub draft: BirdSet,
    pub draft_seen: BirdSet,

    pub bonus: [u32; MAX_PLAYERS],
    pub bonus_deck: [u8; N_BONUS],
    pub bonus_len: u8,
    pub bonus_discard: u32,
    /// Drawn with a power, one to be kept.
    pub bonus_offer: u32,
    /// Every bonus card the player has ever held or been offered.
    pub bonus_seen: [u32; MAX_PLAYERS],

    /// Dice in the birdfeeder by face; the others are outside.
    pub dice: [u8; 6],
    pub goals: [u8; 4],
    pub goal_points: [[u8; 4]; MAX_PLAYERS],

    /// Cards to discard when this turn ends.
    pub discards_due: u8,
    /// This turn's gain-food action has given a rodent.
    pub rodent: bool,

    pub stack: [Step; MAX_STACK],
    pub depth: u8,
    /// Answers to the question on top of the stack.
    pub legal: Mask,
    /// Answers given so far.
    pub decisions: u16,
    /// Times something hidden or random was revealed (for undo).
    pub reveals: u16,
    /// For display: the last roll of the dice outside, and the last card hunted.
    pub last_roll: [u8; 6],
    pub last_hunt: u8,
}

/// Whether a game of a mix of both decks has the four strong birds: half of all seeds.
pub fn strong_by_seed(seed: u64) -> bool {
    // not the game's own numbers, so that the choice says nothing about the deal
    Rng::new(seed ^ 0x7770_6563_6b73_7472).below(2) == 1
}

impl State {
    pub fn new(n: u8, seed: u64, strong_birds: bool) -> Self {
        let mut s = State::blank(n, seed, strong_birds);
        let mut cards: Vec<u8> = (0..N_BIRDS as u8).filter(|&b| strong_birds || bird(b).tags & OPTIONAL == 0).collect();
        (0..N_BIRDS as u8).filter(|b| !cards.contains(b)).for_each(|b| s.out.add(b));
        s.rng.shuffle(&mut cards);
        s.deck[..cards.len()].copy_from_slice(&cards);
        s.deck_len = cards.len() as u8;
        s.rng.shuffle(&mut s.bonus_deck);
        s.bonus_len = N_BONUS as u8;

        // Four different tiles, each with either side up.
        let mut tiles: Vec<u8> = (0..data().goals.len() as u8).filter(|&g| g < data().goals[g as usize].back).collect();
        s.rng.shuffle(&mut tiles);
        for r in 0..4 {
            let g = tiles[r];
            s.goals[r] = if s.rng.below(2) == 0 { g } else { data().goals[g as usize].back };
        }
        s.roll_feeder();
        s.fill_tray();
        for p in 0..n as usize {
            for _ in 0..5 {
                let b = s.pop_deck().expect("a full deck");
                s.dealt[p].add(b);
            }
            for _ in 0..2 {
                s.dealt_bonus[p] |= 1 << s.pop_bonus().expect("a full deck");
            }
            s.bonus_seen[p] = s.dealt_bonus[p];
            s.food[p] = [1; N_FOODS];
        }
        s.reveals = 0;
        s
    }

    /// Empty mats and decks, before setup.
    pub(crate) fn blank(n: u8, seed: u64, strong_birds: bool) -> Self {
        assert!((MIN_PLAYERS..=MAX_PLAYERS).contains(&(n as usize)), "{n} players");
        let none = BirdSet::default();
        State {
            rng: Rng::new(seed),
            n,
            strong_birds,
            round: 0,
            first: 0,
            active: 0,
            cubes: std::array::from_fn(|p| if p < n as usize { TURNS[0] } else { 0 }),
            setup: std::array::from_fn(|p| if p < n as usize { 0 } else { SET_UP }),
            dealt: [none; MAX_PLAYERS],
            dealt_bonus: [0; MAX_PLAYERS],
            owed: [0; MAX_PLAYERS],
            hand: [none; MAX_PLAYERS],
            shown: [none; MAX_PLAYERS],
            flow: [[0; MAX_FLOW]; MAX_PLAYERS],
            flow_len: [0; MAX_PLAYERS],
            food: [[0; N_FOODS]; MAX_PLAYERS],
            board: [[EMPTY; N_PLACES]; MAX_PLAYERS],
            count: [[0; 3]; MAX_PLAYERS],
            tucked_seen: [none; MAX_PLAYERS],
            tucked_hand: [none; MAX_PLAYERS],
            tucked_deck: [none; MAX_PLAYERS],
            deck: [NONE; N_BIRDS],
            deck_len: 0,
            tray: [NONE; 3],
            discard: none,
            out: none,
            draft: none,
            draft_seen: none,
            bonus: [0; MAX_PLAYERS],
            bonus_deck: std::array::from_fn(|i| i as u8),
            bonus_len: 0,
            bonus_discard: 0,
            bonus_offer: 0,
            bonus_seen: [0; MAX_PLAYERS],
            dice: [0; 6],
            goals: [0; 4],
            goal_points: [[0; 4]; MAX_PLAYERS],
            discards_due: 0,
            rodent: false,
            stack: [Step::Nop; MAX_STACK],
            depth: 0,
            legal: Mask::default(),
            decisions: 0,
            reveals: 0,
            last_roll: [0; 6],
            last_hunt: NONE,
        }
    }

    // ---- seats ----

    pub fn seats(&self) -> std::ops::Range<u8> {
        0..self.n
    }

    /// The seat to the left of `p`, whose turn comes next.
    #[inline]
    pub fn next(&self, p: u8) -> u8 {
        if p + 1 == self.n { 0 } else { p + 1 }
    }

    /// Everyone from `p` on, clockwise.
    #[inline]
    pub fn clockwise(&self, p: u8) -> impl DoubleEndedIterator<Item = u8> {
        let n = self.n;
        (0..n).map(move |k| if p + k < n { p + k } else { p + k - n })
    }

    /// The others, clockwise from `p`'s left.
    #[inline]
    pub fn others(&self, p: u8) -> impl DoubleEndedIterator<Item = u8> {
        let n = self.n;
        (1..n).map(move |k| if p + k < n { p + k } else { p + k - n })
    }

    // ---- cards ----

    /// Is there a card to draw from the deck (after a reshuffle if need be)?
    #[inline]
    pub fn deck_has_card(&self) -> bool {
        self.deck_len > 0 || !self.discard.is_empty()
    }

    #[inline]
    pub fn can_draw(&self) -> bool {
        self.tray != [NONE; 3] || self.deck_has_card()
    }

    /// The top card. An emptied deck is refilled from the discards at once (ruling 17).
    pub(crate) fn pop_deck(&mut self) -> Option<u8> {
        self.reshuffle();
        if self.deck_len == 0 {
            return None;
        }
        self.reveals += 1;
        self.deck_len -= 1;
        let b = std::mem::replace(&mut self.deck[self.deck_len as usize], NONE);
        self.reshuffle();
        Some(b)
    }

    fn reshuffle(&mut self) {
        if self.deck_len > 0 || self.discard.is_empty() {
            return;
        }
        for b in std::mem::take(&mut self.discard).iter() {
            self.deck[self.deck_len as usize] = b;
            self.deck_len += 1;
        }
        self.rng.shuffle(&mut self.deck[..self.deck_len as usize]);
    }

    pub(crate) fn pop_bonus(&mut self) -> Option<u8> {
        self.reshuffle_bonus();
        if self.bonus_len == 0 {
            return None;
        }
        self.reveals += 1;
        self.bonus_len -= 1;
        let b = self.bonus_deck[self.bonus_len as usize];
        self.bonus_deck[self.bonus_len as usize] = NONE;
        self.reshuffle_bonus();
        Some(b)
    }

    fn reshuffle_bonus(&mut self) {
        if self.bonus_len > 0 {
            return;
        }
        let cards = std::mem::take(&mut self.bonus_discard);
        for b in (0..N_BONUS as u8).filter(|b| cards >> b & 1 == 1) {
            self.bonus_deck[self.bonus_len as usize] = b;
            self.bonus_len += 1;
        }
        self.rng.shuffle(&mut self.bonus_deck[..self.bonus_len as usize]);
    }

    pub(crate) fn fill_tray(&mut self) {
        for i in 0..3 {
            if self.tray[i] == NONE {
                self.tray[i] = self.pop_deck().unwrap_or(NONE);
            }
        }
    }

    /// A card comes to the hand; `seen`: the other seats know which.
    pub(crate) fn to_hand(&mut self, p: u8, b: u8, seen: bool) {
        self.hand[p as usize].add(b);
        if seen {
            self.shown[p as usize].add(b);
        }
        self.flow_push(p, if seen { b } else { FLOW_CARD });
    }

    /// A card leaves the hand for a place all players see.
    pub(crate) fn from_hand(&mut self, p: u8, b: u8) {
        let known = self.shown[p as usize].has(b);
        self.hand[p as usize].del(b);
        self.shown[p as usize].del(b);
        if known {
            // it was never tucked, so it says nothing about the tucks
            self.flow_drop(p, |x| x == b);
        } else if self.flow_of(p).contains(&FLOW_TUCK) {
            self.flow_push(p, FLOW_SHOW);
        } else {
            self.flow_drop(p, |x| x == FLOW_CARD);
        }
        self.flow_settle(p);
    }

    /// A card goes from the hand under a bird, unseen. `shown` keeps it if it was
    /// there: the opponents can't see which one was tucked.
    pub(crate) fn tuck_hidden(&mut self, p: u8, b: u8) {
        self.hand[p as usize].del(b);
        self.tucked_hand[p as usize].add(b);
        self.flow_push(p, FLOW_TUCK);
        self.flow_settle(p);
    }

    pub fn flow_of(&self, p: u8) -> &[u8] {
        &self.flow[p as usize][..self.flow_len[p as usize] as usize]
    }

    /// Remove the first entry like this; false if there is none.
    fn flow_drop(&mut self, p: u8, is: impl Fn(u8) -> bool) -> bool {
        let Some(i) = self.flow_of(p).iter().position(|&x| is(x)) else { return false };
        let n = &mut self.flow_len[p as usize];
        let f = &mut self.flow[p as usize];
        f.copy_within(i + 1..*n as usize, i);
        *n -= 1;
        f[*n as usize] = 0;
        true
    }

    /// Start the history over once no card the other seats have seen can have been
    /// tucked: which of the unseen ones were makes no difference to them.
    fn flow_settle(&mut self, p: u8) {
        let flow = self.flow_of(p);
        let Some(last) = flow.iter().rposition(|&x| x == FLOW_TUCK) else { return };
        if flow[..last].iter().any(|&x| x < FLOW_CARD) {
            return;
        }
        let unseen = flow.iter().fold(0, |n, &x| match x {
            FLOW_CARD => n + 1,
            FLOW_TUCK | FLOW_SHOW => n - 1,
            _ => n,
        });
        let mut new = [0; MAX_FLOW];
        let mut n = 0;
        let seen = flow[last..].iter().copied().filter(|&x| x < FLOW_CARD);
        for x in std::iter::repeat_n(FLOW_CARD, unseen.max(0) as usize).chain(seen) {
            new[n] = x;
            n += 1;
        }
        self.flow[p as usize] = new;
        self.flow_len[p as usize] = n as u8;
    }

    fn flow_push(&mut self, p: u8, x: u8) {
        if self.flow_len[p as usize] as usize == MAX_FLOW {
            // Full (hardly ever): forget the oldest tuck, as if of the oldest card.
            self.flow_drop(p, |x| x == FLOW_TUCK);
            self.flow_drop(p, |x| x == FLOW_CARD);
        }
        let n = &mut self.flow_len[p as usize];
        if (*n as usize) < MAX_FLOW {
            self.flow[p as usize][*n as usize] = x;
            *n += 1;
        }
    }

    /// Cards whose place `p` can't know: the deck, unseen tucked cards and the
    /// other players' hidden cards. (After a reshuffle `p` could tell a little
    /// more: the new deck is made of cards all have seen.)
    pub fn unseen_by(&self, p: u8) -> BirdSet {
        let mut s = BirdSet::default();
        self.deck[..self.deck_len as usize].iter().for_each(|&b| s.add(b));
        for i in self.seats().map(usize::from) {
            s = s.union(&self.tucked_deck[i]);
            if i != p as usize {
                s = s.union(&self.dealt[i]).union(&self.hand[i].union(&self.tucked_hand[i]).minus(&self.shown[i]));
            }
        }
        if self.draft_hidden(p) {
            s = s.union(&self.draft.minus(&self.draft_seen));
        }
        s
    }

    /// `p`'s turn to pick from the draft is still to come, so its cards from the
    /// deck are hidden from `p`. (The active player drew them.)
    pub fn draft_hidden(&self, p: u8) -> bool {
        let waiting = &self.stack[..(self.depth as usize).saturating_sub(1)];
        p != self.active && waiting.iter().any(|s| matches!(s, Step::DraftPick { p: q, .. } if *q == p))
    }

    // ---- dice ----

    pub fn dice_inside(&self) -> u8 {
        self.dice.iter().sum()
    }

    /// All dice left show one face (one die is enough), so they may be rolled again.
    #[inline]
    pub fn can_reroll(&self) -> bool {
        self.dice.iter().filter(|&&n| n > 0).count() == 1
    }

    pub(crate) fn roll(&mut self, n: u8) -> [u8; 6] {
        self.reveals += 1;
        let mut out = [0; 6];
        for _ in 0..n {
            out[self.rng.below(6)] += 1;
        }
        out
    }

    pub(crate) fn roll_feeder(&mut self) {
        self.dice = self.roll(5);
    }

    /// Take a die out; the last one out brings all five back (ruling 10).
    pub(crate) fn remove_die(&mut self, face: usize) {
        self.dice[face] -= 1;
        if self.dice_inside() == 0 {
            self.roll_feeder();
        }
    }

    // ---- mats ----

    #[inline]
    pub fn at(&self, p: u8, slot: u8) -> &Place {
        &self.board[p as usize][slot as usize]
    }

    #[inline]
    pub(crate) fn at_mut(&mut self, p: u8, slot: u8) -> &mut Place {
        &mut self.board[p as usize][slot as usize]
    }

    /// The bird in a place, if there is one.
    #[inline]
    pub fn bird_at(&self, p: u8, slot: u8) -> Option<&'static Bird> {
        let b = self.at(p, slot).bird;
        if b == NONE { None } else { Some(bird(b)) }
    }

    pub fn power_at(&self, p: u8, slot: u8) -> Option<Power> {
        self.bird_at(p, slot)?.power
    }

    /// Occupied places, left to right, forest first.
    pub fn places(&self, p: u8) -> impl Iterator<Item = u8> {
        let count = self.count[p as usize];
        (0..3u8).flat_map(move |h| (0..count[h as usize]).map(move |c| h * COLUMNS + c))
    }

    pub fn eggs(&self, p: u8) -> u8 {
        self.places(p).map(|s| self.at(p, s).eggs).sum()
    }

    /// Bit s set: the bird in place s has an egg.
    pub fn with_eggs(&self, p: u8) -> u16 {
        self.places(p).filter(|&s| self.at(p, s).eggs > 0).fold(0, |m, s| m | 1 << s)
    }

    pub fn room(&self, p: u8, slot: u8) -> u8 {
        self.bird_at(p, slot).map_or(0, |b| b.eggs - self.at(p, slot).eggs)
    }

    /// Bit s set: the bird in place s has the nest (or a star) and room for an egg.
    pub fn with_room(&self, p: u8, nest: u8) -> u16 {
        self.places(p)
            .filter(|&s| self.room(p, s) > 0 && self.bird_at(p, s).is_some_and(|b| b.nests(nest)))
            .fold(0, |m, s| m | 1 << s)
    }

    /// Has `p` a pink power for a predator's success that is not used up?
    pub fn scavenger_ready(&self, p: u8) -> bool {
        self.places(p).any(|s| {
            !self.at(p, s).used && matches!(self.power_at(p, s), Some(Power { effect: Effect::PinkPredator { .. }, .. }))
        })
    }

    pub fn is_brown(&self, p: u8, slot: u8) -> bool {
        self.power_at(p, slot).is_some_and(|w| w.color == Color::Brown)
    }

    pub fn is_over(&self) -> bool {
        self.round >= MAX_ROUNDS
    }

    pub fn in_setup(&self) -> bool {
        self.setup != [SET_UP; MAX_PLAYERS]
    }

    pub(crate) fn push(&mut self, s: Step) {
        self.stack[self.depth as usize] = s;
        self.depth += 1;
    }

    pub(crate) fn pop(&mut self) -> Step {
        self.depth -= 1;
        std::mem::replace(&mut self.stack[self.depth as usize], Step::Nop)
    }
}
