//! The Python module: one game at a time, with answers by name. Batches and
//! observations will be separate.

use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::PyDict;

use crate::answer::{self, Mask, N_ANSWERS};
use crate::data::{data, FOODS};
use crate::json;
use crate::rng::Rng;
use crate::score::CATEGORIES;
use crate::sim;
use crate::state::{State, NONE};
use crate::turn::{Decision, KINDS};

fn verr(s: impl Into<String>) -> PyErr {
    PyValueError::new_err(s.into())
}

fn answer_names(m: Mask) -> Vec<String> {
    m.iter().map(answer::name).collect()
}

fn decision<'py>(py: Python<'py>, d: Decision) -> PyResult<Bound<'py, PyDict>> {
    let out = PyDict::new(py);
    out.set_item("seat", d.seat)?;
    out.set_item("kind", KINDS[d.kind as usize])?;
    out.set_item("bird", (d.bird != NONE).then(|| data().birds[d.bird as usize].id.as_str()))?;
    out.set_item("place", (d.slot != NONE).then(|| answer::name(answer::PLACE + d.slot)))?;
    out.set_item("owner", d.owner)?;
    out.set_item("n", d.n)?;
    Ok(out)
}

#[pyclass(module = "wingspan_core")]
#[derive(Clone)]
pub struct Game {
    pub s: State,
}

#[pymethods]
impl Game {
    #[new]
    #[pyo3(signature = (seed, strong_birds = false))]
    fn new(seed: u64, strong_birds: bool) -> Self {
        Game { s: State::deal(seed, strong_birds) }
    }

    /// A position at the start of a turn, from JSON (see `json.rs`).
    #[staticmethod]
    fn from_state(text: &str) -> PyResult<Self> {
        let v = serde_json::from_str(text).map_err(|e| verr(e.to_string()))?;
        Ok(Game { s: json::from_json(&v).map_err(verr)? })
    }

    /// Everything, hidden cards included, as JSON.
    fn state(&self) -> String {
        json::to_json(&self.s).to_string()
    }

    fn copy(&self) -> Self {
        self.clone()
    }

    /// The question to answer next (None when the game is over), or with `seat`
    /// the one waiting for that seat: both have one during setup.
    #[pyo3(signature = (seat = None))]
    fn current<'py>(&self, py: Python<'py>, seat: Option<u8>) -> PyResult<Option<Bound<'py, PyDict>>> {
        let d = match seat {
            Some(p) if p > 1 => return Err(verr("seat out of range")),
            Some(p) => self.s.pending(p),
            None => self.s.current(),
        };
        d.map(|d| decision(py, d)).transpose()
    }

    /// Names of the legal answers to `current(seat)`.
    #[pyo3(signature = (seat = None))]
    fn legal(&self, seat: Option<u8>) -> PyResult<Vec<String>> {
        match seat {
            Some(p) if p > 1 => Err(verr("seat out of range")),
            Some(p) => Ok(answer_names(self.s.legal_for(p))),
            None => Ok(answer_names(self.s.legal())),
        }
    }

    /// Answer `current(seat)`, by name. ValueError and no change if it isn't legal.
    #[pyo3(signature = (answer, seat = None))]
    fn apply(&mut self, answer: &str, seat: Option<u8>) -> PyResult<()> {
        let a = answer::parse(answer).ok_or_else(|| verr(format!("unknown answer {answer:?}")))?;
        match seat {
            Some(p) => self.s.apply_for(p, a),
            None => self.s.apply(a),
        }
        .map_err(verr)
    }

    #[getter]
    fn done(&self) -> bool {
        self.s.is_over()
    }

    /// Points by category and in total, for each seat.
    fn scores<'py>(&self, py: Python<'py>) -> PyResult<Vec<Bound<'py, PyDict>>> {
        let one = |p: u8| {
            let d = PyDict::new(py);
            for (k, v) in CATEGORIES.iter().zip(self.s.score(p)) {
                d.set_item(*k, v)?;
            }
            d.set_item("total", self.s.total(p))?;
            Ok(d)
        };
        (0..2).map(one).collect()
    }

    /// The seats that win; both if the tie-break ties too.
    fn winners(&self) -> Vec<usize> {
        let w = self.s.winners();
        (0..2).filter(|&p| w[p]).collect()
    }

    /// Cards whose place `seat` can't know.
    fn unseen_by(&self, seat: u8) -> PyResult<Vec<&'static str>> {
        if seat > 1 {
            return Err(verr("seat out of range"));
        }
        Ok(self.s.unseen_by(seat).iter().map(|b| data().birds[b as usize].id.as_str()).collect())
    }

    /// Answer at random to the end; returns the number of questions asked.
    fn play_random(&mut self, seed: u64) -> u32 {
        sim::play_random(&mut self.s, &mut Rng::new(seed))
    }
}

/// `n` random games in Rust: (questions asked, the most in one game).
#[pyfunction]
#[pyo3(signature = (n, seed = 0, strong_birds = false))]
fn simulate_random(py: Python<'_>, n: usize, seed: u64, strong_birds: bool) -> (u64, u32) {
    py.detach(|| {
        let mut rng = Rng::new(seed);
        let (mut all, mut most) = (0, 0);
        for _ in 0..n {
            let k = sim::play_random(&mut State::deal(rng.next_u64(), strong_birds), &mut rng);
            all += k as u64;
            most = most.max(k);
        }
        (all, most)
    })
}

#[pymodule]
fn wingspan_core(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_class::<Game>()?;
    m.add_function(wrap_pyfunction!(simulate_random, m)?)?;
    m.add("N_ANSWERS", N_ANSWERS)?;
    m.add("ANSWERS", (0..N_ANSWERS as u8).map(answer::name).collect::<Vec<_>>())?;
    m.add("DECISIONS", KINDS.to_vec())?;
    m.add("FOODS", FOODS.to_vec())?;
    Ok(())
}
