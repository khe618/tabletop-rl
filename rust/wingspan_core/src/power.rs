//! Bird powers: what each effect in the data README does. Rulings are named by
//! their number in `docs/wingspan-rulings.md`.
//!
//! Whether to use a power is only asked where skipping it could be better
//! (ruling 62): it costs something, helps the opponent, or takes from the
//! birdfeeder. "Done" on its first question is then the way to skip it, or a
//! yes/no question if it has no other. A power that was picked to be repeated is
//! not asked about again (`chosen`).

use crate::answer::*;
use crate::data::*;
use crate::state::*;

impl State {
    /// A brown or white power comes up.
    pub(crate) fn power(&mut self, p: u8, slot: u8, chosen: bool) {
        // the bird may have moved away
        let Some(power) = self.power_at(p, slot) else { return };
        if !self.can_use(p, slot, power.effect) {
            return;
        }
        if !chosen && self.ask_first(p, power.effect) {
            return self.push(Step::UsePower { p, slot });
        }
        self.use_power(p, slot, power.effect, !chosen);
    }

    /// Would the power do anything for its owner now?
    fn can_use(&self, p: u8, slot: u8, effect: Effect) -> bool {
        let me = p as usize;
        match effect {
            Effect::FeederFood { foods, .. } => self.dice_for(foods) != 0 || self.can_reroll(),
            Effect::SupplyFood { .. } | Effect::EachGainsDie | Effect::CacheSupply { .. } => true,
            Effect::FewestGain { habitat, die } => self.has_fewest(p, habitat) && (die || self.can_draw()),
            Effect::TradeFood => self.foods_of(p) != 0,
            Effect::RollDice { .. } => self.dice_inside() < 5,
            Effect::Hunt { .. } | Effect::AllDraw { .. } => self.deck_has_card(),
            Effect::TuckHand { .. } => !self.hand[me].is_empty(),
            Effect::PayTuckDeck { food, .. } => self.food[me][food as usize] > 0 && self.deck_has_card(),
            Effect::DiscardEgg { cards, .. } => self.eggs_for_power(p, slot) != 0 && (!cards || self.can_draw()),
            Effect::Draw { .. } | Effect::Draft { .. } => self.can_draw(),
            Effect::DrawTray => self.tray != [NONE; 3],
            Effect::DrawBonus { .. } => self.bonus_len > 0 || self.bonus_discard != 0,
            Effect::LayEgg { here: true, .. } => self.room(p, slot) > 0,
            Effect::LayEgg { .. } => self.with_room(p, ANY_NEST) != 0,
            Effect::LayEach { nest, .. } | Effect::AllLay { nest, .. } => self.with_room(p, nest) != 0,
            Effect::PlayAnother { habitat } => {
                let h = if habitat == 255 { slot / COLUMNS } else { habitat };
                !self.playable(p, 1 << h).is_empty()
            }
            Effect::Move => self.moves(p, slot) != 0,
            Effect::Repeat { .. } => self.repeatable(p, slot) != 0,
            // set off by events, see `pink`
            Effect::PinkPredator { .. } | Effect::PinkLay { .. } | Effect::PinkFood { .. } | Effect::PinkPlayed { .. } => false,
        }
    }

    /// Is a yes/no question needed before the power starts?
    fn ask_first(&self, p: u8, effect: Effect) -> bool {
        let any = |is: &dyn Fn(u8) -> bool| self.others(p).any(is);
        match effect {
            // a cost
            Effect::PayTuckDeck { .. } => true,
            // others gain too
            Effect::SupplyFood { everyone, .. } => everyone,
            Effect::AllDraw { .. } | Effect::Draft { .. } => true,
            Effect::FewestGain { habitat, die: false } => any(&|o| self.has_fewest(o, habitat)),
            Effect::AllLay { nest, .. } => any(&|o| self.with_room(o, nest) != 0),
            // success would feed someone else's scavengers
            Effect::Hunt { .. } | Effect::RollDice { .. } => any(&|o| self.scavenger_ready(o)),
            _ => false,
        }
    }

    /// `may`: the first question also offers to skip the power.
    fn use_power(&mut self, p: u8, slot: u8, effect: Effect, may: bool) {
        #[cfg(test)]
        crate::tests::note_used(self.at(p, slot).bird);
        let me = p as usize;
        match effect {
            Effect::FeederFood { foods, all: true, .. } => self.push(Step::TakeAll { p, slot, foods, may }),
            Effect::FeederFood { foods, may_cache, .. } => {
                self.push(Step::TakeDie { p, slot, foods, n: 1, cache: may_cache, may, from: Source::Power })
            }
            Effect::SupplyFood { foods, count, everyone } => {
                for q in self.clockwise(p).rev().filter(|&q| everyone || q == p) {
                    self.push(Step::GainFood { p: q, slot, foods, n: count });
                }
            }
            Effect::EachGainsDie => self.push(Step::WhoFirst { p, slot, may }),
            Effect::FewestGain { habitat, die: true } => {
                if self.others(p).any(|o| self.has_fewest(o, habitat)) {
                    self.push(Step::WhoFirst { p, slot, may });
                } else {
                    self.take_dice(p, slot, ALL_FOODS, 1, may, Source::Power);
                }
            }
            Effect::FewestGain { habitat, die: false } => {
                for q in self.clockwise(p).rev() {
                    if self.has_fewest(q, habitat) {
                        self.draw(q, slot, 1);
                    }
                }
            }
            Effect::TradeFood => self.push(Step::GiveFood { p, slot, may }),
            Effect::CacheSupply { count } => self.at_mut(p, slot).cached += count,
            Effect::RollDice { food } => {
                self.last_roll = self.roll(5 - self.dice_inside());
                if self.last_roll[food as usize] > 0 || food < 2 && self.last_roll[TWO_FOOD] > 0 {
                    self.at_mut(p, slot).cached += 1;
                    self.set_off_pink(p, Event::Predator);
                }
            }
            Effect::Hunt { below } => {
                let b = self.pop_deck().expect("a card to hunt");
                self.last_hunt = b;
                if bird(b).wingspan < below {
                    self.tucked_seen[me].add(b);
                    self.at_mut(p, slot).tucked += 1;
                    self.set_off_pink(p, Event::Predator);
                } else {
                    self.discard.add(b);
                }
            }
            Effect::TuckHand { .. } => self.push(Step::Tuck { p, slot, may }),
            Effect::PayTuckDeck { food, count } => {
                self.food[me][food as usize] -= 1;
                for _ in 0..count {
                    // fewer if the cards run out (ruling 20)
                    if let Some(b) = self.pop_deck() {
                        self.tucked_deck[me].add(b);
                        self.at_mut(p, slot).tucked += 1;
                    }
                }
            }
            Effect::DiscardEgg { .. } => self.push(Step::DiscardEgg { p, slot, may }),
            Effect::Draw { count, discard } => {
                self.push(Step::Draw { p, slot, n: count, discard, draft: false });
            }
            Effect::AllDraw { count } => {
                for seat in self.clockwise(p) {
                    for _ in 0..count {
                        if let Some(b) = self.pop_deck() {
                            self.to_hand(seat, b, false);
                        }
                    }
                }
            }
            Effect::Draft { extra } => {
                self.push(Step::DraftRest { p });
                self.clockwise(p).rev().for_each(|q| self.push(Step::DraftPick { p: q, slot }));
                self.push(Step::Draw { p, slot, n: self.n + extra, discard: 0, draft: true });
            }
            Effect::DrawTray => {
                for b in std::mem::replace(&mut self.tray, [NONE; 3]) {
                    if b != NONE {
                        self.to_hand(p, b, true);
                    }
                }
            }
            Effect::DrawBonus { draw, keep } => {
                for _ in 0..draw {
                    if let Some(b) = self.pop_bonus() {
                        self.bonus_offer |= 1 << b;
                    }
                }
                self.bonus_seen[me] |= self.bonus_offer;
                self.push(Step::KeepBonus { p, slot, n: keep });
            }
            Effect::LayEgg { here: true, count } => {
                let n = count.min(self.room(p, slot));
                self.at_mut(p, slot).eggs += n;
            }
            Effect::LayEgg { count, .. } => self.lay(p, slot, ANY_NEST, count),
            Effect::LayEach { nest, count } => {
                let slots = self.with_room(p, nest);
                for s in (0..N_PLACES as u8).filter(|s| slots >> s & 1 == 1) {
                    let n = count.min(self.room(p, s));
                    self.at_mut(p, s).eggs += n;
                }
            }
            // Each egg of yours on a different bird (ruling 26).
            Effect::AllLay { nest, extra } => {
                for q in self.clockwise(p).rev() {
                    let n = if q == p { 1 + extra } else { 1 };
                    self.push(Step::Lay { p: q, slot, nest, n, exclude: 0, spread: true });
                }
            }
            Effect::PlayAnother { habitat } => {
                let h = if habitat == 255 { slot / COLUMNS } else { habitat };
                self.push(Step::PlayAnother { p, slot, h });
            }
            Effect::Move => self.push(Step::Move { p, slot, may }),
            Effect::Repeat { .. } => self.push(Step::Repeat { p, slot, may }),
            Effect::PinkPredator { .. } | Effect::PinkLay { .. } | Effect::PinkFood { .. } | Effect::PinkPlayed { .. } => {
                unreachable!("pink powers go through `pink`")
            }
        }
    }

    /// `event`, on `p`'s turn, may set off everyone else's pink powers: one player
    /// after another, starting on `p`'s left (ruling 37).
    pub(crate) fn set_off_pink(&mut self, p: u8, event: Event) {
        self.others(p).rev().for_each(|q| self.push(Step::Pink { p: q, slot: 0, event }));
    }

    /// `p`'s pink powers from `slot` on that `event`, on another player's turn,
    /// sets off. Each works once between two of p's turns; declining doesn't use it
    /// up. Several go left to right, forest first (ruling 36).
    pub(crate) fn pink(&mut self, p: u8, slot: u8, event: Event) {
        for s in slot..N_PLACES as u8 {
            let Some(Power { color: Color::Pink, effect }) = self.power_at(p, s) else { continue };
            if self.at(p, s).used {
                continue;
            }
            match (effect, event) {
                (Effect::PinkPredator { count }, Event::Predator) => {
                    self.push(Step::Pink { p, slot: s + 1, event });
                    self.take_dice(p, s, ALL_FOODS, count, true, Source::Pink);
                }
                (Effect::PinkLay { nest, count }, Event::LayEggs) => {
                    let exclude = 1 << s;
                    if self.with_room(p, nest) & !exclude == 0 {
                        continue;
                    }
                    self.at_mut(p, s).used = true;
                    self.push(Step::Pink { p, slot: s + 1, event });
                    self.push(Step::Lay { p, slot: s, nest, n: count, exclude, spread: false });
                }
                (Effect::PinkFood { count, .. }, Event::GainFood) if self.rodent => {
                    self.at_mut(p, s).used = true;
                    self.at_mut(p, s).cached += count;
                    #[cfg(test)]
                    crate::tests::note_used(self.at(p, s).bird);
                    continue;
                }
                (Effect::PinkPlayed { habitat, foods }, Event::Played(h)) if h == habitat => {
                    self.push(Step::Pink { p, slot: s + 1, event });
                    if foods == 0 {
                        self.push(Step::Tuck { p, slot: s, may: true });
                    } else {
                        self.at_mut(p, s).used = true;
                        self.push(Step::GainFood { p, slot: s, foods, n: 1 });
                    }
                }
                _ => continue,
            }
            #[cfg(test)]
            crate::tests::note_used(self.at(p, s).bird);
            return;
        }
    }

    pub(crate) fn answer_power(&mut self, step: Step, a: u8) {
        if a == DONE {
            return;
        }
        match step {
            Step::UsePower { p, slot } => {
                if a == YES {
                    self.push(Step::Power { p, slot, chosen: true });
                }
            }
            // Each may still decline the die itself (ruling 3).
            Step::WhoFirst { p, slot, .. } => {
                let first = self.clockwise(p).nth(first_of(a) as usize).expect("a seat");
                for q in self.clockwise(first).rev() {
                    if self.takes_die(q, p, slot) {
                        self.take_dice(q, slot, ALL_FOODS, 1, true, Source::Power);
                    }
                }
            }
            Step::Tuck { p, slot, .. } => {
                let b = a - BIRD;
                self.tuck_hidden(p, b);
                self.at_mut(p, slot).tucked += 1;
                match self.power_at(p, slot).map(|w| w.effect) {
                    Some(Effect::TuckHand { then }) => match then {
                        Then::Draw => self.draw(p, slot, 1),
                        Then::EggHere => {
                            if self.room(p, slot) > 0 {
                                self.at_mut(p, slot).eggs += 1;
                            }
                        }
                        Then::EggAnywhere => self.lay(p, slot, ANY_NEST, 1),
                        Then::Food(foods) => self.push(Step::GainFood { p, slot, foods, n: 1 }),
                    },
                    _ => self.at_mut(p, slot).used = true,
                }
            }
            Step::GiveFood { p, slot, .. } => {
                let f = a - FOOD;
                self.food[p as usize][f as usize] -= 1;
                self.push(Step::GainFood { p, slot, foods: ALL_FOODS & !(1 << f), n: 1 });
            }
            Step::DiscardEgg { p, slot, .. } => {
                self.at_mut(p, a - PLACE).eggs -= 1;
                if let Some(Effect::DiscardEgg { cards, count, .. }) = self.power_at(p, slot).map(|w| w.effect) {
                    if cards {
                        self.draw(p, slot, count);
                    } else {
                        self.push(Step::GainFood { p, slot, foods: ALL_FOODS, n: count });
                    }
                }
            }
            Step::DraftPick { p, .. } => {
                let b = a - BIRD;
                self.draft.del(b);
                // Whoever picked before has seen what was left, so when the last player
                // picks all others know the cards.
                let last = self.next(p) == self.active;
                self.to_hand(p, b, last || self.draft_seen.has(b));
            }
            Step::KeepBonus { p, slot, n } => {
                let b = 1 << (a - BONUS);
                self.bonus[p as usize] |= b;
                self.bonus_offer &= !b;
                if n > 1 && self.bonus_offer != 0 {
                    self.push(Step::KeepBonus { p, slot, n: n - 1 });
                } else {
                    self.bonus_discard |= std::mem::take(&mut self.bonus_offer);
                }
            }
            Step::Repeat { p, .. } => self.push(Step::Power { p, slot: a - PLACE, chosen: true }),
            Step::Move { p, slot, .. } => {
                let h = a - HABITAT;
                let n = &mut self.count[p as usize];
                let to = h * COLUMNS + n[h as usize];
                n[h as usize] += 1;
                n[(slot / COLUMNS) as usize] -= 1;
                *self.at_mut(p, to) = std::mem::replace(self.at_mut(p, slot), EMPTY);
            }
            _ => unreachable!("not a power's question: {step:?}"),
        }
    }

    // ---- what a power may choose from ----

    /// Has `p` as few birds in the habitat as anyone (none counts, ties count: ruling 30)?
    fn has_fewest(&self, p: u8, h: u8) -> bool {
        self.others(p).all(|o| self.count[p as usize][h as usize] <= self.count[o as usize][h as usize])
    }

    /// Does `q` get a die from the power in `slot` of `p`, which gives several players one?
    pub(crate) fn takes_die(&self, q: u8, p: u8, slot: u8) -> bool {
        match self.power_at(p, slot).map(|w| w.effect) {
            Some(Effect::FewestGain { habitat, .. }) => self.has_fewest(q, habitat),
            _ => true,
        }
    }

    /// Birds whose egg the power in `slot` may discard (ruling 28).
    pub(crate) fn eggs_for_power(&self, p: u8, slot: u8) -> u16 {
        let own = match self.power_at(p, slot).map(|w| w.effect) {
            Some(Effect::DiscardEgg { others: true, .. }) => 1 << slot,
            _ => 0,
        };
        self.with_eggs(p) & !own
    }

    /// Habitats the bird in `slot` can move to: other ones with a free place, if
    /// nothing is to its right.
    pub(crate) fn moves(&self, p: u8, slot: u8) -> u8 {
        let (home, count) = (slot / COLUMNS, &self.count[p as usize]);
        if count[home as usize] != slot % COLUMNS + 1 {
            return 0;
        }
        (0..3u8).filter(|&h| h != home && count[h as usize] < COLUMNS).fold(0, |m, h| m | 1 << h)
    }

    /// Other birds in the row whose power the one in `slot` can repeat to some
    /// effect. Never another repeating bird (ruling 42).
    pub(crate) fn repeatable(&self, p: u8, slot: u8) -> u16 {
        let Some(Power { effect: Effect::Repeat { predator }, .. }) = self.power_at(p, slot) else { return 0 };
        let h = slot / COLUMNS;
        (h * COLUMNS..h * COLUMNS + self.count[p as usize][h as usize])
            .filter(|&s| s != slot && self.is_brown(p, s))
            .filter(|&s| !predator || self.bird_at(p, s).is_some_and(|b| b.tags & PREDATOR != 0))
            .filter(|&s| match self.power_at(p, s) {
                Some(Power { effect: Effect::Repeat { .. }, .. }) | None => false,
                Some(w) => self.can_use(p, s, w.effect),
            })
            .fold(0, |m, s| m | 1 << s)
    }
}
