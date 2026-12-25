//! Whole games between searching players: positions to learn from, and matches.

use std::sync::atomic::{AtomicUsize, Ordering};
use std::sync::Mutex;

use crate::bots::{self, Bot};
use crate::net::{Net, Scratch};
use crate::obs::{obs_dim, observe};
use crate::rng::Rng;
use crate::search::{Search, Settings, MARGIN_CLIP, MARGIN_COEF};
use crate::state::{n_actions, Phase, State};

/// Positions, row by row.
#[derive(Default)]
pub struct Rows {
    pub obs: Vec<f32>,
    pub mask: Vec<bool>,
    /// The improved policy, where `searched`.
    pub policy: Vec<f32>,
    pub searched: Vec<bool>,
    /// The game's result for the seat the row belongs to.
    pub result: Vec<f32>,
    /// What the search thought the position was worth to it.
    pub value: Vec<f32>,
}

impl Rows {
    fn append(&mut self, mut x: Rows) {
        self.obs.append(&mut x.obs);
        self.mask.append(&mut x.mask);
        self.policy.append(&mut x.policy);
        self.searched.append(&mut x.searched);
        self.result.append(&mut x.result);
        self.value.append(&mut x.value);
    }
}

pub struct Totals {
    pub rows: Rows,
    pub rounds: usize,
    pub moves: usize,
    pub points: i64,
}

/// Do `job(i)` for i below `n` on some threads.
fn spread(n: usize, threads: usize, job: impl Fn(usize) + Sync) {
    let next = AtomicUsize::new(0);
    std::thread::scope(|t| {
        for _ in 0..threads.clamp(1, n.max(1)) {
            t.spawn(|| loop {
                let i = next.fetch_add(1, Ordering::Relaxed);
                if i >= n {
                    return;
                }
                job(i);
            });
        }
    });
}

/// Games of the network against itself. A share `full` of the moves is searched with
/// `cfg.sims` and recorded with its policy; the others get `quick` and only teach the value.
/// The positions between two rounds are recorded too, since the search asks for their value.
pub fn play(net: &Net, games: usize, cfg: Settings, quick: usize, full: f32, seed: u64, threads: usize) -> Totals {
    let all = Mutex::new(Totals { rows: Rows::default(), rounds: 0, moves: 0, points: 0 });
    spread(games, threads, |i| {
        let mut rng = Rng(seed.wrapping_add(i as u64).wrapping_mul(0x9e37_79b9_7f4a_7c15));
        let mut s = State::new(2, rng.next());
        let mut search = Search::new(net, cfg);
        let (dim, actions) = (obs_dim(2), n_actions(2));
        let (mut rows, mut seats, mut waiting) = (Rows::default(), Vec::new(), None);
        let mut moves = 0;
        while !s.is_over() {
            let mut start = |rows: &mut Rows, s: &State| {
                let at = rows.obs.len();
                rows.obs.resize(at + dim, 0.0);
                observe(s, s.turn, &mut rows.obs[at..]);
                let at = rows.mask.len();
                rows.mask.resize(at + actions, false);
                s.each_legal(|a| rows.mask[at + a] = true);
                rows.policy.resize(at + actions, 0.0);
                seats.push(s.turn);
            };
            if s.phase == Phase::Deal {
                start(&mut rows, &s);
                rows.searched.push(false);
                rows.value.push(0.0);
                waiting = Some(rows.value.len() - 1);
                s.deal();
                continue;
            }
            let deep = rng.unit() < full;
            search.set(Settings { sims: if deep { cfg.sims } else { quick }, ..cfg });
            let out = search.run(&s, &mut rng);
            start(&mut rows, &s);
            if deep {
                let row = rows.policy.len() - actions;
                let most = out.moves.iter().fold(f32::NEG_INFINITY, |m, x| m.max(x.1));
                let sum: f32 = out.moves.iter().map(|x| (x.1 - most).exp()).sum();
                out.moves.iter().for_each(|x| rows.policy[row + x.0] = (x.1 - most).exp() / sum);
            }
            rows.searched.push(deep);
            rows.value.push(out.value);
            if let Some(i) = waiting.take() {
                rows.value[i] = out.value;          // the same seat starts the round
            }
            s.play(out.action, &mut |_| ());
            moves += 1;
        }
        let r = s.rewards(MARGIN_COEF, MARGIN_CLIP);
        rows.result = seats.iter().map(|&p| r[p]).collect();
        let mut all = all.lock().unwrap();
        all.rows.append(rows);
        all.rounds += s.round as usize;
        all.moves += moves;
        all.points += i64::from(s.seats[0].score + s.seats[1].score);
    });
    all.into_inner().unwrap()
}

pub enum Player<'a> {
    /// A network, and how it searches; `sims` 0: it plays its likeliest move.
    Net(&'a Net, Settings),
    Bot(Bot),
}

impl Player<'_> {
    fn act(&self, s: &State, rng: &mut Rng) -> usize {
        match self {
            Player::Bot(b) => bots::act(*b, s, rng),
            Player::Net(net, cfg) if cfg.sims > 0 => Search::new(net, *cfg).run(s, rng).action,
            Player::Net(net, _) => {
                let (mut obs, mut x) = (vec![0.0; obs_dim(2)], Scratch::default());
                observe(s, s.turn, &mut obs);
                net.eval(&obs, &mut x, true);
                let best = s.legal().into_iter().max_by(|&a, &b| x.logits[a].total_cmp(&x.logits[b]));
                best.expect("a move")
            }
        }
    }
}

/// Points of `a` and of `b` in each game. Games come in pairs from the same seed, in which they
/// change seats.
pub fn matches(a: &Player, b: &Player, games: usize, seed: u64, threads: usize) -> Vec<[f32; 3]> {
    let out = Mutex::new(vec![[0.0; 3]; games]);
    spread(games, threads, |i| {
        let mut rng = Rng(seed.wrapping_add(i as u64 / 2).wrapping_mul(0x9e37_79b9_7f4a_7c15));
        let mut s = State::new(2, rng.next());
        while !s.is_over() {
            let who = if s.turn == i % 2 { a } else { b };
            let m = who.act(&s, &mut rng);
            s.step(m, |_| ());
        }
        let (x, y) = (i % 2, 1 - i % 2);
        out.lock().unwrap()[i] = [share(&s, x), f32::from(s.seats[x].score), f32::from(s.seats[y].score)];
    });
    out.into_inner().unwrap()
}

/// The game played to its end `deals` times after each of `first` (None: whatever the network
/// does), drawing every move from the network's own odds. Per playout, each seat's share of the
/// win. Playout `d` gets the same tiles after every first move, so luck mostly cancels between them.
pub fn playouts(net: &Net, from: &State, first: &[Option<usize>], deals: usize, seed: u64) -> Vec<[f32; 2]> {
    let (mut obs, mut x) = (vec![0.0; obs_dim(2)], Scratch::default());
    let mut out = Vec::with_capacity(first.len() * deals);
    for &a in first {
        for d in 0..deals {
            let mut rng = Rng(seed.wrapping_add(d as u64).wrapping_mul(0x9e37_79b9_7f4a_7c15));
            let mut s = *from;
            s.reseed(rng.next());
            if let Some(a) = a {
                s.step(a, |_| ());
            }
            while !s.is_over() {
                observe(&s, s.turn, &mut obs);
                net.eval(&obs, &mut x, true);
                let mut best = (f32::NEG_INFINITY, 0);
                s.each_legal(|a| {
                    let z = x.logits[a] + rng.gumbel();
                    if z > best.0 {
                        best = (z, a);
                    }
                });
                s.step(best.1, |_| ());
            }
            let won = share(&s, 0);
            out.push([won, 1.0 - won]);
        }
    }
    out
}

/// Seat `p`'s share of the win in a finished two-player game.
fn share(s: &State, p: usize) -> f32 {
    match s.rank_key(p).cmp(&s.rank_key(1 - p)) {
        std::cmp::Ordering::Greater => 1.0,
        std::cmp::Ordering::Equal => 0.5,
        std::cmp::Ordering::Less => 0.0,
    }
}
