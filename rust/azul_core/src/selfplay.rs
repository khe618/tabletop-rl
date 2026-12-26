//! Whole games between searching players: positions to learn from, and matches.

use std::sync::atomic::{AtomicUsize, Ordering};
use std::sync::Mutex;

use crate::bots::{self, Bot};
use crate::net::{Net, Scratch};
use crate::obs::{obs_dim, observe};
use crate::rng::Rng;
use crate::search::{n_values, Search, Settings, Values, MARGIN_CLIP, MARGIN_COEF};
use crate::state::{n_actions, Phase, State, MAX_SEATS};

/// Positions, row by row.
#[derive(Default)]
pub struct Rows {
    pub obs: Vec<f32>,
    pub mask: Vec<bool>,
    /// The improved policy, where `searched`.
    pub policy: Vec<f32>,
    pub searched: Vec<bool>,
    /// The game's result, as the value head has it (`n_values` numbers): the row's seat first.
    pub result: Vec<f32>,
    /// What the search thought the position was worth, likewise.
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

/// Games of the network against itself, for `players`. A share `full` of the moves is searched with
/// `cfg.sims` and recorded with its policy; the others get `quick` and only teach the value.
/// The positions between two rounds are recorded too, since the search asks for their value.
#[allow(clippy::too_many_arguments)]
pub fn play(net: &Net, players: usize, games: usize, cfg: Settings, quick: usize, full: f32, seed: u64, threads: usize) -> Totals {
    let all = Mutex::new(Totals { rows: Rows::default(), rounds: 0, moves: 0, points: 0 });
    spread(games, threads, |i| {
        let mut rng = Rng(seed.wrapping_add(i as u64).wrapping_mul(0x9e37_79b9_7f4a_7c15));
        let mut s = State::new(players, rng.next());
        let mut search = Search::new(net, cfg);
        let (dim, actions, outs) = (obs_dim(players), n_actions(players), n_values(players));
        let turned = |x: &Values, seat: usize| -> Vec<f32> { (0..outs).map(|i| x[(seat + i) % players]).collect() };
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
                rows.value.resize(rows.value.len() + outs, 0.0);
                waiting = Some(rows.value.len() - outs);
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
            let value = turned(&out.values, s.turn);
            if let Some(i) = waiting.take() {
                rows.value[i..i + outs].copy_from_slice(&value);          // the same seat starts the round
            }
            rows.value.extend(value);
            s.play(out.action, &mut |_| ());
            moves += 1;
        }
        let r = s.rewards(MARGIN_COEF, MARGIN_CLIP);
        rows.result = seats.iter().flat_map(|&p| turned(&r, p)).collect();
        let mut all = all.lock().unwrap();
        all.rows.append(rows);
        all.rounds += s.round as usize;
        all.moves += moves;
        all.points += s.seats[..players].iter().map(|q| i64::from(q.score)).sum::<i64>();
    });
    all.into_inner().unwrap()
}

/// One position between rounds of each game (before round `at` + 1; 0: any), and how it ends each of
/// `reps` times with new deals: (observations, results with that seat first).
#[allow(clippy::too_many_arguments)]
pub fn redeals(net: &Net, players: usize, games: usize, reps: usize, at: u8, cfg: Settings, seed: u64,
               threads: usize) -> (Vec<f32>, Vec<f32>) {
    let (dim, outs) = (obs_dim(players), n_values(players));
    let all = Mutex::new((Vec::new(), Vec::new()));
    spread(games, threads, |i| {
        let mut rng = Rng(seed.wrapping_add(i as u64).wrapping_mul(0x9e37_79b9_7f4a_7c15));
        let mut s = State::new(players, rng.next());
        let mut search = Search::new(net, cfg);
        let at = if at == 0 { 1 + rng.below(4) as u8 } else { at };
        while !s.is_over() && !(s.phase == Phase::Deal && s.round >= at) {
            if s.phase == Phase::Deal {
                s.deal();
                continue;
            }
            let a = search.run(&s, &mut rng).action;
            s.play(a, &mut |_| ());
        }
        if s.is_over() {
            return;
        }
        let mut obs = vec![0.0; dim];
        observe(&s, s.turn, &mut obs);
        let mut res = Vec::with_capacity(reps * outs);
        for _ in 0..reps {
            let mut x = s;
            x.reseed(rng.next());
            while !x.is_over() {
                if x.phase == Phase::Deal {
                    x.deal();
                    continue;
                }
                let a = search.run(&x, &mut rng).action;
                x.play(a, &mut |_| ());
            }
            let r = x.rewards(MARGIN_COEF, MARGIN_CLIP);
            res.extend((0..outs).map(|k| r[(s.turn + k) % players]));
        }
        let mut all = all.lock().unwrap();
        all.0.append(&mut obs);
        all.1.append(&mut res);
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
                let (mut obs, mut x) = (vec![0.0; obs_dim(s.n)], Scratch::default());
                observe(s, s.turn, &mut obs);
                net.eval(&obs, &mut x, true);
                let best = s.legal().into_iter().max_by(|&a, &b| x.logits[a].total_cmp(&x.logits[b]));
                best.expect("a move")
            }
        }
    }
}

/// One seat for `a`, all others for `b`. Per game: `a`'s share of the win, its points and the
/// average of the others'. Games come in groups of `players` from the same seed, in which `a`
/// takes each seat once.
pub fn matches(a: &Player, b: &Player, players: usize, games: usize, seed: u64, threads: usize) -> Vec<[f32; 3]> {
    let out = Mutex::new(vec![[0.0; 3]; games]);
    spread(games, threads, |i| {
        let mut rng = Rng(seed.wrapping_add((i / players) as u64).wrapping_mul(0x9e37_79b9_7f4a_7c15));
        let (mut s, x) = (State::new(players, rng.next()), i % players);
        while !s.is_over() {
            let who = if s.turn == x { a } else { b };
            let m = who.act(&s, &mut rng);
            s.step(m, |_| ());
        }
        let own = f32::from(s.seats[x].score);
        let all: f32 = s.seats[..players].iter().map(|q| f32::from(q.score)).sum();
        out.lock().unwrap()[i] = [shares(&s)[x], own, (all - own) / (players - 1) as f32];
    });
    out.into_inner().unwrap()
}

/// The game played to its end `deals` times after each of `first` (None: whatever the network
/// does), drawing every move from the network's own odds. Per playout, each seat's share of the
/// win. Playout `d` gets the same tiles after every first move, so luck mostly cancels between them.
pub fn playouts(net: &Net, from: &State, first: &[Option<usize>], deals: usize, seed: u64) -> Vec<Values> {
    let (mut obs, mut x) = (vec![0.0; obs_dim(from.n)], Scratch::default());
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
            out.push(shares(&s));
        }
    }
    out
}

/// Everyone's share of the win in a finished game: 1, split among those who tie.
fn shares(s: &State) -> Values {
    let best = (0..s.n).map(|p| s.rank_key(p)).max().expect("players");
    let first = |p: usize| p < s.n && s.rank_key(p) == best;
    let n = (0..s.n).filter(|&p| first(p)).count() as f32;
    let mut out = [0.0; MAX_SEATS];
    (0..s.n).filter(|&p| first(p)).for_each(|p| out[p] = 1.0 / n);
    out
}
