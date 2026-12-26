//! What a seat sees, as `obs_dim(n)` numbers of about 0 to 1 for a network. The
//! layout is written down only here, as the order of the `part` calls; Python gets
//! the names and places from `layout(n)`.
//!
//! The first `obs_dim(2)` numbers mean the same for any number of players, with the
//! player on the seat's left as "the opponent", so that a network for one table can
//! start from another's. More players add `further`: the others in short, turn by
//! turn clockwise, and how the seat stands among all.
//!
//! Nothing hidden from `me` may be read: see the table in `state.rs`. The tests
//! change every hidden card and compare.

use std::sync::OnceLock;

use crate::data::*;
use crate::facts::{yields, YIELDS};
use crate::state::*;
use crate::turn::{feasible, start_cost, KINDS};

/// Numbers per place of a mat.
pub const PLACE_FACTS: [&str; 18] = [
    "bird", "points", "eggs", "room", "platform", "bowl", "cavity", "ground", "cached", "tucked", "brown", "pink_ready",
    "food", "cards", "laying", "power_points", "plays", "opponent",
];
/// Numbers for a card described by its facts.
pub const CARD_FACTS: [&str; 32] = [
    "card", "forest", "grassland", "wetland", "invertebrate", "seed", "fish", "fruit", "rodent", "wild", "food_cost",
    "points", "platform", "bowl", "cavity", "ground", "egg_limit", "wingspan", "predator", "brown", "white", "pink",
    "food", "cards", "laying", "power_points", "plays", "opponent", "affordable", "food_missing", "playable",
    "bonus_fit",
];
/// Numbers per habitat of a mat.
pub const ROW_FACTS: [&str; 4] = ["birds", "full", "egg_cost", "trade"];
/// Numbers per goal, after which goal it is.
pub const GOAL_FACTS: [&str; 6] = ["mine", "theirs", "scored", "now", "my_points", "their_points"];
/// What sets off a pink power still to be used, for the further opponents.
pub const PINKS: [&str; 6] = ["predator", "lay_eggs", "gain_food", "forest_bird", "grassland_bird", "wetland_bird"];
/// Numbers per player.
pub const STATS: [&str; 6] = ["food", "hand", "known_in_hand", "bonus_cards", "eggs", "egg_room"];

/// Named part of the observation, `from..to`.
pub type Part = (String, usize, usize);

struct Writer<'a> {
    out: &'a mut [f32],
    at: usize,
    parts: Option<&'a mut Vec<Part>>,
}

impl Writer<'_> {
    #[inline]
    fn part(&mut self, prefix: &str, name: &str, n: usize) -> &mut [f32] {
        let from = self.at;
        self.at += n;
        if let Some(v) = &mut self.parts {
            v.push((format!("{prefix}{name}"), from, self.at));
        }
        &mut self.out[from..from + n]
    }
}

static LAYOUT: [OnceLock<Vec<Part>>; MAX_PLAYERS + 1] = [const { OnceLock::new() }; MAX_PLAYERS + 1];

/// The parts at a table of `n`.
pub fn layout(n: u8) -> &'static [Part] {
    LAYOUT[n as usize].get_or_init(|| {
        let mut parts = Vec::new();
        let mut out = vec![0.0; 8192];
        write(&State::deal(n, 0, false), 0, &mut Writer { out: &mut out, at: 0, parts: Some(&mut parts) });
        parts
    })
}

pub fn obs_dim(n: u8) -> usize {
    layout(n).last().unwrap().2
}

/// Fill `out` (`obs_dim(s.n)` long) with what `me` sees.
pub fn observe(s: &State, me: u8, out: &mut [f32]) {
    out.fill(0.0);
    write(s, me, &mut Writer { out, at: 0, parts: None });
}

fn mark(out: &mut [f32], cards: &BirdSet, x: f32) {
    cards.iter().for_each(|b| out[b as usize] = x);
}

fn nests(out: &mut [f32], b: &Bird) {
    // a star nest is each of the four, as the rules have it
    (0..4u8).filter(|&n| b.nests(n)).for_each(|n| out[n as usize] = 1.0);
}

/// What the seat's own hand and mat say about cards it might play.
struct Own<'a> {
    s: &'a State,
    me: u8,
    open: u8,
    bonus: u32,
}

impl Own<'_> {
    fn affordable(&self, b: u8) -> bool {
        feasible(&self.s.food[self.me as usize], &start_cost(b))
    }
    fn playable(&self, b: u8) -> bool {
        bird(b).habitats & self.open != 0 && self.affordable(b)
    }
    fn missing(&self, b: u8) -> u8 {
        let (due, food) = (start_cost(b), &self.s.food[self.me as usize]);
        if due.any != 0 {
            return u8::from((0..N_FOODS).all(|f| due.any >> f & 1 == 0 || food[f] == 0));
        }
        let short: u8 = (0..N_FOODS).map(|f| due.need[f].saturating_sub(food[f])).sum();
        let spare: u8 = (0..N_FOODS).map(|f| food[f].saturating_sub(due.need[f])).sum();
        short + due.wild.saturating_sub(spare)
    }
    /// How many of the seat's bonus cards count this bird.
    fn fit(&self, b: u8) -> f32 {
        let one = |c: &u32| matches!(data().bonus[*c as usize].condition, Condition::Birds(set) if set.has(b));
        (0..N_BONUS as u32).filter(|c| self.bonus >> c & 1 == 1).filter(one).count() as f32
    }
    fn card(&self, out: &mut [f32], b: u8) {
        let x = bird(b);
        out[0] = 1.0;
        (0..3).filter(|h| x.habitats >> h & 1 == 1).for_each(|h| out[1 + h] = 1.0);
        for f in 0..N_FOODS {
            // half: one of several foods will do
            out[4 + f] = x.cost.need[f] as f32 / 3.0 + if x.cost.any >> f & 1 == 1 { 0.5 } else { 0.0 };
        }
        out[9] = x.cost.wild as f32 / 3.0;
        out[10] = (x.cost.need.iter().sum::<u8>() + x.cost.wild + u8::from(x.cost.any != 0)) as f32 / 3.0;
        out[11] = x.points as f32 / 9.0;
        nests(&mut out[12..16], x);
        out[16] = x.eggs as f32 / 6.0;
        out[17] = x.wingspan as f32 / 100.0;
        out[18] = f32::from(x.tags & PREDATOR != 0);
        if let Some(w) = x.power {
            out[19 + w.color as usize] = 1.0;
        }
        out[22..28].copy_from_slice(yields(b));
        out[28] = f32::from(self.affordable(b));
        out[29] = self.missing(b) as f32 / 3.0;
        out[30] = f32::from(self.playable(b));
        out[31] = self.fit(b) / 2.0;
    }
}

fn write(s: &State, me: u8, w: &mut Writer) {
    let opp = s.next(me);
    let (m, o) = (me as usize, opp as usize);
    let setup = s.in_setup();
    let playing = !setup && !s.is_over();
    let own = Own { s, me, open: s.open_habitats(me, 0b111), bonus: s.bonus[m] | s.dealt_bonus[m] };
    let asked = s.pending(me);

    // ---- the question; all zero when the seat isn't asked ----
    let q = w.part("", "decision", KINDS.len());
    if let Some(d) = asked {
        q[d.kind as usize] = 1.0;
    }
    w.part("", "choices_left", 1)[0] = asked.map_or(0.0, |d| d.n as f32 / 5.0);
    let due = w.part("", "food_due", N_FOODS + 2);
    if let Some(d) = asked {
        for f in 0..N_FOODS {
            due[f] = d.due.need[f] as f32 / 3.0 + if (d.due.any | d.due.half) >> f & 1 == 1 { 0.5 } else { 0.0 };
        }
        due[5] = d.due.wild as f32 / 3.0;
        due[6] = f32::from(d.due.half != 0);
    }
    let place = w.part("", "power_place", N_PLACES);
    if let Some(d) = asked.filter(|d| d.slot != NONE) {
        place[d.slot as usize] = 1.0;
    }
    w.part("", "power_is_mine", 1)[0] = f32::from(asked.is_some_and(|d| d.slot != NONE && d.owner == me));
    let card = w.part("", "card", CARD_FACTS.len());
    if let Some(d) = asked.filter(|d| d.bird != NONE) {
        own.card(card, d.bird);
    }

    // ---- the turn ----
    w.part("", "my_turn", 1)[0] = f32::from(playing && s.active == me);
    // Birds in the row still to be used this turn: a power means less if more follow.
    let left = w.part("", "row_left", N_PLACES);
    for step in &s.stack[..s.depth as usize] {
        if let Step::Row { p, h, col } = *step {
            (0..=col).map(|c| h * COLUMNS + c).filter(|&x| s.is_brown(p, x)).for_each(|x| left[x as usize] = 1.0);
        }
    }
    w.part("", "discards_due", 1)[0] = s.discards_due as f32 / 2.0;
    let round = w.part("", "round", MAX_ROUNDS as usize);
    if !s.is_over() {
        round[s.round as usize] = 1.0;
    }
    let later: u8 = TURNS.iter().skip(s.round as usize + 1).sum();
    let turns = w.part("", "turns_left", 3);
    if !s.is_over() {
        turns[0] = s.cubes[m] as f32 / 8.0;
        turns[1] = s.cubes[o] as f32 / 8.0;
        turns[2] = (s.cubes[m] + later) as f32 / 26.0;
    }
    w.part("", "first", 1)[0] = f32::from(playing && s.first == me);
    w.part("", "strong_birds", 1)[0] = f32::from(s.strong_birds);
    w.part("", "deck", 1)[0] = s.deck_len as f32 / N_BIRDS as f32;

    // ---- the birdfeeder ----
    let dice = w.part("", "dice", 6);
    (0..6).for_each(|i| dice[i] = s.dice[i] as f32 / 3.0);
    // the foods to be had: spares the network working out the two-food face
    let have = w.part("", "dice_foods", N_FOODS);
    (0..N_FOODS).for_each(|f| have[f] = f32::from(s.dice[f] > 0 || f < 2 && s.dice[TWO_FOOD] > 0));
    w.part("", "can_reroll", 1)[0] = f32::from(s.can_reroll());

    // ---- goals: the tile, then `GOAL_FACTS` ----
    for (r, &g) in s.goals.iter().enumerate() {
        let x = w.part(["goal0_", "goal1_", "goal2_", "goal3_"][r], "tile", N_GOALS);
        x[g as usize] = 1.0;
        let x = w.part(["goal0_", "goal1_", "goal2_", "goal3_"][r], "facts", GOAL_FACTS.len());
        x[0] = s.goal_count(me, g) as f32 / 8.0;
        x[1] = s.goal_count(opp, g) as f32 / 8.0;
        x[2] = f32::from(r < s.round as usize);
        x[3] = f32::from(r == s.round as usize);
        x[4] = s.goal_points[m][r] as f32 / 7.0;
        x[5] = s.goal_points[o][r] as f32 / 7.0;
    }

    // ---- the seat and the opponent on its left ----
    for (prefix, p) in [("my_", me), ("opp_", opp)] {
        // An opponent's setup is secret until all are done: their part stays zero.
        let hidden = setup && p == opp;
        player(s, p, w, prefix, hidden, p == me);
        // Row and column are where the numbers stand. Which bird it is comes from
        // `my_birds` / `opp_birds`: a name per place would take 5,400 numbers.
        let mat = w.part(prefix, "mat", N_PLACES * PLACE_FACTS.len());
        for c in s.places(p) {
            let (at, b) = (s.at(p, c), bird(s.at(p, c).bird));
            let x = &mut mat[c as usize * PLACE_FACTS.len()..][..PLACE_FACTS.len()];
            x[0] = 1.0;
            x[1] = b.points as f32 / 9.0;
            x[2] = at.eggs as f32 / 6.0;
            x[3] = s.room(p, c) as f32 / 6.0;
            nests(&mut x[4..8], b);
            x[8] = at.cached as f32 / 5.0;
            x[9] = at.tucked as f32 / 5.0;
            // a white power is spent, so it isn't shown
            let color = b.power.map(|w| w.color).filter(|&c| c != Color::White);
            x[10] = f32::from(color == Some(Color::Brown));
            x[11] = f32::from(color == Some(Color::Pink) && !at.used);
            if color.is_some() {
                x[12..18].copy_from_slice(yields(at.bird));
            }
        }
    }

    // ---- cards by name ----
    let tray = s.tray.iter().filter(|&&b| b != NONE).fold(BirdSet::default(), |mut t, &b| {
        t.add(b);
        t
    });
    let draft = if s.draft_hidden(me) { s.draft.minus(&s.draft.minus(&s.draft_seen)) } else { s.draft };
    let offered = s.dealt[m].union(&draft);
    let mine = s.hand[m];
    mark(w.part("", "hand", N_BIRDS), &mine, 1.0);
    // Cards to be had: those laid out for this choice, and at half the tray (its
    // places are in `tray`), so that both share one block.
    let open = w.part("", "open", N_BIRDS);
    mark(open, &tray, 0.5);
    mark(open, &offered, 1.0);
    // For each card above, whether food and eggs would let it be played now, and
    // how many own bonus cards count it: products a small network can't form.
    let all = mine.union(&tray).union(&offered);
    let x = w.part("", "playable", N_BIRDS);
    all.iter().for_each(|b| x[b as usize] = f32::from(own.playable(b)));
    let x = w.part("", "bonus_fit", N_BIRDS);
    if own.bonus != 0 {
        all.iter().for_each(|b| x[b as usize] = own.fit(b) / 2.0);
    }
    for (name, p) in [("my_birds", me), ("opp_birds", opp)] {
        let x = w.part("", name, N_BIRDS);
        s.places(p).for_each(|c| x[s.at(p, c).bird as usize] = 1.0);
    }
    // Seen going to the opponent's hand and not since; after a hidden tuck it may be under a bird.
    mark(w.part("", "opp_known", N_BIRDS), &s.shown[o], 1.0);
    // Discarded, or tucked where the seat saw it. What is in no part may still be drawn.
    let gone = s.tucked_seen.iter().fold(s.discard.union(&s.tucked_hand[m]), |all, x| all.union(x));
    mark(w.part("", "gone", N_BIRDS), &gone, 1.0);
    // The draw answers name places of the tray, so each place describes its card.
    let x = w.part("", "tray", 3 * CARD_FACTS.len());
    for (i, &b) in s.tray.iter().enumerate().filter(|(_, &b)| b != NONE) {
        own.card(&mut x[i * CARD_FACTS.len()..][..CARD_FACTS.len()], b);
    }

    // ---- own bonus cards ----
    let offer = s.dealt_bonus[m] | if s.active == me { s.bonus_offer } else { 0 };
    let has = |set: u32| (0..N_BONUS as u8).filter(move |c| set >> c & 1 == 1);
    let x = w.part("", "bonus", N_BONUS);
    has(s.bonus[m]).for_each(|c| x[c as usize] = 1.0);
    let x = w.part("", "bonus_offer", N_BONUS);
    has(offer).for_each(|c| x[c as usize] = 1.0);
    // How far each held or offered card is, its points now, and the hand's cards for it.
    let x = w.part("", "bonus_count", N_BONUS);
    has(s.bonus[m] | offer).for_each(|c| x[c as usize] = s.bonus_count(me, c) as f32 / 5.0);
    let x = w.part("", "bonus_points", N_BONUS);
    has(s.bonus[m] | offer).for_each(|c| x[c as usize] = s.bonus_points(me, c) as f32 / 7.0);
    let x = w.part("", "bonus_in_hand", N_BONUS);
    for c in has(s.bonus[m] | offer) {
        if let Condition::Birds(set) = data().bonus[c as usize].condition {
            x[c as usize] = mine.iter().filter(|&b| set.has(b)).count() as f32 / 5.0;
        }
    }
    if s.n > 2 {
        further(s, me, w, asked.filter(|d| d.slot != NONE).map(|d| d.owner));
    }
}

/// A player's things in numbers.
fn player(s: &State, p: u8, w: &mut Writer, prefix: &str, hidden: bool, own: bool) {
    let i = p as usize;
    let food = w.part(prefix, "food", N_FOODS);
    if !hidden {
        (0..N_FOODS).for_each(|f| food[f] = s.food[i][f] as f32 / 5.0);
    }
    let eggs = s.eggs(p);
    let x = w.part(prefix, "stats", STATS.len());
    if !hidden {
        x[0] = s.food[i].iter().sum::<u8>() as f32 / 10.0;
        x[1] = s.hand[i].len() as f32 / 10.0;
        x[2] = s.shown[i].len() as f32 / 10.0;
        x[3] = s.bonus[i].count_ones() as f32 / 3.0;
        x[4] = eggs as f32 / 20.0;
        x[5] = s.places(p).map(|c| s.room(p, c)).sum::<u8>() as f32 / 20.0;
    }
    let rows = w.part(prefix, "rows", 3 * ROW_FACTS.len());
    for h in 0..3 {
        let n = s.count[i][h];
        let x = &mut rows[h * ROW_FACTS.len()..];
        x[0] = n as f32 / 5.0;
        x[1] = f32::from(n == COLUMNS);
        x[2] = EGG_COST.get(n as usize).map_or(0.0, |&c| c as f32 / 2.0);
        x[3] = f32::from(n % 2 == 1);
    }
    let x = w.part(prefix, "score", 7);
    let mut score = s.score(p);
    if !own {
        score[1] = 0; // their bonus cards are secret; `stats` has how many
    }
    (0..6).for_each(|c| x[c] = score[c] as f32 / 30.0);
    x[6] = score.iter().sum::<u16>() as f32 / 100.0;
}

/// What three to five players add. The opponents after the first are shown by row
/// instead of by place, and their birds by name share one block.
fn further(s: &State, me: u8, w: &mut Writer, owner: Option<u8>) {
    let n = s.n as usize;
    let setup = s.in_setup();
    let playing = !setup && !s.is_over();
    // by how many places to the left: whose turn, who began the round, whose power it is
    for (name, seat) in [("turn_of", playing.then_some(s.active)), ("began", playing.then_some(s.first)), ("power_of", owner)] {
        let x = w.part("", name, n);
        s.clockwise(me).zip(x).for_each(|(p, x)| *x = f32::from(seat == Some(p)));
    }
    let now: [_; 4] = std::array::from_fn(|r| s.goal_places(r));
    let x = w.part("", "goal_points_now", 4);
    (0..4).for_each(|r| x[r] = now[r][me as usize] as f32 / 7.0);
    let x = w.part("", "goal_best_other", 4);
    (0..4).for_each(|r| x[r] = s.others(me).map(|p| s.goal_count(p, s.goals[r])).max().unwrap_or(0) as f32 / 8.0);
    // points ahead of each opponent, bonus cards left out
    let open = |p: u8| {
        let x = s.score(p);
        (x.iter().sum::<u16>() - x[1]) as f32
    };
    let x = w.part("", "lead", n - 1);
    s.others(me).zip(x).for_each(|(p, x)| *x = ((open(me) - open(p)) / 50.0).clamp(-1.0, 1.0));

    for (p, prefix) in s.others(me).skip(1).zip(["opp2_", "opp3_", "opp4_"]) {
        let i = p as usize;
        player(s, p, w, prefix, setup, false);
        w.part(prefix, "turns_left", 1)[0] = if s.is_over() { 0.0 } else { s.cubes[i] as f32 / 8.0 };
        let x = w.part(prefix, "goal_counts", 4);
        (0..4).for_each(|r| x[r] = s.goal_count(p, s.goals[r]) as f32 / 8.0);
        let x = w.part(prefix, "goal_points", 4);
        (0..4).for_each(|r| x[r] = s.goal_points[i][r] as f32 / 7.0);
        // what one use of each row's brown powers brings
        let x = w.part(prefix, "row_powers", 3 * YIELDS.len());
        for c in s.places(p).filter(|&c| s.is_brown(p, c)) {
            let row = &mut x[(c / COLUMNS) as usize * YIELDS.len()..][..YIELDS.len()];
            row.iter_mut().zip(yields(s.at(p, c).bird)).for_each(|(x, y)| *x += y / 2.0);
        }
        let x = w.part(prefix, "pinks", PINKS.len());
        for c in s.places(p).filter(|&c| !s.at(p, c).used) {
            let k = match s.power_at(p, c).map(|w| w.effect) {
                Some(Effect::PinkPredator { .. }) => 0,
                Some(Effect::PinkLay { .. }) => 1,
                Some(Effect::PinkFood { .. }) => 2,
                Some(Effect::PinkPlayed { habitat, .. }) => 3 + habitat as usize,
                _ => continue,
            };
            x[k] = 1.0;
        }
    }
    let x = w.part("", "further_birds", N_BIRDS);
    s.others(me).skip(1).for_each(|p| s.places(p).for_each(|c| x[s.at(p, c).bird as usize] = 1.0));
    let x = w.part("", "further_known", N_BIRDS);
    s.others(me).skip(1).for_each(|p| mark(x, &s.shown[p as usize], 1.0));
}

const _: () = assert!(YIELDS.len() == 6 && CARD_FACTS.len() == 32 && PLACE_FACTS.len() == 18);
