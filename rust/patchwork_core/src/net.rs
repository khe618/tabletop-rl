//! The network: a plain ReLU trunk with a value and a head that judges moves
//! (`tabletop_rl/games/patchwork/train.py` trains it). One position at a time, and as the
//! inputs are mostly zeros and so is half of what ReLU lets through, every layer adds up only
//! the rows of its nonzero inputs.
//!
//! The head doesn't have an output per place, as there are too many. It says how much it
//! wants each cell filled and each cell touched, and how much every fact about a placement
//! (`obs::place_facts`) counts now. A placement scores the sum of what applies to it.

use std::ops::Range;

use crate::patches::{CELLS, PIECES};
use crate::obs::{obs_dim, observe, place_facts, Facts, FACTS};
use crate::state::{State, FIRST_PLACE, NOTHING};

pub const HEAD: usize = FIRST_PLACE + 2 * CELLS + FACTS;

pub struct Layer {
    /// (inputs, outputs), row by row.
    pub w: Vec<f32>,
    pub b: Vec<f32>,
}

pub struct Net {
    pub trunk: Vec<Layer>,
    pub pi: Layer,
    pub v: Layer,
}

/// Room for one position's numbers, to be used again and again.
#[derive(Default)]
pub struct Scratch {
    obs: Vec<f32>,
    h: Vec<f32>,
    next: Vec<f32>,
    /// The legal actions and what the network makes of them.
    pub moves: Vec<(u16, f32)>,
}

impl Layer {
    pub fn new(w: Vec<f32>, b: Vec<f32>) -> Result<Self, String> {
        if b.is_empty() || w.is_empty() || w.len() % b.len() != 0 {
            return Err(format!("a layer of {} weights can't have {} outputs", w.len(), b.len()));
        }
        Ok(Layer { w, b })
    }

    pub fn inputs(&self) -> usize {
        self.w.len() / self.b.len()
    }

    /// Only the outputs of `part`.
    fn run(&self, x: &[f32], part: Range<usize>, out: &mut Vec<f32>) {
        assert_eq!(x.len(), self.inputs());
        out.clear();
        out.extend_from_slice(&self.b[part.clone()]);
        let (w, stride) = (&self.w[part.start..], self.b.len());
        #[cfg(target_arch = "x86_64")]
        if is_x86_feature_detected!("avx2") && is_x86_feature_detected!("fma") {
            // SAFETY: the processor has just been asked.
            return unsafe { add_rows_fma(x, w, stride, out) };
        }
        add_rows(x, w, stride, out, |a, b, c| a * b + c);
    }
}

#[cfg(target_arch = "x86_64")]
#[target_feature(enable = "avx2,fma")]
unsafe fn add_rows_fma(x: &[f32], w: &[f32], stride: usize, out: &mut [f32]) {
    add_rows(x, w, stride, out, |a, b, c| f32::mul_add(a, b, c));
}

/// `out += x @ w`, four nonzero inputs at a time.
#[inline(always)]
fn add_rows(x: &[f32], w: &[f32], stride: usize, out: &mut [f32], fma: impl Fn(f32, f32, f32) -> f32 + Copy) {
    let n = out.len();
    let row = |i: usize| &w[i * stride..i * stride + n];
    let mut on = x.iter().copied().enumerate().filter(|&(_, v)| v != 0.0);
    loop {
        let Some((i, a)) = on.next() else { return };
        let (Some((j, b)), Some((k, c)), Some((l, d))) = (on.next(), on.next(), on.next()) else {
            // up to three are left over: start again from the first of them
            for (i, a) in x.iter().copied().enumerate().skip(i).filter(|&(_, v)| v != 0.0) {
                out.iter_mut().zip(row(i)).for_each(|(o, &w)| *o = fma(a, w, *o));
            }
            return;
        };
        let (p, q, r, s) = (row(i), row(j), row(k), row(l));
        for (((o, p), q), (r, s)) in out.iter_mut().zip(p).zip(q).zip(r.iter().zip(s)) {
            *o = fma(a, *p, fma(b, *q, fma(c, *r, fma(d, *s, *o))));
        }
    }
}

impl Net {
    /// Checks that the layers fit together and the game.
    pub fn new(trunk: Vec<Layer>, pi: Layer, v: Layer) -> Result<Self, String> {
        let mut width = obs_dim();
        for l in &trunk {
            if l.inputs() != width {
                return Err(format!("a layer has {} inputs, not {width}", l.inputs()));
            }
            width = l.b.len();
        }
        if trunk.is_empty() || pi.inputs() != width || v.inputs() != width || (pi.b.len(), v.b.len()) != (HEAD, 1) {
            return Err("the heads don't fit the trunk or the game".into());
        }
        Ok(Net { trunk, pi, v })
    }

    /// The value for the seat to act. The legal actions are left in `x.moves` with their
    /// logits.
    pub fn eval(&self, s: &State, x: &mut Scratch) -> f32 {
        let Scratch { obs, h, next, moves } = x;
        obs.resize(obs_dim(), 0.0);
        observe(s, s.seat(), [0, 0], obs);
        for (i, l) in self.trunk.iter().enumerate() {
            l.run(if i == 0 { obs } else { h }, 0..l.b.len(), next);
            next.iter_mut().for_each(|x| *x = x.max(0.0));
            std::mem::swap(h, next);
        }
        self.v.run(h, 0..1, next);
        let value = next[0];
        moves.clear();
        if s.hand == NOTHING {
            self.pi.run(h, 0..FIRST_PLACE, next);
            s.each_legal(|a| moves.push((a as u16, next[a])));
            return value;
        }
        self.pi.run(h, FIRST_PLACE..HEAD, next);
        let (fill, rest) = next.split_at(CELLS);
        let (touch, weight) = rest.split_at(CELLS);
        let (filled, mut f) = (s.filled[s.seat()], [0.0; FACTS]);
        let before = Facts::of(filled);
        for (i, x) in PIECES[s.hand as usize].places.iter().enumerate() {
            if x.mask & filled != 0 {
                continue;
            }
            place_facts(&before, filled, x, &mut f);
            let cells: f32 = x.cells.iter().map(|&c| fill[c as usize]).sum();
            // only cells that are open: the others are what `f` calls touching
            let rim: f32 = x.rim_cells.iter().filter(|&&c| filled & crate::patches::bit(c as usize) == 0)
                .map(|&c| touch[c as usize]).sum();
            let facts: f32 = f.iter().zip(weight).map(|(a, b)| a * b).sum();
            moves.push(((FIRST_PLACE + i) as u16, cells + rim + facts));
        }
        value
    }
}
