//! Looking ahead, with a network to say what is worth trying and how
//! good a position is: the tree search of Danihelka et al., "Policy improvement by planning
//! with Gumbel" (ICLR 2022).
//!
//! Until a round ends nothing is random, so the tree is exact. It stops where the next round
//! would be dealt: the network values that position before the tiles are known, so it is
//! already an average over the deals.
//!
//! With more than two players every seat plays for its own result, so the values are one per
//! seat (`Values`).

use std::time::Instant;

use crate::net::{Net, Scratch};
use crate::obs::{obs_dim, observe};
use crate::rng::Rng;
use crate::state::{Phase, State, MAX_SEATS};

pub const MARGIN_COEF: f64 = 0.005;
pub const MARGIN_CLIP: f64 = 40.0;

/// What a position is worth to each seat.
pub type Values = [f32; MAX_SEATS];

/// How many numbers a network's value head has for a game of `players`. For two it is the seat
/// to act's own, and the other's is the opposite; for more it is everyone's, that seat's first
/// and then in turn order.
pub fn n_values(players: usize) -> usize {
    if players == 2 { 1 } else { players }
}

#[derive(Clone, Copy, Debug)]
pub struct Settings {
    /// Positions to look at.
    pub sims: usize,
    /// Moves of the root to compare.
    pub top: usize,
    /// How far measured results outweigh the network's first opinion.
    pub scale: f32,
    /// Random variation of the root's choice, for training; 0 for the best play.
    pub noise: f32,
    pub deadline: Option<Instant>,
}

impl Default for Settings {
    fn default() -> Self {
        Settings { sims: 64, top: 16, scale: 0.25, noise: 0.0, deadline: None }
    }
}

struct Node {
    state: State,
    /// The network's values, or the results if the game is over.
    value: Values,
    /// Empty where the search stops: at the end of a round.
    edges: Vec<Edge>,
    visits: u32,
}

struct Edge {
    action: u16,
    child: u32, // 0: not visited yet (the root is nobody's child)
    n: u32,
    logit: f32,
    /// Sum of the results.
    w: Values,
}

pub struct Outcome {
    pub action: usize,
    /// (action, improved log-odds, average result or None if never tried)
    pub moves: Vec<(usize, f32, Option<f32>)>,
    /// What the position is worth to each seat, if the one to act follows the improved policy.
    pub values: Values,
    pub sims: usize,
    pub nodes: usize,
}

pub struct Search<'a> {
    net: &'a Net,
    cfg: Settings,
    nodes: Vec<Node>,
    obs: Vec<f32>,
    scratch: Scratch,
    path: Vec<(u32, u32)>,
    prob: Vec<f32>,
}

const VISITS: f32 = 50.0;

/// Average results for all edges, for the seat to act; the untried ones get the value that the
/// tried ones suggest.
fn completed(node: &Node, out: &mut Vec<f32>) {
    let turn = node.state.turn;
    let own = node.value[node.state.turn];
    let most = node.edges.iter().fold(f32::NEG_INFINITY, |m, e| m.max(e.logit));
    let (mut n, mut p, mut pq) = (0u32, 0.0f32, 0.0f32);
    for e in node.edges.iter().filter(|e| e.n > 0) {
        let x = (e.logit - most).exp().max(1e-12);
        n += e.n;
        p += x;
        pq += x * e.w[turn] / e.n as f32;
    }
    let mix = if n > 0 { (own + n as f32 * pq / p) / (1 + n) as f32 } else { own };
    out.clear();
    out.extend(node.edges.iter().map(|e| if e.n > 0 { e.w[turn] / e.n as f32 } else { mix }));
}

/// Turns average results into the improved log-odds, in place.
fn improve(node: &Node, scale: f32, q: &mut [f32]) {
    let most = node.edges.iter().map(|e| e.n).max().unwrap_or(0) as f32;
    let k = (VISITS + most) * scale;
    q.iter_mut().zip(&node.edges).for_each(|(q, e)| *q = e.logit + k * *q);
}

/// Everyone's values from what a value head says about a position seen from `seat`.
fn values(v: &[f32], seat: usize, n: usize) -> Values {
    let mut out = [0.0; MAX_SEATS];
    if n == 2 {
        out[seat] = v[0];
        out[1 - seat] = -v[0];
    } else {
        (0..n).for_each(|i| out[(seat + i) % n] = v[i]);
    }
    out
}

impl<'a> Search<'a> {
    pub fn new(net: &'a Net, cfg: Settings) -> Self {
        Search { net, cfg, nodes: Vec::new(), obs: Vec::new(), scratch: Scratch::default(), path: Vec::new(), prob: Vec::new() }
    }

    pub fn set(&mut self, cfg: Settings) {
        self.cfg = cfg;
    }

    /// The network's values of a position, and its logits in `scratch`.
    fn ask(&mut self, s: &State) -> Values {
        if let (Phase::Deal, Some(net)) = (s.phase, &self.net.between) {
            // the average of what it says from every seat
            let mut out = [0.0; MAX_SEATS];
            for k in 0..s.n {
                let seat = (s.turn + k) % s.n;
                observe(s, seat, &mut self.obs);
                self.obs[0] = 1.0; // it only ever sees positions as if it were to act
                net.eval(&self.obs, k, &mut self.scratch);
                let v = values(&self.scratch.values, seat, s.n);
                out.iter_mut().zip(v).for_each(|(o, x)| *o += x / s.n as f32);
            }
            return out;
        }
        observe(s, s.turn, &mut self.obs);
        self.net.eval(&self.obs, &mut self.scratch, s.phase == Phase::Take);
        values(&self.scratch.values, s.turn, s.n)
    }

    fn add(&mut self, state: State) -> u32 {
        let value = match state.phase {
            Phase::Over => state.rewards(MARGIN_COEF, MARGIN_CLIP),
            _ => self.ask(&state),
        };
        let mut edges = Vec::new();
        let logits = &self.scratch.logits;
        state.each_legal(|a| edges.push(Edge { action: a as u16, child: 0, n: 0, logit: logits[a], w: [0.0; MAX_SEATS] }));
        self.nodes.push(Node { state, value, edges, visits: 0 });
        self.nodes.len() as u32 - 1
    }

    /// The move to try next below the root: the visits should follow the improved policy.
    fn select(&mut self, at: u32) -> usize {
        let node = &self.nodes[at as usize];
        completed(node, &mut self.prob);
        improve(node, self.cfg.scale, &mut self.prob);
        let most = self.prob.iter().fold(f32::NEG_INFINITY, |a, &b| a.max(b));
        let mut sum = 0.0;
        self.prob.iter_mut().for_each(|x| {
            *x = (*x - most).exp();
            sum += *x;
        });
        let all = 1.0 / (1 + node.visits) as f32;
        let mut best = (f32::NEG_INFINITY, 0);
        for (i, (p, e)) in self.prob.iter().zip(&node.edges).enumerate() {
            let x = p / sum - e.n as f32 * all;
            if x > best.0 {
                best = (x, i);
            }
        }
        best.1
    }

    /// Look at one more position, starting with this move of the root.
    fn simulate(&mut self, first: usize) {
        self.path.clear();
        let (mut at, mut edge) = (0u32, first);
        let value = loop {
            self.path.push((at, edge as u32));
            let e = &self.nodes[at as usize].edges[edge];
            if e.child == 0 {
                let mut s = self.nodes[at as usize].state;
                s.play(e.action as usize, &mut |_| ());
                let child = self.add(s);
                self.nodes[at as usize].edges[edge].child = child;
                break self.nodes[child as usize].value;
            }
            at = e.child;
            if self.nodes[at as usize].edges.is_empty() {
                break self.nodes[at as usize].value;
            }
            edge = self.select(at);
        };
        for &(at, edge) in &self.path {
            let node = &mut self.nodes[at as usize];
            node.visits += 1;
            let e = &mut node.edges[edge as usize];
            e.n += 1;
            e.w.iter_mut().zip(&value).for_each(|(w, v)| *w += v);
        }
    }

    /// Choose a move for the seat to act; the game must not be over.
    pub fn run(&mut self, state: &State, rng: &mut Rng) -> Outcome {
        assert!(state.phase == Phase::Take);
        assert_eq!(self.net.v.b.len(), n_values(state.n));
        self.obs.resize(obs_dim(state.n), 0.0);
        self.nodes.clear();
        self.add(*state);
        let k = self.nodes[0].edges.len();
        let noise: Vec<f32> = (0..k).map(|_| if self.cfg.noise > 0.0 { self.cfg.noise * rng.gumbel() } else { 0.0 }).collect();
        let mut q = Vec::with_capacity(k);
        // the likeliest moves (with noise) compete: after equal tries the worse half drops out
        let mut on: Vec<usize> = (0..k).collect();
        let by = |on: &mut Vec<usize>, x: &[f32]| on.sort_by(|&a, &b| (x[b] + noise[b]).total_cmp(&(x[a] + noise[a])));
        let logits: Vec<f32> = self.nodes[0].edges.iter().map(|e| e.logit).collect();
        by(&mut on, &logits);
        on.truncate(self.cfg.top.min(self.cfg.sims).max(1));
        let halvings = (on.len() as f32).log2().ceil().max(1.0) as usize;
        let mut left = if k == 1 { 0 } else { self.cfg.sims };
        let late = |d: Option<Instant>| d.is_some_and(|d| Instant::now() >= d);
        'all: while left > 0 {
            let tries = (self.cfg.sims / (halvings * on.len())).max(1);
            for _ in 0..tries {
                for i in 0..on.len() {
                    if left == 0 || late(self.cfg.deadline) {
                        break 'all;
                    }
                    self.simulate(on[i]);
                    left -= 1;
                }
            }
            completed(&self.nodes[0], &mut q);
            improve(&self.nodes[0], self.cfg.scale, &mut q);
            by(&mut on, &q);
            on.truncate(on.len().div_ceil(2).max(2));
        }
        let root = &self.nodes[0];
        completed(root, &mut q);
        let mut values = [0.0; MAX_SEATS];
        // an untried move leaves the others where the tried ones on average do
        let tried_n = root.edges.iter().map(|e| e.n).sum::<u32>();
        let mean: Values = std::array::from_fn(|p| match tried_n {
            0 => root.value[p],
            n => root.edges.iter().map(|e| e.w[p]).sum::<f32>() / n as f32,
        });
        let results = q.clone();
        improve(root, self.cfg.scale, &mut q);
        let top = q.iter().fold(f32::NEG_INFINITY, |a, &b| a.max(b));
        let mut sum = 0.0;
        for ((x, own), e) in q.iter().zip(&results).zip(&root.edges) {
            let p = (x - top).exp();
            sum += p;
            for (i, v) in values[..state.n].iter_mut().enumerate() {
                *v += p * if i == state.turn { *own } else if e.n > 0 { e.w[i] / e.n as f32 } else { mean[i] };
            }
        }
        values.iter_mut().for_each(|v| *v /= sum);
        if state.n == 2 {
            values[1 - state.turn] = -values[state.turn];
        }
        let most = root.edges.iter().map(|e| e.n).max().unwrap_or(0);
        let tried = (0..k).filter(|&i| root.edges[i].n == most);
        let best = tried.max_by(|&a, &b| (q[a] + noise[a]).total_cmp(&(q[b] + noise[b]))).expect("a move");
        let result = |e: &Edge| (e.n > 0).then(|| e.w[state.turn] / e.n as f32);
        Outcome {
            action: root.edges[best].action as usize,
            moves: root.edges.iter().zip(&q).map(|(e, &x)| (e.action as usize, x, result(e))).collect(),
            values,
            sims: self.cfg.sims - left,
            nodes: self.nodes.len(),
        }
    }
}
