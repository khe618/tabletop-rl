use crate::board::*;
use crate::bots;
use crate::obs::{observe, OBS_DIM};
use crate::rng::Rng;
use crate::state::*;

fn go(s: &mut State, acts: &[usize]) {
    acts.iter().for_each(|&a| s.step(a).unwrap());
}

/// A game after the setup, at the first player's trades and building; nobody has any cards.
fn table() -> State {
    let mut s = State::deal(3, 4);
    while s.turns == 0 {
        let a = bots::act(1, &s, &mut Rng(1));
        go(&mut s, &[a]);
    }
    for q in 0..4 {
        s.hand[q] = [0; RES];
    }
    s.sure = Default::default();
    s.bank = [EACH; RES];
    s.phase = Phase::Main;
    s.rolled = true;
    s
}

/// Cards from the bank that everybody has seen.
fn give(s: &mut State, p: usize, cards: Cards) {
    for r in 0..RES {
        s.bank[r] -= cards[r];
        s.hand[p][r] += cards[r];
        (0..4).for_each(|v| s.sure[v][p][r] += cards[r]);
    }
}

fn clear(s: &mut State) {
    s.house = [NONE; NODES];
    s.city = [false; NODES];
    s.road = [NONE; EDGES];
    s.road_len = [0; N];
}

fn edge(a: usize, b: usize) -> usize {
    geo().node_edges[a].iter().find(|x| x.1 == b).unwrap().0
}

/// The corners around the coast's top left hex and on: a path of `n` corners along a hex and its neighbors.
fn path(n: usize) -> Vec<usize> {
    fn walk(at: &mut Vec<usize>, n: usize) -> bool {
        if at.len() == n {
            return true;
        }
        for &(_, j) in &geo().node_edges[*at.last().unwrap()] {
            if !at.contains(&j) {
                at.push(j);
                if walk(at, n) {
                    return true;
                }
                at.pop();
            }
        }
        false
    }
    let mut at = vec![0];
    assert!(walk(&mut at, n));
    at
}

#[test]
fn the_island() {
    let g = geo();
    let three = g.node_hexes.iter().filter(|h| h.len() == 3).count();
    assert_eq!((three, g.node_edges.iter().map(Vec::len).sum::<usize>()), (24, 2 * EDGES));
    // harbors: 18 different corners, all on the coast
    assert_eq!(g.node_harbor.iter().filter(|&&h| h != NONE).count(), 2 * HARBORS);
    let coast = |e: usize| (0..HEXES).filter(|&h| g.hex_nodes[h].contains(&g.edge[e].0) && g.hex_nodes[h].contains(&g.edge[e].1)).count() == 1;
    assert!(g.harbor.iter().all(|&e| coast(e)));
    assert!((0..PAIRS).all(|k| pair_index(pair(k).0, pair(k).1) == k && pair(k).0 != pair(k).1));
}

#[test]
fn the_deal() {
    for seed in 0..50 {
        let b = Board::deal(&mut Rng(seed));
        let of = |t: u8| b.terrain.iter().filter(|&&x| x == t).count();
        assert_eq!((0..6).map(of).collect::<Vec<_>>(), [3, 4, 4, 4, 3, 1]);
        let mut tokens = b.token;
        tokens.sort();
        assert_eq!(tokens, [0, 2, 3, 3, 4, 4, 5, 5, 6, 6, 8, 8, 9, 9, 10, 10, 11, 11, 12]);
        assert!((0..HEXES).all(|h| (b.token[h] == 0) == (b.terrain[h] == DESERT)));
        assert_eq!(b.harbor.iter().filter(|&&h| h == ANY).count(), 4);
    }
    assert_eq!([2, 3, 6, 8, 12].map(pips), [1, 2, 5, 5, 1]);
}

#[test]
fn the_setup() {
    let mut s = State::deal(5, 4);
    let mut order = Vec::new();
    while s.turns == 0 {
        order.push(s.actor);
        let i = s.legal()[7 % s.legal().len()];
        go(&mut s, &[i]);
        assert!(geo().node_edges[i].iter().all(|&(_, j)| !s.is_open(j)));
        assert!(s.legal().iter().all(|&a| [geo().edge[a - A_ROAD].0, geo().edge[a - A_ROAD].1].contains(&i)));
        if order.len() > 4 {
            let land = geo().node_hexes[i].iter().filter(|&&h| s.board.terrain[h] != DESERT).count() as u8;
            assert_eq!(count(&s.hand[order[order.len() - 1]]), land);
        }
        let e = s.legal()[0];
        go(&mut s, &[e]);
    }
    assert_eq!(order, [0, 1, 2, 3, 3, 2, 1, 0]);
    assert_eq!((s.actor, s.phase, s.legal()), (0, Phase::Roll, vec![A_ROLL]));
}

/// Rolls until the dice show `sum`, by trying seeds.
fn roll(s: &State, sum: u8) -> State {
    (0..).map(|k| {
        let mut t = s.clone();
        t.phase = Phase::Roll;
        t.rolled = false;
        t.redeal(t.turn, Rng(k));
        t.step(A_ROLL).unwrap();
        t
    }).find(|t| t.dice[0] + t.dice[1] == sum).unwrap()
}

#[test]
fn harvest_and_a_short_bank() {
    let mut s = table();
    clear(&mut s);
    let h = (0..HEXES).find(|&h| s.board.token[h] == 8).unwrap();
    let r = s.board.terrain[h] as usize;
    let at = geo().hex_nodes[h];
    let twin = (0..HEXES).find(|&x| x != h && s.board.token[x] == 8).unwrap();
    // nothing else on the other 8
    let free: Vec<usize> = at.iter().copied().filter(|i| !geo().hex_nodes[twin].contains(i)).collect();
    s.house[free[0]] = 0;
    s.city[free[0]] = true;
    s.house[free[2]] = 1;
    let t = roll(&s, 8);
    assert_eq!((t.hand[0][r], t.hand[1][r], t.bank[r]), (2, 1, 16));
    // too few for both: nobody gets any
    give(&mut s, 2, std::array::from_fn(|x| if x == r { 17 } else { 0 }));
    let t = roll(&s, 8);
    assert_eq!((t.hand[0][r], t.hand[1][r], t.bank[r]), (0, 0, 2));
    // only one player: the rest
    give(&mut s, 2, std::array::from_fn(|x| u8::from(x == r)));
    s.house[free[2]] = NONE;
    assert_eq!(roll(&s, 8).hand[0][r], 1);
    // the robber stops it
    s.robber = h;
    assert_eq!(roll(&s, 8).hand[0][r], 0);
}

#[test]
fn a_seven() {
    let mut s = table();
    give(&mut s, 0, [7, 0, 0, 0, 0]);
    give(&mut s, 2, [5, 4, 0, 0, 0]);
    let mut t = roll(&s, 7);
    assert_eq!((t.phase, t.actor, t.legal()), (Phase::Discard, 2, vec![A_RES, A_RES + 1])); // seven are fine
    go(&mut t, &[A_RES, A_RES, A_RES, A_RES + 1]);
    assert_eq!((t.phase, t.actor, t.hand[2]), (Phase::Robber, 0, [2, 3, 0, 0, 0]));
    assert!(!t.is_legal(A_ROBBER + t.robber));
    // next to seat 2 alone: a card of theirs
    let h = (0..HEXES).find(|&h| h != t.robber && {
        let who: Vec<u8> = geo().hex_nodes[h].iter().map(|&i| t.house[i]).filter(|&q| q != NONE && q != 0).collect();
        who == [2]
    });
    let h = h.unwrap();
    go(&mut t, &[A_ROBBER + h]);
    assert_eq!((t.phase, count(&t.hand[0]), count(&t.hand[2])), (Phase::Main, 8, 4));
    // those two know the card, the others only what is left for certain
    let r = (0..2).find(|&r| t.sure[2][0][r] > s.hand[0][r]).unwrap();
    assert_eq!(t.sure[0][2], t.hand[2]);
    assert_eq!((t.sure[1][2], t.sure[1][0], r < 2), ([1, 2, 0, 0, 0], [7, 0, 0, 0, 0], true));
}

#[test]
fn building() {
    let mut s = table();
    assert_eq!(s.legal(), [A_END]);
    give(&mut s, 0, [4, 4, 4, 4, 4]);
    let before = s.clone();
    let e = (A_ROAD..A_ROBBER).find(|&a| s.is_legal(a)).unwrap();
    go(&mut s, &[e]);
    assert_eq!((s.hand[0], s.bank[0]), ([3, 3, 4, 4, 4], 16));
    assert!((A_HOUSE..A_CITY).filter(|&a| s.is_legal(a)).all(|i| s.has_road_at(0, i) && s.is_open(i)));
    let c = (0..NODES).find(|&i| s.house[i] == 0).unwrap();
    assert!(!s.is_legal(A_CITY + (0..NODES).find(|&i| s.house[i] == 1).unwrap()));
    go(&mut s, &[A_CITY + c]);
    assert_eq!((s.points(0), s.built(0), s.hand[0]), (3, (1, 1, 3), [3, 3, 4, 2, 1]));
    // no pieces left
    let mut s = before;
    s.road.iter_mut().filter(|q| **q == NONE).take(13).for_each(|q| *q = 0);
    assert_eq!(s.built(0).2, ROADS);
    assert!((A_ROAD..A_ROBBER).all(|a| !s.is_legal(a)));
}

#[test]
fn roads_and_buildings_in_the_way() {
    let mut s = table();
    clear(&mut s);
    let at = path(8);
    s.house[at[0]] = 0;
    for w in at.windows(2).take(5) {
        s.lay_for_test(0, edge(w[0], w[1]));
    }
    assert_eq!((s.road_len[0], s.longest, s.open_points(0)), (5, 0, 3));
    // someone's settlement in the middle: 3 and 2, and no way past it
    s.phase = Phase::Main;
    s.hand[1] = SETTLEMENT_COST;
    (s.turn, s.actor) = (1, 1);
    let side = geo().node_edges[at[3]].iter().find(|x| x.1 != at[2] && x.1 != at[4]).map(|x| x.0);
    if let Some(e) = side {
        s.road[e] = 1;
        go(&mut s, &[A_HOUSE + at[3]]);
        assert_eq!((s.road_len[0], s.longest), (3, NONE));
        assert!(!s.road_fits(0, edge(at[3], at[4])));
    } else {
        s.house[at[3]] = 1;
        assert_eq!(s.longest_of(0), 3);
    }
}

#[test]
fn the_longest_road_changes_hands() {
    let mut s = table();
    clear(&mut s);
    // two paths apart from each other: round the first hex, and round the last
    let (a, b) = (geo().hex_nodes[0], geo().hex_nodes[HEXES - 1]);
    (0..5).for_each(|k| s.lay_for_test(0, edge(a[k], a[k + 1])));
    (0..5).for_each(|k| s.lay_for_test(1, edge(b[k], b[k + 1])));
    assert_eq!((s.longest, s.road_len[1]), (0, 5)); // the first to have it keeps it on a tie
    s.lay_for_test(1, edge(b[5], b[0]));
    assert_eq!((s.longest, s.road_len[1]), (1, 6)); // all the way round
    // the longer one is cut, and two are tied: nobody has it
    s.longest = 2;
    s.road_len = [5, 5, 4, 0];
    s.award_for_test();
    assert_eq!(s.longest, NONE);
}

#[test]
fn development_cards() {
    let mut s = table();
    give(&mut s, 0, [0, 0, 2, 2, 2]);
    s.deck = [1, 0, 0, 0, 0];
    go(&mut s, &[A_BUY]);
    assert!(!s.is_legal(A_PLAY + KNIGHT) && !s.is_legal(A_BUY)); // not this turn, and none left
    go(&mut s, &[A_END]);
    s.dev[1] = [1, 1, 1, 1, 0];
    let mut t = s.clone();
    assert_eq!(s.legal(), [A_ROLL, A_PLAY, A_PLAY + 1, A_PLAY + 2, A_PLAY + 3]); // before the roll too
    go(&mut s, &[A_PLAY + PLENTY, A_RES + 4, A_RES + 4]);
    assert_eq!((s.hand[1], s.phase, s.legal()), ([0, 0, 0, 0, 2], Phase::Roll, vec![A_ROLL])); // one a turn
    let had = t.hand[0];
    go(&mut t, &[A_PLAY + MONOPOLY, A_RES + 2]);
    assert_eq!((t.hand[1][2], t.hand[0]), (had[2], [0, 0, 0, had[3], had[4]]));
    let mut u = s.clone();
    u.dev_played = false;
    go(&mut u, &[A_PLAY + ROAD_BUILDING]);
    for _ in 0..2 {
        let a = u.legal()[0];
        go(&mut u, &[a]);
    }
    assert_eq!((u.built(1).2, u.phase), (4, Phase::Roll));
    // the army
    s.dev_played = false;
    s.played[1][KNIGHT] = 2;
    s.played[0][KNIGHT] = 3;
    s.army = 0;
    go(&mut s, &[A_PLAY + KNIGHT]);
    assert_eq!((s.army, s.phase), (0, Phase::Robber));
    s.phase = Phase::Roll;
    s.dev_played = false;
    s.dev[1][KNIGHT] = 1;
    go(&mut s, &[A_PLAY + KNIGHT]);
    assert_eq!((s.army, s.open_points(1), s.open_points(0)), (1, 4, 2));
}

#[test]
fn the_bank_and_harbors() {
    let mut s = table();
    clear(&mut s);
    give(&mut s, 0, [4, 0, 0, 0, 0]);
    let k = A_BANK + pair_index(0, 4);
    let mut t = s.clone();
    go(&mut t, &[k]);
    assert_eq!(t.hand[0], [0, 0, 0, 0, 1]);
    let own = s.board.harbor.iter().position(|&h| h == 0).unwrap();
    s.house[geo().edge[geo().harbor[own]].1] = 0;
    assert_eq!((s.rate(0, 0), s.rate(0, 1)), (2, 4));
    let any = s.board.harbor.iter().position(|&h| h == ANY).unwrap();
    s.house[geo().edge[geo().harbor[any]].0] = 0;
    assert_eq!((s.rate(0, 0), s.rate(0, 1)), (2, 3));
    go(&mut s, &[k]);
    assert_eq!(s.hand[0], [2, 0, 0, 0, 1]);
}

#[test]
fn offers() {
    let mut s = table();
    give(&mut s, 0, [2, 1, 0, 0, 0]);
    give(&mut s, 1, [0, 0, 1, 0, 0]);
    give(&mut s, 2, [0, 0, 2, 0, 0]);
    // two brick and a lumber for one wool; no resource on both sides, nothing that nobody has
    go(&mut s, &[A_GIVE, A_GIVE, A_GIVE + 1]);
    assert_eq!(s.legal(), [A_GET + 2, A_CANCEL]);
    go(&mut s, &[A_GET + 2, A_PROPOSE]);
    assert_eq!((s.phase, s.actor), (Phase::Answer, 1));
    let mut t = s.clone();
    go(&mut s, &[A_YES, A_YES]); // seat 3 has none and isn't asked
    assert_eq!((s.phase, s.actor, s.legal()), (Phase::Pick, 0, vec![A_PICK, A_PICK + 1]));
    go(&mut s, &[A_PICK + 1]);
    assert_eq!((s.hand[0], s.hand[2], s.phase), ([0, 0, 1, 0, 0], [2, 1, 1, 0, 0], Phase::Main));
    go(&mut t, &[A_NO, A_NO]);
    assert_eq!((t.phase, t.actor, t.offers()), (Phase::Main, 0, OFFERS - 1));
    go(&mut t, &[A_GIVE, A_GIVE, A_GIVE + 1, A_GET + 2]);
    let mut again = t.clone();
    go(&mut again, &[A_PROPOSE, A_YES, A_NO]); // people may ask the same again
    assert_eq!((again.hand[1], again.phase), ([2, 1, 0, 0, 0], Phase::Main));
    go(&mut t, &[A_GET + 2, A_PROPOSE, A_YES]); // two wool: only seat 2, and with one yes it's done
    assert_eq!((t.hand[2], t.phase, t.turn), ([2, 1, 0, 0, 0], Phase::Main, 0));
}

#[test]
fn offers_of_any_size() {
    let mut s = table();
    give(&mut s, 0, [8, 0, 0, 0, 0]);
    give(&mut s, 1, [0, 0, 7, 0, 0]);
    go(&mut s, &[A_GIVE; 8]);
    go(&mut s, &[A_GET + 2; 7]);
    assert_eq!(s.legal(), [A_PROPOSE, A_CANCEL]);
    go(&mut s, &[A_PROPOSE, A_YES]);
    assert_eq!((s.hand[0], s.hand[1]), ([0, 0, 7, 0, 0], [8, 0, 0, 0, 0]));
}

#[test]
fn bots_never_repeat_an_offer() {
    let mut s = table();
    give(&mut s, 0, [2, 0, 0, 0, 0]);
    give(&mut s, 1, [0, 0, 2, 0, 0]);
    let a = A_QUICK + pair_index(0, 2);
    go(&mut s, &[a, A_YES]);
    assert!(!s.refused && s.offers() > 0 && !s.for_bots(a));
    go(&mut s, &[a, A_YES]); // a person swaps the same again
    assert_eq!((s.hand[0], s.hand[1]), ([0, 0, 2, 0, 0], [2, 0, 0, 0, 0]));
}

#[test]
fn quick_offers() {
    let mut s = table();
    give(&mut s, 0, [2, 0, 0, 0, 0]);
    give(&mut s, 1, [0, 0, 1, 0, 0]);
    let k = pair_index(0, 2);
    assert!(s.is_legal(A_GIVE) && !s.for_bots(A_GIVE));
    assert!(!s.is_legal(A_QUICK + 2 * PAIRS + k)); // nobody has two
    let mut long = s.clone();
    go(&mut long, &[A_GIVE, A_GIVE, A_GET + 2, A_PROPOSE, A_NO]);
    go(&mut s, &[A_QUICK + PAIRS + k, A_NO]); // the same offer
    assert_eq!((s.made.clone(), s.vain), (long.made, long.vain));
    assert!(s.is_legal(A_QUICK + k) && !s.for_bots(A_QUICK + k)); // a bot asks no more this turn
    go(&mut s, &[A_QUICK + k, A_YES]);
    assert_eq!((s.hand[0], s.hand[1], s.phase), ([1, 0, 1, 0, 0], [1, 0, 0, 0, 0], Phase::Main));
}

#[test]
fn winning() {
    let mut s = table();
    give(&mut s, 0, [0, 0, 1, 1, 1]);
    s.dev[0][POINT] = 4;
    s.longest = 0;
    assert_eq!((s.points(0), s.open_points(0)), (8, 4));
    s.army = 0;
    s.longest = 0;
    s.dev[0][POINT] = 3; // nine
    s.deck = [0, 0, 0, 0, 1];
    s.dev[1] = [0, 0, 0, 0, 8]; // ten, but it's not their turn
    let mut t = s.clone();
    go(&mut s, &[A_BUY]); // a point counts at once
    assert!(s.over && s.legal().is_empty());
    let r = s.rewards(0.0, 1.0);
    assert!(r[0] == 1.0 && r[1] < 0.0 && (r.iter().sum::<f32>()).abs() < 1e-6);
    go(&mut t, &[A_END]);
    assert!(t.over && t.turn == 1 && t.ranks()[1] == 0.0);
}

#[test]
fn leaders_share_the_win_at_the_turn_limit() {
    let mut s = table();
    s.over = true;
    s.dev = [[0; DEVS]; N];
    s.dev[1][POINT] = 3;
    s.dev[2][POINT] = 3;
    let base: Vec<u8> = (0..4).map(|p| s.points(p)).collect();
    assert!(base[1] == base[2] && base[1] > base[0] && base[1] > base[3], "{base:?}");
    assert_eq!(s.wins(), [0.0, 0.5, 0.5, 0.0]);
    let r = s.rewards(0.0, 1.0);
    assert!(r[1] == r[2] && r[1] > 0.4 && r[1] < 0.5 && r[0] < 0.0 && r.iter().sum::<f32>().abs() < 1e-6, "{r:?}");
}

/// What a guess must keep: the seat's own cards, what it knows of the others, and every count.
fn check_redeal(s: &State, p: usize, rng: &mut Rng) {
    let mut t = s.clone();
    t.redeal(p, Rng(rng.next()));
    assert_eq!((t.hand[p], t.dev[p]), (s.hand[p], s.dev[p]));
    for q in 0..s.n {
        assert_eq!(count(&t.hand[q]), count(&s.hand[q]));
        assert_eq!(t.dev[q].iter().sum::<u8>(), s.dev[q].iter().sum::<u8>());
        assert!(q == p || (covers(&t.hand[q], &s.sure[p][q]) && covers(&s.hand[q], &s.sure[p][q])));
    }
    (0..RES).for_each(|r| assert_eq!(t.hand.iter().map(|h| h[r]).sum::<u8>() + t.bank[r], EACH));
    (0..DEVS).for_each(|k| {
        let all: u8 = t.dev.iter().zip(&t.played).map(|(d, u)| d[k] + u[k]).sum();
        assert_eq!(all + t.deck[k] + t.fresh[k], DEV_CARDS[k]);
    });
    // nobody is sure of a card that isn't there
    for (v, q) in (0..s.n).flat_map(|v| (0..s.n).map(move |q| (v, q))) {
        assert!(covers(&t.hand[q], &t.sure[v][q]), "seat {v} about seat {q}, dealt anew for {p}");
    }
    // and the seat can't tell the difference
    let (mut a, mut b) = (vec![0f32; OBS_DIM], vec![0f32; OBS_DIM]);
    observe(s, p, &mut a);
    observe(&t, p, &mut b);
    assert_eq!(a, b);
    if s.actor == p && !s.over {
        assert_eq!(s.legal(), t.legal());
    }
}

/// Bots of every kind, three or four at the table: legal moves, an end, and nothing hidden seen.
#[test]
fn whole_games() {
    let mut row = vec![0f32; OBS_DIM];
    for seed in 0..60 {
        let n = 3 + (seed % 2) as usize;
        let (mut s, mut rng, mut steps) = (State::deal(seed, n), Rng(seed ^ 99), 0);
        while !s.over {
            if steps % 7 == 0 {
                for p in 0..n {
                    observe(&s, p, &mut row);
                    assert!(row.iter().all(|x| x.is_finite() && x.abs() < 9.0));
                    check_redeal(&s, p, &mut rng);
                }
            }
            let bot = (seed as usize / 2 + s.actor) % 3;
            let a = bots::act(bot, &s, &mut rng);
            s.step(a).unwrap();
            steps += 1;
            assert!(steps < 20000);
        }
        assert!((0..n).all(|p| s.road_len[p] == s.longest_of(p) && s.built(p).0 + s.built(p).1 >= 2));
    }
}
