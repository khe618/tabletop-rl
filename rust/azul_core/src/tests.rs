use crate::bots::{act, Bot};
use crate::net::{Between, Layer, Net, Scratch};
use crate::obs::{obs_dim, observe};
use crate::rng::Rng;
use crate::search::{n_values, Search, Settings};
use crate::state::*;

fn wall(rows: [&str; 5]) -> Wall {
    rows.map(|r| r.bytes().enumerate().filter(|x| x.1 == b'#').fold(0, |m, (c, _)| m | 1 << c))
}

/// Tiles of each color anywhere, by color.
fn tiles(s: &State) -> [usize; COLORS] {
    let mut out = [0; COLORS];
    for c in 0..COLORS {
        out[c] = s.bag[c] as usize + s.lid[c] as usize + s.sources.iter().map(|x| x[c] as usize).sum::<usize>();
        for q in &s.seats[..s.n] {
            out[c] += q.floor[..q.n_floor as usize].iter().filter(|&&t| t as usize == c).count();
            out[c] += q.lines.iter().filter(|l| l.color as usize == c).map(|l| l.n as usize).sum::<usize>();
            out[c] += (0..ROWS).filter(|&r| has(&q.wall, r, column(r, c))).count();
        }
    }
    out
}

fn empty(players: usize) -> State {
    let mut s = State::new(players, 1);
    for f in &mut s.sources {
        for c in 0..COLORS {
            s.bag[c] += f[c];
        }
        *f = [0; COLORS];
    }
    s
}

#[test]
fn random_games_keep_all_tiles_and_end_by_the_rules() {
    for (players, bot) in [(2, Bot::Random), (3, Bot::Random), (4, Bot::Random), (2, Bot::Simple), (4, Bot::Planner)] {
        for seed in 0..60 {
            let (mut s, mut rng) = (State::new(players, seed), Rng(seed));
            assert_eq!(s.sources[1..].iter().flatten().map(|&x| x as usize).sum::<usize>(), 4 * factories(players));
            while !s.is_over() {
                assert_eq!(tiles(&s), [PER_COLOR as usize; COLORS]);
                assert!(s.seats.iter().all(|q| q.wall.iter().all(|&r| r != 31)), "the game should be over");
                assert!((0..n_actions(players)).filter(|&a| s.is_legal(a)).eq(s.legal()));
                let a = act(bot, &s, &mut rng);
                s.step(a, |_| ());
            }
            assert_eq!(tiles(&s), [PER_COLOR as usize; COLORS]);
            assert!(s.round == MAX_ROUNDS || s.seats.iter().any(|q| q.wall.contains(&31)));
            for q in &s.seats[..players] {
                assert_eq!(q.score, q.placed - q.lost + q.bonus());
                assert!(q.score >= 0);
            }
        }
    }
}

#[test]
fn every_color_is_once_in_each_row_and_column() {
    for r in 0..ROWS {
        for c in 0..COLORS {
            assert_eq!(color_at(r, column(r, c)), c);
        }
    }
    // the top row reads color 0 to 4, and each row is the one above moved right by one
    assert_eq!((0..5).map(|c| color_at(1, c)).collect::<Vec<_>>(), [4, 0, 1, 2, 3]);
}

#[test]
fn a_tile_scores_its_row_and_its_column() {
    let w = wall([".....", "##...", "..#..", ".##..", "....."]);
    assert_eq!(points_at(&w, 4, 4), 1);
    assert_eq!(lines_of(&w, 1, 2), (3, 3)); // two on its left; two below
    assert_eq!(lines_of(&w, 2, 1), (2, 3));
    assert_eq!(lines_of(&w, 0, 0), (0, 2)); // alone in its row: only the column counts
    assert_eq!(lines_of(&w, 3, 4), (0, 0));
}

#[test]
fn taking_moves_the_rest_to_the_center_and_the_marker_to_the_floor() {
    let mut s = empty(2);
    s.sources[1] = [2, 1, 1, 0, 0];
    s.sources[2] = [0, 0, 3, 1, 0];
    s.step(action(1, 0, 0), |_| ()); // two into a line for one
    assert_eq!(s.sources[CENTER], [0, 1, 1, 0, 0]);
    assert_eq!((s.seats[0].lines[0].n, s.seats[0].n_floor, s.turn), (1, 1, 1));
    assert!(s.marker);
    s.step(action(CENTER, 2, 3), |_| ());
    assert!(!s.marker && s.next == 1 && s.seats[1].floor[0] == MARKER);
    assert!(!s.seats[1].fits(1, 3) && s.seats[1].fits(2, 3));
    assert_eq!(s.turn, 0);
}

#[test]
fn a_round_ends_with_tiles_on_the_wall_and_the_floor_paid() {
    let mut s = empty(2);
    s.seats[0].wall = wall(["#....", ".....", ".....", ".....", "....."]);
    s.seats[0].score = 1;
    s.seats[0].lines[0] = Line { color: 1, n: 1 };
    s.seats[0].lines[1] = Line { color: 0, n: 2 }; // column 1, below the one placed just before
    s.seats[0].lines[4] = Line { color: 3, n: 2 };
    s.seats[1].score = 1;
    s.marker = false;
    s.next = 1;
    s.turn = 1;
    s.sources[CENTER] = [0, 0, 3, 0, 0];
    let mut log = Vec::new();
    s.step(action(CENTER, 2, TO_FLOOR), |e| log.push(e));
    assert_eq!(s.seats[0].score, 1 + 2 + 2);
    assert_eq!(s.seats[1].score, 0); // 4 lost, but never below 0
    assert_eq!(s.seats[1].lost, 1);
    assert_eq!((s.seats[0].lines[4].n, s.seats[0].lines[1].n), (2, 0)); // unfinished lines stay
    assert_eq!((s.round, s.turn, s.phase), (2, 1, Phase::Take));
    assert_eq!(log.len(), 5);
    assert!(!s.seats[0].fits(1, 0) && s.seats[0].fits(2, 0));
}

#[test]
fn a_full_row_ends_the_game_with_the_bonuses() {
    let mut s = empty(2);
    s.seats[0].wall = wall(["####.", "#....", "#....", "#....", "#...."]);
    s.seats[1].wall = wall(["#....", ".#...", "..#..", "...#.", "....."]); // four of color 0
    s.seats[1].lines[4] = Line { color: 0, n: 4 };
    s.seats[0].lines[0] = Line { color: 4, n: 1 };
    s.sources[CENTER] = [1, 0, 0, 0, 0];
    s.marker = false;
    s.turn = 1;
    s.step(action(CENTER, 0, 4), |_| ());
    assert!(s.is_over());
    assert_eq!(s.seats[0].score, 5 + 2 + 7);
    assert_eq!(s.seats[1].score, 1 + 10);
    assert_eq!(&s.rewards(0.0, 1.0)[..2], [1.0, -1.0]);
    s.seats[1].score = 14; // a tie goes to the one with more full rows
    assert_eq!(&s.rewards(0.0, 1.0)[..2], [1.0, -1.0]);
    s.seats[0].wall[0] = 0;
    assert_eq!(&s.rewards(0.0, 1.0)[..2], [0.0, 0.0]);
}

#[test]
fn a_full_floor_sends_tiles_to_the_lid() {
    let mut s = empty(2);
    s.seats[0].floor = [0; 7];
    s.seats[0].n_floor = 6;
    s.sources[CENTER] = [0, 3, 0, 0, 0];
    s.sources[1] = [0, 0, 4, 0, 0];
    s.step(action(CENTER, 1, TO_FLOOR), |_| ());
    assert_eq!((s.seats[0].n_floor, s.seats[0].floor[6], s.lid[1]), (7, MARKER, 3));
    // with no room even for the marker, it still decides who starts
    let mut s = empty(2);
    s.turn = 1;
    s.seats[1].n_floor = 7;
    s.sources[CENTER] = [0, 3, 0, 0, 0];
    s.sources[1] = [0, 0, 4, 0, 0];
    s.step(action(CENTER, 1, 2), |_| ());
    assert!(!s.marker && s.next == 1 && s.seats[1].n_floor == 7);
}

#[test]
fn an_empty_bag_is_refilled_from_the_lid() {
    let mut s = empty(2);
    s.bag = [3, 0, 0, 0, 0];
    s.lid = [0, 5, 0, 0, 0];
    s.phase = Phase::Deal;
    s.deal();
    assert_eq!(s.sources[1..6].iter().fold([0; 2], |a, x| [a[0] + x[0], a[1] + x[1]]), [3, 5]); // all there is
    assert_eq!((s.bag, s.lid), ([0; 5], [0; 5]));
}

fn small_net(players: usize, seed: u64) -> Net {
    let mut rng = Rng(seed);
    let mut layer = |i: usize, o: usize| {
        let w = (0..i * o).map(|_| (rng.unit() - 0.5) / (i as f32).sqrt()).collect();
        Layer::new(w, vec![0.01; o]).unwrap()
    };
    let (a, b) = (layer(obs_dim(players), 32), layer(32, 32));
    let (pi, v) = (layer(32, n_actions(players)), layer(32, n_values(players)));
    Net::new(vec![a, b], pi, v).unwrap()
}

#[test]
fn the_net_adds_up() {
    let net = small_net(2, 3);
    let mut x = vec![0.0; obs_dim(2)];
    observe(&State::new(2, 5), 0, &mut x);
    let run = |l: &Layer, x: &[f32]| -> Vec<f32> {
        let n = l.b.len();
        (0..n).map(|o| l.b[o] + x.iter().enumerate().map(|(i, v)| v * l.w[i * n + o]).sum::<f32>()).collect()
    };
    let mut h = x.clone();
    for l in &net.trunk {
        h = run(l, &h).into_iter().map(|v| v.max(0.0)).collect();
    }
    let mut s = Scratch::default();
    net.eval(&x, &mut s, true);
    assert!((s.values[0] - run(&net.v, &h)[0]).abs() < 1e-5);
    assert!(s.logits.iter().zip(run(&net.pi, &h)).all(|(a, b)| (a - b).abs() < 1e-5));
}

#[test]
fn the_search_finds_a_win_at_the_end_whatever_the_net_says() {
    // Seat 0 leads and ends the game at once by filling its top row; any other move leaves
    // seat 1 the tile that wins it the game.
    for seed in 0..5 {
        let mut s = empty(2);
        s.seats[0].wall = wall(["####.", ".....", ".....", ".....", "....."]);
        s.seats[0].score = 20;
        s.seats[1].score = 21;
        s.sources[CENTER] = [0, 0, 0, 0, 1];
        s.marker = false;
        let net = small_net(2, seed);
        let out = Search::new(&net, Settings { sims: 200, top: 32, ..Default::default() }).run(&s, &mut Rng(1));
        assert_eq!(out.action, action(CENTER, 4, 0));
        assert!(out.values[0] > 0.5, "{:?}", out.values);
        assert_eq!(out.moves.len(), 6);
    }
}

#[test]
fn with_more_players_everyone_plays_for_themselves() {
    // Seat 0 can end the game at once as the winner, as above; it is worth to each seat what the
    // rules then give it.
    for players in [3, 4] {
        for seed in 0..3 {
            let mut s = empty(players);
            s.seats[0].wall = wall(["####.", ".....", ".....", ".....", "....."]);
            for (q, points) in s.seats.iter_mut().zip([20, 21, 5, 1]) {
                q.score = points;
            }
            s.sources[CENTER] = [0, 0, 0, 0, 1];
            s.marker = false;
            let net = small_net(players, seed);
            let out = Search::new(&net, Settings { sims: 200, top: 32, ..Default::default() }).run(&s, &mut Rng(1));
            assert_eq!(out.action, action(CENTER, 4, 0));
            let v = &out.values[..players];
            assert!(v[0] > 0.5 && v[players - 1] < -0.5 && v.windows(2).all(|w| w[0] > w[1]), "{v:?}");
        }
    }
}

#[test]
fn a_round_ends_with_what_the_network_between_rounds_says() {
    // One move is left, and then the round is over. The network gives the k-th seat after the
    // one that starts the next round k points, and says so whichever seat it is asked from.
    for players in [2, 3, 4] {
        let mut s = empty(players);
        s.sources[CENTER] = [0, 0, 1, 0, 0];
        s.marker = false;
        s.next = 1;
        let points = |k: usize| if players == 2 { 0.5 - k as f32 } else { k as f32 };
        let outs = n_values(players);
        let v = (0..players).flat_map(|k| (0..outs).map(move |i| (k + i) % players)).map(points).collect();
        let seat = (0..players).map(|k| (0..players).map(|i| f32::from(u8::from(i == k))).collect()).collect();
        let blank = Layer::new(vec![0.0; obs_dim(players) * players], vec![0.0; players]).unwrap();
        let mut net = small_net(players, 1);
        net.between = Some(Between::new(vec![blank], Layer::new(v, vec![0.0; outs]).unwrap(), seat).unwrap());
        let out = Search::new(&net, Settings { sims: 50, top: 32, ..Default::default() }).run(&s, &mut Rng(1));
        for m in &out.moves {
            assert!((m.2.unwrap() - points(players - 1)).abs() < 1e-5, "{players} players: {m:?}");
        }
    }
}
