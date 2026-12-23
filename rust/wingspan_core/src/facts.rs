//! What each bird's power is roughly worth, as numbers for the observation and
//! the scripted bots. Estimates only: the rules never read them.

use std::sync::OnceLock;

use crate::data::*;

/// What one use of a power brings on average: food, cards, eggs, points (cached
/// food, tucked cards, bonus cards), further plays or repeats, and how much of
/// it goes to the opponent.
pub const YIELDS: [&str; 6] = ["food", "cards", "eggs", "points", "plays", "opponent"];
pub const Y_FOOD: usize = 0;
pub const Y_CARDS: usize = 1;
pub const Y_EGGS: usize = 2;
pub const Y_POINTS: usize = 3;
pub const Y_PLAYS: usize = 4;
pub const Y_OPPONENT: usize = 5;

pub type Yield = [f32; 6];

static TABLE: OnceLock<Vec<Yield>> = OnceLock::new();

/// The yields of a bird's power; zeros if it has none.
#[inline]
pub fn yields(b: u8) -> &'static Yield {
    &TABLE.get_or_init(|| data().birds.iter().map(|b| b.power.map_or([0.0; 6], |w| estimate(w.effect))).collect())
        [b as usize]
}

fn estimate(e: Effect) -> Yield {
    let n = |x: u8| x as f32;
    // food, cards, eggs, points, plays, opponent
    match e {
        Effect::FeederFood { all: true, .. } => [1.3, 0.0, 0.0, 0.0, 0.0, 0.0],
        // one named food is in the feeder more often than not
        Effect::FeederFood { foods, .. } => [if foods == ALL_FOODS { 1.0 } else { 0.7 }, 0.0, 0.0, 0.0, 0.0, 0.0],
        Effect::SupplyFood { count, everyone, .. } => [n(count), 0.0, 0.0, 0.0, 0.0, if everyone { n(count) } else { 0.0 }],
        Effect::EachGainsDie => [1.0, 0.0, 0.0, 0.0, 0.0, 0.8],
        Effect::FewestGain { die: true, .. } => [0.6, 0.0, 0.0, 0.0, 0.0, 0.2],
        Effect::FewestGain { .. } => [0.0, 0.6, 0.0, 0.0, 0.0, 0.2],
        Effect::TradeFood => [0.2, 0.0, 0.0, 0.0, 0.0, 0.0],
        Effect::CacheSupply { count } => [0.0, 0.0, 0.0, n(count), 0.0, 0.0],
        Effect::RollDice { .. } => [0.0, 0.0, 0.0, 0.4, 0.0, 0.0],
        Effect::Hunt { below } => {
            let small = data().birds.iter().filter(|b| b.wingspan < below).count() as f32;
            [0.0, 0.0, 0.0, small / N_BIRDS as f32, 0.0, 0.0]
        }
        Effect::TuckHand { then } => match then {
            Then::Draw => [0.0, 0.0, 0.0, 1.0, 0.0, 0.0],
            Then::EggHere => [0.0, -1.0, 0.6, 1.0, 0.0, 0.0],
            Then::EggAnywhere => [0.0, -1.0, 1.0, 1.0, 0.0, 0.0],
            Then::Food(_) => [1.0, -1.0, 0.0, 1.0, 0.0, 0.0],
        },
        Effect::PayTuckDeck { count, .. } => [-1.0, 0.0, 0.0, n(count), 0.0, 0.0],
        Effect::DiscardEgg { cards: true, count, .. } => [0.0, n(count), -1.0, 0.0, 0.0, 0.0],
        Effect::DiscardEgg { count, .. } => [n(count), 0.0, -1.0, 0.0, 0.0, 0.0],
        // a discarded card still lets you keep the better one
        Effect::Draw { count, discard } => [0.0, n(count) - 0.7 * n(discard), 0.0, 0.0, 0.0, 0.0],
        Effect::AllDraw { count } => [0.0, n(count), 0.0, 0.0, 0.0, n(count)],
        Effect::Draft { extra } => [0.0, 1.0 + n(extra), 0.0, 0.0, 0.0, 1.0],
        Effect::DrawTray => [0.0, 3.0, 0.0, 0.0, 0.0, 0.0],
        Effect::DrawBonus { keep, .. } => [0.0, 0.0, 0.0, 3.0 * n(keep), 0.0, 0.0],
        Effect::LayEgg { here: true, count } => [0.0, 0.0, 0.9 * n(count), 0.0, 0.0, 0.0],
        Effect::LayEgg { count, .. } => [0.0, 0.0, n(count), 0.0, 0.0, 0.0],
        Effect::LayEach { count, .. } => [0.0, 0.0, 2.5 * n(count), 0.0, 0.0, 0.0],
        Effect::AllLay { extra, .. } => [0.0, 0.0, 0.8 + 0.6 * n(extra), 0.0, 0.0, 0.7],
        Effect::PlayAnother { .. } => [0.0, 0.0, 0.0, 0.0, 1.0, 0.0],
        Effect::Move => [0.0, 0.0, 0.0, 0.0, 0.1, 0.0],
        Effect::Repeat { predator } => [0.0, 0.0, 0.0, 0.0, if predator { 0.3 } else { 0.8 }, 0.0],
        // pink: per turn of the opponent's that could set it off
        Effect::PinkPredator { count } => [0.2 * n(count), 0.0, 0.0, 0.0, 0.0, 0.0],
        Effect::PinkLay { count, .. } => [0.0, 0.0, 0.3 * n(count), 0.0, 0.0, 0.0],
        Effect::PinkFood { count, .. } => [0.0, 0.0, 0.0, 0.1 * n(count), 0.0, 0.0],
        Effect::PinkPlayed { foods: 0, .. } => [0.0, -0.1, 0.0, 0.1, 0.0, 0.0],
        Effect::PinkPlayed { .. } => [0.1, 0.0, 0.0, 0.0, 0.0, 0.0],
    }
}
