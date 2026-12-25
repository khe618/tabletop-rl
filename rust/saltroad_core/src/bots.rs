//! Scripted bots, for the first opponents and to measure against.
//!
//! - `random`: any legal action.
//! - `hauler`: salt first, then relics; no company but the mule.
//! - `outfitter`: hires a small company that suits its caravan, plays it in a sensible order,
//!   packs what it can't use today, and turns to relics in time.

use crate::cards::*;
use crate::rng::Rng;
use crate::state::*;

pub const BOT_NAMES: [&str; 3] = ["random", "hauler", "outfitter"];

pub fn act(bot: usize, s: &State, rng: &mut Rng) -> usize {
    if bot == 0 {
        let all = s.legal();
        return all[rng.below(all.len())];
    }
    match s.phase {
        Phase::Road => road(bot, s),
        Phase::Market => market(bot, s),
        Phase::Look | Phase::Recover => best(s, |k| worth(s, k)),
        Phase::Stow => best(s, |k| if is(k, Type::Company) && s.light == 0 { 10 + worth(s, k) } else { -worth(s, k) }),
        Phase::Sweep => {
            let (me, all) = (&s.seats[s.turn], s.owned(s.turn));
            let salt: u8 = (0..KINDS).map(|k| all[k] * CARDS[k].salt).sum();
            if me.hand[SAND] > 0 {
                CHOOSE + SAND
            } else if me.hand[PINCH] > 0 && salt > 6 {
                CHOOSE + PINCH
            } else {
                DONE
            }
        }
        Phase::Trade => [IDOL, TRINKET, SAND].into_iter().map(|k| CHOOSE + k).find(|&a| s.is_legal(a)).unwrap_or(DONE),
    }
}

/// The legal choice that `f` likes most.
fn best(s: &State, f: impl Fn(usize) -> i32) -> usize {
    CHOOSE + (0..KINDS).filter(|&k| s.is_legal(CHOOSE + k)).max_by_key(|&k| f(k)).unwrap()
}

/// How good a card is to have in hand now.
fn worth(s: &State, k: usize) -> i32 {
    match CARDS[k].typ {
        Type::Goods => 2 * i32::from(CARDS[k].salt),
        Type::Company if s.light > 0 => 3 + i32::from(CARDS[k].cost),
        Type::Company => 1,
        _ => 0,
    }
}

/// Company that gives its daylight back comes first, then what draws, then what pays.
const ORDER: [usize; 19] = [DAWN_SINGER, QUARTERMASTER, GLASSBLOWER, WATCHDOG, RECRUITER, PATHFINDER, CARAVAN_MASTER, BACKTRACKER,
    WATER_SELLER, SMUGGLER, SALT_DIGGER, PILGRIM, CAMEL_TRAIN, CHRONICLER, DUSK_PROPHET, RELIC_BEARER, RAIDER, SAND_SWEEPER, MULE];

fn road(bot: usize, s: &State) -> usize {
    let me = &s.seats[s.turn];
    if bot == 1 {
        return if s.is_legal(PLAY + MULE) { PLAY + MULE } else { DONE };
    }
    if let Some(&k) = ORDER.iter().find(|&&k| s.is_legal(PLAY + k)) {
        return PLAY + k;
    }
    // out of daylight: keep company for tomorrow, or salt that buys nothing today
    if s.room > 0 {
        if let Some(k) = (BASIC..KINDS).filter(|&k| me.hand[k] > 0).max_by_key(|&k| CARDS[k].cost) {
            return PACK + k;
        }
        let purse = s.salt + s.goods(s.turn);
        for (k, spare) in [(SACK, 2), (PINCH, 1)] {
            let aim = [9, 7, 6, 3].into_iter().find(|&c| c <= purse).unwrap_or(0);
            if me.hand[k] > 0 && purse - aim >= spare {
                return PACK + k;
            }
        }
    }
    DONE
}

fn market(bot: usize, s: &State) -> usize {
    let all = s.owned(s.turn);
    let late = s.day + 7 > DAYS || s.supply[COLOSSUS] <= 3;
    let last = s.day + 3 > DAYS || s.supply[COLOSSUS] <= 1;
    let mut want: Vec<usize> = vec![COLOSSUS];
    if late {
        want.push(IDOL);
    }
    if last {
        want.push(TRINKET);
    } else {
        if !late && all[SLAB] < 4 {
            want.push(SLAB);
        }
        if bot == 2 && !late {
            // two of the strongest kinds on offer, one of others, about one card in four in all
            let have: u8 = all[BASIC..].iter().sum();
            if usize::from(have) * 3 < size(&all) {
                let mut offer: Vec<usize> = (BASIC..KINDS).filter(|&k| s.market[k]).collect();
                offer.sort_by_key(|&k| std::cmp::Reverse(LIKING[k - BASIC]));
                want.extend(offer.iter().enumerate().filter(|&(i, &k)| all[k] < if i < 2 { 2 } else { 1 } && i < 5).map(|x| x.1));
            }
        }
        want.push(SACK);
    }
    want.into_iter().map(|k| BUY + k).find(|&a| s.is_legal(a)).unwrap_or(DONE)
}

/// How much the outfitter likes each kind of company.
const LIKING: [u8; COMPANY] = [4, 6, 8, 5, 5, 7, 7, 7, 6, 5, 3, 7, 6, 4, 8, 8, 7, 3];
