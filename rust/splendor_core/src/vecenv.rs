//! `VecEnv`: many games behind one numpy-friendly Python object, with the methods
//! and meaning of `wonders_core.VecEnv`. One seat acts at a time, so `step` plays
//! every action at once. A finished game stays finished until `reset`.

use numpy::{PyArray1, PyArrayMethods, PyReadwriteArray2, PyUntypedArrayMethods};
use pyo3::exceptions::{PyIndexError, PyValueError};
use pyo3::prelude::*;
use pyo3::types::PyDict;

use crate::bots::{self, Bot, Rng, BOT_NAMES};
use crate::obs::{obs_dim, observe};
use crate::state::{has, State, MAX_SEATS, NOBLE_POINTS, N_ACTIONS};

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
    history: Vec<(u8, u8)>,
}

impl Slot {
    fn new(seed: u64, n: usize) -> Self {
        Slot { g: State::deal(seed, n), seed, history: Vec::new() }
    }
}

#[pyclass(module = "splendor_core")]
pub struct VecEnv {
    slots: Vec<Slot>,
    n_players: usize,
    margin_coef: f64,
    margin_clip: f64,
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
            if !(0..self.n_players as i64).contains(&p) {
                return Err(PyIndexError::new_err(format!("seat {p} out of range")));
            }
            Ok((e as usize, p as usize))
        };
        envs.iter().zip(&seats).map(one).collect()
    }
}

#[pymethods]
impl VecEnv {
    /// `n_envs` games of `n_players` (2 to 4); game `i` starts from seed `seed + i`.
    #[new]
    #[pyo3(signature = (n_envs, seed, margin_coef, margin_clip, n_players = 3))]
    fn new(n_envs: usize, seed: u64, margin_coef: f64, margin_clip: f64, n_players: usize) -> PyResult<Self> {
        if !(2..=MAX_SEATS).contains(&n_players) {
            return Err(verr("Splendor is for 2 to 4 players"));
        }
        let slots = (0..n_envs).map(|i| Slot::new(seed.wrapping_add(i as u64), n_players)).collect();
        Ok(VecEnv { slots, n_players, margin_coef, margin_clip })
    }

    /// Start a new game in slot `env_id`, dealt from `seed`.
    fn reset(&mut self, env_id: i64, seed: u64) -> PyResult<()> {
        self.slot(env_id)?;
        self.slots[env_id as usize] = Slot::new(seed, self.n_players);
        Ok(())
    }

    /// Copy game `src_env` of `src` into slots `env_ids`, each with everything `seat`
    /// can't see redealt from its own seed. The copies have no history or seed of their
    /// own, so they can't be exported as logs.
    fn fork(&mut self, src: PyRef<'_, VecEnv>, src_env: i64, seat: usize, env_ids: &Bound<'_, PyAny>,
            seeds: &Bound<'_, PyAny>) -> PyResult<()> {
        let (ids, seeds) = (idx_vec(env_ids)?, idx_vec(seeds)?);
        if ids.len() != seeds.len() || seat >= self.n_players || src.n_players != self.n_players {
            return Err(verr("env_ids and seeds differ in length, the seat is out of range, or the games have other numbers of players"));
        }
        let from = src.slot(src_env)?;
        for (&e, &sd) in ids.iter().zip(&seeds) {
            self.slot(e)?;
            let mut g = from.g.clone();
            g.redeal(seat, &mut Rng(sd as u64));
            self.slots[e as usize] = Slot { g, seed: 0, history: Vec::new() };
        }
        Ok(())
    }

    /// (env_ids, seats): the seat to act in every game that isn't over (int64).
    fn to_act<'py>(&self, py: Python<'py>) -> (Bound<'py, PyArray1<i64>>, Bound<'py, PyArray1<i64>>) {
        let on = self.slots.iter().enumerate().filter(|x| !x.1.g.is_over());
        let (e, p): (Vec<i64>, Vec<i64>) = on.map(|(i, s)| (i as i64, s.g.turn as i64)).unzip();
        (PyArray1::from_vec(py, e), PyArray1::from_vec(py, p))
    }

    /// Write the observation of each (env, seat) into row i of `buf`
    /// (float32, C-contiguous, shape (>= k, obs_dim(n_players))).
    fn observe_into(&self, py: Python<'_>, mut buf: PyReadwriteArray2<'_, f32>, env_ids: &Bound<'_, PyAny>,
                    seats: &Bound<'_, PyAny>) -> PyResult<()> {
        let pairs = self.pairs(env_ids, seats)?;
        let dim = obs_dim(self.n_players);
        fits(buf.shape(), pairs.len(), dim)?;
        let out = buf.as_slice_mut().map_err(|_| verr("buffer must be C-contiguous"))?;
        let slots = &self.slots;
        py.detach(|| {
            for (row, &(e, p)) in out.chunks_exact_mut(dim).zip(&pairs) {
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
        fits(buf.shape(), pairs.len(), N_ACTIONS)?;
        let out = buf.as_slice_mut().map_err(|_| verr("buffer must be C-contiguous"))?;
        let slots = &self.slots;
        py.detach(|| {
            for (row, &(e, p)) in out.chunks_exact_mut(N_ACTIONS).zip(&pairs) {
                let g = &slots[e].g;
                let m = if p == g.turn { g.legal() } else { 0 };
                row.iter_mut().enumerate().for_each(|(a, x)| *x = has(m, a));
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
            let mut finished = Vec::new();
            for (&(e, p), &a) in pairs.iter().zip(&acts) {
                let s = &mut slots[e];
                s.g.step(p, usize::try_from(a).unwrap_or(N_ACTIONS)).map_err(|m| format!("env {e}: {m}"))?;
                s.history.push((p as u8, a as u8));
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
        let one = |q: &crate::state::Seat| {
            let (d, nobles) = (PyDict::new(py), NOBLE_POINTS * q.nobles);
            d.set_item("cards", q.points - nobles)?;
            d.set_item("nobles", nobles)?;
            d.set_item("total", q.points)?;
            d.set_item("bought", q.bought)?;
            Ok(d)
        };
        self.slot(env_id)?.g.seats().iter().map(one).collect()
    }

    /// Every (seat, action) so far.
    fn history(&self, env_id: i64) -> PyResult<Vec<(u8, u8)>> {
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
        if let Some((e, p)) = pairs.iter().find(|&&(e, p)| self.slots[e].g.is_over() || self.slots[e].g.turn != p) {
            return Err(verr(format!("env {e}: seat {p} is not to act")));
        }
        let slots = &self.slots;
        let out: Vec<i64> = py.detach(|| {
            let mut rng = Rng(seed);
            pairs.iter().map(|&(e, _)| bots::act(bot, &slots[e].g, &mut rng) as i64).collect()
        });
        Ok(PyArray1::from_vec(py, out))
    }
}
