//! Looking ahead in the two-player game, with a network to say what is worth trying and how
//! good a position is: the tree search of Danihelka et al., "Policy improvement by planning
//! with Gumbel" (ICLR 2022).
//!
//! Nothing is random after the start, so the tree is exact.

#[cfg(all(target_family = "wasm", not(feature = "python")))]
use browser::now;

use crate::net::{Net, Scratch};
use crate::rng::Rng;
use crate::state::State;

pub const MARGIN_COEF: f64 = 0.005;
pub const MARGIN_CLIP: f64 = 40.0;
/// Below the root, only the likeliest places of a piece are looked at.
const PLACES: usize = 16;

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
    /// When `now()` gets there, the search answers with what it has.
    pub deadline: Option<f64>,
}

impl Default for Settings {
    fn default() -> Self {
        Settings { sims: 64, top: 16, scale: 0.25, noise: 0.0, deadline: None }
    }
}

/// Milliseconds since this was first asked.
#[cfg(any(not(target_family = "wasm"), feature = "python"))]
pub fn now() -> f64 {
    use std::{sync::OnceLock, time::Instant};
    static START: OnceLock<Instant> = OnceLock::new();
    START.get_or_init(Instant::now).elapsed().as_secs_f64() * 1000.0
}

struct Node {
    state: State,
    /// The network's value, or the result if the game is over, for seat 0.
    value: f32,
    /// Empty when the game is over.
    edges: Vec<Edge>,
    visits: u32,
}

struct Edge {
    action: u16,
    child: u32, // 0: not visited yet (the root is nobody's child)
    n: u32,
    logit: f32,
    /// Sum of the results, for the seat to act.
    w: f32,
}

pub struct Outcome {
    pub action: usize,
    /// (action, improved log-odds, average result or None if never tried)
    pub moves: Vec<(usize, f32, Option<f32>)>,
    /// What the position is worth to the seat to act, if it follows the improved policy.
    pub value: f32,
    pub sims: usize,
    pub nodes: usize,
}

pub struct Search<'a> {
    net: &'a Net,
    cfg: Settings,
    nodes: Vec<Node>,
    scratch: Scratch,
    path: Vec<(u32, u32)>,
    prob: Vec<f32>,
}

const VISITS: f32 = 50.0;

/// Average results for all edges, for the seat to act; the untried ones get the value that the
/// tried ones suggest.
fn completed(node: &Node, out: &mut Vec<f32>) {
    let own = if node.state.seat() == 0 { node.value } else { -node.value };
    let most = node.edges.iter().fold(f32::NEG_INFINITY, |m, e| m.max(e.logit));
    let (mut n, mut p, mut pq) = (0u32, 0.0f32, 0.0f32);
    for e in node.edges.iter().filter(|e| e.n > 0) {
        let x = (e.logit - most).exp().max(1e-12);
        n += e.n;
        p += x;
        pq += x * e.w / e.n as f32;
    }
    let mix = if n > 0 { (own + n as f32 * pq / p) / (1 + n) as f32 } else { own };
    out.clear();
    out.extend(node.edges.iter().map(|e| if e.n > 0 { e.w / e.n as f32 } else { mix }));
}

/// Turns average results into the improved log-odds, in place.
fn improve(node: &Node, scale: f32, q: &mut [f32]) {
    let most = node.edges.iter().map(|e| e.n).max().unwrap_or(0) as f32;
    let k = (VISITS + most) * scale;
    q.iter_mut().zip(&node.edges).for_each(|(q, e)| *q = e.logit + k * *q);
}

impl<'a> Search<'a> {
    pub fn new(net: &'a Net, cfg: Settings) -> Self {
        Search { net, cfg, nodes: Vec::new(), scratch: Scratch::default(), path: Vec::new(), prob: Vec::new() }
    }

    pub fn set(&mut self, cfg: Settings) {
        self.cfg = cfg;
    }

    fn add(&mut self, state: State) -> u32 {
        let mut value = 0.0;
        let mut edges = Vec::new();
        if state.is_over() {
            value = state.rewards(MARGIN_COEF, MARGIN_CLIP)[0];
        } else {
            let v = self.net.eval(&state, &mut self.scratch);
            value += if state.seat() == 0 { v } else { -v };
            let moves = &mut self.scratch.moves;
            if !self.nodes.is_empty() && moves.len() > PLACES {
                moves.select_nth_unstable_by(PLACES - 1, |a, b| b.1.total_cmp(&a.1));
                moves.truncate(PLACES);
            }
            edges.extend(moves.iter().map(|&(action, logit)| Edge { action, child: 0, n: 0, logit, w: 0.0 }));
        }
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
                s.step(e.action as usize, &mut |_| ());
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
            e.w += if node.state.seat() == 0 { value } else { -value };
        }
    }

    /// Choose a move for the seat to act; the game must not be over.
    pub fn run(&mut self, state: &State, rng: &mut Rng) -> Outcome {
        assert!(!state.is_over());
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
        let late = |d: Option<f64>| d.is_some_and(|d| now() >= d);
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
        let results = q.clone();
        improve(root, self.cfg.scale, &mut q);
        let top = q.iter().fold(f32::NEG_INFINITY, |a, &b| a.max(b));
        let (sum, total) = q.iter().zip(&results).fold((0.0, 0.0), |(s, t), (x, r)| {
            let p = (x - top).exp();
            (s + p, t + p * r)
        });
        let most = root.edges.iter().map(|e| e.n).max().unwrap_or(0);
        let tried = (0..k).filter(|&i| root.edges[i].n == most);
        let best = tried.max_by(|&a, &b| (q[a] + noise[a]).total_cmp(&(q[b] + noise[b]))).expect("a move");
        let result = |e: &Edge| (e.n > 0).then(|| e.w / e.n as f32);
        Outcome {
            action: root.edges[best].action as usize,
            moves: root.edges.iter().zip(&q).map(|(e, &x)| (e.action as usize, x, result(e))).collect(),
            value: total / sum,
            sims: self.cfg.sims - left,
            nodes: self.nodes.len(),
        }
    }
}
