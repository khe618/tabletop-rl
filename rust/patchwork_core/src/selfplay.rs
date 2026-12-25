//! Whole games between searching players: positions to learn from, and matches.

use std::sync::atomic::{AtomicUsize, Ordering};
use std::sync::Mutex;

use crate::bots::{self, Bot};
use crate::learn::Row;
use crate::net::{Net, Scratch};
use crate::rng::Rng;
use crate::search::{Search, Settings, MARGIN_CLIP, MARGIN_COEF};
use crate::state::{State, NOBODY};

#[derive(Default)]
pub struct Totals {
    pub rows: Vec<Row>,
    pub moves: usize,
    pub points: i64,
    pub open: i64,
    /// Games won by the seat that starts, and games in which someone got the square.
    pub starts: usize,
    pub squares: usize,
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
pub fn play(net: &Net, games: usize, cfg: Settings, quick: usize, full: f32, seed: u64, threads: usize) -> Totals {
    let all = Mutex::new(Totals::default());
    spread(games, threads, |i| {
        let mut rng = Rng(seed.wrapping_add(i as u64).wrapping_mul(0x9e37_79b9_7f4a_7c15));
        let mut s = State::new(rng.next());
        let mut search = Search::new(net, cfg);
        let mut rows = Vec::new();
        while !s.is_over() {
            let deep = rng.unit() < full;
            search.set(Settings { sims: if deep { cfg.sims } else { quick }, ..cfg });
            let out = search.run(&s, &mut rng);
            let mut policy = Vec::new();
            if deep && out.moves.len() > 1 {
                let most = out.moves.iter().fold(f32::NEG_INFINITY, |m, x| m.max(x.1));
                let sum: f32 = out.moves.iter().map(|x| (x.1 - most).exp()).sum();
                policy.extend(out.moves.iter().map(|x| (x.1 - most).exp() / sum));
            }
            rows.push(Row { state: s, policy, result: 0.0, value: out.value });
            s.step(out.action, &mut |_| ());
        }
        let r = s.rewards(MARGIN_COEF, MARGIN_CLIP);
        rows.iter_mut().for_each(|x| x.result = r[x.state.seat()]);
        let mut all = all.lock().unwrap();
        all.moves += rows.len();
        all.rows.append(&mut rows);
        all.points += i64::from(s.score(0) + s.score(1));
        all.open += i64::from(s.open(0) + s.open(1));
        all.starts += usize::from(s.winner() == 0);
        all.squares += usize::from(s.square != NOBODY);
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
                let mut x = Scratch::default();
                net.eval(s, &mut x);
                x.moves.iter().max_by(|a, b| a.1.total_cmp(&b.1)).expect("a move").0 as usize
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
        let mut s = State::new(rng.next());
        while !s.is_over() {
            let who = if s.seat() == i % 2 { a } else { b };
            let m = who.act(&s, &mut rng);
            s.step(m, &mut |_| ());
        }
        let (x, y) = (i % 2, 1 - i % 2);
        out.lock().unwrap()[i] = [won(&s, x), f32::from(s.score(x)), f32::from(s.score(y))];
    });
    out.into_inner().unwrap()
}

/// The game played to its end `n` times after each of `first` (None: whatever the network
/// does), drawing every move from the network's own odds, made `sharp` times as decided. Per
/// playout, did seat 0 win? Playout `d` draws with the same numbers after every first move.
pub fn playouts(net: &Net, from: &State, first: &[Option<usize>], n: usize, sharp: f32, seed: u64) -> Vec<f32> {
    let mut x = Scratch::default();
    let mut out = Vec::with_capacity(first.len() * n);
    for &a in first {
        for d in 0..n {
            let mut rng = Rng(seed.wrapping_add(d as u64).wrapping_mul(0x9e37_79b9_7f4a_7c15));
            let mut s = *from;
            if let Some(a) = a {
                s.step(a, &mut |_| ());
            }
            while !s.is_over() {
                net.eval(&s, &mut x);
                let mut best = (f32::NEG_INFINITY, 0);
                for &(a, logit) in &x.moves {
                    let z = sharp * logit + rng.gumbel();
                    if z > best.0 {
                        best = (z, a as usize);
                    }
                }
                s.step(best.1, &mut |_| ());
            }
            out.push(won(&s, 0));
        }
    }
    out
}

fn won(s: &State, p: usize) -> f32 {
    f32::from(u8::from(s.winner() == p))
}
