use crate::bots;
use crate::cards::*;
use crate::obs::{observe, OBS_DIM};
use crate::rng::Rng;
use crate::state::*;

/// A game with these kinds for sale, where seat 0 holds `hand` and has `deck` to draw, the last first.
fn table(hand: &[usize], deck: &[usize]) -> State {
    let mut s = State::with_market(&[DAWN_SINGER, PATHFINDER, RAIDER, PILGRIM, RECRUITER, WATCHDOG, SMUGGLER, CAMEL_TRAIN], Rng(5));
    let me = &mut s.seats[0];
    *me = Seat::default();
    hand.iter().for_each(|&k| me.hand[k] += 1);
    me.top = deck.iter().map(|&k| k as u8).collect();
    s
}

fn go(s: &mut State, acts: &[usize]) {
    acts.iter().for_each(|&a| s.step(a).unwrap());
}

fn total(s: &State) -> usize {
    (0..2).map(|p| size(&s.owned(p))).sum::<usize>() + size(&s.supply)
}

#[test]
fn the_deal() {
    let s = State::deal(1);
    assert_eq!(s.market[BASIC..].iter().filter(|&&x| x).count(), MARKET);
    for (p, q) in s.seats.iter().enumerate() {
        assert_eq!((size(&q.hand), q.deck_size()), (5, 5));
        assert_eq!((s.owned(p)[PINCH], s.owned(p)[SAND], s.owned(p)[MULE]), (6, 3, 1));
    }
    assert_eq!((s.light, s.room, s.day, s.score(0)), (2, 1, 1, 0));
    assert!(!s.is_legal(BUY + SACK));
}

#[test]
fn a_day_with_a_packed_card() {
    let mut s = table(&[PINCH, SACK, SACK, SAND, MULE], &[SLAB, TRINKET, PINCH, PINCH, PINCH, PINCH]);
    go(&mut s, &[PACK + SACK]);
    assert!(!s.is_legal(PACK + PINCH));
    go(&mut s, &[PLAY + MULE, DONE]);
    assert_eq!((s.phase, s.salt), (Phase::Market, 5)); // 1 mule, 2 pinches, 1 sack
    go(&mut s, &[BUY + SACK]);
    assert_eq!((s.salt, s.turn), (2, 0)); // a Watchdog costs 2
    go(&mut s, &[DONE]);
    assert_eq!(s.turn, 1);
    assert_eq!((size(&s.seats[0].hand), s.seats[0].bag[SACK]), (4, 1));
    go(&mut s, &[DONE]);
    while s.turn == 1 {
        go(&mut s, &[DONE]);
    }
    assert_eq!((s.day, size(&s.seats[0].hand), s.seats[0].hand[SACK], s.room), (2, 5, 1, 1));
}

#[test]
fn a_day_ends_by_itself_when_nothing_can_be_bought() {
    let mut s = table(&[PINCH, SAND], &[SAND; 6]);
    go(&mut s, &[DONE]);
    assert_eq!(s.turn, 1);
}

#[test]
fn daylight() {
    let mut s = table(&[DAWN_SINGER, DAWN_SINGER, SMUGGLER, SMUGGLER, SMUGGLER], &[PINCH, PINCH, PINCH]);
    go(&mut s, &[PLAY + DAWN_SINGER]);
    assert_eq!((s.light, s.seats[0].hand[PINCH]), (3, 2));
    go(&mut s, &[PLAY + DAWN_SINGER]);
    assert_eq!(s.light, 3);
    go(&mut s, &[PLAY + SMUGGLER, PLAY + SMUGGLER, PLAY + SMUGGLER]);
    assert_eq!((s.light, s.salt, s.seats[0].discard[SAND]), (0, 15, 3));
}

#[test]
fn choices() {
    let mut s = table(&[PATHFINDER, PINCH], &[SAND, SLAB, SAND, IDOL]);
    let before = (s.owned(0), s.score(0));
    go(&mut s, &[PLAY + PATHFINDER]);
    assert_eq!((s.owned(0), s.score(0)), before);         // or the other seat could tell what it looks at
    assert_eq!((s.phase, s.look[SLAB], s.look[SAND], s.look[IDOL]), (Phase::Look, 1, 1, 1));
    assert!(!s.is_legal(DONE));
    go(&mut s, &[CHOOSE + SLAB]);
    assert_eq!((s.seats[0].hand[SLAB], s.seats[0].discard[IDOL], s.seats[0].deck_size()), (1, 1, 1));

    let mut s = table(&[CAMEL_TRAIN, IDOL], &[SAND, SLAB, PINCH, SACK]);
    go(&mut s, &[PLAY + CAMEL_TRAIN, CHOOSE + SLAB]);
    assert_eq!((size(&s.seats[0].hand), s.seats[0].top.as_slice()), (3, &[SAND as u8, SLAB as u8][..]));

    let mut s = table(&[SAND_SWEEPER, SAND, PINCH, PINCH], &[]);
    let before = total(&s);
    go(&mut s, &[PLAY + SAND_SWEEPER, CHOOSE + SAND, CHOOSE + PINCH]);
    assert_eq!((s.phase, s.salt, total(&s)), (Phase::Road, 0, before - 2));

    let mut s = table(&[PILGRIM, SAND, IDOL], &[]);
    go(&mut s, &[PLAY + PILGRIM]);
    assert!(!s.is_legal(CHOOSE + PILGRIM) && s.is_legal(DONE));
    go(&mut s, &[CHOOSE + IDOL]);
    assert_eq!((s.seats[0].discard[COLOSSUS], s.supply[COLOSSUS], s.score(0)), (1, 7, 8));

    let mut s = table(&[BACKTRACKER, PINCH], &[]);
    s.seats[0].discard[SLAB] = 1;
    go(&mut s, &[PLAY + BACKTRACKER, CHOOSE + SLAB]);
    assert_eq!((s.seats[0].hand[SLAB], s.light), (1, 2));
}

#[test]
fn what_company_pays() {
    let mut s = table(&[WATCHDOG, WATER_SELLER, RELIC_BEARER, IDOL, TRINKET], &[]);
    go(&mut s, &[PLAY + WATCHDOG, PLAY + WATER_SELLER, PLAY + RELIC_BEARER]);
    assert_eq!(s.salt, 3 + 6);

    let mut s = table(&[GLASSBLOWER, SAND, SAND, SALT_DIGGER], &[]);
    go(&mut s, &[PLAY + GLASSBLOWER, PLAY + SALT_DIGGER]);
    assert_eq!((s.salt, s.seats[0].hand[SACK], s.seats[0].discard[SAND]), (4, 1, 0));

    let mut s = table(&[RECRUITER, RECRUITER, SLAB], &[]);
    go(&mut s, &[PLAY + RECRUITER, PLAY + RECRUITER, DONE]);
    assert_eq!((s.salt, s.cost(WATCHDOG), s.cost(PILGRIM), s.cost(IDOL)), (8, 1, 3, 6));

    let mut s = table(&[QUARTERMASTER, CARAVAN_MASTER, SACK, IDOL], &[SAND, SAND, PINCH, PINCH]);
    go(&mut s, &[PLAY + QUARTERMASTER, PLAY + CARAVAN_MASTER]);
    assert_eq!((size(&s.seats[0].hand), s.light, s.room), (5, 2, 2));
}

#[test]
fn trouble_for_the_other_player() {
    for (bag, sand, spilled) in [(None, 1, 0), (Some(SLAB), 0, 1), (Some(WATCHDOG), 0, 0)] {
        let mut s = table(&[RAIDER, DUSK_PROPHET, SAND], &[]);
        bag.iter().for_each(|&k| s.seats[1].bag[k] = 1);
        go(&mut s, &[PLAY + RAIDER, PLAY + DUSK_PROPHET]);
        let q = &s.seats[1];
        assert_eq!((q.discard[SAND], q.discard[SLAB]), (sand, spilled));
        go(&mut s, &[DONE]);
        while s.turn == 0 {
            go(&mut s, &[DONE]);
        }
        assert_eq!(s.light, if bag == Some(WATCHDOG) { 2 } else { 1 });
    }
}

#[test]
fn the_end_and_the_score() {
    let mut s = table(&[SLAB, SLAB, PINCH], &[SAND; 5]);
    s.supply[COLOSSUS] = 1;
    go(&mut s, &[DONE, BUY + COLOSSUS]);
    assert_eq!((s.turn, s.over), (1, false)); // the other player still has this day
    while !s.over {
        go(&mut s, &[DONE]);
    }
    assert_eq!((s.day, s.score(0), s.leader()), (1, 8, 0));
    let r = s.rewards(0.01, 20.0);
    assert!((r[0] - 1.08).abs() < 1e-6 && (r[1] + 1.08).abs() < 1e-6);
    // even: the smaller caravan, then the second player
    let mut s = State::deal(3);
    assert_eq!(s.leader(), 1);
    s.seats[1].discard[SAND] += 1;
    assert_eq!(s.leader(), 0);
    let mut all = [0; KINDS];
    (all[CHRONICLER], all[SACK], all[IDOL], all[SAND], all[MULE]) = (2, 1, 1, 1, 1);
    assert_eq!(prestige(&all), (4, 2));
}

#[test]
fn random_games_keep_every_card() {
    for seed in 0..400 {
        let (mut s, mut rng) = (State::deal(seed), Rng(seed));
        let (mut removed, start, mut row) = (0, total(&s), vec![0.0; OBS_DIM]);
        while !s.over {
            let a = bots::act(seed as usize % 3, &s, &mut rng);
            s.step(a).unwrap();
            removed += s.events.iter().filter(|e| e.what == What::Remove).map(|e| e.n as usize).sum::<usize>();
            assert_eq!(total(&s) + removed, start);
            assert!(s.over || !s.legal().is_empty());
            observe(&s, 0, &mut row);
            observe(&s, 1, &mut row);
        }
        assert!(s.day <= DAYS);
    }
}

#[test]
fn varied_deals_are_even() {
    for seed in 0..50 {
        let s = State::deal_varied(seed);
        assert_eq!(s.owned(0), s.owned(1));
        assert_eq!(size(&s.seats[0].hand), 5);
        assert!(size(&s.owned(0)) > 7);
    }
}

#[test]
fn a_redeal_changes_only_what_is_hidden() {
    let (mut s, mut rng) = (State::deal(8), Rng(1));
    (0..50).for_each(|_| {
        let a = bots::act(2, &s, &mut rng);
        s.step(a).unwrap();
    });
    let p = s.turn;
    let (mut a, mut b) = (vec![0.0; OBS_DIM], vec![0.0; OBS_DIM]);
    observe(&s, p, &mut a);
    let mut other = false;
    for i in 0..20 {
        let mut t = s.clone();
        t.redeal(p, Rng(i));
        observe(&t, p, &mut b);
        assert_eq!(a, b);
        assert_eq!(size(&t.seats[1 - p].hand), size(&s.seats[1 - p].hand));
        other |= t.seats[1 - p].hand != s.seats[1 - p].hand;
    }
    assert!(other);
}
