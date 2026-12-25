use crate::bots;
use crate::cards::*;
use crate::obs::{obs_dim, observe};
use crate::rng::Rng;
use crate::state::*;

/// Seat 0's first turn with these cards in hand and `deck` to draw, the last first. The other
/// holds `theirs` and has Coppers to draw.
fn table(hand: &[usize], deck: &[usize], theirs: &[usize]) -> State {
    tables(hand, deck, &[theirs])
}

/// The same with several others.
fn tables(hand: &[usize], deck: &[usize], others: &[&[usize]]) -> State {
    let mut s = State::with_kingdom(&[MOAT, VILLAGE, WORKSHOP, GARDENS, MILITIA, SMITHY, MARKET, MINE, WITCH, ARTISAN], others.len() + 1, Rng(5));
    (s.phase, s.actions, s.buys, s.coins) = (Phase::Action, 1, 1, 0);
    s.seats = vec![Seat::new(); others.len() + 1];
    hand.iter().for_each(|&k| s.seats[0].hand[k] += 1);
    s.seats[0].top = deck.iter().map(|&k| (k as u8, false)).collect();
    for (q, cards) in s.seats[1..].iter_mut().zip(others) {
        cards.iter().for_each(|&k| q.hand[k] += 1);
        q.deck[COPPER] = 9;
    }
    s
}

fn go(s: &mut State, acts: &[usize]) {
    acts.iter().for_each(|&a| s.step(a).unwrap());
}

fn pile(cards: &[usize]) -> Pile {
    let mut p = [0; KINDS];
    cards.iter().for_each(|&k| p[k] += 1);
    p
}

fn tops(s: &State, p: usize) -> Vec<usize> {
    s.seats[p].top.iter().map(|t| t.0 as usize).collect()
}

fn total(s: &State) -> usize {
    (0..s.seats.len()).map(|p| size(&s.owned(p))).sum::<usize>() + size(&s.supply) + size(&s.trash)
}

#[test]
fn the_deal() {
    let mut s = State::deal(1, 2);
    assert_eq!(s.kinds.iter().filter(|&&x| x).count(), 17);
    for p in 0..2 {
        assert_eq!((size(&s.owned(p)), s.owned(p)[COPPER], s.owned(p)[ESTATE], s.score(p)), (10, 7, 3, 3));
    }
    assert_eq!([COPPER, SILVER, GOLD, ESTATE, DUCHY, PROVINCE, CURSE].map(|k| s.supply[k]), [46, 40, 30, 8, 8, 8, 10]);
    // nothing to play on the first turn, so the treasures are on the table
    assert_eq!((s.phase, s.coins, s.buys), (Phase::Buy, s.seats[0].played[COPPER], 1));
    go(&mut s, &[BUY + COPPER]);
    assert_eq!((s.turn, s.asked, s.seats[0].discard[COPPER] > 0, size(&s.seats[0].hand)), (1, 1, true, 5));
}

#[test]
fn piles_for_three_and_four() {
    for (n, copper, curse) in [(3, 39, 20), (4, 32, 30)] {
        let s = State::with_kingdom(&[GARDENS, MOAT], n, Rng(1));
        assert_eq!([COPPER, SILVER, GOLD, ESTATE, DUCHY, PROVINCE, GARDENS, CURSE, MOAT].map(|k| s.supply[k]), [copper, 40, 30, 12, 12, 12, 12, curse, 10]);
        assert_eq!((s.seats.len(), s.seats[n - 1].hand.iter().sum::<u8>()), (n, 5));
    }
}

#[test]
fn what_actions_give() {
    let mut s = table(&[VILLAGE, SMITHY, MARKET, FESTIVAL, LABORATORY], &[COPPER, COPPER, COPPER, COPPER, COPPER, COPPER, ESTATE], &[]);
    go(&mut s, &[PLAY + VILLAGE, PLAY + SMITHY, PLAY + MARKET, PLAY + FESTIVAL]);
    assert_eq!((s.actions, s.buys, s.coins), (2, 3, 3));
    assert_eq!(size(&s.seats[0].hand), 6);
    go(&mut s, &[DONE]);
    assert_eq!((s.phase, s.coins), (Phase::Buy, 7)); // 4 coppers
    go(&mut s, &[BUY + SILVER, BUY + SILVER]);
    assert!(!s.is_legal(BUY + SILVER));
    go(&mut s, &[DONE]);
    assert_eq!(s.turn, 1);
}

#[test]
fn an_action_each_turn() {
    let mut s = table(&[SMITHY, SMITHY], &[], &[]);
    go(&mut s, &[PLAY + SMITHY]);
    assert_eq!(s.phase, Phase::Buy);
}

#[test]
fn cellar_and_chapel() {
    let mut s = table(&[CELLAR, ESTATE, ESTATE, COPPER], &[SMITHY, GOLD, SILVER], &[]);
    go(&mut s, &[PLAY + CELLAR, CHOOSE + ESTATE, CHOOSE + ESTATE, DONE]);
    assert_eq!((s.seats[0].discard[ESTATE], s.coins, s.actions), (2, 6, 1)); // drew a Silver and a Gold
    let mut s = table(&[CHAPEL, ESTATE, ESTATE, COPPER, COPPER, COPPER], &[], &[]);
    go(&mut s, &[PLAY + CHAPEL, CHOOSE + ESTATE, CHOOSE + ESTATE, CHOOSE + COPPER, CHOOSE + COPPER]);
    assert_eq!((s.phase, s.trash), (Phase::Buy, pile(&[ESTATE, ESTATE, COPPER, COPPER])));
}

#[test]
fn harbinger_merchant_and_vassal() {
    let mut s = table(&[HARBINGER, MERCHANT], &[SILVER, COPPER], &[]);
    s.seats[0].discard[SILVER] = 1;
    go(&mut s, &[PLAY + HARBINGER, CHOOSE + SILVER, PLAY + MERCHANT]);
    assert_eq!((tops(&s, 0), s.coins), (vec![SILVER], 1 + 2 + 1));
    let mut s = table(&[MERCHANT, MERCHANT, SILVER, SILVER], &[], &[]);
    go(&mut s, &[PLAY + MERCHANT, PLAY + MERCHANT]);
    assert_eq!(s.coins, 6);

    let mut s = table(&[VASSAL], &[COPPER, COPPER, COPPER, SMITHY], &[]);
    let before = s.owned(0);
    go(&mut s, &[PLAY + VASSAL]);
    assert_eq!((s.phase, s.owned(0)), (Phase::Vassal, before));
    go(&mut s, &[CHOOSE + SMITHY]);
    assert_eq!((s.coins, s.seats[0].played[SMITHY], s.seats[0].discard[SMITHY]), (5, 1, 0));
    let mut s = table(&[VASSAL], &[GOLD], &[]);
    go(&mut s, &[PLAY + VASSAL]);
    assert_eq!((s.phase, s.coins, s.seats[0].discard[GOLD]), (Phase::Buy, 2, 1));
}

#[test]
fn gaining() {
    let mut s = table(&[WORKSHOP], &[], &[]);
    go(&mut s, &[PLAY + WORKSHOP]);
    assert!(s.is_legal(CHOOSE + SMITHY) && !s.is_legal(CHOOSE + MARKET) && !s.is_legal(DONE));
    go(&mut s, &[CHOOSE + GARDENS]);
    assert_eq!((s.seats[0].discard[GARDENS], s.supply[GARDENS]), (1, 7));

    let mut s = table(&[REMODEL, GOLD, REMODEL], &[], &[]);
    go(&mut s, &[PLAY + REMODEL, CHOOSE + GOLD, CHOOSE + PROVINCE]);
    assert_eq!((s.trash[GOLD], s.seats[0].discard[PROVINCE]), (1, 1));

    let mut s = table(&[MINE, SILVER, ESTATE], &[], &[]);
    go(&mut s, &[PLAY + MINE]);
    assert!(!s.is_legal(CHOOSE + ESTATE) && s.is_legal(DONE));
    go(&mut s, &[CHOOSE + SILVER]);
    assert!(!s.is_legal(CHOOSE + ESTATE));
    go(&mut s, &[CHOOSE + GOLD]);
    assert_eq!(s.coins, 3);

    let mut s = table(&[ARTISAN, ESTATE], &[], &[]);
    go(&mut s, &[PLAY + ARTISAN]);
    assert!(!s.is_legal(CHOOSE + GOLD));
    go(&mut s, &[CHOOSE + MARKET, CHOOSE + ESTATE]);
    assert_eq!((tops(&s, 0), s.seats[0].hand[MARKET]), (vec![ESTATE], 1));
}

#[test]
fn moneylender_and_poacher() {
    let mut s = table(&[MONEYLENDER, COPPER, COPPER], &[], &[]);
    go(&mut s, &[PLAY + MONEYLENDER, CHOOSE + COPPER]);
    assert_eq!((s.coins, s.trash[COPPER]), (4, 1));
    let mut s = table(&[POACHER, ESTATE, SILVER], &[COPPER], &[]);
    s.supply[CURSE] = 0;
    go(&mut s, &[PLAY + POACHER]);
    assert_eq!((s.phase, s.left), (Phase::Poacher, 1));
    go(&mut s, &[CHOOSE + ESTATE]);
    assert_eq!(s.coins, 1 + 2 + 1);
}

#[test]
fn throne_room() {
    // a Throne Room on a Throne Room: two more cards, twice each
    let mut s = table(&[THRONE_ROOM, THRONE_ROOM, MARKET, MERCHANT, SILVER], &[ESTATE; 4], &[]);
    go(&mut s, &[PLAY + THRONE_ROOM, CHOOSE + THRONE_ROOM, CHOOSE + MARKET, CHOOSE + MERCHANT]);
    assert_eq!((s.actions, s.buys, s.coins, s.merchants, s.phase), (4, 3, 2 + 2 + 2, 2, Phase::Buy));
    // choices are made for the first time and then for the second
    let mut s = table(&[THRONE_ROOM, WORKSHOP, COPPER], &[], &[]);
    go(&mut s, &[PLAY + THRONE_ROOM, CHOOSE + WORKSHOP, CHOOSE + VILLAGE, CHOOSE + SMITHY]);
    assert_eq!((s.seats[0].discard[VILLAGE], s.seats[0].discard[SMITHY], s.seats[0].played[WORKSHOP]), (1, 1, 1));
    let mut s = table(&[THRONE_ROOM, COPPER], &[], &[]);
    go(&mut s, &[PLAY + THRONE_ROOM]);
    assert_eq!(s.phase, Phase::Buy);
}

#[test]
fn library() {
    let mut s = table(&[LIBRARY, VILLAGE, COPPER], &[ESTATE, COPPER, COPPER, SMITHY, COPPER, MOAT, COPPER], &[]);
    let before = s.owned(0);
    go(&mut s, &[PLAY + LIBRARY]);
    assert_eq!((s.phase, s.look[MOAT], s.owned(0)), (Phase::Library, 1, before));
    go(&mut s, &[DONE]);
    assert_eq!((s.phase, s.look[SMITHY], s.seats[0].aside[MOAT]), (Phase::Library, 1, 1));
    go(&mut s, &[CHOOSE + SMITHY]);
    // 7 in hand: 2, then Copper, Copper, Smithy, Copper, Copper
    assert_eq!((s.seats[0].hand[SMITHY], s.seats[0].discard[MOAT], s.coins, tops(&s, 0)), (1, 1, 5, vec![ESTATE]));
}

#[test]
fn sentry() {
    let mut s = table(&[SENTRY], &[CURSE, GOLD, COPPER], &[]);
    go(&mut s, &[PLAY + SENTRY, CHOOSE + CURSE]);
    assert_eq!(s.phase, Phase::SentryTrash);
    go(&mut s, &[DONE, DONE]);
    assert_eq!((s.trash[CURSE], tops(&s, 0)), (1, vec![GOLD]));
    let mut s = table(&[SENTRY], &[SILVER, GOLD, COPPER], &[]);
    let before = s.owned(0);
    go(&mut s, &[PLAY + SENTRY]);
    assert_eq!(s.owned(0), before);
    go(&mut s, &[DONE, DONE]);
    assert_eq!(s.phase, Phase::SentryOrder);
    go(&mut s, &[CHOOSE + SILVER]);
    assert_eq!(tops(&s, 0), vec![GOLD, SILVER]);
    let mut s = table(&[SENTRY], &[SILVER, GOLD, COPPER], &[]);
    go(&mut s, &[PLAY + SENTRY, DONE, CHOOSE + SILVER, CHOOSE + GOLD]);
    assert_eq!((s.seats[0].discard[SILVER], s.seats[0].discard[GOLD]), (1, 1));
}

#[test]
fn attacks() {
    let mut s = table(&[MILITIA], &[], &[ESTATE, COPPER, COPPER, SILVER, GOLD]);
    go(&mut s, &[PLAY + MILITIA]);
    assert_eq!((s.turn, s.asked, s.left), (0, 1, 2));
    go(&mut s, &[CHOOSE + ESTATE, CHOOSE + COPPER]);
    assert_eq!((s.asked, s.phase, s.coins, size(&s.seats[1].hand)), (0, Phase::Buy, 2, 3));

    let mut s = table(&[WITCH], &[COPPER, COPPER], &[]);
    go(&mut s, &[PLAY + WITCH]);
    assert_eq!((s.seats[1].discard[CURSE], s.coins, s.score(1)), (1, 2, -1));

    let mut s = table(&[BUREAUCRAT], &[], &[ESTATE, DUCHY]);
    go(&mut s, &[PLAY + BUREAUCRAT, CHOOSE + DUCHY]);
    assert_eq!((tops(&s, 0), tops(&s, 1)), (vec![SILVER], vec![DUCHY]));
    let mut s = table(&[BUREAUCRAT], &[], &[GOLD]);
    go(&mut s, &[PLAY + BUREAUCRAT]);
    assert!(s.events.is_empty() || s.events.iter().any(|e| e.what == What::Reveal && e.card == Some(GOLD as u8)));

    for (deck, choices, trashed, dropped) in [
        (vec![SILVER, GOLD], vec![CHOOSE + SILVER], vec![SILVER], vec![GOLD]),
        (vec![SILVER, COPPER], vec![], vec![SILVER], vec![COPPER]),
        (vec![COPPER, PROVINCE], vec![], vec![], vec![COPPER, PROVINCE]),
        (vec![GOLD, GOLD], vec![], vec![GOLD], vec![GOLD]),
    ] {
        let mut s = table(&[BANDIT], &[], &[]);
        s.seats[1].top = deck.iter().map(|&k| (k as u8, false)).collect();
        go(&mut s, &[PLAY + BANDIT]);
        go(&mut s, &choices);
        assert_eq!((s.trash, s.seats[1].discard, s.seats[0].discard[GOLD]), (pile(&trashed), pile(&dropped), 1));
    }

    let mut s = table(&[COUNCIL_ROOM], &[COPPER; 4], &[]);
    go(&mut s, &[PLAY + COUNCIL_ROOM]);
    assert_eq!((size(&s.seats[1].hand), s.buys, s.coins), (1, 2, 4));
}

#[test]
fn attacks_on_several() {
    // every Moat is shown before anyone is hit, and then it goes round
    let mut s = tables(&[MILITIA], &[], &[&[MOAT, COPPER, COPPER, COPPER], &[ESTATE; 5], &[MOAT, GOLD, GOLD, GOLD, ESTATE]]);
    go(&mut s, &[PLAY + MILITIA]);
    assert_eq!((s.asked, s.phase, s.attack()), (1, Phase::React, Some(MILITIA as u8)));
    go(&mut s, &[CHOOSE + MOAT]);
    assert_eq!((s.asked, s.phase, s.attack()), (3, Phase::React, Some(MILITIA as u8)));
    go(&mut s, &[DONE]);       // seat 2 has only one way to discard
    assert_eq!((s.asked, s.phase, s.left, s.seats[2].discard[ESTATE]), (3, Phase::Militia, 2, 2));
    go(&mut s, &[CHOOSE + MOAT, CHOOSE + ESTATE]);
    assert_eq!((s.asked, s.phase, size(&s.seats[1].hand), size(&s.seats[3].hand)), (0, Phase::Buy, 4, 3));

    // the last Curse goes to the next player
    let mut s = tables(&[WITCH], &[COPPER; 2], &[&[], &[]]);
    s.supply[CURSE] = 1;
    go(&mut s, &[PLAY + WITCH]);
    assert_eq!((s.seats[1].discard[CURSE], s.seats[2].discard[CURSE]), (1, 0));

    let mut s = tables(&[BANDIT], &[], &[&[], &[]]);
    s.seats[1].top = vec![(SILVER as u8, false), (GOLD as u8, false)];
    s.seats[2].top = vec![(GOLD as u8, false), (ESTATE as u8, false)];
    go(&mut s, &[PLAY + BANDIT]);
    assert_eq!((s.asked, s.looked_at(), s.look), (1, Some(1), pile(&[SILVER, GOLD])));
    go(&mut s, &[CHOOSE + SILVER]);
    assert_eq!((s.trash, s.seats[1].discard, s.seats[2].discard), (pile(&[SILVER, GOLD]), pile(&[GOLD]), pile(&[ESTATE])));

    let mut s = tables(&[BUREAUCRAT, COUNCIL_ROOM], &[COPPER; 4], &[&[ESTATE, DUCHY], &[ESTATE, DUCHY]]);
    s.actions = 2;
    go(&mut s, &[PLAY + BUREAUCRAT, CHOOSE + DUCHY, CHOOSE + ESTATE]);
    assert_eq!((tops(&s, 1), tops(&s, 2)), (vec![DUCHY], vec![ESTATE]));
    go(&mut s, &[PLAY + COUNCIL_ROOM]);
    assert_eq!((s.seats[1].hand, s.seats[2].hand), (pile(&[ESTATE, DUCHY]), pile(&[ESTATE, DUCHY])));
}

#[test]
fn winning_among_several() {
    let mut s = tables(&[], &[], &[&[], &[], &[]]);
    s.seats.iter_mut().for_each(|q| q.discard[DUCHY] = 1);
    (s.seats[0].turns, s.seats[3].discard[DUCHY]) = (1, 0);
    assert_eq!((s.winners(), s.leader()), (vec![1, 2], None));     // 0 had a turn more
    let r = s.rewards(0.0, 20.0);
    assert!((r[1] - 1.0 / 3.0).abs() < 1e-6 && (r[0] + 1.0 / 3.0).abs() < 1e-6, "{r:?}");
    s.seats[2].discard[ESTATE] = 1;
    let r = s.rewards(0.01, 20.0);
    assert_eq!(s.leader(), Some(2));
    assert!((r[2] - 1.01).abs() < 1e-6 && (r[1] + 1.0 / 3.0 + 0.01).abs() < 1e-6, "{r:?}");
}

#[test]
fn moat() {
    for show in [true, false] {
        let mut s = table(&[THRONE_ROOM, WITCH], &[], &[MOAT, COPPER]);
        go(&mut s, &[PLAY + THRONE_ROOM, CHOOSE + WITCH]);
        assert_eq!((s.asked, s.phase, s.attack()), (1, Phase::React, Some(WITCH as u8)));
        go(&mut s, &[if show { CHOOSE + MOAT } else { DONE }]);
        assert_eq!((s.asked, s.phase), (1, Phase::React)); // the second time counts for itself
        go(&mut s, &[CHOOSE + MOAT]);
        assert_eq!((s.asked, s.seats[1].discard[CURSE], s.seats[1].hand[MOAT]), (0, u8::from(!show), 1));
    }
}

#[test]
fn the_end_and_the_score() {
    let mut s = table(&[GOLD, GOLD, GOLD], &[], &[]);
    s.supply[PROVINCE] = 1;
    go(&mut s, &[DONE]);
    go(&mut s, &[BUY + PROVINCE]);
    assert_eq!((s.over, s.score(0), s.leader()), (true, 6, Some(0)));
    let r = s.rewards(0.01, 20.0);
    assert!((r[0] - 1.06).abs() < 1e-6 && (r[1] + 1.06).abs() < 1e-6);
    // three empty piles, and as many points: fewer turns win
    let mut s = table(&[COPPER, COPPER], &[], &[]);
    (s.supply[CURSE], s.supply[MOAT], s.supply[ESTATE]) = (0, 0, 1);
    s.seats[1].discard[ESTATE] = 1;
    go(&mut s, &[DONE, BUY + ESTATE]);
    assert_eq!((s.over, s.score(0), s.score(1), s.leader()), (true, 1, 1, Some(1)));
    s.seats[1].turns = 1;
    assert_eq!((s.leader(), s.rewards(0.01, 20.0)), (None, vec![0.0, 0.0]));
    assert_eq!(points(&{ let mut p = [0; KINDS]; (p[GARDENS], p[COPPER], p[CURSE]) = (2, 27, 1); p }), (-1, 6));
}

#[test]
fn random_games_keep_every_card() {
    let mut seen = [0; PHASES];
    for seed in 0..1500 {
        let n = 2 + seed as usize % 3;
        let (mut s, mut rng) = (State::deal(seed, n), Rng(seed));
        let (start, mut row) = (total(&s), vec![0.0; obs_dim(n)]);
        while !s.over {
            seen[s.phase as usize] += 1;
            assert!(s.legal().len() > 1, "{:?}", s.phase);
            let bot = if s.asked == 0 { seed as usize / 3 % 3 } else { 2 };
            let a = bots::act(bot, &s, &mut rng);
            s.step(a).unwrap();
            assert_eq!(total(&s), start);
            for q in &s.seats {
                assert!((0..KINDS).all(|k| q.unseen[k] <= q.discard[k]));
            }
            (0..n).for_each(|p| observe(&s, p, &mut row));
        }
    }
    assert!(seen.iter().all(|&n| n > 0), "{seen:?}");
}

#[test]
fn only_training_stops_a_long_game() {
    for endless in [false, true] {
        let mut s = State::deal(5, 2);
        s.endless = endless;
        for _ in 0..4 * TURNS {
            if !s.over {
                s.step(DONE).unwrap();        // nobody buys anything
            }
        }
        assert_eq!((s.over, s.seats[0].turns), if endless { (false, 2 * TURNS) } else { (true, TURNS) });
    }
}

#[test]
fn varied_deals() {
    let mut same = 0;
    for seed in 0..300 {
        let s = State::deal_varied(seed, 2 + seed as usize % 3);
        assert!((0..s.seats.len()).all(|p| (6..=16).contains(&size(&s.owned(p)))));
        assert_eq!((s.turn, size(&s.seats[1].hand)), (0, 5));
        same += usize::from(s.owned(0) == s.owned(1));
    }
    assert!((60..150).contains(&same), "{same}");
}

#[test]
fn a_redeal_changes_only_what_is_hidden() {
        let mut other = 0;
    for seed in 0..60 {
        let n = 2 + seed as usize % 3;
        let (mut a, mut b) = (vec![0.0; obs_dim(n)], vec![0.0; obs_dim(n)]);
        let (mut s, mut rng) = (State::deal(seed, n), Rng(1));
        for step in 0..100 {
            if s.over {
                break;
            }
            if step % 7 == 0 {
                // the seat to act, and in a review also the others
                let p = if step % 2 == 0 { s.asked } else { (s.asked + 1) % n };
                observe(&s, p, &mut a);
                let mut t = s.clone();
                t.redeal(p, Rng(step));
                observe(&t, p, &mut b);
                assert_eq!(a, b);
                assert!(p != s.asked || t.legal() == s.legal());
                for q in 0..n {
                    assert_eq!((t.owned(q), t.seats[q].deck_size()), (s.owned(q), s.seats[q].deck_size()));
                    other += usize::from(q != p && t.seats[q].hand != s.seats[q].hand);
                }
            }
            let bot = [0, 2, 2, 0][s.asked];
            let act = bots::act(bot, &s, &mut rng);
            s.step(act).unwrap();
        }
    }
    assert!(other > 100);
}
