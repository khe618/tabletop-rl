//! The trainer's network (`tabletop_rl/rl/npolicy.py`: a plain ReLU trunk, a policy head and
//! a value head), one position at a time. The observation is mostly zeros and so is half of
//! what ReLU lets through, so every layer adds up only the rows of its nonzero inputs.
//!
//! It may come with a second, smaller network that knows only the positions between two rounds,
//! where the search stops and has to believe what it is told (`tabletop_rl/games/azul/between.py`).

pub struct Layer {
    /// (inputs, outputs), row by row.
    pub w: Vec<f32>,
    pub b: Vec<f32>,
}

pub struct Net {
    pub trunk: Vec<Layer>,
    pub pi: Layer,
    pub v: Layer,
    pub between: Option<Between>,
}

/// Values of a position between rounds, for each seat that it can be seen from.
pub struct Between {
    pub trunk: Vec<Layer>,
    pub v: Layer,
    /// Added to the first layer's bias when the `k`-th seat after the one to act is looking.
    pub seat: Vec<Vec<f32>>,
}

/// Room for one position's numbers, to be used again and again.
#[derive(Default)]
pub struct Scratch {
    h: Vec<f32>,
    next: Vec<f32>,
    pub logits: Vec<f32>,
    pub values: Vec<f32>,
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

    fn run(&self, x: &[f32], out: &mut Vec<f32>) {
        assert_eq!(x.len(), self.inputs());
        out.clear();
        out.extend_from_slice(&self.b);
        #[cfg(target_arch = "x86_64")]
        if is_x86_feature_detected!("avx2") && is_x86_feature_detected!("fma") {
            // SAFETY: the processor has just been asked.
            return unsafe { add_rows_fma(x, &self.w, out) };
        }
        add_rows(x, &self.w, out, |a, b, c| a * b + c);
    }
}

#[cfg(target_arch = "x86_64")]
#[target_feature(enable = "avx2,fma")]
unsafe fn add_rows_fma(x: &[f32], w: &[f32], out: &mut [f32]) {
    add_rows(x, w, out, |a, b, c| f32::mul_add(a, b, c));
}

/// `out += x @ w`, four nonzero inputs at a time.
#[inline(always)]
fn add_rows(x: &[f32], w: &[f32], out: &mut [f32], fma: impl Fn(f32, f32, f32) -> f32 + Copy) {
    let n = out.len();
    let row = |i: usize| &w[i * n..(i + 1) * n];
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

/// The width of what comes out of `trunk`, if its layers fit together.
fn width(trunk: &[Layer]) -> Result<usize, String> {
    let mut width = trunk.first().ok_or("no layers")?.inputs();
    for l in trunk {
        if l.inputs() != width {
            return Err("the layers don't fit together".into());
        }
        width = l.b.len();
    }
    Ok(width)
}

impl Between {
    pub fn new(trunk: Vec<Layer>, v: Layer, seat: Vec<Vec<f32>>) -> Result<Self, String> {
        if v.inputs() != width(&trunk)? {
            return Err("the head doesn't fit the trunk".into());
        }
        if seat.iter().any(|s| s.len() != trunk[0].b.len()) {
            return Err("the seats don't fit the first layer".into());
        }
        Ok(Between { trunk, v, seat })
    }

    /// The values are left in `s`, those of the seat that looks first.
    pub fn eval(&self, obs: &[f32], k: usize, s: &mut Scratch) {
        let Scratch { h, next, values, .. } = s;
        for (i, l) in self.trunk.iter().enumerate() {
            l.run(if i == 0 { obs } else { h }, next);
            if i == 0 {
                next.iter_mut().zip(&self.seat[k]).for_each(|(x, b)| *x += b);
            }
            next.iter_mut().for_each(|x| *x = x.max(0.0));
            std::mem::swap(h, next);
        }
        self.v.run(h, values);
    }
}

impl Net {
    /// Checks that the layers fit together.
    pub fn new(trunk: Vec<Layer>, pi: Layer, v: Layer) -> Result<Self, String> {
        let width = width(&trunk)?;
        if pi.inputs() != width || v.inputs() != width {
            return Err("the heads don't fit the trunk".into());
        }
        Ok(Net { trunk, pi, v, between: None })
    }

    pub fn inputs(&self) -> usize {
        self.trunk[0].inputs()
    }

    /// The value head's numbers are left in `s`, and the logits of all actions, legal or not,
    /// if asked for.
    pub fn eval(&self, obs: &[f32], s: &mut Scratch, policy: bool) {
        let Scratch { h, next, logits, values } = s;
        for (i, l) in self.trunk.iter().enumerate() {
            l.run(if i == 0 { obs } else { h }, next);
            next.iter_mut().for_each(|x| *x = x.max(0.0));
            std::mem::swap(h, next);
        }
        if policy {
            self.pi.run(h, logits);
        }
        self.v.run(h, values);
    }
}
