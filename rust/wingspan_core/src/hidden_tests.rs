//! Observations hide what they should, redealt copies look the same to the seat
//! and are fair, and the scripted bots are worth playing against.

use crate::answer::Mask;
use crate::bots::{Bot, EGGS, GREEDY};
use crate::data::*;
use crate::obs;
use crate::rng::Rng;
use crate::sim::play_bots;
use crate::state::*;
use crate::tests::check;
use crate::turn::{Decision, KINDS};

/// Tables of 2 to 5 by turns.
fn table_of(seed: u64) -> u8 {
    (2 + seed / 2 % 4) as u8
}

fn games(default: u64) -> u64 {
    std::env::var("WINGSPAN_GAMES").ok().map_or(default, |s| s.parse().unwrap())
}

fn pick(m: &Mask, rng: &mut Rng) -> u8 {
    m.nth(rng.below(m.count() as usize) as u32).unwrap()
}

fn sees(s: &State, p: u8) -> (Vec<f32>, Mask, Option<Decision>) {
    let mut out = vec![7.0; obs::obs_dim(s.n)];
    obs::observe(s, p, &mut out);
    (out, s.legal_for(p), s.pending(p))
}

fn random_bits(n: u32, from: u32, rng: &mut Rng) -> u32 {
    let mut all: Vec<u32> = (0..32).filter(|b| from >> b & 1 == 1).collect();
    rng.shuffle(&mut all);
    all[..n as usize].iter().fold(0, |m, b| m | 1 << b)
}

/// Change everything the table in `state.rs` says `me` can't see. Written apart
/// from `redeal`, straight from that table, so that the two check each other.
fn scramble(s: &mut State, me: u8, rng: &mut Rng) {
    let m = me as usize;
    let others: Vec<usize> = s.others(me).map(usize::from).collect();
    s.rng = Rng::new(rng.next_u64());
    let mut pool: Vec<u8> = s.deck[..s.deck_len as usize].to_vec();
    if s.in_setup() {
        // another deal, and setups that have got to some other point
        others.iter().for_each(|&o| pool.extend(s.dealt[o].iter().chain(s.hand[o].iter())));
        rng.shuffle(&mut pool);
        for (i, &o) in others.iter().enumerate() {
            (s.dealt[o], s.hand[o]) = Default::default();
            let kept = rng.below(6);
            for i in 0..5 {
                let to = if i < kept { &mut s.hand[o] } else { &mut s.dealt[o] };
                to.add(pool.pop().unwrap());
            }
            s.food[o] = std::array::from_fn(|_| rng.below(2) as u8);
            s.owed[o] = rng.below(5) as u8;
            // someone must still be setting up
            s.setup[o] = rng.below(if s.setup[m] == SET_UP && i == 0 { 3 } else { 4 }) as u8;
        }
    } else {
        // each hidden set with the cards in it that can be seen
        let none = BirdSet::default();
        let draft_known = if s.draft_hidden(me) { s.draft_seen } else { s.draft };
        let known: Vec<BirdSet> = others.iter().flat_map(|&o| [s.shown[o]; 2]).chain([none; MAX_PLAYERS]).chain([draft_known]).collect();
        let places = |s: &mut State, f: &mut dyn FnMut(usize, &mut BirdSet)| {
            for (i, &o) in others.iter().enumerate() {
                f(2 * i, &mut s.hand[o]);
                f(2 * i + 1, &mut s.tucked_hand[o]);
            }
            let from = 2 * others.len();
            s.tucked_deck.iter_mut().enumerate().for_each(|(i, x)| f(from + i, x));
            f(from + MAX_PLAYERS, &mut s.draft);
        };
        places(s, &mut |i, x| pool.extend(x.minus(&known[i]).iter()));
        rng.shuffle(&mut pool);
        places(s, &mut |i, x| {
            let hidden = x.minus(&known[i]);
            *x = x.minus(&hidden);
            hidden.iter().for_each(|_| x.add(pool.pop().unwrap()));
        });
        // a seen card may be in the hand or tucked
        for &o in &others {
            let (a, b) = (s.hand[o].iter().find(|&c| s.shown[o].has(c)), s.tucked_hand[o].iter().next());
            if let (Some(a), Some(b)) = (a, b) {
                (s.hand[o].del(a), s.hand[o].add(b), s.tucked_hand[o].del(b), s.tucked_hand[o].add(a));
            }
        }
    }
    s.deck[..s.deck_len as usize].copy_from_slice(&pool);

    let mine = s.bonus[m] | s.dealt_bonus[m] | if s.active == me { s.bonus_offer } else { 0 };
    let mut free = ((1u32 << N_BONUS) - 1) & !mine;
    let mut deal = |n: u32, rng: &mut Rng| {
        let x = random_bits(n, free, rng);
        free &= !x;
        x
    };
    for &o in &others {
        s.bonus[o] = deal(s.bonus[o].count_ones(), rng);
        s.dealt_bonus[o] = deal(s.dealt_bonus[o].count_ones(), rng);
        s.bonus_seen[o] = random_bits(5, (1 << N_BONUS) - 1, rng);
    }
    s.bonus_discard = deal(s.bonus_discard.count_ones(), rng);
    if s.active != me {
        s.bonus_offer = deal(s.bonus_offer.count_ones(), rng);
    }
}

#[test]
fn observations_hide_what_they_should() {
    let mut rng = Rng::new(11);
    // by who is asked: the seat looking, or the other
    let mut met = [[0u32; KINDS.len()]; 2];
    let mut differ = 0;
    for seed in 0..games(1500) {
        let mut s = State::deal(table_of(seed), seed, seed % 2 == 0);
        while !s.is_over() {
            for me in s.seats() {
                let mut t = s.clone();
                scramble(&mut t, me, &mut rng);
                let (a, b) = (sees(&s, me), sees(&t, me));
                if a != b {
                    let i = a.0.iter().zip(&b.0).position(|(x, y)| x != y);
                    let part = i.and_then(|i| obs::layout(s.n).iter().find(|p| p.1 <= i && i < p.2));
                    panic!("seat {me} sees a hidden change: {part:?}, {:?}", s.current());
                }
                differ += u32::from(sees(&s, s.next(me)).0 != sees(&t, s.next(me)).0);
                for seat in s.seats() {
                    if let Some(d) = s.pending(seat) {
                        met[(seat != me) as usize][d.kind as usize] += 1;
                    }
                }
            }
            let asked: Vec<u8> = s.asked().collect();
            let p = asked[rng.below(asked.len())];
            let a = pick(&s.legal_for(p), &mut rng);
            s.apply_for(p, a).unwrap();
        }
    }
    for (i, k) in KINDS.iter().enumerate() {
        assert!(met[0][i] > 0 && met[1][i] > 0, "{k} was never asked");
    }
    assert!(differ > 1000);
}

#[test]
fn every_number_is_small_and_used() {
    let mut rng = Rng::new(12);
    // two players' numbers, the same at every table, and what the largest adds
    let dim = obs::obs_dim(5);
    let (mut used, mut most) = (vec![false; dim], 0f32);
    for seed in 0..games(3000) {
        let n = if seed % 3 == 0 { 5 } else { 2 };
        let mut s = State::deal(n, seed, seed % 2 == 0);
        while !s.is_over() {
            let p = s.to_act().unwrap();
            for (i, x) in sees(&s, p).0.into_iter().enumerate() {
                // a row whose powers all have a cost is the lowest
                assert!(x.is_finite() && x >= -2.5, "{x} at {i}");
                used[i] |= x != 0.0;
                most = most.max(x);
            }
            s.apply(pick(&s.legal(), &mut rng)).unwrap();
        }
    }
    // a random player can pile up dozens of one food
    assert!(most <= 12.0, "{most}");
    for (name, a, b) in obs::layout(5) {
        let never = (*a..*b).filter(|&i| !used[i]).count();
        assert!(never < b - a, "{name} is always 0");
        if never > 0 {
            println!("{name}: {never} of {} always 0 in random games", b - a);
        }
    }
    println!("{dim} numbers, the largest {most}");
}

/// The table's cards that are open to both, and all the counts.
fn public(s: &State) -> impl PartialEq + std::fmt::Debug {
    let n = |x: &[BirdSet; MAX_PLAYERS]| x.map(|x| x.len());
    ((s.board, s.tray, s.discard, s.dice, s.goals, s.goal_points), (s.deck_len, s.bonus_len, s.shown, s.tucked_seen),
     (s.round, s.first, s.active, s.cubes, n(&s.tucked_hand), n(&s.tucked_deck), s.flow_len))
}

#[test]
fn redealt_copies_look_the_same_and_play_on() {
    let mut rng = Rng::new(13);
    let (mut copies, mut changed) = (0u32, 0u32);
    for seed in 0..games(400) {
        let mut s = State::deal(table_of(seed), seed, seed % 2 == 0);
        while !s.is_over() {
            for me in s.seats() {
                let mut t = s.clone();
                t.redeal(me, &mut rng);
                check(&t);
                // the opponent's own question may answer itself with other cards
                let asked_o = !s.in_setup() && s.to_act() != Some(me);
                if !asked_o || t.decisions == s.decisions && t.to_act() == s.to_act() {
                    assert!(sees(&s, me) == sees(&t, me));
                }
                if s.in_setup() {
                    for o in s.others(me).map(usize::from) {
                        assert_eq!((t.setup[o], t.dealt[o].len(), t.food[o]), (0, 5, [1; 5]));
                    }
                } else if !asked_o {
                    assert_eq!(public(&s), public(&t));
                    for o in s.others(me).map(usize::from) {
                        assert_eq!(s.hand[o].len(), t.hand[o].len());
                        // what the opponents see stays possible for them too
                        assert_eq!(s.bonus[o].count_ones(), t.bonus[o].count_ones());
                        assert_eq!(t.bonus[o] & !t.bonus_seen[o], 0);
                        assert_eq!(s.bonus_seen[o].count_ones(), t.bonus_seen[o].count_ones());
                    }
                    copies += 1;
                    changed += u32::from(s.hand != t.hand || s.deck != t.deck);
                }
                if rng.below(40) == 0 {
                    while !t.is_over() {
                        t.apply(pick(&t.legal(), &mut rng)).unwrap();
                        check(&t);
                    }
                }
            }
            s.apply(pick(&s.legal(), &mut rng)).unwrap();
        }
        let mut t = s.clone();
        t.redeal(0, &mut rng);
        assert!(t.is_over());
    }
    assert!(changed as f32 > 0.9 * copies as f32);
}

/// With the opponent's setup hidden, a copy is as good as a new deal: every
/// unseen card is equally likely to be theirs, whatever they have done so far.
#[test]
fn redealt_cards_are_uniform() {
    let mut rng = Rng::new(14);
    let mut s = State::deal(2, 5, false);
    let a = pick(&s.legal_for(1), &mut rng);
    s.apply_for(1, a).unwrap();
    let pool = s.unseen_by(0);
    let n = 40_000;
    let (mut held, mut top, mut bonus, mut first) = ([0u32; N_BIRDS], [0u32; N_BIRDS], [0u32; N_BONUS], 0);
    for _ in 0..n {
        let mut t = s.clone();
        t.redeal(0, &mut rng);
        t.dealt[1].iter().for_each(|b| held[b as usize] += 1);
        top[t.deck[t.deck_len as usize - 1] as usize] += 1;
        (0..N_BONUS).filter(|b| t.dealt_bonus[1] >> b & 1 == 1).for_each(|b| bonus[b] += 1);
        while t.in_setup() {
            t.apply(t.legal().nth(0).unwrap()).unwrap();
        }
        first += u32::from(t.first == 0);
    }
    let near = |x: u32, p: f64| ((x as f64 - n as f64 * p) / (n as f64 * p * (1.0 - p)).sqrt()).abs() < 5.0;
    for b in 0..N_BIRDS {
        if pool.has(b as u8) {
            assert!(near(held[b], 5.0 / pool.len() as f64) && near(top[b], 1.0 / pool.len() as f64), "{b}");
        } else {
            assert_eq!(held[b] + top[b], 0);
        }
    }
    for (b, &x) in bonus.iter().enumerate() {
        if s.dealt_bonus[0] >> b & 1 == 1 { assert_eq!(x, 0) } else { assert!(near(x, 2.0 / 24.0), "{b}") }
    }
    assert!(near(first, 0.5));
}

/// A card the seat saw go to the opponent's hand: surely there without a tuck since,
/// surely under a bird if it was the only one, else as likely tucked as the others.
#[test]
fn tucked_cards_are_redealt_by_what_was_seen() {
    let mut rng = Rng::new(15);
    let id = |s: &str| data().bird_by_id[s];
    let (a, b, c) = (id("mallard"), id("osprey"), id("blue_jay"));
    let share = |s: &State, card: u8, rng: &mut Rng| {
        let hits = (0..4000).filter(|_| {
            let mut t = s.clone();
            t.redeal(0, rng);
            assert_eq!((t.hand[1].len(), t.tucked_hand[1].len()), (s.hand[1].len(), s.tucked_hand[1].len()));
            t.hand[1].has(card)
        });
        hits.count() as f32 / 4000.0
    };
    let table = || {
        let text = r#"{"players": [{}, {"board": {"forest": ["canada_goose"]}}]}"#;
        crate::json::from_json(&serde_json::from_str(text).unwrap()).unwrap()
    };
    let take = |s: &mut State, card: u8, seen: bool| {
        let n = s.deck_len as usize;
        let i = s.deck[..n].iter().position(|&x| x == card).unwrap();
        s.deck.copy_within(i + 1..n, i);
        s.deck[n - 1] = NONE;
        s.deck_len -= 1;
        s.to_hand(1, card, seen);
    };
    let tuck = |s: &mut State, card: u8| {
        s.tuck_hidden(1, card);
        s.board[1][0].tucked += 1;
    };
    // the only card, tucked; then another drawn
    let mut s = table();
    take(&mut s, a, true);
    assert_eq!(share(&s, a, &mut rng), 1.0);
    tuck(&mut s, a);
    take(&mut s, b, false);
    assert_eq!(share(&s, a, &mut rng), 0.0);
    // one of two tucked, a third seen drawn after it
    let mut s = table();
    take(&mut s, a, true);
    take(&mut s, b, false);
    tuck(&mut s, b);
    take(&mut s, c, true);
    assert!((share(&s, a, &mut rng) - 0.5).abs() < 0.05);
    assert_eq!(share(&s, c, &mut rng), 1.0);
    // the unseen one is then discarded, so the seen one must have been tucked
    let mut s = table();
    take(&mut s, a, true);
    take(&mut s, b, false);
    tuck(&mut s, a);
    s.from_hand(1, b);
    s.discard.add(b);
    take(&mut s, c, false);
    assert_eq!(share(&s, a, &mut rng), 0.0);
}

/// A history too long to keep (no real game has one) loses detail, never cards.
#[test]
fn a_full_history_still_redeals() {
    let mut rng = Rng::new(17);
    let mut s = crate::json::from_json(&serde_json::json!({"players": [{}, {"board": {"forest": ["canada_goose"]}}]}))
        .unwrap();
    for i in 0..130 {
        let b = s.pop_deck().unwrap();
        s.to_hand(1, b, i % 3 == 0);
        if i % 2 == 1 {
            let all: Vec<u8> = s.hand[1].iter().collect();
            s.tuck_hidden(1, all[rng.below(all.len())]);
            s.board[1][0].tucked += 1;
        }
        let mut t = s.clone();
        t.redeal(0, &mut rng);
        check(&t);
        assert_eq!((t.hand[1].len(), t.shown[1]), (s.hand[1].len(), s.shown[1]));
        assert!(sees(&s, 0) == sees(&t, 0));
    }
    assert!(s.flow_len[1] as usize >= MAX_FLOW - 1);
}

/// How far the shortcuts in `redeal.rs` reach: long histories, and decks run out.
#[test]
fn hands_and_decks_stay_within_bounds() {
    let mut rng = Rng::new(16);
    let (mut longest, mut empty, n) = (0, 0, games(300));
    for seed in 0..n {
        let mut s = State::deal(table_of(seed), seed, seed % 2 == 0);
        let bots = if seed % 3 == 0 { [Bot::Random; 5] } else { [Bot::Greedy(GREEDY), Bot::Eggs(EGGS)].repeat(3)[..5].try_into().unwrap() };
        let mut least = s.deck_len;
        let mut ran_out = false;
        while let Some(p) = s.to_act() {
            let a = crate::bots::act(bots[p as usize], &s, p, &mut rng).unwrap();
            s.apply_for(p, a).unwrap();
            ran_out |= s.deck_len > least;
            least = s.deck_len;
            longest = s.flow_len.into_iter().fold(longest, u8::max);
        }
        empty += u32::from(ran_out);
    }
    println!("longest hand history {longest} of {MAX_FLOW}; the deck ran out in {empty} of {n} games");
    assert!((longest as usize) < MAX_FLOW, "histories are being cut short");
}

/// First seat's share of wins (ties count half) over `n` deals, each played from both seats.
fn share(a: Bot, b: Bot, n: u64, from: u64) -> f64 {
    let mut won = 0.0;
    for seed in from..from + n {
        for seat in 0..2 {
            let mut s = State::deal(2, seed, seed % 2 == 0);
            let bots = if seat == 0 { [a, b] } else { [b, a] };
            play_bots(&mut s, &bots, &mut Rng::new(seed ^ 0x5eed));
            won += match (s.winners()[seat], s.winners()[1 - seat]) {
                (true, true) => 0.5,
                (w, _) => f64::from(w),
            };
        }
    }
    won / (2 * n) as f64
}

#[test]
fn greedy_beats_random_and_bots_answer_legally() {
    assert!(share(Bot::Greedy(GREEDY), Bot::Random, 100, 0) > 0.95);
    assert!(share(Bot::Eggs(EGGS), Bot::Random, 100, 0) > 0.95);
}

/// At bigger tables too: one good bot among random ones wins nearly always.
#[test]
fn scripted_bots_hold_up_at_bigger_tables() {
    for n in 3..=5u8 {
        for bot in [Bot::Greedy(GREEDY), Bot::Eggs(EGGS)] {
            let mut won = 0;
            for seed in 0..40 {
                let mut s = State::deal(n, seed, seed % 2 == 0);
                let mut bots = vec![Bot::Random; n as usize];
                bots[seed as usize % n as usize] = bot;
                play_bots(&mut s, &bots, &mut Rng::new(seed));
                won += u32::from(s.winners()[seed as usize % n as usize]);
            }
            assert!(won >= 36, "{bot:?} won {won} of 40 at a table of {n}");
        }
    }
}

/// Not a test: mean points by category for a pair of bots, and the share of wins.
#[test]
#[ignore]
fn table() {
    let (g, e, r) = (Bot::Greedy(GREEDY), Bot::Eggs(EGGS), Bot::Random);
    for (name, bots) in [("greedy", [g, g]), ("eggs", [e, e]), ("random", [r, r]), ("greedy-random", [g, r]),
                         ("eggs-random", [e, r]), ("greedy-eggs", [g, e])] {
        let n = games(400);
        let (mut sum, mut asked) = ([[0f64; 7]; 2], 0);
        for seed in 0..n {
            let mut s = State::deal(2, seed, seed % 2 == 0);
            asked += play_bots(&mut s, &bots, &mut Rng::new(seed));
            for p in 0..2u8 {
                for (i, x) in s.score(p).into_iter().chain([s.total(p)]).enumerate() {
                    sum[p as usize][i] += x as f64 / n as f64;
                }
            }
        }
        println!("{name}: {:.1?} questions {} share {:.3}", sum, asked as u64 / n, share(bots[0], bots[1], n / 2, 0));
    }
}

/// Not a test: looks for better weights. `cargo test --release --no-default-features tune -- --ignored --nocapture`
#[test]
#[ignore]
fn tune() {
    use crate::bots::{Weights, N_WEIGHTS};
    let mut rng = Rng::new(std::env::var("TUNE_SEED").ok().map_or(1, |s| s.parse().unwrap()));
    let rounds: u32 = std::env::var("TUNE_ROUNDS").ok().map_or(60, |s| s.parse().unwrap());
    let mut top = GREEDY;
    let mut seed = 1_000_000;
    for r in 0..rounds {
        let mut x = top.to_array();
        for _ in 0..3 {
            let i = rng.below(N_WEIGHTS);
            x[i] *= [0.7, 0.85, 1.2, 1.4][rng.below(4)];
        }
        let new = Weights::from_array(x);
        // a short match first, then a longer one on other deals for those that look good
        let first = share(Bot::Greedy(new), Bot::Greedy(top), 60, seed);
        seed += 60;
        if first < 0.53 {
            continue;
        }
        let second = share(Bot::Greedy(new), Bot::Greedy(top), 300, seed);
        seed += 300;
        if second > 0.525 {
            top = new;
            println!("{r}: {first:.3} {second:.3} {top:?}");
        }
    }
    println!("against the start: {:.3}", share(Bot::Greedy(top), Bot::Greedy(GREEDY), 1000, 1));
    println!("{top:?}");
}
