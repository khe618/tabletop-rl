use crate::bots::{act, Bot};
use crate::patches::{bit, cells_of, turned, CELLS, PIECES, LEATHER, PATCHES, SMALLEST, QUILT};
use crate::obs::{obs_dim, observe, place_facts, Facts, FACTS};
use crate::rng::Rng;
use crate::state::*;

fn quiet() -> impl FnMut(Event) {
    |_| ()
}

/// The first place of a piece whose cells are these.
fn at(piece: usize, cells: &[usize]) -> usize {
    let mask = cells.iter().fold(0, |m, &c| m | bit(c));
    FIRST_PLACE + PIECES[piece].places.iter().position(|x| x.mask == mask).expect("a place")
}

fn with_circle(first: &[u8]) -> State {
    // swap patches into place by looking for a seed is slow; buy order is all that matters
    (0..).map(State::new).find(|s| s.circle()[..first.len()] == *first).unwrap()
}

#[test]
fn the_patches_add_up() {
    assert_eq!(PIECES.len(), PATCHES + 1);
    let sum = |f: &dyn Fn(&crate::patches::Patch) -> u8| PIECES.iter().map(|p| u32::from(f(p))).sum::<u32>();
    assert_eq!(sum(&|p| p.size), 166 + 1);
    assert_eq!((sum(&|p| p.cost), sum(&|p| p.time), sum(&|p| p.income)), (133, 107, 38));
    // orientations times positions
    assert_eq!(PIECES[SMALLEST].places.len(), 2 * 9 * 8);
    assert_eq!(PIECES[LEATHER].places.len(), CELLS);
    assert_eq!(PIECES[15].places.len(), 7 * 7);              // a cross is the same turned
    assert_eq!(PIECES[7].places.len(), 8 * 7 * 8);
    assert_eq!(*crate::patches::MOST_PLACES, 448);
    assert_eq!(QUILT.count_ones(), 81);
}

#[test]
fn turns_of_the_quilt_are_eight_different_ones() {
    let all: std::collections::HashSet<Vec<usize>> = (0..8).map(|s| (0..CELLS).map(|c| turned(c, s)).collect()).collect();
    assert_eq!(all.len(), 8);
    for x in &all {
        let mut y = x.clone();
        y.sort_unstable();
        assert_eq!(y, (0..CELLS).collect::<Vec<_>>());
    }
}

#[test]
fn the_start() {
    let s = State::new(5);
    assert_eq!((s.buttons, s.time, s.turn, s.on_circle), ([5, 5], [0, 0], 0, 33));
    assert_eq!(s.circle()[32] as usize, SMALLEST);
    let mut all = s.circle().to_vec();
    all.sort_unstable();
    assert_eq!(all, (0..33).collect::<Vec<u8>>());
    assert_eq!(s.score(0), 5 - 2 * 81);
    assert_ne!(State::new(6).circle(), s.circle());
}

#[test]
fn advancing_pays_by_the_time() {
    let mut s = State::new(1);
    let mut log = Vec::new();
    s.step(0, &mut |e| log.push(e));
    assert_eq!(log, [Event::Advance { seat: 0, spaces: 1 }]);
    assert_eq!((s.buttons, s.time, s.turn), ([6, 5], [1, 0], 1));
    s.step(0, &mut quiet());
    assert_eq!((s.buttons, s.time, s.turn), ([6, 7], [1, 2], 0));
    s.time = [3, 7];
    s.income = [4, 9];
    s.step(0, &mut quiet());        // over the income at 5
    assert_eq!((s.buttons[0], s.time[0], s.turn), (6 + 5 + 4, 8, 1));
}

#[test]
fn buying_turns_the_ring() {
    let mut s = with_circle(&[7]);
    let before = s.circle().to_vec();
    let (a, b) = (before[0] as usize, before[1] as usize);
    s.buttons[0] = 20;
    assert_eq!(s.legal(), [0, 1, 2, 3]);
    s.step(2, &mut quiet());
    assert_eq!((s.hand as usize, s.turn, s.on_circle), (b, 0, 32));
    assert_eq!(s.circle()[..31], before[2..]);
    assert_eq!(s.circle()[31] as usize, a);
    assert_eq!(s.buttons[0], 20 - i16::from(PIECES[b].cost));
    assert_eq!(s.legal().len(), PIECES[b].places.len());
    s.step(FIRST_PLACE, &mut quiet());
    assert_eq!((s.time[0], s.income[0], s.hand, s.turn), (PIECES[b].time, PIECES[b].income, NOTHING, 1));
    assert_eq!(s.open(0), 81 - i16::from(PIECES[b].size));
}

#[test]
fn only_what_can_be_paid_for_and_fits() {
    let mut s = State::new(3);
    s.buttons[0] = 0;
    let free = s.circle()[..3].iter().any(|&k| PIECES[k as usize].cost == 0);
    assert_eq!(s.legal().len(), 1 + usize::from(free));
    s.buttons[0] = 50;
    s.filled[0] = !bit(40);
    assert_eq!(s.legal(), [0]);
    s.filled[0] = !(bit(40) | bit(41));
    assert_eq!(s.fits(0, SMALLEST), true);
}

#[test]
fn whoever_arrives_last_at_the_same_time_goes_on() {
    let mut s = with_circle(&[1]);        // time 2
    s.time = [4, 6];
    s.step(1, &mut quiet());
    s.step(FIRST_PLACE, &mut quiet());
    assert_eq!((s.time, s.turn), ([6, 6], 0));
    s.step(0, &mut quiet());
    assert_eq!((s.time, s.turn, s.buttons[0]), ([7, 6], 1, 5 - 2 + 1));
}

#[test]
fn a_income_pays_for_the_patch_just_placed() {
    let mut s = with_circle(&[9]);        // cost 3, time 2, one income
    s.time = [3, 9];
    let mut log = Vec::new();
    s.step(1, &mut quiet());
    s.step(FIRST_PLACE, &mut |e| log.push(e));
    assert_eq!(log[1..], [Event::Income { seat: 0, buttons: 1 }]);
    assert_eq!(s.buttons[0], 5 - 3 + 1);
}

#[test]
fn a_leather_goes_to_the_first_and_is_placed_at_once() {
    let mut s = State::new(1);
    s.time = [18, 20];
    s.leathers = 0;
    s.step(0, &mut quiet());
    assert_eq!((s.time, s.hand as usize, s.turn, s.leathers), ([21, 20], LEATHER, 0, 1));
    assert_eq!(s.legal().len(), 81);
    s.step(at(LEATHER, &[80]), &mut quiet());
    assert_eq!((s.turn, s.open(0), s.hand), (1, 80, NOTHING));
    s.step(0, &mut quiet());
    assert_eq!((s.hand, s.turn), (NOTHING, 0));
    // a full quilt has no use for one
    s.time = [24, 25];
    s.turn = 0;
    s.filled[0] = u128::MAX;
    s.step(0, &mut quiet());
    assert_eq!((s.leathers, s.hand, s.turn), (2, NOTHING, 1));
}

#[test]
fn the_square_counts_once() {
    let mut s = State::new(1);
    let hole = 1 * 9 + 1;
    s.filled = [!QUILT | SQUARES[4] & !bit(hole); 2];
    s.hand = LEATHER as u8;
    s.step(at(LEATHER, &[0]), &mut quiet());
    assert_eq!(s.square, NOBODY);
    s.turn = 0;
    s.hand = LEATHER as u8;
    s.step(at(LEATHER, &[hole]), &mut quiet());
    assert_eq!((s.square, s.score(0)), (0, 5 + 7 - 2 * (81 - 50)));
    s.turn = 1;
    s.hand = LEATHER as u8;
    s.step(at(LEATHER, &[hole]), &mut quiet());
    assert_eq!((s.square, s.score(1)), (0, 5 - 2 * (81 - 49)));
}

#[test]
fn the_last_space() {
    let mut s = State::new(1);
    s.time = [51, 53];
    s.first = 1;
    s.leathers = 5;
    s.income = [6, 0];
    s.buttons = [10, 18];
    s.step(0, &mut quiet());        // only the two spaces that are left, and the last income
    assert!(s.is_over() && s.legal().is_empty());
    assert_eq!(s.buttons, [18, 18]);
    assert_eq!(s.winner(), 1);      // level: the first to finish
    assert_eq!(s.rewards(0.005, 40.0), [-1.0, 1.0]);
    s.buttons[0] = 28;
    assert_eq!(s.rewards(0.005, 40.0), [1.05, -1.05]);
}

#[test]
fn a_long_patch_stops_at_the_end_and_the_last_leather_is_placed_after_it() {
    let mut s = with_circle(&[2]);        // time 3
    s.time = [49, 53];
    s.leathers = 4;
    s.step(1, &mut quiet());
    s.step(FIRST_PLACE, &mut quiet());
    assert_eq!((s.time[0], s.hand as usize), (52, LEATHER));
    s.time[0] = 53;
    assert!(!s.is_over());
    s.step(s.legal()[0], &mut quiet());
    assert!(s.is_over());
}

#[test]
fn whole_games() {
    let mut rng = Rng(9);
    for seed in 0..300 {
        let mut s = State::new(seed);
        let (mut steps, mut leathers) = (0, 0);
        let mut row = vec![0.0; obs_dim()];
        while !s.is_over() {
            let p = s.seat();
            assert!(s.hand != NOTHING || s.time[p] <= s.time[1 - p]);
            for q in 0..2 {
                observe(&s, q, [0, 0], &mut row);
                let far = row.iter().position(|x| !(-1.5..=1.5).contains(x));
                assert_eq!(far.map(|i| (i, row[i])), None);
            }
            let a = act(if seed % 2 == 0 { Bot::Random } else { Bot::Planner }, &s, &mut rng);
            assert!(s.is_legal(a));
            s.step(a, &mut |e| leathers += i32::from(matches!(e, Event::Leather { .. })));
            steps += 1;
        }
        assert_eq!(leathers, 5);
        assert!(steps < 250);
        for p in 0..2 {
            assert_eq!(cells_of(s.filled[p]).len() as i16, 81 - s.open(p));
        }
    }
}

#[test]
fn facts_do_not_depend_on_how_the_quilt_is_turned() {
    let mut rng = Rng(3);
    for _ in 0..50 {
        let fill = (0..CELLS).filter(|_| rng.below(3) == 0).collect::<Vec<_>>();
        let of = |sym: usize, xs: &[usize]| xs.iter().fold(!QUILT, |m, &c| m | bit(turned(c, sym)));
        let first = Facts::of(of(0, &fill));
        for sym in 1..8 {
            assert_eq!(first, Facts::of(of(sym, &fill)));
        }
    }
}

#[test]
fn placement_facts_by_hand() {
    let empty = !QUILT;
    let corner = &PIECES[LEATHER].places[0];
    let mut x = [0.0; FACTS];
    place_facts(&Facts::of(empty), empty, corner, &mut x);
    // a leather patch in the corner touches the frame twice and closes no cell in
    assert_eq!(x[0], 2.0 / 8.0);
    assert_eq!(x[1], 0.0);
    // next to it, a cell with only the corner open around it is closed in
    let around = empty | bit(1) | bit(9);
    let next = &PIECES[LEATHER].places[2];
    place_facts(&Facts::of(around), around, next, &mut x);
    assert_eq!(x[1], 0.0);
    let almost = empty | bit(9);
    place_facts(&Facts::of(almost), almost, &PIECES[LEATHER].places[1], &mut x);
    assert_eq!(x[1], 1.0);
}

#[test]
fn positions_as_bytes() {
    let mut rng = Rng(8);
    for seed in 0..5 {
        let mut s = State::new(seed);
        while !s.is_over() {
            assert_eq!(State::from_bytes(&s.to_bytes()), Some(s));
            let legal = s.legal();
            s.step(legal[rng.below(legal.len())], &mut |_| ());
        }
    }
    let good = State::new(1).to_bytes();
    for (i, x) in [(0, 0), (38, 54), (40, 2), (41, 40), (42, 3), (44, 6), (45, 34), (50, 33)] {
        let mut bad = good.clone();
        bad[i] = x;
        assert_eq!(State::from_bytes(&bad).is_some(), good[i] == x, "byte {i}");
    }
    assert_eq!(State::from_bytes(&good[1..]), None);
}
