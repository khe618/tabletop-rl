//! Deal again what one seat can't see, for bots that think ahead: the copy looks
//! exactly the same to that seat, and every hidden card is a fair draw from the
//! cards it can't place.
//!
//! What the seat knows beyond single cards is kept:
//! - **Setup.** The opponents start theirs again. How many birds they have kept so
//!   far is as hidden as which.
//! - **Cards it saw go to an opponent's hand** stay there, unless one was tucked
//!   unseen since. Then the tucks are drawn again from what the hand held at the
//!   time (`State::flow`), each card alike.
//! - **A bird an opponent is paying for** stays: it is about to be shown.
//!
//! Not used: what the opponent's choices suggest about their cards, and, once the
//! deck has run out, that the new deck is made of cards already seen.

use crate::data::{BirdSet, N_BIRDS, N_BONUS, N_FOODS};
use crate::rng::Rng;
use crate::state::*;

impl State {
    /// See the top of the file. All further luck comes from `rng` too.
    pub fn redeal(&mut self, me: u8, rng: &mut Rng) {
        if self.in_setup() {
            for q in self.others(me).map(usize::from) {
                self.dealt[q] = self.dealt[q].union(&std::mem::take(&mut self.hand[q]));
                self.dealt_bonus[q] |= std::mem::take(&mut self.bonus[q]);
                (self.food[q], self.owed[q], self.setup[q]) = ([1; N_FOODS], 0, 0);
            }
            return self.deal_unseen(me, rng);
        }
        if self.is_over() || self.top().0 == me {
            return self.deal_unseen(me, rng);
        }
        // An opponent is being asked: the answers depend on the new cards. "Play
        // another bird" is only asked with one to play, so deal until there is.
        let tries = if matches!(self.stack[self.depth as usize - 1], Step::PlayAnother { .. }) { 50 } else { 1 };
        let start = self.clone();
        for _ in 0..tries {
            *self = start.clone();
            self.deal_unseen(me, rng);
            let Step::PlayAnother { p: o, h, .. } = self.stack[self.depth as usize - 1] else { break };
            if !self.playable(o, 1 << h).is_empty() {
                break;
            }
        }
        self.advance();
    }

    fn deal_unseen(&mut self, me: u8, rng: &mut Rng) {
        let m = me as usize;
        self.rng = Rng::new(rng.next_u64());

        // The birds being paid for, by who plays them.
        let mut open = [BirdSet::default(); MAX_PLAYERS];
        for step in &self.stack[..self.depth as usize] {
            match *step {
                Step::Habitat { p, bird, .. } | Step::PayEggs { p, bird, .. } | Step::PayFood { p, bird, .. }
                | Step::PutDown { p, bird, .. }
                    if p != me =>
                {
                    open[p as usize].add(bird)
                }
                _ => {}
            }
        }
        let pool = open.iter().fold(self.unseen_by(me), |pool, x| pool.minus(x));
        for o in self.others(me).map(usize::from) {
            if !self.tucked_hand[o].is_empty() && !self.shown[o].is_empty() {
                self.redo_tucks(o, &open[o], rng);
            }
        }

        // A random swap of names among the unseen cards deals them all at once.
        let from: Vec<u8> = pool.iter().collect();
        let mut to = from.clone();
        rng.shuffle(&mut to);
        let mut name: [u8; N_BIRDS] = std::array::from_fn(|i| i as u8);
        from.iter().zip(&to).for_each(|(&a, &b)| name[a as usize] = b);
        let rename = |s: &mut BirdSet| {
            let mut out = BirdSet::default();
            s.iter().for_each(|b| out.add(name[b as usize]));
            *s = out;
        };
        self.deck[..self.deck_len as usize].iter_mut().for_each(|b| *b = name[*b as usize]);
        for o in self.others(me).map(usize::from) {
            rename(&mut self.dealt[o]);
            rename(&mut self.hand[o]);
            rename(&mut self.tucked_hand[o]);
        }
        self.tucked_deck.iter_mut().for_each(rename);
        rename(&mut self.draft);

        // The same for bonus cards: all but the seat's own and those it turned down.
        let offer_is_mine = self.active == me;
        let mut known = self.bonus[m] | self.dealt_bonus[m] | self.bonus_discard & self.bonus_seen[m];
        if offer_is_mine {
            known |= self.bonus_offer;
        }
        let from: Vec<u8> = (0..N_BONUS as u8).filter(|b| known >> b & 1 == 0).collect();
        let mut to = from.clone();
        rng.shuffle(&mut to);
        let mut name: [u8; N_BONUS] = std::array::from_fn(|i| i as u8);
        from.iter().zip(&to).for_each(|(&a, &b)| name[a as usize] = b);
        let rename =
            |x: &mut u32| *x = (0..N_BONUS).filter(|&b| *x >> b & 1 == 1).fold(0, |s, b| s | 1 << name[b]);
        self.bonus_deck[..self.bonus_len as usize].iter_mut().for_each(|b| *b = name[*b as usize]);
        for o in self.others(me).map(usize::from) {
            rename(&mut self.bonus[o]);
            rename(&mut self.dealt_bonus[o]);
            rename(&mut self.bonus_seen[o]);
        }
        rename(&mut self.bonus_discard);
        rename(&mut self.bonus_offer);
    }

    /// Draw again which of `o`'s cards lie under birds, some of which the other seats
    /// have seen. The unseen ones only change places; their names are dealt later.
    fn redo_tucks(&mut self, o: usize, open: &BirdSet, rng: &mut Rng) {
        let flow = self.flow_of(o as u8);
        // The unseen cards that must still be in the hand after each entry, to be shown later.
        let mut need_after = [0i32; MAX_FLOW];
        let mut need = 0;
        for (i, &x) in flow.iter().enumerate().rev() {
            need_after[i] = need;
            match x {
                FLOW_CARD => need = (need - 1).max(0),
                FLOW_SHOW => need += 1,
                _ => {}
            }
        }
        let mut seen = Vec::with_capacity(16);
        let mut unseen = 0i32;
        for (i, &x) in flow.iter().enumerate() {
            match x {
                FLOW_CARD => unseen += 1,
                FLOW_SHOW => unseen -= 1,
                FLOW_TUCK => {
                    let free = if unseen > need_after[i] { unseen as usize } else { 0 };
                    if free + seen.len() > 0 {
                        let k = rng.below(free + seen.len());
                        if k < free {
                            unseen -= 1;
                        } else {
                            seen.swap_remove(k - free);
                        }
                    }
                }
                b => seen.push(b),
            }
        }
        let all = self.hand[o].union(&self.tucked_hand[o]);
        let rest: Vec<u8> = all.minus(&self.shown[o]).minus(open).iter().collect();
        let mut hand = *open;
        seen.iter().for_each(|&b| hand.add(b));
        let size = self.hand[o].len();
        // Only a history that was cut short (`flow_push`) can miss the hand's size.
        let fill: Vec<u8> = self.shown[o].minus(&hand).iter().collect();
        for b in rest.into_iter().chain(fill) {
            if hand.len() < size {
                hand.add(b);
            }
        }
        while hand.len() > size {
            let b = hand.minus(open).iter().next().expect("a card to tuck");
            hand.del(b);
        }
        self.hand[o] = hand;
        self.tucked_hand[o] = all.minus(&hand);
    }
}
