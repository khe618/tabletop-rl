//! `VecEnv`: many games behind one numpy-friendly Python object, with the methods
//! and meaning of `wonders_core.VecEnv`. At the start of a game all seats choose at once:
//! their actions are kept until the last one is in. A finished game stays finished until `reset`.

use numpy::{PyArray1, PyArrayMethods, PyReadwriteArray2, PyUntypedArrayMethods};
use pyo3::exceptions::{PyIndexError, PyValueError};
use pyo3::prelude::*;
use pyo3::types::PyDict;

use crate::bots::{self, Bot, BOT_NAMES};
use crate::data::{map, DRAW_TICKETS};
use crate::obs::{observe, OBS_DIM};
use crate::rng::Rng;
use crate::state::{Phase, State, N};

fn verr(s: impl Into<String>) -> PyErr {
    PyValueError::new_err(s.into())
}

/// Index arrays: any 1-D integer sequence (numpy int64 arrays, lists).
fn idx_vec(obj: &Bound<'_, PyAny>) -> PyResult<Vec<i64>> {
    match obj.cast::<PyArray1<i64>>() {
        Ok(a) => a.to_vec().map_err(|e| verr(e.to_string())),
        Err(_) => obj.extract(),
    }
}

fn fits(shape: &[usize], rows: usize, cols: usize) -> PyResult<()> {
    if shape[1] == cols && shape[0] >= rows {
        return Ok(());
    }
    Err(verr(format!("buffer shape {shape:?}, need ({rows}+, {cols})")))
}

struct Slot {
    g: State,
    seed: u64,
    /// What each seat chose, of those that choose at once.
    staged: [Option<u16>; N],
    history: Vec<Vec<(u8, u16)>>,
    /// The share of turns on which a seat can only draw tickets, while it has trains for them (training only).
    nudge: f64,
}

impl Slot {
    fn new(seed: u64, nudge: f64) -> Self {
        Slot { g: State::deal(seed), seed, staged: [None; N], history: Vec::new(), nudge }
    }

    fn legal(&self, p: usize, m: &mut [bool]) {
        self.g.legal(p, m);
        if self.nudge > 0.0 && self.g.phase == Phase::Turn && m[DRAW_TICKETS] && self.g.final_turns.is_none()
            && self.g.seats[p].trains >= 12
        {
            let mut rng = Rng(self.seed ^ (self.history.len() as u64) << 40);
            rng.next();
            if (rng.next() >> 11) as f64 / (1u64 << 53) as f64 <= self.nudge {
                m.fill(false);
                m[DRAW_TICKETS] = true;
            }
        }
    }

    fn acts(&self, p: usize) -> bool {
        self.g.acts(p) && self.staged[p].is_none()
    }

    /// One action; an error changes nothing.
    fn step(&mut self, p: usize, a: i64, m: &mut Vec<bool>) -> Result<(), String> {
        if !self.acts(p) {
            return Err(format!("seat {p} is not to act"));
        }
        m.clear();
        m.resize(map().n_actions(), false);
        self.legal(p, m);
        let a = usize::try_from(a).ok().filter(|&a| m.get(a) == Some(&true)).ok_or(format!("illegal action {a} for seat {p}"))?;
        if self.g.phase != Phase::Setup {
            self.g.play(a);
            self.history.push(vec![(p as u8, a as u16)]);
            return Ok(());
        }
        self.staged[p] = Some(a as u16);
        if let [Some(x), Some(y), Some(z)] = self.staged {
            self.staged = [None; N];
            self.g.setup([x, y, z].map(|a| a as usize));
            self.history.push(vec![(0, x), (1, y), (2, z)]);
        }
        Ok(())
    }
}

#[pyclass(module = "ttr_core")]
pub struct VecEnv {
    slots: Vec<Slot>,
    margin_coef: f64,
    margin_clip: f64,
    nudge: f64,
}

impl VecEnv {
    fn slot(&self, e: i64) -> PyResult<&Slot> {
        let slot = usize::try_from(e).ok().and_then(|e| self.slots.get(e));
        slot.ok_or_else(|| PyIndexError::new_err(format!("env id {e} out of range")))
    }

    /// Both lists, checked: same length, known slots and seats.
    fn pairs(&self, envs: &Bound<'_, PyAny>, seats: &Bound<'_, PyAny>) -> PyResult<Vec<(usize, usize)>> {
        let (envs, seats) = (idx_vec(envs)?, idx_vec(seats)?);
        if envs.len() != seats.len() {
            return Err(verr("env_ids and seats differ in length"));
        }
        let one = |(&e, &p): (&i64, &i64)| {
            self.slot(e)?;
            if !(0..N as i64).contains(&p) {
                return Err(PyIndexError::new_err(format!("seat {p} out of range")));
            }
            Ok((e as usize, p as usize))
        };
        envs.iter().zip(&seats).map(one).collect()
    }
}

#[pymethods]
impl VecEnv {
    /// `n_envs` games; game `i` starts from seed `seed + i`.
    #[new]
    #[pyo3(signature = (n_envs, seed, margin_coef, margin_clip, nudge = 0.0))]
    fn new(n_envs: usize, seed: u64, margin_coef: f64, margin_clip: f64, nudge: f64) -> Self {
        let slots = (0..n_envs).map(|i| Slot::new(seed.wrapping_add(i as u64), nudge)).collect();
        VecEnv { slots, margin_coef, margin_clip, nudge }
    }

    /// Start a new game in slot `env_id`, dealt from `seed`.
    fn reset(&mut self, env_id: i64, seed: u64) -> PyResult<()> {
        self.slot(env_id)?;
        self.slots[env_id as usize] = Slot::new(seed, self.nudge);
        Ok(())
    }

    /// Copy game `src_env` of `src` into slots `env_ids`, each with everything `seat`
    /// can't see redealt from its own seed. The copies have no history or seed of their
    /// own, so they can't be exported as logs.
    fn fork(&mut self, src: PyRef<'_, VecEnv>, src_env: i64, seat: usize, env_ids: &Bound<'_, PyAny>,
            seeds: &Bound<'_, PyAny>) -> PyResult<()> {
        let (ids, seeds) = (idx_vec(env_ids)?, idx_vec(seeds)?);
        if ids.len() != seeds.len() || seat >= N {
            return Err(verr("env_ids and seeds differ in length, or the seat is out of range"));
        }
        let from = src.slot(src_env)?;
        for (&e, &sd) in ids.iter().zip(&seeds) {
            self.slot(e)?;
            let mut g = from.g.clone();
            g.redeal(seat, sd as u64);
            self.slots[e as usize] = Slot { g, seed: 0, staged: [None; N], history: Vec::new(), nudge: 0.0 };
        }
        Ok(())
    }

    /// (env_ids, seats): every seat that must choose now, in every game that isn't over (int64).
    fn to_act<'py>(&self, py: Python<'py>) -> (Bound<'py, PyArray1<i64>>, Bound<'py, PyArray1<i64>>) {
        let all = self.slots.iter().enumerate().flat_map(|(i, s)| (0..N).filter(|&p| s.acts(p)).map(move |p| (i as i64, p as i64)));
        let (e, p): (Vec<i64>, Vec<i64>) = all.unzip();
        (PyArray1::from_vec(py, e), PyArray1::from_vec(py, p))
    }

    /// Write the observation of each (env, seat) into row i of `buf`
    /// (float32, C-contiguous, shape (>= k, OBS_DIM)).
    fn observe_into(&self, py: Python<'_>, mut buf: PyReadwriteArray2<'_, f32>, env_ids: &Bound<'_, PyAny>,
                    seats: &Bound<'_, PyAny>) -> PyResult<()> {
        let pairs = self.pairs(env_ids, seats)?;
        fits(buf.shape(), pairs.len(), OBS_DIM)?;
        let out = buf.as_slice_mut().map_err(|_| verr("buffer must be C-contiguous"))?;
        let slots = &self.slots;
        py.detach(|| {
            for (row, &(e, p)) in out.chunks_exact_mut(OBS_DIM).zip(&pairs) {
                observe(&slots[e].g, p, row);
            }
        });
        Ok(())
    }

    /// Write the legal mask of each (env, seat) into row i of `buf` (bool,
    /// C-contiguous, shape (>= k, N_ACTIONS)): all False if that seat isn't to act.
    fn masks_into(&self, py: Python<'_>, mut buf: PyReadwriteArray2<'_, bool>, env_ids: &Bound<'_, PyAny>,
                  seats: &Bound<'_, PyAny>) -> PyResult<()> {
        let pairs = self.pairs(env_ids, seats)?;
        let n = map().n_actions();
        fits(buf.shape(), pairs.len(), n)?;
        let out = buf.as_slice_mut().map_err(|_| verr("buffer must be C-contiguous"))?;
        let slots = &self.slots;
        py.detach(|| {
            for (row, &(e, p)) in out.chunks_exact_mut(n).zip(&pairs) {
                row.fill(false);
                if slots[e].acts(p) {
                    slots[e].legal(p, row);
                }
            }
        });
        Ok(())
    }

    /// Play one action per (env, seat). Returns the ids (int64) of the games that
    /// finished. ValueError if a seat isn't to act or its action is illegal: that
    /// game doesn't change, and those earlier in the batch have moved on.
    fn step<'py>(&mut self, py: Python<'py>, env_ids: &Bound<'_, PyAny>, seats: &Bound<'_, PyAny>,
                 actions: &Bound<'_, PyAny>) -> PyResult<Bound<'py, PyArray1<i64>>> {
        let (pairs, acts) = (self.pairs(env_ids, seats)?, idx_vec(actions)?);
        if acts.len() != pairs.len() {
            return Err(verr("actions and env_ids differ in length"));
        }
        let slots = &mut self.slots;
        let res: Result<Vec<i64>, String> = py.detach(|| {
            let (mut finished, mut m) = (Vec::new(), Vec::new());
            for (&(e, p), &a) in pairs.iter().zip(&acts) {
                let s = &mut slots[e];
                s.step(p, a, &mut m).map_err(|m| format!("env {e}: {m}"))?;
                if s.g.is_over() {
                    finished.push(e as i64);
                }
            }
            Ok(finished)
        });
        Ok(PyArray1::from_vec(py, res.map_err(verr)?))
    }

    /// Whether each game (all of them if `env_ids` is None) is over (bool array).
    #[pyo3(signature = (env_ids = None))]
    fn done<'py>(&self, py: Python<'py>, env_ids: Option<&Bound<'_, PyAny>>) -> PyResult<Bound<'py, PyArray1<bool>>> {
        let v: Vec<bool> = match env_ids {
            None => self.slots.iter().map(|s| s.g.is_over()).collect(),
            Some(ids) => idx_vec(ids)?.iter().map(|&e| Ok(self.slot(e)?.g.is_over())).collect::<PyResult<_>>()?,
        };
        Ok(PyArray1::from_vec(py, v))
    }

    /// Final reward per seat (float32).
    fn rewards<'py>(&self, py: Python<'py>, env_id: i64) -> PyResult<Bound<'py, PyArray1<f32>>> {
        let r = self.slot(env_id)?.g.rewards(self.margin_coef, self.margin_clip);
        Ok(PyArray1::from_slice(py, &r))
    }

    /// Points per seat, as `State.scores()` in Python.
    fn scores<'py>(&self, py: Python<'py>, env_id: i64) -> PyResult<Vec<Bound<'py, PyDict>>> {
        let one = |x: &crate::state::Score| {
            let d = PyDict::new(py);
            d.set_item("routes", x.routes)?;
            d.set_item("tickets", x.tickets)?;
            d.set_item("missed", x.missed)?;
            d.set_item("path", x.path)?;
            d.set_item("total", x.total())?;
            Ok(d)
        };
        self.slot(env_id)?.g.scores().iter().map(one).collect()
    }

    /// Every step so far: its (seat, action) pairs.
    fn history(&self, env_id: i64) -> PyResult<Vec<Vec<(u8, u16)>>> {
        Ok(self.slot(env_id)?.history.clone())
    }

    /// The seed slot `env_id` was last dealt from.
    fn seed(&self, env_id: i64) -> PyResult<u64> {
        Ok(self.slot(env_id)?.seed)
    }

    /// The actions a scripted bot (``BOT_NAMES``) chooses for each (env, seat)
    /// (int64). Plays nothing.
    fn bot_act<'py>(&self, py: Python<'py>, env_ids: &Bound<'_, PyAny>, seats: &Bound<'_, PyAny>, bot: &str,
                    seed: u64) -> PyResult<Bound<'py, PyArray1<i64>>> {
        let bot = Bot::parse(bot).ok_or_else(|| verr(format!("unknown bot {bot:?}; choose from {BOT_NAMES:?}")))?;
        let pairs = self.pairs(env_ids, seats)?;
        if let Some((e, p)) = pairs.iter().find(|&&(e, p)| !self.slots[e].acts(p)) {
            return Err(verr(format!("env {e}: seat {p} is not to act")));
        }
        let slots = &self.slots;
        let out: Vec<i64> = py.detach(|| {
            let (mut rng, mut m) = (Rng(seed), Vec::new());
            let one = |&(e, p): &(usize, usize)| {
                m.clear();
                m.resize(map().n_actions(), false);
                slots[e].legal(p, &mut m);
                bots::act(bot, &slots[e].g, p, &mut m, &mut rng) as i64
            };
            pairs.iter().map(one).collect()
        });
        Ok(PyArray1::from_vec(py, out))
    }
}
