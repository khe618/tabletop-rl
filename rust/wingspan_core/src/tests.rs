//! Random full games: what must hold after every answer, and that together
//! they use every bird and every effect.

use std::cell::RefCell;

use crate::answer::{self, Mask};
use crate::data::*;
use crate::rng::Rng;
use crate::state::*;

thread_local! {
    static PLAYED: RefCell<[u32; N_BIRDS]> = const { RefCell::new([0; N_BIRDS]) };
    static USED: RefCell<[u32; N_BIRDS]> = const { RefCell::new([0; N_BIRDS]) };
}

pub fn note_played(b: u8) {
    PLAYED.with_borrow_mut(|x| x[b as usize] += 1);
}

pub fn note_used(b: u8) {
    USED.with_borrow_mut(|x| x[b as usize] += 1);
}

/// Every card in exactly one place, mats and counts consistent, all in range.
pub fn check(s: &State) {
    let mut seen = [0u8; N_BIRDS];
    let mut put = |b: u8| seen[b as usize] += 1;
    assert!(s.deck[..s.deck_len as usize].iter().all(|&b| b != NONE));
    assert!(s.deck[s.deck_len as usize..].iter().all(|&b| b == NONE));
    s.deck[..s.deck_len as usize].iter().for_each(|&b| put(b));
    s.tray.iter().filter(|&&b| b != NONE).for_each(|&b| put(b));
    [s.discard, s.out, s.draft].iter().flat_map(|x| x.iter()).for_each(&mut put);
    let mut bonus = vec![s.bonus_discard, s.bonus_offer];
    bonus.extend(s.bonus_deck[..s.bonus_len as usize].iter().map(|&b| 1u32 << b));
    for p in 0..2usize {
        let tucked = [s.tucked_seen[p], s.tucked_hand[p], s.tucked_deck[p]];
        let on_birds: usize = s.board[p].iter().map(|x| x.tucked as usize).sum();
        assert_eq!(tucked.iter().map(BirdSet::len).sum::<usize>(), on_birds);
        tucked.iter().chain([&s.hand[p], &s.dealt[p]]).flat_map(|x| x.iter()).for_each(&mut put);
        assert!(s.shown[p].minus(&s.hand[p].union(&s.tucked_hand[p])).is_empty());
        for (i, x) in s.board[p].iter().enumerate() {
            // rows fill from the left, without gaps
            assert_eq!(x.bird != NONE, i % 5 < s.count[p][i / 5] as usize);
            if x.bird == NONE {
                assert_eq!(*x, EMPTY);
            } else {
                put(x.bird);
                assert!(x.eggs <= bird(x.bird).eggs);
            }
        }
        bonus.extend([s.bonus[p], s.dealt_bonus[p]]);
        // u8: a food below zero would be near 255
        assert!(s.food[p].iter().all(|&n| n < 100));
        assert!(s.is_over() || s.cubes[p] <= TURNS[s.round as usize]);
        assert!(s.dealt[p].is_empty() || s.in_setup());
    }
    assert_eq!(seen, [1; N_BIRDS]);
    // a seat can place its own cards and all public ones
    for p in 0..2u8 {
        let mut known = s.discard.union(&s.hand[p as usize]).union(&s.dealt[p as usize]).union(&s.tucked_hand[p as usize]);
        known = known.union(&s.tucked_seen[0]).union(&s.tucked_seen[1]).union(&s.shown[1 - p as usize]).union(&s.out);
        let mats = s.board.iter().flatten().map(|x| x.bird);
        s.tray.iter().copied().chain(mats).filter(|&b| b != NONE).for_each(|b| known.add(b));
        let unseen = s.unseen_by(p);
        assert_eq!(unseen.minus(&known), unseen);
        assert_eq!(unseen.union(&known).union(&s.draft).len(), N_BIRDS);
    }
    assert_eq!(bonus.iter().sum::<u32>(), (1 << N_BONUS) - 1);
    assert_eq!(bonus.iter().fold(0, |a, b| a | b), (1 << N_BONUS) - 1);
    assert!((1..=5).contains(&s.dice_inside()));
    if !s.is_over() && !s.in_setup() {
        let (a, o) = (s.active as usize, 1 - s.active as usize);
        // Turns alternate, so before this one the players had the same number left, or the active one more.
        let taken = !matches!(s.stack[s.depth as usize - 1], Step::Turn { .. });
        let left = s.cubes[a] + u8::from(taken);
        assert!(left == s.cubes[o] || left == s.cubes[o] + 1, "{:?}", s.cubes);
    }
}

fn pick(m: &Mask, rng: &mut Rng) -> u8 {
    m.nth(rng.below(m.count() as usize) as u32).unwrap()
}

#[test]
fn random_games_keep_the_rules() {
    let games: u64 = std::env::var("WINGSPAN_GAMES").ok().map_or(3000, |s| s.parse().unwrap());
    let mut rng = Rng::new(7);
    let mut deepest = 0;
    for seed in 0..games {
        let strong = seed % 2 == 0;
        let mut s = State::deal(seed, strong);
        // a copy that gets the same answers must stay the same (compared now and then, and at the end)
        let mut twin: Option<State> = None;
        let mut turns = [[0u8; 2]; 4];
        let mut starters = Vec::new();
        check(&s);
        let stop = 1 + rng.below(100);
        let mut answers = Vec::new();
        while !s.is_over() {
            let (d, legal) = (s.current().unwrap(), s.legal());
            assert!(legal.count() >= 2, "a question with {} answers: {d:?}", legal.count());
            assert!(legal.iter().all(|a| (a as usize) < answer::N_ANSWERS));
            if d.kind == crate::turn::Kind::Turn {
                assert_eq!((d.seat, s.depth), (s.active, 1));
                if turns[s.round as usize] == [0, 0] {
                    starters.push(d.seat);
                }
                turns[s.round as usize][d.seat as usize] += 1;
            }
            let a = pick(&legal, &mut rng);
            if answers.len() == stop {
                twin = Some(s.clone());
            }
            s.apply(a).unwrap();
            if let Some(t) = &mut twin {
                t.apply(a).unwrap();
            }
            answers.push(a);
            deepest = deepest.max(s.depth);
            check(&s);
        }
        // 26 turns each, the first player changing every round
        assert_eq!(turns, TURNS.map(|n| [n, n]));
        assert!(starters.windows(2).all(|w| w[0] != w[1]));
        assert!(s.legal().count() == 0 && s.current().is_none() && s.apply(0).is_err());
        assert!(twin.is_none_or(|t| t == s));
        // same seed and answers, same game
        let mut again = State::deal(seed, strong);
        answers.iter().for_each(|&a| again.apply(a).unwrap());
        assert!(again == s);
    }
    println!("deepest stack {deepest} of {MAX_STACK}, state {} bytes", std::mem::size_of::<State>());
    assert!(deepest as usize <= MAX_STACK - 2);

    // every bird was played, and every power was used
    let (played, used) = (PLAYED.with_borrow(|x| *x), USED.with_borrow(|x| *x));
    let mut effects = [0; 26];
    for (i, b) in data().birds.iter().enumerate() {
        assert!(played[i] > 0, "{} was never played", b.id);
        if let Some(w) = b.power {
            assert!(used[i] > 0, "{} was never used", b.id);
            effects[w.effect.index()] += used[i];
        }
    }
    println!("{:?}", EFFECTS.iter().zip(effects).collect::<Vec<_>>());
}

/// Setup in any order: what a seat is asked and offered never depends on the
/// other's choices, and the game that follows is the same.
#[test]
fn setup_does_not_leak() {
    let mut rng = Rng::new(3);
    for seed in 0..300 {
        let start = State::deal(seed, false);
        let mut plans = Vec::new();
        // seat 1's questions with seat 0 untouched
        let mut s = start.clone();
        while s.pending(1).is_some() {
            let a = pick(&s.legal_for(1), &mut rng);
            plans.push((s.pending(1), s.legal_for(1), a));
            s.apply_for(1, a).unwrap();
        }
        // the same with seat 0 finished first, in two different ways
        for _ in 0..2 {
            let mut first = start.clone();
            let mut zero = Vec::new();
            while first.in_setup() && first.setup[0] != SET_UP {
                assert_eq!(first.current().unwrap().seat, 0);
                let a = pick(&first.legal_for(0), &mut rng);
                zero.push(a);
                first.apply(a).unwrap();
            }
            for (d, m, a) in &plans {
                assert_eq!((first.pending(1), first.legal_for(1)), (*d, *m));
                first.apply_for(1, *a).unwrap();
            }
            let mut second = s.clone();
            zero.iter().for_each(|&a| second.apply_for(0, a).unwrap());
            assert!(!first.in_setup() && first == second);
        }
    }
}

/// The question on top always belongs to the seat it says, illegal answers
/// change nothing, and the JSON of a turn's start sets the same game up again.
#[test]
fn illegal_answers_and_json() {
    let mut rng = Rng::new(5);
    for seed in 0..100 {
        let mut s = State::deal(seed, true);
        while !s.is_over() {
            let before = s.clone();
            let legal = s.legal();
            for a in 0..=255u8 {
                if (a as usize) >= answer::N_ANSWERS || !legal.has(a) {
                    assert!(s.apply(a).is_err());
                }
            }
            assert!(s == before);
            if !s.in_setup() && s.depth == 1 {
                let mut t = crate::json::from_json(&crate::json::to_json(&s)).unwrap();
                (t.decisions, t.reveals) = (s.decisions, s.reveals);
                (t.last_roll, t.last_hunt, t.rodent) = (s.last_roll, s.last_hunt, s.rodent);
                assert!(t == s);
            }
            s.apply(pick(&legal, &mut rng)).unwrap();
        }
    }
}
