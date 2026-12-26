//! The flow of a game: setup, turns, rounds, the four actions, paying for a
//! bird, and the questions. Work waits on `State::stack`. `advance` does the
//! top item until it is a question with at least two answers; a question with
//! one answer is answered here, and one with none is dropped.

use crate::answer::*;
use crate::data::*;
use crate::state::*;

/// What is being asked. The names are for Python and the observation.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Kind {
    SetupBirds,
    SetupFood,
    SetupBonus,
    Turn,
    Habitat,
    PayEggs,
    PayFood,
    TakeDie,
    TakeAll,
    CacheIt,
    LayEgg,
    Draw,
    CardForDie,
    FoodForEgg,
    EggForCard,
    UsePower,
    WhoFirst,
    Tuck,
    GainFood,
    GiveFood,
    DiscardEgg,
    DraftPick,
    KeepBonus,
    PlayAnother,
    Repeat,
    Move,
    DiscardCard,
}

pub const KINDS: [&str; 27] = [
    "setup_birds", "setup_food", "setup_bonus", "turn", "habitat", "pay_eggs", "pay_food", "take_die", "take_all",
    "cache_it", "lay_egg", "draw", "card_for_die", "food_for_egg", "egg_for_card", "use_power", "who_first", "tuck",
    "gain_food", "give_food", "discard_egg", "draft_pick", "keep_bonus", "play_another", "repeat", "move",
    "discard_card",
];

/// A question put to `seat`.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Decision {
    pub seat: u8,
    pub kind: Kind,
    /// The card it is about: the one being played or paid for, else the bird
    /// whose power it is. `NONE` if it comes from the mat.
    pub bird: u8,
    /// The place of the bird whose power it is, or `NONE`. It is on the mat of
    /// `owner`, who may not be the seat asked.
    pub slot: u8,
    pub owner: u8,
    /// How many are still to be chosen, this one included.
    pub n: u8,
    /// What is left to pay (`Kind::PayFood`).
    pub due: Due,
}

pub(crate) fn feasible(food: &[u8; N_FOODS], due: &Due) -> bool {
    let total: u8 = food.iter().sum();
    if due.any != 0 {
        return total >= 2 || (0..N_FOODS).any(|f| due.any >> f & 1 == 1 && food[f] > 0);
    }
    // each missing food takes two spare ones
    let (mut missing, mut spare) = (0, 0);
    for f in 0..N_FOODS {
        missing += due.need[f].saturating_sub(food[f]);
        spare += food[f].saturating_sub(due.need[f]);
    }
    spare >= 2 * missing + due.wild
}

/// `due` without the unit being paid now (the first food still needed, else the
/// choice, else a wild one), and the foods that pay it.
pub(crate) fn next_unit(due: &Due) -> (Due, u8) {
    let mut rest = Due { half: 0, ..*due };
    if due.half != 0 {
        return (rest, due.half);
    }
    if let Some(f) = (0..N_FOODS).find(|&f| due.need[f] > 0) {
        rest.need[f] -= 1;
        (rest, 1 << f)
    } else if due.any != 0 {
        rest.any = 0;
        (rest, due.any)
    } else {
        rest.wild = rest.wild.saturating_sub(1);
        (rest, ALL_FOODS)
    }
}

fn without(food: &[u8; N_FOODS], f: usize) -> [u8; N_FOODS] {
    let mut x = *food;
    x[f] -= 1;
    x
}

/// Foods that can stand in as one half of a unit that `foods` would pay, with
/// `rest` still to pay after `halves` such foods. Only foods `rest` doesn't need:
/// replacing one food with another that must then be replaced itself just costs more.
fn stand_ins(food: &[u8; N_FOODS], rest: &Due, foods: u8, halves: u8) -> u8 {
    (0..N_FOODS)
        .filter(|&f| food[f] > rest.need[f] && foods >> f & 1 == 0)
        .filter(|&f| {
            let left = without(food, f);
            if halves == 1 { feasible(&left, rest) } else { stand_ins(&left, rest, foods, 1) != 0 }
        })
        .fold(0, |m, f| m | 1 << f)
}

/// Does this pay for `cost` with a food to spare? Then a smaller payment would do.
fn is_wasteful(spent: &[u8; N_FOODS], cost: &Due) -> bool {
    (0..N_FOODS).any(|f| spent[f] > 0 && feasible(&without(spent, f), cost))
}

/// The foods that pay the next unit as itself, and those that start (or finish)
/// two standing in for it. Each leaves a cost that can be paid.
fn next_foods(food: &[u8; N_FOODS], due: &Due) -> (u8, u8) {
    let (rest, foods) = next_unit(due);
    if due.half != 0 {
        return (0, stand_ins(food, &rest, foods, 1));
    }
    let own = (0..N_FOODS)
        .filter(|&f| food[f] > 0 && foods >> f & 1 == 1 && feasible(&without(food, f), &rest))
        .fold(0, |m, f| m | 1 << f);
    (own, if foods == ALL_FOODS { 0 } else { stand_ins(food, &rest, foods, 2) })
}

/// `due` after paying food `f` of the next unit.
fn after(due: &Due, f: usize) -> Due {
    let (mut rest, foods) = next_unit(due);
    rest.paid[f] += 1;
    if due.half == 0 && foods >> f & 1 == 0 {
        rest.half = foods;
    }
    rest
}

/// Can the rest be paid so that the whole payment isn't wasteful? With `swap`,
/// only counting ways in which two foods still stand in for a named one.
fn can_finish(food: &[u8; N_FOODS], due: &Due, cost: &Due, swap: bool) -> bool {
    if due.is_paid() {
        return !swap && !is_wasteful(&due.paid, cost);
    }
    let named = due.need != [0; N_FOODS];
    if swap && !named {
        return false;
    }
    let (own, others) = next_foods(food, due);
    let starts = due.half == 0;
    (0..N_FOODS).any(|f| {
        (own | others) >> f & 1 == 1
            && can_finish(&without(food, f), &after(due, f), cost, swap && !(starts && others >> f & 1 == 1))
    })
}

/// Foods that may be paid now, and whether "yes" (pay every named food as
/// printed) is offered. Every answer leaves a cost that can be paid without waste:
/// no payment offered spends all that another does and more (ruling 65).
fn payments(food: &[u8; N_FOODS], due: &Due, cost: &Due) -> (u8, bool) {
    let (own, others) = next_foods(food, due);
    let named: u8 = due.need.iter().sum();
    let printed = due.half == 0 && named > 1 && (0..N_FOODS).all(|f| food[f] >= due.need[f]);
    let good = |foods: u8, swap: bool| {
        (0..N_FOODS)
            .filter(|&f| foods >> f & 1 == 1 && can_finish(&without(food, f), &after(due, f), cost, swap))
            .fold(0, |m, f| m | 1 << f)
    };
    // Beside "yes", paying one as printed only makes sense if another is then replaced.
    (good(own, printed) | good(others, false), printed)
}

pub(crate) fn start_cost(b: u8) -> Due {
    let c = &bird(b).cost;
    Due { need: c.need, wild: c.wild, any: c.any, ..Due::default() }
}

impl State {
    /// A new game, at its first question.
    pub fn deal(n: u8, seed: u64, strong_birds: bool) -> Self {
        let mut s = State::new(n, seed, strong_birds);
        s.advance();
        s
    }

    // ---- questions ----

    /// The question to answer next. In setup, where all seats have one, it is
    /// the lowest seat's; `pending` gives any.
    pub fn current(&self) -> Option<Decision> {
        self.pending(self.to_act()?)
    }

    pub fn to_act(&self) -> Option<u8> {
        if self.in_setup() {
            return self.setup.iter().position(|&x| x != SET_UP).map(|p| p as u8);
        }
        if self.is_over() { None } else { Some(self.top().0) }
    }

    /// The seats with a question now: all during setup, none when the game is over.
    pub fn asked(&self) -> impl Iterator<Item = u8> {
        let now = self.to_act();
        let (setting_up, setup) = (self.in_setup(), self.setup);
        self.seats().filter(move |&p| if setting_up { setup[p as usize] != SET_UP } else { now == Some(p) })
    }

    /// The question waiting for `seat`. Setup can be answered in any order: what one
    /// seat is asked never depends on the others.
    pub fn pending(&self, seat: u8) -> Option<Decision> {
        let p = seat as usize;
        let mut d =
            Decision { seat, kind: Kind::Turn, bird: NONE, slot: NONE, owner: seat, n: 1, due: Due::default() };
        if self.in_setup() {
            (d.kind, d.n) = match self.setup[p] {
                0 => (Kind::SetupBirds, self.dealt[p].len() as u8),
                1 => (Kind::SetupFood, self.owed[p]),
                2 => (Kind::SetupBonus, 1),
                _ => return None,
            };
            return Some(d);
        }
        if self.is_over() || self.top().0 != seat {
            return None;
        }
        let step = self.stack[self.depth as usize - 1];
        (d.kind, d.slot) = match step {
            Step::Turn { .. } => (Kind::Turn, NONE),
            Step::Habitat { bird, .. } => {
                d.bird = bird;
                (Kind::Habitat, NONE)
            }
            Step::PayEggs { bird, n, .. } => {
                (d.bird, d.n) = (bird, n);
                (Kind::PayEggs, NONE)
            }
            Step::PayFood { bird, due, .. } => {
                (d.bird, d.due) = (bird, due);
                (Kind::PayFood, NONE)
            }
            Step::TakeDie { slot, n, from, .. } => {
                d.n = n;
                // a die on offer through the active player's power, or one's own pink power
                d.owner = if from == Source::Pink { seat } else { self.active };
                (Kind::TakeDie, slot)
            }
            Step::TakeAll { slot, .. } => (Kind::TakeAll, slot),
            Step::CacheIt { slot, .. } => (Kind::CacheIt, slot),
            Step::Lay { slot, n, .. } => {
                d.n = n;
                (Kind::LayEgg, slot)
            }
            Step::Draw { slot, n, .. } => {
                d.n = n;
                d.owner = self.active;
                (Kind::Draw, slot)
            }
            Step::CardForDie { .. } => (Kind::CardForDie, NONE),
            Step::FoodForEgg { .. } => (Kind::FoodForEgg, NONE),
            Step::EggForCard { .. } => (Kind::EggForCard, NONE),
            Step::UsePower { slot, .. } => (Kind::UsePower, slot),
            Step::WhoFirst { slot, .. } => (Kind::WhoFirst, slot),
            Step::Tuck { slot, .. } => (Kind::Tuck, slot),
            Step::GainFood { slot, n, .. } => {
                d.n = n;
                (Kind::GainFood, slot)
            }
            Step::GiveFood { slot, .. } => (Kind::GiveFood, slot),
            Step::DiscardEgg { slot, .. } => (Kind::DiscardEgg, slot),
            Step::DraftPick { slot, .. } => {
                d.owner = self.active;
                (Kind::DraftPick, slot)
            }
            Step::KeepBonus { slot, n, .. } => {
                d.n = n;
                (Kind::KeepBonus, slot)
            }
            Step::PlayAnother { slot, .. } => (Kind::PlayAnother, slot),
            Step::Repeat { slot, .. } => (Kind::Repeat, slot),
            Step::Move { slot, .. } => (Kind::Move, slot),
            Step::DiscardCard { n, .. } => {
                d.n = n;
                (Kind::DiscardCard, NONE)
            }
            _ => unreachable!("not a question: {step:?}"),
        };
        // Another seat's egg from an "all players" power names the active player's bird.
        if matches!(step, Step::Lay { spread: true, .. }) {
            d.owner = self.active;
        }
        if d.slot != NONE {
            d.bird = self.at(d.owner, d.slot).bird;
        }
        Some(d)
    }

    /// The legal answers of `seat` (none if nothing is asked of it).
    pub fn legal_for(&self, seat: u8) -> Mask {
        if self.in_setup() {
            self.setup_legal(seat)
        } else if !self.is_over() && self.top().0 == seat {
            self.legal
        } else {
            Mask::default()
        }
    }

    /// The legal answers to `current()`.
    pub fn legal(&self) -> Mask {
        self.to_act().map_or(Mask::default(), |p| self.legal_for(p))
    }

    /// Answer `current()`.
    pub fn apply(&mut self, a: u8) -> Result<(), String> {
        let p = self.to_act().ok_or("the game is over")?;
        self.apply_for(p, a)
    }

    /// Answer the question waiting for `seat`. An illegal answer changes nothing.
    pub fn apply_for(&mut self, seat: u8, a: u8) -> Result<(), String> {
        if seat >= self.n || a as usize >= N_ANSWERS || !self.legal_for(seat).has(a) {
            return Err(format!("illegal answer {} for seat {seat}", name(a)));
        }
        self.decisions += 1;
        if self.in_setup() {
            self.setup_answer(seat, a);
        } else {
            let step = self.pop();
            self.answer(step, a);
        }
        self.advance();
        Ok(())
    }

    /// Who does the top item, and whether it is a question.
    pub(crate) fn top(&self) -> (u8, bool) {
        use Step::*;
        match self.stack[self.depth as usize - 1] {
            EndTurn { p } | Refill { p } | Row { p, .. } | Power { p, .. } | Pink { p, .. } | PutDown { p, .. }
            | DraftRest { p } => (p, false),
            Turn { p } | Step::Habitat { p, .. } | PayEggs { p, .. } | PayFood { p, .. } | TakeDie { p, .. }
            | TakeAll { p, .. } | CacheIt { p, .. } | Lay { p, .. } | Draw { p, .. } | CardForDie { p }
            | FoodForEgg { p } | EggForCard { p } | UsePower { p, .. } | WhoFirst { p, .. } | Tuck { p, .. }
            | GainFood { p, .. } | GiveFood { p, .. } | DiscardEgg { p, .. } | DraftPick { p, .. }
            | KeepBonus { p, .. } | PlayAnother { p, .. } | Repeat { p, .. } | Move { p, .. }
            | DiscardCard { p, .. } => (p, true),
            Nop => unreachable!("an empty step"),
        }
    }

    pub(crate) fn advance(&mut self) {
        if self.in_setup() {
            for p in self.seats() {
                loop {
                    let m = self.setup_legal(p);
                    if m.count() != 1 {
                        break;
                    }
                    self.setup_answer(p, m.nth(0).unwrap());
                }
            }
            if self.in_setup() {
                return;
            }
        }
        // All have finished setting up; from then on there is always work on the stack.
        if self.depth == 0 && !self.is_over() {
            self.finish_setup();
        }
        while !self.is_over() {
            if !self.top().1 {
                let step = self.pop();
                self.run(step);
                continue;
            }
            let step = self.stack[self.depth as usize - 1];
            if self.lay_all(step) {
                self.pop();
                continue;
            }
            self.legal = self.answers(step);
            match self.legal.count() {
                0 => {
                    self.pop();
                }
                1 => {
                    self.pop();
                    let only = self.legal.nth(0).unwrap();
                    self.answer(step, only);
                }
                _ => return,
            }
        }
        self.legal = Mask::default();
    }

    // ---- setup ----

    fn setup_legal(&self, seat: u8) -> Mask {
        let p = seat as usize;
        let mut m = Mask::default();
        match self.setup[p] {
            0 => {
                m.add_birds(&self.dealt[p]);
                m.add(DONE);
            }
            1 => m.add_bits(FOOD, self.foods_of(seat) as u32),
            2 => m.add_bits(BONUS, self.dealt_bonus[p]),
            _ => {}
        }
        m
    }

    /// Only the seat's own cards and food change here: nothing the other seats
    /// can see, and no random numbers, until all have finished.
    fn setup_answer(&mut self, seat: u8, a: u8) {
        let p = seat as usize;
        match self.setup[p] {
            0 if a == DONE => {
                // keeping none or all leaves no choice of food
                match self.hand[p].len() {
                    0 => self.setup[p] = 2,
                    N_FOODS => (self.food[p], self.setup[p]) = ([0; N_FOODS], 2),
                    n => (self.owed[p], self.setup[p]) = (n as u8, 1),
                }
            }
            0 => {
                self.dealt[p].del(a - BIRD);
                self.hand[p].add(a - BIRD);
            }
            1 => {
                self.food[p][(a - FOOD) as usize] -= 1;
                self.owed[p] -= 1;
                if self.owed[p] == 0 {
                    self.setup[p] = 2;
                }
            }
            _ => {
                self.bonus[p] = 1 << (a - BONUS);
                self.dealt_bonus[p] &= !self.bonus[p];
                self.setup[p] = SET_UP;
            }
        }
    }

    fn finish_setup(&mut self) {
        for p in 0..self.n as usize {
            self.discard = self.discard.union(&std::mem::take(&mut self.dealt[p]));
            self.bonus_discard |= std::mem::take(&mut self.dealt_bonus[p]);
            for b in std::mem::take(&mut self.hand[p]).iter() {
                self.to_hand(p as u8, b, false);
            }
        }
        self.first = self.rng.below(self.n as usize) as u8;
        self.reveals += 1;
        self.start_turn(self.first);
    }

    // ---- turns and rounds ----

    fn start_turn(&mut self, p: u8) {
        self.active = p;
        self.board[p as usize].iter_mut().for_each(|x| x.used = false);
        self.push(Step::Turn { p });
    }

    fn end_turn(&mut self, p: u8) {
        self.push(Step::Refill { p });
        let n = (self.discards_due as usize).min(self.hand[p as usize].len()) as u8;
        self.discards_due = 0;
        if n > 0 {
            self.push(Step::DiscardCard { p, n });
        }
    }

    fn next_turn(&mut self, p: u8) {
        self.fill_tray();
        let next = self.others(p).chain([p]).find(|&q| self.cubes[q as usize] > 0);
        if let Some(q) = next {
            return self.start_turn(q);
        }
        self.score_goal();
        self.round += 1;
        if self.is_over() {
            return;
        }
        for i in 0..3 {
            let b = std::mem::replace(&mut self.tray[i], NONE);
            if b != NONE {
                self.discard.add(b);
            }
        }
        self.fill_tray();
        self.first = self.next(self.first);
        self.cubes[..self.n as usize].fill(TURNS[self.round as usize]);
        self.start_turn(self.first);
    }

    /// One of the three actions with a row: the mat's own gain (more of it and,
    /// in every second column, a trade), pink reactions, then the row's brown powers.
    fn row_action(&mut self, p: u8, a: u8) {
        let h = a - GAIN;
        let n = self.count[p as usize][h as usize];
        let (gain, trade) = (1 + n / 2, n % 2 == 1);
        self.push(Step::EndTurn { p });
        if n > 0 {
            self.push(Step::Row { p, h, col: n - 1 });
        }
        if a == GAIN {
            self.rodent = false;
            self.set_off_pink(p, Event::GainFood);
            if trade {
                self.push(Step::CardForDie { p });
            }
            self.take_dice(p, NONE, ALL_FOODS, gain, false, Source::Mat);
        } else if a == LAY {
            self.set_off_pink(p, Event::LayEggs);
            if trade {
                self.push(Step::FoodForEgg { p });
            }
            self.lay(p, NONE, ANY_NEST, gain + 1);
        } else {
            if trade {
                self.push(Step::EggForCard { p });
            }
            self.draw(p, NONE, gain);
        }
    }

    // ---- playing a bird ----

    /// Birds in `p`'s hand that can be placed in one of `habitats` and paid for.
    pub fn playable(&self, p: u8, habitats: u8) -> BirdSet {
        let mut out = BirdSet::default();
        let open = self.open_habitats(p, habitats);
        if open != 0 {
            for b in self.hand[p as usize].iter() {
                if bird(b).habitats & open != 0 && feasible(&self.food[p as usize], &start_cost(b)) {
                    out.add(b);
                }
            }
        }
        out
    }

    /// Those of `habitats` with a free place whose egg cost `p` can pay.
    pub(crate) fn open_habitats(&self, p: u8, habitats: u8) -> u8 {
        let eggs = self.eggs(p);
        (0..3u8)
            .filter(|h| habitats >> h & 1 == 1)
            .filter(|&h| {
                let n = self.count[p as usize][h as usize];
                n < COLUMNS && EGG_COST[n as usize] <= eggs
            })
            .fold(0, |m, h| m | 1 << h)
    }

    fn play(&mut self, p: u8, b: u8, habitats: u8) {
        let habitats = self.open_habitats(p, bird(b).habitats & habitats);
        self.push(Step::Habitat { p, bird: b, habitats });
    }

    fn put_down(&mut self, p: u8, b: u8, h: u8) {
        self.from_hand(p, b);
        let n = &mut self.count[p as usize][h as usize];
        let slot = h * COLUMNS + *n;
        *n += 1;
        *self.at_mut(p, slot) = Place { bird: b, ..EMPTY };
        #[cfg(test)]
        crate::tests::note_played(b);
        if self.power_at(p, slot).is_some_and(|w| w.color == Color::White) {
            self.push(Step::Power { p, slot, chosen: false });
        }
        self.set_off_pink(p, Event::Played(h));
    }

    // ---- small helpers for actions and powers ----

    pub(crate) fn lay(&mut self, p: u8, slot: u8, nest: u8, n: u8) {
        self.push(Step::Lay { p, slot, nest, n, exclude: 0, spread: false });
    }

    pub(crate) fn draw(&mut self, p: u8, slot: u8, n: u8) {
        self.push(Step::Draw { p, slot, n, discard: 0, draft: false });
    }

    pub(crate) fn take_dice(&mut self, p: u8, slot: u8, foods: u8, n: u8, may: bool, from: Source) {
        self.push(Step::TakeDie { p, slot, foods, n, cache: false, may, from });
    }

    pub(crate) fn foods_of(&self, p: u8) -> u8 {
        (0..N_FOODS).filter(|&f| self.food[p as usize][f] > 0).fold(0, |m, f| m | 1 << f)
    }

    /// Answers for the dice inside that can be taken as one of `foods`.
    pub(crate) fn dice_for(&self, foods: u8) -> u32 {
        let mut m = (0..N_FOODS).filter(|&f| self.dice[f] > 0).fold(0, |m, f| m | 1 << f) & foods as u32;
        if self.dice[TWO_FOOD] > 0 {
            m |= (foods as u32 & 0b11) << TWO_FOOD;
        }
        m
    }

    /// Lay without asking when the eggs fill every place they may go.
    fn lay_all(&mut self, step: Step) -> bool {
        let Step::Lay { p, nest, n, exclude, spread, .. } = step else { return false };
        let slots = self.with_room(p, nest) & !exclude;
        let places = (0..N_PLACES as u8).filter(|s| slots >> s & 1 == 1);
        let room: u8 = places.clone().map(|s| if spread { 1 } else { self.room(p, s) }).sum();
        if room > n {
            return false;
        }
        for s in places {
            let add = if spread { 1 } else { self.room(p, s) };
            self.at_mut(p, s).eggs += add;
        }
        true
    }

    // ---- the steps ----

    fn run(&mut self, step: Step) {
        match step {
            Step::EndTurn { p } => self.end_turn(p),
            Step::Refill { p } => self.next_turn(p),
            Step::Row { p, h, col } => {
                if col > 0 {
                    self.push(Step::Row { p, h, col: col - 1 });
                }
                let slot = h * COLUMNS + col;
                if self.is_brown(p, slot) {
                    self.push(Step::Power { p, slot, chosen: false });
                }
            }
            Step::Power { p, slot, chosen } => self.power(p, slot, chosen),
            Step::Pink { p, slot, event } => self.pink(p, slot, event),
            Step::PutDown { p, bird, h } => self.put_down(p, bird, h),
            Step::DraftRest { p } => {
                // The other seats saw these when they picked.
                let rest = std::mem::take(&mut self.draft);
                self.draft_seen = BirdSet::default();
                rest.iter().for_each(|b| self.to_hand(p, b, true));
            }
            _ => unreachable!("a question can't be run: {step:?}"),
        }
    }

    /// The legal answers to a question.
    fn answers(&self, step: Step) -> Mask {
        let mut m = Mask::default();
        let decline = |m: &mut Mask, may: bool| {
            // Nothing to choose from: the question is dropped, not declined.
            if may && m.count() > 0 {
                m.add(DONE);
            }
        };
        match step {
            Step::Turn { p } => {
                m.add_bits(GAIN, 0b111);
                m.add_birds(&self.playable(p, 0b111));
            }
            Step::Habitat { habitats, .. } => m.add_bits(HABITAT, habitats as u32),
            Step::PayEggs { p, .. } => m.add_bits(PLACE, self.with_eggs(p) as u32),
            Step::PayFood { p, bird, due } => {
                let (foods, printed) = payments(&self.food[p as usize], &due, &start_cost(bird));
                m.add_bits(FOOD, foods as u32);
                if printed {
                    m.add(YES);
                }
            }
            Step::TakeDie { foods, may, .. } => {
                m.add_bits(DIE, self.dice_for(foods));
                if self.can_reroll() {
                    m.add(REROLL);
                }
                decline(&mut m, may);
            }
            Step::TakeAll { foods, may, .. } => {
                if self.dice_for(foods) != 0 {
                    m.add(YES);
                }
                if self.can_reroll() {
                    m.add(REROLL);
                }
                if may && m.count() > 0 {
                    m.add(NO);
                }
            }
            Step::CacheIt { .. } | Step::UsePower { .. } => {
                m.add(YES);
                m.add(NO);
            }
            Step::Lay { p, nest, exclude, .. } => m.add_bits(PLACE, (self.with_room(p, nest) & !exclude) as u32),
            Step::Draw { .. } => {
                (0..3u8).filter(|&i| self.tray[i as usize] != NONE).for_each(|i| m.add(TRAY + i));
                if self.deck_has_card() {
                    m.add(DECK);
                }
            }
            Step::CardForDie { p } | Step::Tuck { p, may: true, .. } => {
                m.add_birds(&self.hand[p as usize]);
                decline(&mut m, true);
            }
            Step::Tuck { p, .. } | Step::DiscardCard { p, .. } => m.add_birds(&self.hand[p as usize]),
            Step::FoodForEgg { p } => {
                if self.with_room(p, ANY_NEST) != 0 {
                    m.add_bits(FOOD, self.foods_of(p) as u32);
                    decline(&mut m, true);
                }
            }
            Step::EggForCard { p } => {
                if self.can_draw() {
                    m.add_bits(PLACE, self.with_eggs(p) as u32);
                    decline(&mut m, true);
                }
            }
            Step::WhoFirst { p, slot, may } => {
                let takers = self.clockwise(p).zip(0..).filter(|&(q, _)| self.takes_die(q, p, slot));
                takers.for_each(|(_, k)| m.add(goes_first(k)));
                decline(&mut m, may);
            }
            Step::GainFood { foods, .. } => m.add_bits(FOOD, foods as u32),
            Step::GiveFood { p, may, .. } => {
                m.add_bits(FOOD, self.foods_of(p) as u32);
                decline(&mut m, may);
            }
            Step::DiscardEgg { p, slot, may } => {
                m.add_bits(PLACE, self.eggs_for_power(p, slot) as u32);
                decline(&mut m, may);
            }
            Step::DraftPick { .. } => m.add_birds(&self.draft),
            Step::KeepBonus { .. } => m.add_bits(BONUS, self.bonus_offer),
            Step::PlayAnother { p, h, .. } => {
                m.add_birds(&self.playable(p, 1 << h));
                decline(&mut m, true);
            }
            Step::Repeat { p, slot, may } => {
                m.add_bits(PLACE, self.repeatable(p, slot) as u32);
                decline(&mut m, may);
            }
            Step::Move { p, slot, may } => {
                m.add_bits(HABITAT, self.moves(p, slot) as u32);
                decline(&mut m, may);
            }
            _ => unreachable!("not a question: {step:?}"),
        }
        m
    }

    /// Carry out a legal answer to `step`, already taken off the stack.
    fn answer(&mut self, step: Step, a: u8) {
        let me = |p: u8| p as usize;
        match step {
            Step::Turn { p } => {
                self.cubes[me(p)] -= 1;
                if a >= BIRD {
                    self.push(Step::EndTurn { p });
                    self.play(p, a - BIRD, 0b111);
                } else {
                    self.row_action(p, a);
                }
            }
            Step::Habitat { p, bird, .. } => {
                let h = a - HABITAT;
                self.push(Step::PutDown { p, bird, h });
                self.pay_food(p, bird, start_cost(bird));
                let n = EGG_COST[self.count[me(p)][h as usize] as usize];
                if n > 0 {
                    self.push(Step::PayEggs { p, bird, n });
                }
            }
            Step::PayEggs { p, bird, n } => {
                self.at_mut(p, a - PLACE).eggs -= 1;
                if n > 1 {
                    self.push(Step::PayEggs { p, bird, n: n - 1 });
                }
            }
            Step::PayFood { p, bird, mut due } => {
                if a == YES {
                    for f in 0..N_FOODS {
                        let n = std::mem::take(&mut due.need[f]);
                        self.food[me(p)][f] -= n;
                        due.paid[f] += n;
                    }
                } else {
                    let f = (a - FOOD) as usize;
                    self.food[me(p)][f] -= 1;
                    due = after(&due, f);
                }
                self.pay_food(p, bird, due);
            }
            Step::TakeDie { p, slot, foods, n, cache, may, from } => {
                if a == DONE {
                    return;
                }
                if from == Source::Pink {
                    self.at_mut(p, slot).used = true;
                }
                if a == REROLL {
                    self.roll_feeder();
                    return self.push(step);
                }
                let d = (a - DIE) as usize;
                let food = if d >= TWO_FOOD { d - TWO_FOOD } else { d } as u8;
                self.remove_die(d.min(TWO_FOOD));
                if n > 1 {
                    self.push(Step::TakeDie { p, slot, foods, n: n - 1, cache, may, from });
                }
                if from == Source::Mat && food == RODENT {
                    self.rodent = true;
                }
                if cache {
                    self.push(Step::CacheIt { p, slot, food });
                } else {
                    self.food[me(p)][food as usize] += 1;
                }
            }
            Step::TakeAll { p, foods, .. } => match a {
                REROLL => {
                    self.roll_feeder();
                    self.push(step);
                }
                YES => {
                    let f = foods.trailing_zeros() as usize;
                    let mut n = std::mem::take(&mut self.dice[f]);
                    if f < 2 {
                        n += std::mem::take(&mut self.dice[TWO_FOOD]);
                    }
                    self.food[me(p)][f] += n;
                    if self.dice_inside() == 0 {
                        self.roll_feeder();
                    }
                }
                _ => {}
            },
            Step::CacheIt { p, slot, food } => {
                if a == YES {
                    self.at_mut(p, slot).cached += 1;
                } else {
                    self.food[me(p)][food as usize] += 1;
                }
            }
            Step::Lay { p, slot, nest, n, mut exclude, spread } => {
                let s = a - PLACE;
                self.at_mut(p, s).eggs += 1;
                if spread {
                    exclude |= 1 << s;
                }
                if n > 1 {
                    self.push(Step::Lay { p, slot, nest, n: n - 1, exclude, spread });
                }
            }
            Step::Draw { p, slot, n, discard, draft } => {
                self.discards_due += discard;
                if n > 1 {
                    self.push(Step::Draw { p, slot, n: n - 1, discard: 0, draft });
                }
                let seen = a != DECK;
                let b = if seen {
                    std::mem::replace(&mut self.tray[(a - TRAY) as usize], NONE)
                } else {
                    self.pop_deck().expect("a card in the deck")
                };
                if !draft {
                    self.to_hand(p, b, seen);
                } else {
                    self.draft.add(b);
                    if seen {
                        self.draft_seen.add(b);
                    }
                }
            }
            Step::CardForDie { p } => {
                if a != DONE {
                    self.from_hand(p, a - BIRD);
                    self.discard.add(a - BIRD);
                    self.take_dice(p, NONE, ALL_FOODS, 1, false, Source::Mat);
                }
            }
            Step::FoodForEgg { p } => {
                if a != DONE {
                    self.food[me(p)][(a - FOOD) as usize] -= 1;
                    self.lay(p, NONE, ANY_NEST, 1);
                }
            }
            Step::EggForCard { p } => {
                if a != DONE {
                    self.at_mut(p, a - PLACE).eggs -= 1;
                    self.draw(p, NONE, 1);
                }
            }
            Step::DiscardCard { p, n } => {
                self.from_hand(p, a - BIRD);
                self.discard.add(a - BIRD);
                if n > 1 {
                    self.push(Step::DiscardCard { p, n: n - 1 });
                }
            }
            Step::GainFood { p, slot, foods, n } => {
                self.food[me(p)][(a - FOOD) as usize] += 1;
                if n > 1 {
                    self.push(Step::GainFood { p, slot, foods, n: n - 1 });
                }
            }
            Step::PlayAnother { p, h, .. } => {
                if a != DONE {
                    self.play(p, a - BIRD, 1 << h);
                }
            }
            _ => self.answer_power(step, a),
        }
    }

    fn pay_food(&mut self, p: u8, bird: u8, due: Due) {
        if !due.is_paid() {
            self.push(Step::PayFood { p, bird, due });
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn pay_all(food: [u8; 5], due: Due, cost: &Due, out: &mut std::collections::BTreeSet<[u8; 5]>) {
        if due.is_paid() {
            out.insert(food);
            return;
        }
        let (foods, printed) = payments(&food, &due, cost);
        assert!(foods != 0 || printed, "dead end with {food:?} for {due:?}");
        if printed {
            let (mut f, mut paid) = (food, due.paid);
            (0..5).for_each(|i| (f[i], paid[i]) = (f[i] - due.need[i], paid[i] + due.need[i]));
            pay_all(f, Due { need: [0; 5], paid, ..due }, cost, out);
        }
        for f in (0..5).filter(|f| foods >> f & 1 == 1) {
            pay_all(without(&food, f), after(&due, f), cost, out);
        }
    }

    /// What is left after each way to pay, by trying every use of every food.
    fn brute(food: [u8; 5], units: &[u8], out: &mut std::collections::BTreeSet<[u8; 5]>) {
        let Some((&unit, rest)) = units.split_first() else {
            out.insert(food);
            return;
        };
        for f in (0..5).filter(|&f| food[f] > 0) {
            let left = without(&food, f);
            if unit >> f & 1 == 1 {
                brute(left, rest, out);
            } else {
                for g in (0..5).filter(|&g| left[g] > 0 && unit >> g & 1 == 0) {
                    brute(without(&left, g), rest, out);
                }
            }
        }
    }

    /// Every cost in the deck against every supply of up to 2 of each food: the
    /// questions have no dead end, and lead to exactly the payments the rules allow
    /// that aren't wasteful (leaving less of everything than another).
    #[test]
    fn paying_has_no_dead_end_no_waste_and_misses_nothing() {
        let mut costs: Vec<Due> = Vec::new();
        for b in 0..N_BIRDS as u8 {
            let c = start_cost(b);
            if !c.is_paid() && !costs.contains(&c) {
                costs.push(c);
            }
        }
        for due in costs {
            let mut units: Vec<u8> = Vec::new();
            (0..5).for_each(|f| units.extend((0..due.need[f]).map(|_| 1u8 << f)));
            units.extend((due.any != 0).then_some(due.any));
            units.extend((0..due.wild).map(|_| ALL_FOODS));
            for k in 0..243u32 {
                let food = std::array::from_fn(|i| (k / 3u32.pow(i as u32) % 3) as u8);
                let mut want = Default::default();
                brute(food, &units, &mut want);
                assert_eq!(feasible(&food, &due), !want.is_empty(), "{food:?} {due:?}");
                if !want.is_empty() {
                    let mut got = Default::default();
                    pay_all(food, due, &due, &mut got);
                    let worse = |a: &[u8; 5], b: &[u8; 5]| a != b && (0..5).all(|i| a[i] <= b[i]);
                    let best = want.iter().filter(|x| !want.iter().any(|y| worse(x, y))).copied().collect();
                    assert_eq!(got, best, "{food:?} {due:?}");
                }
            }
        }
    }
}
