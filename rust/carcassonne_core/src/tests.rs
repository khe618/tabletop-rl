//! The rules on hand-made positions, and random games against a slow second scorer.

use std::collections::{HashMap, HashSet};

use crate::obs::encode;
use crate::players::{bot_move, moves, play, Bot};
use crate::rng::Rng;
use crate::state::{Event, Phase, Place, State, MEEPLES};
use crate::tiles::{tables, COUNTS, ROAD, MAX_SEGS, FIELD, MONASTERY, NO_SEG, N_TILES, CITY};

// tile kinds by what is on them
const MONASTERY_ONLY: u8 = 1;
const CITY_CAP: u8 = 4;         // city on the north side
const STRAIGHT: u8 = 20;        // road north to south
const CURVE: u8 = 21;           // road south to west
const CROSSING: u8 = 23;
const FULL_CITY: u8 = 2;

fn put(s: &mut State, x: i32, y: i32, turn: u8, part: Option<usize>) {
    let want = Place { x: (73 + x) as u8, y: (73 + y) as u8, turn };
    let i = s.places().iter().position(|p| *p == want).expect("the tile doesn't fit there");
    s.step(i).unwrap();
    if s.phase == Phase::Settle {
        s.step(part.map_or(0, |g| g + 1)).unwrap();
    } else {
        assert!(part.is_none());
    }
}

#[test]
fn the_tiles_are_sound() {
    let t = tables();
    assert_eq!(COUNTS.iter().map(|&c| c as usize).sum::<usize>(), N_TILES);
    for v in t.tile.iter().flatten() {
        for s in 0..4 {
            assert_eq!(v.at_side[s] != NO_SEG, v.edge[s] != FIELD);
            for h in [2 * s, 2 * s + 1] {
                assert_eq!(v.at_half[h] == NO_SEG, v.edge[s] == CITY, "{v:?}");
            }
            if v.edge[s] == FIELD {
                assert_eq!(v.at_half[2 * s], v.at_half[2 * s + 1]);
            }
        }
        for g in v.parts() {
            assert!((0..8).all(|c| g.cities >> c & 1 == 0 || v.segs[c].kind == CITY));
        }
    }
    let ways: Vec<usize> = t.turns.iter().map(|r| r.len()).collect();
    assert_eq!((ways[1], ways[FULL_CITY as usize], ways[CROSSING as usize], ways[STRAIGHT as usize], ways[5], ways[7]),
               (1, 1, 1, 2, 2, 2));
    assert_eq!(ways[CURVE as usize], 4);
}

#[test]
fn a_city_of_two_tiles() {
    // the first tile has a city to the north: a cap turned round shuts it
    let mut s = State::with_bag(&[CITY_CAP, MONASTERY_ONLY], 3);
    put(&mut s, 0, -1, 2, Some(0));
    assert_eq!(s.score[0], 4);
    assert_eq!(s.supply[0], MEEPLES);          // and home again the same turn
    assert!(s.meeples.is_empty());
}

#[test]
fn an_unfinished_city_counts_half_at_the_end() {
    // a city through (kind 6) turned to run north from the first tile
    let mut s = State::with_bag(&[6], 2);
    put(&mut s, 0, -1, 1, Some(0));
    assert!(s.is_over());
    assert_eq!(s.score[..2], [2, 0]);
}

#[test]
fn a_field_scores_three_for_each_finished_city() {
    let mut s = State::with_bag(&[CITY_CAP, STRAIGHT], 2);
    put(&mut s, 0, -1, 2, None);
    // the road tile to the west: its northern field is the one that touches the city
    let north = tables().tile[STRAIGHT as usize][1].at_half[0] as usize;
    put(&mut s, -1, 0, 1, Some(north));
    assert_eq!(s.score[..2], [0, 3]);
    assert_eq!(s.by_kind[1], [3, 0, 0, 0]);
}

#[test]
fn roads_score_a_point_a_tile() {
    // the first tile's road runs west to east
    let mut s = State::with_bag(&[STRAIGHT, STRAIGHT], 2);
    put(&mut s, 1, 0, 1, Some(0));
    put(&mut s, 2, 0, 1, None);
    assert!(s.is_over());
    assert_eq!(s.score[..2], [3, 0]);       // the first tile and two more, unfinished
}

#[test]
fn nobody_joins_an_occupied_feature_directly() {
    let mut s = State::with_bag(&[STRAIGHT, STRAIGHT], 2);
    put(&mut s, 1, 0, 1, Some(0));
    let i = s.places().iter().position(|p| *p == Place { x: 75, y: 73, turn: 1 }).unwrap();
    s.step(i).unwrap();
    assert_eq!(s.phase, Phase::Settle);
    assert!(!s.can_settle(0) && s.can_settle(1) && s.can_settle(2));
    assert!(s.step(1).is_err());
}

#[test]
fn a_tile_that_fits_nowhere_is_set_aside() {
    // a tile that is all city needs a side where nothing or a city shows
    let mut s = State::with_bag(&[CITY_CAP, FULL_CITY, MONASTERY_ONLY], 2);
    put(&mut s, 0, -1, 2, None);            // the only open city side is gone
    assert_eq!(s.aside, vec![FULL_CITY]);
    assert_eq!(s.now, MONASTERY_ONLY);
    assert_eq!(s.turn, 1);
}

#[test]
fn a_monastery_scores_when_surrounded() {
    let mut s = State::with_bag(&[MONASTERY_ONLY; 9], 2);
    put(&mut s, 0, 1, 0, Some(0));
    for (x, y) in [(1, 1), (-1, 1), (0, 2), (1, 2), (-1, 2)] {
        put(&mut s, x, y, 0, None);
    }
    assert_eq!(s.score[0], 0);
    assert_eq!(s.around(73, 74), 6);
    assert_eq!(s.supply[0], MEEPLES - 1);
    let worth = s.worth(s.meeples[0].node as usize);
    assert_eq!(worth, 7);
}

/// A slow, separate count: features found by walking from tile to tile.
fn walk(s: &State) -> Vec<(u8, HashSet<(usize, usize)>, usize)> {
    let mut seen = HashSet::new();
    let mut out = Vec::new();
    for i in 0..s.n_tiles {
        for g in 0..s.shape(i).n {
            if !seen.insert((i, g)) {
                continue;
            }
            let kind = s.shape(i).segs[g].kind;
            let (mut all, mut todo, mut open) = (HashSet::from([(i, g)]), vec![(i, g)], 0);
            while let Some((i, g)) = todo.pop() {
                let (t, l) = (s.shape(i), s.tiles[i]);
                for h in 0..8usize {
                    let side = h / 2;
                    let on = if kind == FIELD { t.at_half[h] == g as u8 } else { h % 2 == 0 && t.at_side[side] == g as u8 };
                    if !on {
                        continue;
                    }
                    let (a, b) = State::beside(l.x, l.y, side);
                    let Some(j) = s.tile_at(a, b) else {
                        open += 1;
                        continue;
                    };
                    let (u, o) = (s.shape(j), (side + 2) % 4);
                    let k = if kind == FIELD { u.at_half[2 * o + 1 - h % 2] } else { u.at_side[o] } as usize;
                    assert_eq!(u.segs[k].kind, kind);
                    if all.insert((j, k)) {
                        todo.push((j, k));
                    }
                }
            }
            seen.extend(all.iter().copied());
            out.push((kind, all, open));
        }
    }
    out
}

fn check(s: &State) {
    let features = walk(s);
    let whole: HashMap<(usize, usize), usize> =
        features.iter().enumerate().flat_map(|(k, f)| f.1.iter().map(move |&n| (n, k))).collect();
    let mut hands = [0u8; 5];
    s.meeples.iter().for_each(|m| hands[m.seat as usize] += 1);
    (0..s.n).for_each(|p| assert_eq!(hands[p] + s.supply[p], MEEPLES));
    for (kind, nodes, open) in &features {
        let &(i, g) = nodes.iter().next().unwrap();
        let r = s.root(i, g);
        let f = s.feat(r);
        assert!(nodes.iter().all(|&(i, g)| s.root(i, g) == r));
        let tiles: HashSet<usize> = nodes.iter().map(|n| n.0).collect();
        assert_eq!(f.size() as usize, tiles.len());
        for p in 0..s.n {
            let c = s.meeples.iter().filter(|m| m.seat as usize == p
                && nodes.contains(&(m.node as usize / MAX_SEGS, m.node as usize % MAX_SEGS))).count();
            assert_eq!(f.meeples[p] as usize, c);
        }
        if *kind == CITY || *kind == ROAD {
            assert_eq!(f.open as usize, *open);
            assert!(*open > 0 || f.empty(), "a finished feature still has meeples on it");
        }
        let pennants = nodes.iter().filter(|&&(i, g)| s.shape(i).segs[g].pennant).count() as i32;
        let worth = match *kind {
            CITY => tiles.len() as i32 + pennants,
            ROAD => tiles.len() as i32,
            MONASTERY => 1 + s.around(s.tiles[i].x, s.tiles[i].y),
            _ => {
                let near: HashSet<usize> = nodes.iter()
                    .flat_map(|&(i, g)| (0..8).filter(move |c| s.shape(i).segs[g].cities >> c & 1 == 1).map(move |c| (i, c)))
                    .map(|n| whole[&n]).filter(|&k| features[k].2 == 0).collect();
                3 * near.len() as i32
            }
        };
        assert_eq!(s.worth(r), worth);
    }
}

#[test]
fn random_games_hold_together() {
    let mut rng = Rng(5);
    for seed in 0..150u64 {
        let mut s = State::deal(seed, 2 + seed as usize % 4);
        s.record = true;
        let mut paid = [0; 5];
        while !s.is_over() {
            let a = s.legal();
            assert!(!a.is_empty() && (s.phase == Phase::Lay || a.len() > 1));
            s.step(a[rng.below(a.len())]).unwrap();
            for e in &s.events {
                if let Event::Scored { seat, points, .. } = e {
                    paid[*seat as usize] += points;
                }
            }
            if s.phase != Phase::Settle && (s.n_tiles % 6 == 0 || s.tiles_left() < 2) {
                check(&s);
            }
        }
        assert_eq!(paid, s.score);
        assert!(s.meeples.is_empty());
        assert_eq!(s.n_tiles + s.aside.len(), N_TILES);
        for p in 0..s.n {
            assert_eq!(s.by_kind[p].iter().sum::<i32>(), s.score[p]);
        }
        assert!(s.placing()[..s.n].iter().sum::<f32>().abs() < 1e-5);
    }
}

#[test]
fn moves_end_where_steps_do() {
    let mut rng = Rng(3);
    for seed in 0..10 {
        let mut s = State::deal(seed, 2 + seed as usize % 4);
        while !s.is_over() {
            let ms = moves(&s);
            let m = &ms[rng.below(ms.len())];
            let mut t = s.clone();
            t.step(m.lay).unwrap();
            if t.phase == Phase::Settle && t.turn == s.turn && t.n_tiles == s.n_tiles + 1 {
                t.step(m.settle).unwrap();
            }
            play(&mut s, m);
            assert_eq!((s.score, s.turn, s.now, s.n_tiles), (t.score, t.turn, t.now, t.n_tiles));
            if !m.after.is_over() {
                let e = encode(&m.after, m.after.turn);
                assert_eq!(e.places.len(), m.after.edge.len());
                assert!(e.tokens.iter().flatten().chain(e.places.iter().flatten()).chain(&e.global).all(|v| v.is_finite() && v.abs() < 20.0));
            }
        }
    }
}

#[test]
fn what_a_seat_sees_says_nothing_of_the_draw_order() {
    let mut s = State::deal(1, 3);
    (0..20).for_each(|_| { let a = s.legal(); s.step(a[0]).unwrap(); });
    let mut t = s.clone();
    t.reshuffle(&mut Rng(9));
    let (a, b) = (encode(&s, 1), encode(&t, 1));
    assert!(a.global == b.global && a.tokens == b.tokens && a.places == b.places);
    assert_eq!(crate::view::view(&s, true), crate::view::view(&t, true));
}

#[test]
fn the_planner_beats_the_greedy_bot() {
    let mut first = 0;
    for seed in 0..24u64 {
        let (mut s, mut rng) = (State::deal(seed, 3), Rng(seed));
        while !s.is_over() {
            let ms = moves(&s);
            let b = if s.turn == seed as usize % 3 { Bot::Planner } else { Bot::Greedy };
            let k = bot_move(b, &s, &ms, &mut rng);
            play(&mut s, &ms[k]);
        }
        first += (s.margin(seed as usize % 3) > 0) as usize;
    }
    assert!(first >= 14, "{first} of 24");
}
