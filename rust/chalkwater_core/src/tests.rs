use crate::bots;
use crate::cards::*;
use crate::obs::{observe, OBS_DIM};
use crate::rng::Rng;
use crate::state::*;

fn card(name: &str) -> usize {
    CARDS.iter().position(|c| c.name == name).unwrap()
}

fn go(s: &mut State, acts: &[usize]) {
    acts.iter().for_each(|&a| s.step(a).unwrap_or_else(|e| panic!("{e}")));
}

/// Both players' plans made, whatever they are.
fn plan(s: &mut State) {
    while s.keep > 0 {
        let a = s.legal()[0];
        go(s, &[a]);
    }
}

/// The first season's work, with nothing in hand or on the board, plenty of goods, and these
/// cards in the first player's hand.
fn table(hand: &[&str]) -> State {
    let mut s = State::deal(5);
    plan(&mut s);
    s.place = [Place::Deck; KINDS];
    hand.iter().for_each(|n| s.place[card(n)] = Place::Hand(0));
    s.seats.iter_mut().for_each(|q| q.goods = [40, 20, 20]);
    s
}

fn build(s: &mut State, name: &str) {
    s.turn = 0;
    go(s, &[BUILD + card(name)]);
}

#[test]
fn the_deal() {
    let mut s = State::deal(1);
    assert_eq!((s.count(Place::Board), s.count(Place::Look(0)), s.count(Place::Look(1)), s.keep), (4, 6, 6, 3));
    assert!(s.legal().iter().all(|&a| (KEEP..WORK).contains(&a)));
    plan(&mut s);
    assert_eq!((s.turn, s.count(Place::Hand(0)), s.count(Place::Hand(1)), s.count(Place::Discard)), (0, 3, 3, 6));
    assert_eq!((s.seats[0].goods, s.seats[1].goods[STONE], s.season), (START, START[STONE] + SECOND, 1));
}

#[test]
fn a_season() {
    let mut s = table(&[]);
    s.place[card("Site Hut")] = Place::Built(0);
    s.used[card("Stonecutters")] = true;
    go(&mut s, &[WORK + POND, PASS, WORK + POND, PASS]);
    assert_eq!((s.season, s.first, s.turn, s.keep), (2, 1, 1, 1)); // passed first, so starts
    assert_eq!((s.seats[0].goods, s.seats[1].goods), ([45, 11, 21], [45, 21, 21]));
    assert_eq!((s.count(Place::Board), s.count(Place::Look(0)), s.count(Place::Look(1))), (4, 3, 3));
    assert!(!s.used[card("Stonecutters")]);
    let left: Vec<usize> = s.at(Place::Board).collect();
    plan(&mut s);
    assert_eq!((s.turn, s.count(Place::Hand(0))), (1, 1));
    go(&mut s, &[PASS, PASS]);
    assert!(left.iter().all(|&k| s.place[k] != Place::Board || s.count(Place::Deck) == 0));
}

#[test]
fn tracks_and_their_extras() {
    let mut s = table(&[]);
    for _ in 0..8 {
        s.turn = 0;
        s.seats[0].goods[WATER] = 5;
        go(&mut s, &[WORK + POND]);
    }
    assert_eq!((s.tracks, s.seats[0].yields[WATER], s.count(Place::Hand(0))), ([0, 8, 0], 2, 1));
    assert_eq!((s.points(0).steps, s.points(0).tops, s.score(1)), (16, 3, 0));
    (s.turn, s.seats[0].goods) = (0, [40, 20, 20]);
    assert!(!s.is_legal(WORK + POND) && s.is_legal(WORK + MEADOW));
}

#[test]
fn building() {
    let mut s = table(&["Rope Crane", "Kingfisher", "Rain Barrels", "Volunteer Day"]);
    s.place[card("Deep Well")] = Place::Board;
    build(&mut s, "Rope Crane");
    assert_eq!((s.seats[0].goods[STONE], s.seats[0].yields[STONE], s.turn), (31, 7, 1));
    s.turn = 0;
    assert!(!s.is_legal(BUILD + card("Kingfisher")) && s.is_legal(BUILD + card("Rain Barrels")));
    s.tracks[POND] = 5;
    assert!(s.is_legal(BUILD + card("Kingfisher")) && !s.is_legal(BUILD + card("Rain Barrels")));
    build(&mut s, "Kingfisher");
    build(&mut s, "Deep Well"); // from the board: 2 stone more
    assert_eq!((s.seats[0].goods, s.points(0).cards), ([40 - 9 - 9 - CARDS[card("Deep Well")].cost[0] - BOARD_COST, 19, 20], 5));
    build(&mut s, "Volunteer Day");
    assert_eq!((s.seats[0].goods[STONE], s.place[card("Volunteer Day")]), (12, Place::Discard));
}

#[test]
fn abilities_markers_and_sets() {
    let mut s = table(&["Stonecutters", "Crested Newts", "Otter Holt", "Bird Hide", "Badger Sett"]);
    s.tracks = [8, 6, 0];
    ["Stonecutters", "Crested Newts", "Otter Holt", "Bird Hide", "Badger Sett"].iter().for_each(|n| build(&mut s, n));
    s.turn = 0;
    assert!(!s.is_legal(USES + card("Badger Sett"))); // the terraces are full
    let before = s.seats[0].goods;
    go(&mut s, &[USES + card("Stonecutters")]);
    assert_eq!(s.seats[0].goods, [before[0] + 3, before[1] - 1, before[2]]);
    s.turn = 0;
    assert!(!s.is_legal(USES + card("Stonecutters")));
    s.markers[card("Crested Newts")] = 4;
    go(&mut s, &[USES + card("Crested Newts")]);
    assert_eq!((s.points(0).markers, s.points(0).sets), (2, 2 + 3)); // 2 wetland, 3 animals
}

#[test]
fn cards_that_answer_others() {
    let mut s = table(&["Bumblebees", "Star Moss", "Fern Gully", "Orchard", "Field School", "Sluice Gate", "Dragonflies", "Bat Roost"]);
    build(&mut s, "Bumblebees");
    build(&mut s, "Fern Gully");
    assert_eq!(s.seats[0].goods, [40 - 5 - 6, 20, 22]);
    build(&mut s, "Orchard");
    assert_eq!(s.seats[0].goods, [21, 20, 24]);
    build(&mut s, "Sluice Gate");
    build(&mut s, "Dragonflies");
    s.seats[0].goods = [20, 10, 10];
    s.turn = 1;
    go(&mut s, &[WORK + POND]);
    assert_eq!(s.seats[0].goods, [20, 11, 10]);
    s.turn = 0;
    go(&mut s, &[WORK + POND]);
    assert_eq!(s.seats[0].goods, [20, 7, 12]);
    build(&mut s, "Field School");
    build(&mut s, "Bat Roost");
    assert_eq!(s.seats[0].goods, [20 - CARDS[card("Field School")].cost[0] - CARDS[card("Bat Roost")].cost[0] + CARDS[card("Field School")].pays[0], 7, 12]);
}

#[test]
fn swaps_and_sales() {
    let mut s = table(&["Orchard"]);
    go(&mut s, &[TRADE + 1]);
    s.turn = 0;
    go(&mut s, &[SELL + card("Orchard")]);
    assert_eq!((s.seats[0].goods, s.place[card("Orchard")]), ([40, 20, 21], Place::Discard));
}

#[test]
fn the_end() {
    let mut s = table(&[]);
    s.tracks = [8, 8, 7];
    go(&mut s, &[WORK + MEADOW]);
    assert!(!s.over); // the season is played out
    go(&mut s, &[PASS, PASS]);
    assert!(s.over && s.legal().is_empty());
    assert_eq!((s.score(0), s.leader()), (5, 0));
    let r = s.rewards(0.01, 20.0);
    assert!((r[0] - 1.05).abs() < 1e-6 && (r[1] + 1.05).abs() < 1e-6);
    // even: more cards built, then the second player
    let mut s = table(&[]);
    assert_eq!(s.leader(), 1);
    s.place[card("Site Hut")] = Place::Built(0);
    assert_eq!(s.leader(), 0);
}

#[test]
fn whole_games() {
    let mut row = vec![0.0; OBS_DIM];
    for seed in 0..300 {
        let (mut s, mut rng) = (State::deal(seed), Rng(seed));
        while !s.over {
            assert!(!s.legal().is_empty());
            assert_eq!(s.seats.iter().map(|q| q.steps).sum::<u8>(), s.tracks.iter().sum::<u8>());
            (0..N).for_each(|p| observe(&s, p, &mut row));
            assert!(row.iter().all(|x| x.abs() < 20.0));
            let a = bots::act((seed as usize + s.turn) % 3, &s, &mut rng);
            go(&mut s, &[a]);
        }
        assert!(s.season <= SEASONS);
    }
}

#[test]
fn a_redeal_changes_only_what_is_hidden() {
    for steps in [2, 60] {
        let (mut s, mut rng) = (State::deal(8), Rng(1));
        (0..steps).for_each(|_| {
            let a = bots::act(0, &s, &mut rng);
            go(&mut s, &[a]);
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
            other |= t.at(Place::Look(1 - p as u8)).chain(t.at(Place::Hand(1 - p as u8))).ne(s.at(Place::Look(1 - p as u8)).chain(s.at(Place::Hand(1 - p as u8))));
        }
        assert!(other);
    }
}

#[test]
fn every_card_says_what_it_does() {
    for k in 0..KINDS {
        assert!(text(k).len() > 8 && !text(k).contains("  "), "{}", text(k));
    }
    assert_eq!(text(card("Field School")).split('.').next(), Some("When you build an Animal, get 3 stone"));
}
