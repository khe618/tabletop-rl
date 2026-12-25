use crate::bots;
use crate::chart::*;
use crate::obs::{observe, OBS_DIM};
use crate::rng::Rng;
use crate::state::*;

/// A game after setting out: seat 0 on islands 0 and 4, seat 1 on 1 and 5, seat 2 on 9 and 13, nobody
/// has any goods.
fn table() -> State {
    let mut s = State::deal(3);
    go(&mut s, &[0, 1, 9, 13, 5, 4]);
    s.goods = Default::default();
    s
}

fn go(s: &mut State, acts: &[usize]) {
    acts.iter().for_each(|&a| s.step(a).unwrap());
}

/// What everybody could want of the building goods.
const PLENTY: Goods = [8, 8, 8, 8, 8];

#[test]
fn the_deal() {
    for seed in 0..50 {
        let s = State::deal(seed);
        assert!((0..GOODS).all(|g| s.good.iter().filter(|&&x| x as usize == g).count() == 3));
        assert!(LANE.iter().all(|&(a, b)| s.good[a] != s.good[b]));
        let mut signs = s.signs;
        signs.sort();
        assert!(signs.windows(2).all(|w| w[0] != w[1]) && signs.iter().all(|x| x[0] < x[1]));
        assert_eq!(s.unseen.iter().filter(|&&x| !x).count(), SHOWN);
    }
}

#[test]
fn the_chart_and_the_orders() {
    assert!((0..ISLES).all(|i| (3..=5).contains(&lanes_of(i).count())));
    assert!(ORDER.iter().all(|o| count(&o.needs) == o.worth + 2 && count(&o.needs) <= STORE));
    assert!((0..PAIRS).all(|k| pair_index(pair(k).0, pair(k).1) == k && pair(k).0 != pair(k).1));
}

#[test]
fn setting_out() {
    let mut s = State::deal(3);
    go(&mut s, &[0]);
    assert!(!s.is_legal(0) && s.actor == 1);
    go(&mut s, &[1, 9]);
    assert_eq!(s.actor, 2);
    go(&mut s, &[13, 5]);
    assert_eq!((s.actor, s.goods.iter().map(count).sum::<u8>(), s.score(1)), (0, 6, 4));
    go(&mut s, &[4]);
    assert_eq!((s.phase, s.day, s.actor), (Phase::Day, 1, 0));
}

#[test]
fn weather() {
    let mut s = table();
    s.light[0] = 0;
    s.houses[0][1] = 2;
    let [a, b] = s.signs[0];
    s.deck = [0; SIGNS];
    s.deck[a as usize] = 1;
    s.deck[b as usize] = 1;
    let (g, others) = (s.good[0] as usize, s.clone());
    go(&mut s, &[END]);
    // both cards suit island 0: two each time with the lighthouse, one without
    let rest = |p: usize| (1..ISLES).filter(|&i| s.good[i] as usize == g).map(|i| {
        others.harvest(p, i) * others.signs[i].iter().filter(|x| [a, b].contains(x)).count() as u8
    }).sum::<u8>();
    assert_eq!((s.goods[0][g] - rest(0), s.goods[2][g] - rest(2)), (4, 2));
    assert_eq!(s.deck, SIGN_CARDS); // shuffled anew
}

#[test]
fn ferries_and_houses() {
    let mut s = table();
    assert_eq!(s.legal(), [END]);
    s.goods[0] = PLENTY;
    let lane = LANE.iter().position(|&l| l == (0, 7)).unwrap();
    assert!(!s.is_legal(SETTLE + 7) && !s.is_legal(FERRY + LANE.iter().position(|&l| l == (3, 9)).unwrap()));
    go(&mut s, &[FERRY + lane, SETTLE + 7]);
    assert_eq!((s.score(0), s.goods[0], s.phase), (6, [6, 6, 7, 7, 8], Phase::Day)); // its own ferry
    // seat 1, on island 5, has no ferry there
    s.actor = 1;
    s.goods[1] = [2, 2, 1, 1, 0];
    assert!(!s.is_legal(SETTLE + 7));
}

#[test]
fn someone_elses_ferry() {
    let mut s = table();
    let lane = LANE.iter().position(|&l| l == (0, 7)).unwrap();
    s.ferry[lane] = 2;
    s.houses[7][0] = 1;
    s.goods[0] = [2, 0, 1, 1, 0];
    assert!(!s.is_legal(SETTLE + 7)); // nothing left for the owner
    s.goods[0][4] = 2;
    go(&mut s, &[SETTLE + 7]);
    assert_eq!((s.phase, s.toll, s.legal()), (Phase::Toll, 2, vec![GOOD + 4]));
    go(&mut s, &[GOOD + 4]);
    assert_eq!((s.goods[0][4], s.goods[2][4], s.score(0), s.phase), (1, 1, 5, Phase::Day)); // the second house: 1
    assert!(s.room(7) == 0 && !s.is_legal(SETTLE + 7));
}

#[test]
fn lighthouses_and_the_mainland() {
    let mut s = table();
    s.goods[0] = PLENTY;
    let g = s.good[0] as usize;
    let to = (g + 1) % GOODS;
    go(&mut s, &[BANK + pair_index(g, to)]);
    assert_eq!((s.goods[0][g], s.goods[0][to]), (5, 9));
    assert!(!s.is_legal(BANK + pair_index(g, to))); // once a day
    s.mailed = false;
    let was = s.goods[0][g];
    go(&mut s, &[LIGHT]);
    let paid = LIGHT_COST[g];
    assert!(!s.is_legal(LIGHT) && !s.is_legal(LIGHT + 1));
    go(&mut s, &[BANK + pair_index(g, to)]);
    assert_eq!((s.goods[0][g], s.score(0)), (was - paid - 2, 6));
}

#[test]
fn orders() {
    let mut s = table();
    s.goods[0] = PLENTY;
    let o = &ORDER[s.orders[2] as usize];
    go(&mut s, &[FILL + 2]);
    assert_eq!(s.score(0), 4 + u32::from(o.worth));
    assert_eq!(count(&s.goods[0]), 40 - count(&o.needs));
    assert_ne!(s.orders[2], s.filled[0][0]);
}

#[test]
fn offers() {
    let mut s = table();
    s.goods = [[3, 0, 0, 0, 0], [0, 0, 0, 1, 0], [0, 0, 0, 2, 0]];
    let k = pair_index(0, 3);
    go(&mut s, &[OFFER + 2 * PAIRS + k]); // one for two: only seat 2 can pay
    assert_eq!((s.phase, s.actor), (Phase::Answer, 2));
    go(&mut s, &[NO]);
    assert!(s.actor == 0 && s.phase == Phase::Day && !s.is_legal(OFFER + 2 * PAIRS + k));
    let mut t = s.clone();
    assert!(t.is_legal(OFFER + k));
    go(&mut s, &[OFFER + k, YES, YES]);
    assert!(s.offers == 0 && (OFFER..GOOD).all(|a| !s.is_legal(a)));
    assert_eq!((s.phase, s.actor), (Phase::Pick, 0));
    go(&mut s, &[PICK + 1]);
    assert_eq!(s.goods, [[2, 0, 0, 1, 0], [0, 0, 0, 1, 0], [1, 0, 0, 1, 0]]);
    go(&mut t, &[OFFER + PAIRS + k, YES, NO]); // two for one, with seat 1
    assert_eq!(t.goods, [[1, 0, 0, 1, 0], [2, 0, 0, 0, 0], [0, 0, 0, 2, 0]]);
}

#[test]
fn at_most_ten_goods_keep() {
    let mut s = table();
    s.goods[0] = [6, 6, 0, 0, 0];
    go(&mut s, &[END]);
    assert_eq!((s.phase, s.legal()), (Phase::Store, vec![GOOD, GOOD + 1]));
    go(&mut s, &[GOOD]);
    assert_eq!(s.phase, Phase::Store);
    go(&mut s, &[GOOD + 1]);
    assert_eq!((s.turn, s.day), (1, 2));
}

#[test]
fn the_end_and_ties() {
    let mut s = table();
    s.filled[1] = vec![14, 15, 16, 17]; // 16 renown, and 4 for the houses
    go(&mut s, &[END]);
    while s.turn == 1 {
        let a = if s.is_legal(END) { END } else { s.legal()[0] };
        go(&mut s, &[a]);
    }
    assert!(!s.over);
    s.filled[2] = vec![18, 19, 0, 0, 1, 1, 2];
    s.goods = [[0; GOODS], [0; GOODS], [1, 0, 0, 0, 0]];
    go(&mut s, &[END]);
    assert!(s.over && s.legal().is_empty());
    assert_eq!(s.placing(), [2, 1, 0]);
    s.filled[1].push(3);
    s.goods[1] = [1, 0, 0, 0, 0];
    assert_eq!((s.score(1), s.score(2), s.placing()), (22, 22, [2, 1, 0])); // the later seat
    s.goods[1][1] = 1;
    assert_eq!(s.placing(), [1, 2, 0]); // more goods
    assert_eq!(s.rewards(0.0, 1.0), [-1.0, 1.0, 0.0]);
}

#[test]
fn houses_among_all_goods() {
    let mut s = table();
    s.houses = [[NONE; ROOM]; ISLES];
    s.range = [false; N];
    let of = |g: usize| s.good.iter().position(|&x| x as usize == g).unwrap();
    let at: Vec<usize> = (0..GOODS).map(of).collect();
    at[..4].iter().for_each(|&i| s.houses[i][0] = 0);
    let l = lanes_of(at[4]).next().unwrap();
    s.houses[l.1][0] = 0;
    s.ferry[l.0] = 0;
    s.goods[0] = PLENTY;
    let before = s.score(0);
    assert_eq!(s.renown(0)[3], 0);
    go(&mut s, &[SETTLE + at[4]]);
    assert_eq!((s.score(0), s.range[0]), (before + 4, true));
}

/// Every bot against every other: legal moves, an end, and a fair count of goods and houses.
#[test]
fn whole_games() {
    let mut row = vec![0f32; OBS_DIM];
    for seed in 0..300 {
        let (mut s, mut rng, mut steps) = (State::deal(seed), Rng(seed ^ 99), 0);
        while !s.over {
            for p in 0..N {
                observe(&s, p, &mut row);
                assert!(row.iter().all(|x| x.is_finite() && x.abs() < 9.0));
            }
            let bot = (seed as usize + s.actor) % 3;
            let a = bots::act(bot, &s, &mut rng);
            s.step(a).unwrap();
            steps += 1;
            assert!(steps < 5000);
        }
        for p in 0..N {
            let homes = s.houses.iter().filter(|h| h.contains(&(p as u8))).count();
            assert!(homes >= 2 && s.light.iter().enumerate().all(|(i, &q)| q != p as u8 || s.has_house(p, i)));
        }
        assert!(s.houses.iter().all(|h| h[0] == NONE || h[0] != h[1]));
    }
}
