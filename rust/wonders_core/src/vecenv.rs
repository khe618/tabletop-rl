//! `VecEnv`: N games of 7 Wonders behind one numpy-friendly Python object.
//!
//! It mirrors `SevenWondersEnv` (observation, legal mask, rewards, card
//! tracking) for many games at once, so the hot loop of a rollout never
//! touches a per-game Python object:
//!
//! ```python
//! env_ids, seats = venv.to_act()            # every seat that must decide now
//! venv.observe_into(obs[:k], env_ids, seats)
//! venv.masks_into(mask[:k], env_ids, seats)
//! venv.step(env_ids, seats, actions)        # returns the env ids that just finished
//! ```
//!
//! Simultaneous moves: `step` stages each (env, seat) action and applies an
//! env's joint action as soon as every seat in its `to_act()` has one (like
//! one `SevenWondersEnv.step({seat: action})`). Seats whose action is staged
//! drop out of `to_act()` until the env steps. A finished env stays finished
//! (no seat to act) until `reset(env_id, seed)`.

use pyo3::exceptions::{PyIndexError, PyValueError};
use pyo3::prelude::*;
use pyo3::types::PyDict;
use numpy::{PyArray1, PyArray2, PyReadwriteArray2, PyArrayMethods, PyUntypedArrayMethods};

use crate::bots::{self, Bot};
use crate::data::{data, SIDES};
use crate::game::{self, CATEGORIES};
use crate::obs::{self, Prev, Tracker};
use crate::rng::Rng;
use crate::Game;

fn verr(s: impl Into<String>) -> PyErr {
    PyValueError::new_err(s.into())
}

/// Index arrays: any 1-D integer sequence (numpy int64/int32 arrays, lists).
fn idx_vec(obj: &Bound<'_, PyAny>) -> PyResult<Vec<i64>> {
    if let Ok(a) = obj.cast::<PyArray1<i64>>() {
        return a.to_vec().map_err(|e| verr(e.to_string()));
    }
    if let Ok(a) = obj.cast::<PyArray1<i32>>() {
        return Ok(a.to_vec().map_err(|e| verr(e.to_string()))?.into_iter().map(|x| x as i64).collect());
    }
    obj.extract::<Vec<i64>>()
}

pub struct Slot {
    pub g: game::Game,
    trk: Tracker,
    seed: u64,
    staged: Vec<Option<u16>>,
    history: Vec<Vec<(u8, u16)>>,
}

impl Slot {
    fn waiting(&self, p: usize) -> bool {
        self.staged[p].is_none()
    }
}

#[pyclass(module = "wonders_core")]
pub struct VecEnv {
    slots: Vec<Slot>,
    n: usize,
    wonders: Option<Vec<u8>>,
    sides: Option<Vec<u8>>,
    margin_coef: f64,
    margin_clip: f64,
    mask_buf: Vec<u8>,
}

impl VecEnv {
    fn new_game(&self, seed: u64) -> PyResult<game::Game> {
        game::Game::new(seed, self.n, self.wonders.clone(), self.sides.clone()).map_err(verr)
    }

    fn slot(&self, e: i64) -> PyResult<&Slot> {
        usize::try_from(e).ok().and_then(|e| self.slots.get(e))
            .ok_or_else(|| PyIndexError::new_err(format!("env id {e} out of range")))
    }

    fn check_pairs(&self, envs: &[i64], seats: &[i64]) -> PyResult<()> {
        if envs.len() != seats.len() {
            return Err(verr("env_ids and seats differ in length"));
        }
        for (&e, &s) in envs.iter().zip(seats) {
            self.slot(e)?;
            if s < 0 || s as usize >= self.n {
                return Err(PyIndexError::new_err(format!("seat {s} out of range")));
            }
        }
        Ok(())
    }

    fn fresh_slot(&self, g: game::Game, seed: u64) -> Slot {
        Slot { trk: Tracker::new(self.n), seed, staged: vec![None; self.n], history: Vec::new(), g }
    }
}

#[pymethods]
impl VecEnv {
    /// `n_envs` games; game `i` starts from seed `seed + i`. `wonders` /
    /// `sides` fix the wonders for every game (like `SevenWondersEnv`);
    /// otherwise each game draws them from its seed with the Rust RNG.
    /// Rewards: placing +1/0/-1 (ties share) + `margin_coef * clip(own -
    /// best opponent, ±margin_clip)`.
    #[new]
    #[pyo3(signature = (n_envs, seed = 0, n_players = 3, wonders = None, sides = None,
                        margin_coef = 0.01, margin_clip = 20.0))]
    fn new(n_envs: usize, seed: u64, n_players: usize, wonders: Option<Vec<String>>,
           sides: Option<Vec<String>>, margin_coef: f64, margin_clip: f64) -> PyResult<Self> {
        if !(game::MIN_PLAYERS..=game::MAX_PLAYERS).contains(&n_players) {
            return Err(verr("n_players out of range"));
        }
        let d = data();
        let wonders = match wonders {
            Some(v) => Some(v.iter().map(|s| d.wonder_by_id.get(s).copied()
                .ok_or_else(|| verr(format!("unknown wonder id {s:?}")))).collect::<PyResult<Vec<u8>>>()?),
            None => None,
        };
        let sides = match sides {
            Some(v) => Some(v.iter().map(|s| SIDES.iter().position(|x| x == s).map(|i| i as u8)
                .ok_or_else(|| verr(format!("unknown side {s:?}")))).collect::<PyResult<Vec<u8>>>()?),
            None => None,
        };
        let mut v = VecEnv {
            slots: Vec::with_capacity(n_envs), n: n_players, wonders, sides, margin_coef, margin_clip,
            mask_buf: Vec::new(),
        };
        for i in 0..n_envs {
            let s = seed.wrapping_add(i as u64);
            let g = v.new_game(s)?;
            let slot = v.fresh_slot(g, s);
            v.slots.push(slot);
        }
        Ok(v)
    }

    #[getter]
    fn n_envs(&self) -> usize {
        self.slots.len()
    }
    #[getter]
    fn n_players(&self) -> usize {
        self.n
    }
    #[getter]
    fn obs_dim(&self) -> usize {
        obs::obs_dim(self.n)
    }
    #[getter]
    fn action_dim(&self) -> usize {
        game::action_size()
    }

    /// Start a new game in slot `env_id`, dealt from `seed`.
    fn reset(&mut self, env_id: i64, seed: u64) -> PyResult<()> {
        self.slot(env_id)?;
        let g = self.new_game(seed)?;
        self.slots[env_id as usize] = self.fresh_slot(g, seed);
        Ok(())
    }

    /// Put a Python ``State.to_dict()`` state in slot `env_id`. With
    /// `keep_tracking=False` (default) the card memory restarts empty, which
    /// is right only at the start of a game; `True` keeps it (tests use that
    /// to swap hidden information under the same history).
    #[pyo3(signature = (env_id, state, keep_tracking = false))]
    fn set_state(&mut self, env_id: i64, state: &Bound<'_, PyDict>, keep_tracking: bool) -> PyResult<()> {
        self.slot(env_id)?;
        let g = Game::from_state_dict(state)?.g;
        if g.n != self.n {
            return Err(verr(format!("a game for {} players in a VecEnv for {}", g.n, self.n)));
        }
        let seed = g.seed.unwrap_or(0) as u64;
        let s = &mut self.slots[env_id as usize];
        if keep_tracking {
            s.g = g;
            s.staged.iter_mut().for_each(|x| *x = None);
        } else {
            *s = Slot { trk: Tracker::new(self.n), seed, staged: vec![None; self.n], history: Vec::new(), g };
        }
        Ok(())
    }

    /// Copy game `src_env` of `src` into each slot of `env_ids`, redealing what
    /// `seat` can't see (`Tracker::redeal`). Slot `env_ids[i]` uses the deal of
    /// `seeds[i]`, so equal seeds give equal deals.
    fn fork(&mut self, src: PyRef<'_, VecEnv>, src_env: i64, seat: usize, env_ids: &Bound<'_, PyAny>,
            seeds: &Bound<'_, PyAny>) -> PyResult<()> {
        let (ids, seeds) = (idx_vec(env_ids)?, idx_vec(seeds)?);
        if ids.len() != seeds.len() || seat >= self.n {
            return Err(verr("env_ids and seeds differ in length, or the seat is out of range"));
        }
        if src.n != self.n {
            return Err(verr("the two VecEnvs differ in their number of players"));
        }
        let from = src.slot(src_env)?;
        for (&e, &sd) in ids.iter().zip(&seeds) {
            self.slot(e)?;
            let (mut g, mut trk) = (from.g.clone(), from.trk.clone());
            trk.redeal(&mut g, seat, &mut Rng::new(sd as u64));
            self.slots[e as usize] = Slot { g, trk, seed: 0, staged: vec![None; self.n], history: Vec::new() };
        }
        Ok(())
    }

    /// (env_ids, seats): int64 arrays of every seat that must act now and has
    /// no staged action, env by env, seats in decision order.
    fn to_act<'py>(&self, py: Python<'py>) -> (Bound<'py, PyArray1<i64>>, Bound<'py, PyArray1<i64>>) {
        let mut e = Vec::new();
        let mut s = Vec::new();
        for (i, slot) in self.slots.iter().enumerate() {
            for &p in &slot.g.players {
                if slot.waiting(p as usize) {
                    e.push(i as i64);
                    s.push(p as i64);
                }
            }
        }
        (PyArray1::from_vec(py, e), PyArray1::from_vec(py, s))
    }

    /// Write the observation of each (env, seat) into row i of `buf`
    /// (float32, C-contiguous, shape (>= k, obs_dim)).
    fn observe_into(&mut self, py: Python<'_>, mut buf: PyReadwriteArray2<'_, f32>,
                    env_ids: &Bound<'_, PyAny>, seats: &Bound<'_, PyAny>) -> PyResult<()> {
        let envs = idx_vec(env_ids)?;
        let seats = idx_vec(seats)?;
        self.check_pairs(&envs, &seats)?;
        let dim = obs::obs_dim(self.n);
        let shape = buf.shape().to_vec();
        if shape[1] != dim || shape[0] < envs.len() {
            return Err(verr(format!("buffer shape {shape:?}, need ({}+, {dim})", envs.len())));
        }
        let out = buf.as_slice_mut().map_err(|_| verr("buffer must be C-contiguous"))?;
        let slots = &self.slots;
        let mask = &mut self.mask_buf;
        py.detach(|| {
            for (i, (&e, &s)) in envs.iter().zip(&seats).enumerate() {
                let slot = &slots[e as usize];
                obs::observe(&slot.g, &slot.trk, s as usize, &mut out[i * dim..(i + 1) * dim], mask);
            }
        });
        Ok(())
    }

    /// Write the legal mask of each (env, seat) into row i of `buf` (bool or
    /// uint8, C-contiguous, shape (>= k, action_dim)).
    fn masks_into(&self, py: Python<'_>, buf: &Bound<'_, PyAny>, env_ids: &Bound<'_, PyAny>,
                  seats: &Bound<'_, PyAny>) -> PyResult<()> {
        let envs = idx_vec(env_ids)?;
        let seats = idx_vec(seats)?;
        self.check_pairs(&envs, &seats)?;
        let n_act = game::action_size();
        let slots = &self.slots;
        let fill = |out: &mut [u8]| {
            let mut idx = Vec::new();
            for (i, (&e, &s)) in envs.iter().zip(&seats).enumerate() {
                let row = &mut out[i * n_act..(i + 1) * n_act];
                row.iter_mut().for_each(|x| *x = 0);
                slots[e as usize].g.legal(s as usize, &mut idx);
                for &(a, _) in &idx {
                    row[a as usize] = 1;
                }
            }
        };
        macro_rules! go {
            ($t:ty, $o:ident => $conv:expr) => {{
                let mut a = buf.extract::<PyReadwriteArray2<'_, $t>>()?;
                let shape = a.shape().to_vec();
                if shape[1] != n_act || shape[0] < envs.len() {
                    return Err(verr(format!("buffer shape {shape:?}, need ({}+, {n_act})", envs.len())));
                }
                let $o = a.as_slice_mut().map_err(|_| verr("buffer must be C-contiguous"))?;
                let out: &mut [u8] = $conv;
                py.detach(|| fill(out));
                return Ok(());
            }};
        }
        if buf.cast::<PyArray2<bool>>().is_ok() {
            // bool is one byte holding 0 or 1, which is all `fill` writes
            go!(bool, o => unsafe { std::slice::from_raw_parts_mut(o.as_mut_ptr() as *mut u8, o.len()) });
        }
        if buf.cast::<PyArray2<u8>>().is_ok() {
            go!(u8, o => o);
        }
        Err(verr("mask buffer must be a 2-D bool or uint8 array"))
    }

    /// Observation of one seat (a new float32 array; for tests and tools).
    fn observe<'py>(&mut self, py: Python<'py>, env_id: i64, seat: usize) -> PyResult<Bound<'py, PyArray1<f32>>> {
        self.check_pairs(&[env_id], &[seat as i64])?;
        let mut out = vec![0f32; obs::obs_dim(self.n)];
        let s = &self.slots[env_id as usize];
        obs::observe(&s.g, &s.trk, seat, &mut out, &mut self.mask_buf);
        Ok(PyArray1::from_vec(py, out))
    }

    /// Legal mask of one seat (a new bool array).
    fn legal_mask<'py>(&self, py: Python<'py>, env_id: i64, seat: usize) -> PyResult<Bound<'py, PyArray1<bool>>> {
        self.check_pairs(&[env_id], &[seat as i64])?;
        let mut m = Vec::new();
        obs::legal_mask(&self.slots[env_id as usize].g, seat, &mut m);
        Ok(PyArray1::from_vec(py, m.into_iter().map(|x| x != 0).collect()))
    }

    /// Stage one action per (env, seat); every env whose pending seats all
    /// have an action steps. Returns the ids (int64) of envs that finished.
    /// ValueError on an unknown pair or an illegal joint action (that env's
    /// staged actions are dropped and it does not step; envs earlier in the
    /// batch have already stepped).
    fn step<'py>(&mut self, py: Python<'py>, env_ids: &Bound<'_, PyAny>, seats: &Bound<'_, PyAny>,
                 actions: &Bound<'_, PyAny>) -> PyResult<Bound<'py, PyArray1<i64>>> {
        let envs = idx_vec(env_ids)?;
        let seats = idx_vec(seats)?;
        let acts = idx_vec(actions)?;
        self.check_pairs(&envs, &seats)?;
        if acts.len() != envs.len() {
            return Err(verr("actions and env_ids differ in length"));
        }
        for (&e, &s) in envs.iter().zip(&seats) {
            let slot = &self.slots[e as usize];
            if !slot.g.players.contains(&(s as u8)) {
                return Err(verr(format!("env {e}: seat {s} is not to act")));
            }
        }
        let n_act = game::action_size() as i64;
        if let Some(a) = acts.iter().find(|&&a| a < 0 || a >= n_act) {
            return Err(verr(format!("action {a} out of range")));
        }
        let slots = &mut self.slots;
        let res: Result<Vec<i64>, String> = py.detach(|| {
            let mut touched = Vec::new();
            for ((&e, &s), &a) in envs.iter().zip(&seats).zip(&acts) {
                let slot = &mut slots[e as usize];
                slot.staged[s as usize] = Some(a as u16);
                touched.push(e as usize);
            }
            touched.sort_unstable();
            touched.dedup();
            let mut finished = Vec::new();
            let mut joint = Vec::new();
            for e in touched {
                let slot = &mut slots[e];
                if slot.g.is_terminal() || slot.g.players.iter().any(|&p| slot.staged[p as usize].is_none()) {
                    continue;
                }
                joint.clear();
                joint.extend(slot.g.players.iter().map(|&p| (p as usize, slot.staged[p as usize].unwrap() as usize)));
                slot.staged.iter_mut().for_each(|x| *x = None);
                let prev = Prev::of(&slot.g);
                slot.g.step(&joint).map_err(|m| format!("env {e}: {m}"))?;
                slot.history.push(joint.iter().map(|&(p, a)| (p as u8, a as u16)).collect());
                slot.trk.update(&prev, &slot.g);
                if slot.g.is_terminal() {
                    finished.push(e as i64);
                }
            }
            Ok(finished)
        });
        Ok(PyArray1::from_vec(py, res.map_err(verr)?))
    }

    /// Whether each env (all envs if `env_ids` is None) is finished (bool array).
    #[pyo3(signature = (env_ids = None))]
    fn done<'py>(&self, py: Python<'py>, env_ids: Option<&Bound<'_, PyAny>>) -> PyResult<Bound<'py, PyArray1<bool>>> {
        let v: Vec<bool> = match env_ids {
            None => self.slots.iter().map(|s| s.g.is_terminal()).collect(),
            Some(ids) => idx_vec(ids)?.iter().map(|&e| self.slot(e).map(|s| s.g.is_terminal()))
                .collect::<PyResult<_>>()?,
        };
        Ok(PyArray1::from_vec(py, v))
    }

    /// Terminal reward per seat (float32), as `SevenWondersEnv.rewards()`.
    fn rewards<'py>(&self, py: Python<'py>, env_id: i64) -> PyResult<Bound<'py, PyArray1<f32>>> {
        let s = self.slot(env_id)?;
        Ok(PyArray1::from_vec(py, obs::rewards(&s.g, self.margin_coef, self.margin_clip)))
    }

    /// Points per category plus total, per seat (Python ``score_breakdown``).
    fn scores<'py>(&self, py: Python<'py>, env_id: i64) -> PyResult<Vec<Bound<'py, PyDict>>> {
        let s = self.slot(env_id)?;
        let mut out = Vec::new();
        for b in s.g.score() {
            let d = PyDict::new(py);
            for (k, v) in CATEGORIES.iter().zip(b.0.iter()) {
                d.set_item(*k, *v)?;
            }
            d.set_item("total", b.total())?;
            out.push(d);
        }
        Ok(out)
    }

    /// The deal of the game in slot `env_id` (log v3 ``initial`` block).
    fn initial_deal<'py>(&self, py: Python<'py>, env_id: i64) -> PyResult<Bound<'py, PyDict>> {
        let s = self.slot(env_id)?;
        Game { g: s.g.clone() }.initial_deal(py)
    }

    /// Every joint action applied so far: one ``{seat: action_index}`` per decision.
    fn action_history(&self, env_id: i64) -> PyResult<Vec<std::collections::BTreeMap<usize, usize>>> {
        let s = self.slot(env_id)?;
        Ok(s.history.iter().map(|j| j.iter().map(|&(p, a)| (p as usize, a as usize)).collect()).collect())
    }

    /// The seed slot `env_id` was last reset with.
    fn seed(&self, env_id: i64) -> PyResult<u64> {
        Ok(self.slot(env_id)?.seed)
    }

    /// A copy of the game in slot `env_id` (a `wonders_core.Game`).
    fn game(&self, env_id: i64) -> PyResult<Game> {
        Ok(Game { g: self.slot(env_id)?.g.clone() })
    }

    /// Actions chosen by a scripted bot (``random``, ``greedy``, ``science``,
    /// ``military``, ``mixed``) for each (env, seat); int64 array. The bot's
    /// randomness comes from one RNG seeded with `seed` and consumed in row
    /// order. Does not stage or step anything.
    fn bot_act<'py>(&self, py: Python<'py>, env_ids: &Bound<'_, PyAny>, seats: &Bound<'_, PyAny>,
                    bot: &str, seed: u64) -> PyResult<Bound<'py, PyArray1<i64>>> {
        let b = Bot::parse(bot).ok_or_else(|| verr(format!("unknown bot {bot:?}; choose from {:?}", bots::BOT_NAMES)))?;
        let envs = idx_vec(env_ids)?;
        let seats = idx_vec(seats)?;
        self.check_pairs(&envs, &seats)?;
        for (&e, &s) in envs.iter().zip(&seats) {
            if !self.slots[e as usize].g.players.contains(&(s as u8)) {
                return Err(verr(format!("env {e}: seat {s} is not to act")));
            }
        }
        let slots = &self.slots;
        let out: Vec<i64> = py.detach(|| {
            let mut rng = Rng::new(seed);
            let mut sc = bots::Scratch::default();
            envs.iter().zip(&seats)
                .map(|(&e, &s)| bots::act(b, &slots[e as usize].g, s as usize, &mut rng, &mut sc).action as i64)
                .collect()
        });
        Ok(PyArray1::from_vec(py, out))
    }
}
