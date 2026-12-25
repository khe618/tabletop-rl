//! The value network: every feature through the same two layers, every empty place through
//! two of its own, the two sums beside the global numbers, three layers on top. Two outputs for the seat that just moved: its
//! expected placing (+1 first to -1 last) and its final margin over the best other
//! seat (in 50 points).

use std::collections::HashMap;

use crate::obs::{Encoded, F, G, H};

pub struct Layer {
    pub n_in: usize,
    pub n_out: usize,
    /// `w[i * n_out + o]`: a row per input.
    pub w: Vec<f32>,
    pub b: Vec<f32>,
}

impl Layer {
    fn run(&self, x: &[f32], out: &mut Vec<f32>, relu: bool) {
        out.clear();
        out.extend_from_slice(&self.b);
        for (&v, row) in x.iter().zip(self.w.chunks_exact(self.n_out)) {
            if v != 0.0 {
                for (o, w) in out.iter_mut().zip(row) {
                    *o += v * w;
                }
            }
        }
        if relu {
            out.iter_mut().for_each(|o| *o = o.max(0.0));
        }
    }
}

/// `token` and `place` two layers each, `head` three.
pub struct Net {
    pub token: Vec<Layer>,
    pub place: Vec<Layer>,
    pub head: Vec<Layer>,
}

/// Tokens already worked out: most don't change from one move to the next.
#[derive(Default)]
pub struct Cache {
    seen: HashMap<[u32; F], Vec<f32>>,
    places: HashMap<[u32; H], Vec<f32>>,
    a: Vec<f32>,
    b: Vec<f32>,
}

impl Cache {
    /// Forget everything: a cache belongs to one network.
    pub fn clear(&mut self) {
        self.seen.clear();
        self.places.clear();
    }
}

/// Add up what two layers make of each item, a tenth of each.
fn pool<const K: usize>(layers: &[Layer], items: &[[f32; K]], seen: &mut HashMap<[u32; K], Vec<f32>>,
                        a: &mut Vec<f32>, b: &mut Vec<f32>, out: &mut [f32]) {
    if seen.len() > 4000 {
        seen.clear();
    }
    for t in items {
        let h = seen.entry(t.map(f32::to_bits)).or_insert_with(|| {
            layers[0].run(t, a, true);
            layers[1].run(a, b, true);
            b.clone()
        });
        out.iter_mut().zip(h.iter()).for_each(|(s, v)| *s += v * 0.1);
    }
}

impl Net {
    pub fn new(layers: Vec<Layer>) -> Result<Net, String> {
        let mut l = layers.into_iter();
        let token: Vec<Layer> = l.by_ref().take(2).collect();
        let place: Vec<Layer> = l.by_ref().take(2).collect();
        let head: Vec<Layer> = l.collect();
        let ok = head.len() == 3 && token[0].n_in == F && token[1].n_in == token[0].n_out
            && place[0].n_in == H && place[1].n_in == place[0].n_out
            && head[0].n_in == G + token[1].n_out + place[1].n_out && head[1].n_in == head[0].n_out && head[2].n_in == head[1].n_out
            && head[2].n_out == 2
            && token.iter().chain(&place).chain(&head).all(|x| x.w.len() == x.n_in * x.n_out && x.b.len() == x.n_out);
        if ok { Ok(Net { token, place, head }) } else { Err("these weights don't fit the Carcassonne network".into()) }
    }

    /// (placing, margin) for one position.
    pub fn eval(&self, e: &Encoded, c: &mut Cache) -> (f32, f32) {
        let d = G + self.token[1].n_out;
        let mut x = vec![0.0f32; d + self.place[1].n_out];
        x[..G].copy_from_slice(&e.global);
        let (a, b) = (&mut c.a, &mut c.b);
        pool(&self.token, &e.tokens, &mut c.seen, a, b, &mut x[G..d]);
        pool(&self.place, &e.places, &mut c.places, a, b, &mut x[d..]);
        self.head[0].run(&x, &mut c.a, true);
        self.head[1].run(&c.a, &mut c.b, true);
        self.head[2].run(&c.b, &mut c.a, false);
        (c.a[0], c.a[1])
    }
}
