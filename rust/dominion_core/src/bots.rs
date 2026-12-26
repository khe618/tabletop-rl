//! Scripted bots, for the first opponents and to measure against.
//!
//! - `random`: any legal action.
//! - `bigmoney`: only treasures, and points at the right time: the usual yardstick in Dominion.
//! - `steward`: the same, plus a few of the action cards on offer that go well with money,
//!   played in a sensible order.

use crate::cards::*;
use crate::rng::Rng;
use crate::state::*;

pub const BOT_NAMES: [&str; 3] = ["random", "bigmoney", "steward"];

pub fn act(bot: usize, s: &State, rng: &mut Rng) -> usize {
    if bot == 0 {
        let all = s.legal();
        return all[rng.below(all.len())];
    }
    let own = s.owned(s.asked);
    let money: u8 = (0..KINDS).filter(|&k| is(k, Type::Treasure)).map(|k| own[k] * CARDS[k].coins).sum();
    let late = s.supply[PROVINCE] <= 4;
    let junk = |k: usize| k == CURSE || (k == ESTATE && !late) || (k == COPPER && money > 6);
    let yes = |k: usize| if s.is_legal(CHOOSE + k) { Some(CHOOSE + k) } else { None };
    match s.phase {
        Phase::Action => ORDER.iter().map(|&k| PLAY + k).find(|&a| s.is_legal(a)).unwrap_or(DONE),
        Phase::Buy => buy(bot, s, &own),
        Phase::React => CHOOSE + MOAT,
        Phase::Vassal => best(s, |_| 0),
        Phase::Cellar => (0..KINDS).find(|&k| s.is_legal(CHOOSE + k) && worth(s, k) == 0).map_or(DONE, |k| CHOOSE + k),
        Phase::Chapel | Phase::SentryTrash => [CURSE, ESTATE, COPPER].into_iter().filter(|&k| junk(k)).find_map(yes).unwrap_or(DONE),
        Phase::SentryDiscard => [CURSE, ESTATE, DUCHY, PROVINCE, GARDENS, COPPER].into_iter().find_map(yes).unwrap_or(DONE),
        Phase::Harbinger => {
            let a = best(s, |k| worth(s, k));
            if worth(s, a - CHOOSE) > 1 { a } else { DONE }
        }
        Phase::Moneylender => CHOOSE + COPPER,
        Phase::Throne => ORDER.iter().rev().find_map(|&k| yes(k)).unwrap_or(DONE),
        Phase::Library => if s.actions > 0 { CHOOSE + (0..KINDS).find(|&k| s.look[k] > 0).unwrap() } else { DONE },
        Phase::Mine => [SILVER, COPPER].into_iter().find_map(yes).unwrap_or(DONE),
        Phase::Remodel => {
            let first = if late { [GOLD, CURSE, ESTATE, COPPER] } else { [CURSE, ESTATE, COPPER, SILVER] };
            first.into_iter().find_map(yes).unwrap_or_else(|| best(s, |k| -worth(s, k)))
        }
        Phase::Militia | Phase::Poacher | Phase::Bureaucrat | Phase::ArtisanPut => best(s, |k| -worth(s, k)),
        Phase::Bandit => yes(SILVER).unwrap_or(CHOOSE + GOLD),
        Phase::SentryOrder => best(s, |k| worth(s, k)),
        Phase::Gain | Phase::ArtisanGain | Phase::MineGain => {
            let wish = |k: usize| match k {
                PROVINCE => 100,
                DUCHY => if late { 90 } else { 1 },
                ESTATE => if s.supply[PROVINCE] <= 2 { 40 } else { 0 },
                CURSE => -9,
                COPPER => -1,
                _ => 10 * i32::from(CARDS[k].cost) + i32::from(LIKING[k]),
            };
            best(s, wish)
        }
    }
}

/// The legal choice that `f` likes most.
fn best(s: &State, f: impl Fn(usize) -> i32) -> usize {
    (0..KINDS).filter(|&k| s.is_legal(CHOOSE + k)).max_by_key(|&k| f(k)).map_or(DONE, |k| CHOOSE + k)
}

/// How good a card is to have in hand.
fn worth(s: &State, k: usize) -> i32 {
    match CARDS[k].typ {
        Type::Treasure => 2 * i32::from(CARDS[k].coins) - 1,
        Type::Action if s.asked != s.turn || s.actions > 0 => 2 + i32::from(CARDS[k].cost) / 2,
        Type::Action => 1,
        _ => 0,
    }
}

/// What costs no action comes first, then what draws, then what pays.
const ORDER: [usize; 25] = [VILLAGE, FESTIVAL, MARKET, LABORATORY, SENTRY, MERCHANT, HARBINGER, POACHER, THRONE_ROOM, CELLAR,
    WITCH, COUNCIL_ROOM, LIBRARY, SMITHY, BANDIT, ARTISAN, MILITIA, MONEYLENDER, MINE, REMODEL, VASSAL, BUREAUCRAT, MOAT, CHAPEL, WORKSHOP];

fn buy(bot: usize, s: &State, own: &Pile) -> usize {
    let left = s.supply[PROVINCE];
    let mut want: Vec<usize> = vec![PROVINCE];
    if left <= 4 {
        want.push(DUCHY);
    }
    if left <= 2 {
        want.push(ESTATE);
    }
    want.push(GOLD);
    if bot == 2 && left > 2 {
        // two of the best kind on offer and one of the next, and then more as the deck grows
        let mut offer: Vec<usize> = (BASIC..KINDS).filter(|&k| s.kinds[k] && LIKING[k] > 0).collect();
        offer.sort_by_key(|&k| std::cmp::Reverse(LIKING[k]));
        let actions: u8 = (BASIC..KINDS).map(|k| own[k]).sum();
        if usize::from(actions) * 7 < size(own) {
            want.extend(offer.iter().enumerate().filter(|&(i, &k)| i < 4 && own[k] < if i == 0 { 2 } else { 1 }).map(|x| x.1));
        }
    }
    want.push(SILVER);
    want.into_iter().map(|k| BUY + k).find(|&a| s.is_legal(a)).unwrap_or(DONE)
}

/// How well a kind goes with money (0: not at all).
const LIKING: [u8; KINDS] = [0, 0, 0, 0, 0, 0, 0, 0, 5, 3, 0, 4, 2, 0, 0, 4, 0, 7, 6, 3, 2, 8, 0, 7, 7, 3, 6, 6, 5, 5, 6, 10, 4];
