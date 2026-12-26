//! `VecEnv`: N games behind one numpy-friendly Python object, with the methods
//! and meaning of `wonders_core.VecEnv`:
//!
//! ```python
//! env_ids, seats = venv.to_act()            # every seat that must decide now
//! venv.observe_into(obs[:k], env_ids, seats)
//! venv.masks_into(mask[:k], env_ids, seats)
//! venv.step(env_ids, seats, actions)        # returns the env ids that just finished
//! ```
//!
//! Actions are the engine's fixed answers (`answer.rs`). One seat is asked at a
//! time, except in setup, where all are: `step` stages each action and goes on
//! once every seat asked in that game has one. A finished game stays finished
//! until `reset`.

use numpy::{PyArray1, PyArray2, PyArrayMethods, PyReadwriteArray2, PyUntypedArrayMethods};
use pyo3::exceptions::{PyIndexError, PyValueError};
use pyo3::prelude::*;
use pyo3::types::PyDict;

use crate::answer::{answers_for, Mask};
use crate::bots::{self, Bot, BOT_NAMES};
use crate::data::{N_BIRDS, N_BONUS};
use crate::json;
use crate::obs;
use crate::python::{players, score_dicts, Deck, Game};
use crate::rng::Rng;
use crate::state::{State, MAX_PLAYERS};

/// What `privileged_into` writes per row: the other seats' hands and bonus cards.
pub const PRIV_DIM: usize = N_BIRDS + N_BONUS;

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

/// Answer for every seat that is asked something, at once. Nothing changes if one is illegal.
pub fn joint_step(s: &mut State, actions: &[(u8, u8)]) -> Result<(), String> {
    if let Some(x) = actions.iter().find(|x| x.0 >= s.n) {
        return Err(format!("seat {} out of range", x.0));
    }
    for p in s.seats() {
        let given = actions.iter().filter(|x| x.0 == p).count();
        if given != usize::from(s.pending(p).is_some()) {
            return Err(format!("{given} actions for seat {p}, which is {}asked", if given > 0 { "not " } else { "" }));
        }
    }
    if let Some(&(p, a)) = actions.iter().find(|&&(p, a)| a as usize >= answers_for(s.n) || !s.legal_for(p).has(a)) {
        return Err(format!("illegal action {a} for seat {p}"));
    }
    // In setup no answer changes what another seat may do.
    actions.iter().try_for_each(|&(p, a)| s.apply_for(p, a))
}

fn write_mask(m: Mask, row: &mut [u8]) {
    row.fill(0);
    for (i, mut w) in m.0.into_iter().enumerate() {
        while w != 0 {
            row[64 * i + w.trailing_zeros() as usize] = 1;
            w &= w - 1;
        }
    }
}

struct Slot {
    g: State,
    seed: u64,
    staged: [Option<u8>; MAX_PLAYERS],
    history: Vec<Vec<(u8, u8)>>,
}

impl Slot {
    fn new(g: State, seed: u64) -> Self {
        Slot { g, seed, staged: [None; MAX_PLAYERS], history: Vec::new() }
    }
}

#[pyclass(module = "wingspan_core")]
pub struct VecEnv {
    slots: Vec<Slot>,
    n: u8,
    deck: Deck,
    margin_coef: f64,
    margin_clip: f64,
}

impl VecEnv {
    fn slot(&self, e: i64) -> PyResult<&Slot> {
        let slot = usize::try_from(e).ok().and_then(|e| self.slots.get(e));
        slot.ok_or_else(|| PyIndexError::new_err(format!("env id {e} out of range")))
    }

    /// Both lists, checked: same length, known slots and seats.
    fn pairs(&self, envs: &Bound<'_, PyAny>, seats: &Bound<'_, PyAny>) -> PyResult<Vec<(usize, u8)>> {
        let (envs, seats) = (idx_vec(envs)?, idx_vec(seats)?);
        if envs.len() != seats.len() {
            return Err(verr("env_ids and seats differ in length"));
        }
        let one = |(&e, &s): (&i64, &i64)| {
            self.slot(e)?;
            if !(0..self.n as i64).contains(&s) {
                return Err(PyIndexError::new_err(format!("seat {s} out of range")));
            }
            Ok((e as usize, s as u8))
        };
        envs.iter().zip(&seats).map(one).collect()
    }

    fn same_table(&self, g: &State) -> PyResult<()> {
        if g.n == self.n { Ok(()) } else { Err(verr(format!("a game of {}, not of {}", g.n, self.n))) }
    }

    fn asked(&self, pairs: &[(usize, u8)]) -> PyResult<()> {
        match pairs.iter().find(|&&(e, s)| self.slots[e].g.pending(s).is_none()) {
            Some((e, s)) => Err(verr(format!("env {e}: seat {s} is not to act"))),
            None => Ok(()),
        }
    }
}

fn fits(shape: &[usize], rows: usize, cols: usize) -> PyResult<()> {
    if shape[1] == cols && shape[0] >= rows {
        return Ok(());
    }
    Err(verr(format!("buffer shape {shape:?}, need ({rows}+, {cols})")))
}

#[pymethods]
impl VecEnv {
    /// `n_envs` games of `n_players`; game `i` starts from seed `seed + i`.
    /// `strong_birds`: True, False or "mix" (half of the seeds). Rewards: from +1 for
    /// the winner in even steps to -1 for the last, ties sharing, plus `margin_coef *
    /// clip(own - best other, ±margin_clip)`.
    #[new]
    #[pyo3(signature = (n_envs, seed = 0, strong_birds = Deck::Mix, margin_coef = 0.005, margin_clip = 40.0,
                        n_players = 2))]
    fn new(n_envs: usize, seed: u64, strong_birds: Deck, margin_coef: f64, margin_clip: f64, n_players: usize)
           -> PyResult<Self> {
        let n = players(n_players)?;
        let slot = |i: usize| {
            let s = seed.wrapping_add(i as u64);
            Slot::new(State::deal(n, s, strong_birds.strong(s)), s)
        };
        Ok(VecEnv { slots: (0..n_envs).map(slot).collect(), n, deck: strong_birds, margin_coef, margin_clip })
    }

    #[getter]
    fn n_envs(&self) -> usize {
        self.slots.len()
    }
    #[getter]
    fn n_players(&self) -> usize {
        self.n as usize
    }
    #[getter]
    fn obs_dim(&self) -> usize {
        obs::obs_dim(self.n)
    }
    #[getter]
    fn action_dim(&self) -> usize {
        answers_for(self.n)
    }

    /// Start a new game in slot `env_id`, dealt from `seed`.
    fn reset(&mut self, env_id: i64, seed: u64) -> PyResult<()> {
        self.slot(env_id)?;
        self.slots[env_id as usize] = Slot::new(State::deal(self.n, seed, self.deck.strong(seed)), seed);
        Ok(())
    }

    /// Put a position in slot `env_id`: a `Game`, or JSON (see `json.rs`).
    fn set_state(&mut self, env_id: i64, state: &Bound<'_, PyAny>) -> PyResult<()> {
        self.slot(env_id)?;
        let g = if let Ok(g) = state.cast::<Game>() {
            g.borrow().s.clone()
        } else {
            let v = serde_json::from_str(&state.extract::<String>()?).map_err(|e| verr(e.to_string()))?;
            json::from_json(&v).map_err(verr)?
        };
        self.same_table(&g)?;
        self.slots[env_id as usize] = Slot::new(g, 0);
        Ok(())
    }

    /// Copy game `src_env` of `src` into each slot of `env_ids`, dealing again what
    /// `seat` can't see (`redeal.rs`). Slot `env_ids[i]` uses the deal of
    /// `seeds[i]`, so equal seeds give equal deals.
    fn fork(&mut self, src: PyRef<'_, VecEnv>, src_env: i64, seat: u8, env_ids: &Bound<'_, PyAny>,
            seeds: &Bound<'_, PyAny>) -> PyResult<()> {
        let (ids, seeds) = (idx_vec(env_ids)?, idx_vec(seeds)?);
        if ids.len() != seeds.len() || seat >= src.n {
            return Err(verr("env_ids and seeds differ in length, or the seat is out of range"));
        }
        let from = &src.slot(src_env)?.g;
        self.same_table(from)?;
        for (&e, &sd) in ids.iter().zip(&seeds) {
            self.slot(e)?;
            let mut g = from.clone();
            g.redeal(seat, &mut Rng::new(sd as u64));
            self.slots[e as usize] = Slot::new(g, 0);
        }
        Ok(())
    }

    /// (env_ids, seats): int64 arrays of every seat that must act now and has no
    /// staged action, env by env.
    fn to_act<'py>(&self, py: Python<'py>) -> (Bound<'py, PyArray1<i64>>, Bound<'py, PyArray1<i64>>) {
        let (mut e, mut s) = (Vec::with_capacity(self.slots.len()), Vec::with_capacity(self.slots.len()));
        for (i, slot) in self.slots.iter().enumerate() {
            for p in slot.g.asked().filter(|&p| slot.staged[p as usize].is_none()) {
                e.push(i as i64);
                s.push(p as i64);
            }
        }
        (PyArray1::from_vec(py, e), PyArray1::from_vec(py, s))
    }

    /// Write the observation of each (env, seat) into row i of `buf`
    /// (float32, C-contiguous, shape (>= k, obs_dim)).
    fn observe_into(&self, py: Python<'_>, mut buf: PyReadwriteArray2<'_, f32>, env_ids: &Bound<'_, PyAny>,
                    seats: &Bound<'_, PyAny>) -> PyResult<()> {
        let pairs = self.pairs(env_ids, seats)?;
        let dim = obs::obs_dim(self.n);
        fits(buf.shape(), pairs.len(), dim)?;
        let out = buf.as_slice_mut().map_err(|_| verr("buffer must be C-contiguous"))?;
        let slots = &self.slots;
        py.detach(|| {
            for (row, &(e, p)) in out.chunks_exact_mut(dim).zip(&pairs) {
                obs::observe(&slots[e].g, p, row);
            }
        });
        Ok(())
    }

    /// Write the legal mask of each (env, seat) into row i of `buf` (bool or
    /// uint8, C-contiguous, shape (>= k, action_dim)).
    fn masks_into(&self, py: Python<'_>, buf: &Bound<'_, PyAny>, env_ids: &Bound<'_, PyAny>,
                  seats: &Bound<'_, PyAny>) -> PyResult<()> {
        let pairs = self.pairs(env_ids, seats)?;
        let (slots, dim) = (&self.slots, answers_for(self.n));
        let fill = |out: &mut [u8]| {
            for (row, &(e, p)) in out.chunks_exact_mut(dim).zip(&pairs) {
                write_mask(slots[e].g.legal_for(p), row);
            }
        };
        macro_rules! go {
            ($t:ty, $o:ident => $conv:expr) => {{
                let mut a = buf.extract::<PyReadwriteArray2<'_, $t>>()?;
                fits(a.shape(), pairs.len(), dim)?;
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

    /// For a value network used only in training: what each seat can't see of the
    /// others' cards, as 0/1 (uint8, shape (>= k, PRIV_DIM)): hands (in setup also
    /// the cards not yet chosen), then bonus cards, all others' together.
    fn privileged_into(&self, py: Python<'_>, mut buf: PyReadwriteArray2<'_, u8>, env_ids: &Bound<'_, PyAny>,
                       seats: &Bound<'_, PyAny>) -> PyResult<()> {
        let pairs = self.pairs(env_ids, seats)?;
        fits(buf.shape(), pairs.len(), PRIV_DIM)?;
        let out = buf.as_slice_mut().map_err(|_| verr("buffer must be C-contiguous"))?;
        let slots = &self.slots;
        py.detach(|| {
            for (row, &(e, p)) in out.chunks_exact_mut(PRIV_DIM).zip(&pairs) {
                let g = &slots[e].g;
                row.fill(0);
                let mut bonus = 0;
                for o in g.others(p).map(usize::from) {
                    g.hand[o].union(&g.dealt[o]).iter().for_each(|b| row[b as usize] = 1);
                    bonus |= g.bonus[o] | g.dealt_bonus[o];
                }
                (0..N_BONUS).for_each(|b| row[N_BIRDS + b] = (bonus >> b & 1) as u8);
            }
        });
        Ok(())
    }

    /// Observation of one seat (a new float32 array; for tests and tools).
    fn observe<'py>(&self, py: Python<'py>, env_id: i64, seat: u8) -> PyResult<Bound<'py, PyArray1<f32>>> {
        self.game(env_id)?.observe(py, seat)
    }

    /// Legal mask of one seat (a new bool array).
    fn legal_mask<'py>(&self, py: Python<'py>, env_id: i64, seat: u8) -> PyResult<Bound<'py, PyArray1<bool>>> {
        self.game(env_id)?.legal_mask(py, seat)
    }

    /// Stage one action per (env, seat); every env whose seats to act all have one
    /// steps. Returns the ids (int64) of envs that finished. ValueError on an
    /// unknown pair or an illegal action (that env's staged actions are dropped and
    /// it does not step; envs earlier in the batch have already stepped).
    fn step<'py>(&mut self, py: Python<'py>, env_ids: &Bound<'_, PyAny>, seats: &Bound<'_, PyAny>,
                 actions: &Bound<'_, PyAny>) -> PyResult<Bound<'py, PyArray1<i64>>> {
        let pairs = self.pairs(env_ids, seats)?;
        let acts = idx_vec(actions)?;
        if acts.len() != pairs.len() {
            return Err(verr("actions and env_ids differ in length"));
        }
        self.asked(&pairs)?;
        if let Some(a) = acts.iter().find(|&&a| a < 0 || a >= answers_for(self.n) as i64) {
            return Err(verr(format!("action {a} out of range")));
        }
        let slots = &mut self.slots;
        let res: Result<Vec<i64>, String> = py.detach(|| {
            let mut touched = Vec::with_capacity(pairs.len());
            for (&(e, p), &a) in pairs.iter().zip(&acts) {
                slots[e].staged[p as usize] = Some(a as u8);
                touched.push(e);
            }
            touched.sort_unstable();
            touched.dedup();
            let mut finished = Vec::new();
            for e in touched {
                let slot = &mut slots[e];
                if slot.g.asked().any(|p| slot.staged[p as usize].is_none()) {
                    continue;
                }
                let staged = std::mem::take(&mut slot.staged);
                let joint: Vec<(u8, u8)> = slot.g.seats().filter_map(|p| Some((p, staged[p as usize]?))).collect();
                joint_step(&mut slot.g, &joint).map_err(|m| format!("env {e}: {m}"))?;
                slot.history.push(joint);
                if slot.g.is_over() {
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

    /// Points per category plus total, per seat.
    fn scores<'py>(&self, py: Python<'py>, env_id: i64) -> PyResult<Vec<Bound<'py, PyDict>>> {
        score_dicts(py, &self.slot(env_id)?.g)
    }

    /// Every step so far: one ``{seat: action}`` each.
    fn action_history(&self, env_id: i64) -> PyResult<Vec<std::collections::BTreeMap<u8, u8>>> {
        Ok(self.slot(env_id)?.history.iter().map(|j| j.iter().copied().collect()).collect())
    }

    /// The seed slot `env_id` was last reset with.
    fn seed(&self, env_id: i64) -> PyResult<u64> {
        Ok(self.slot(env_id)?.seed)
    }

    /// Whether the four strong birds are in the game in slot `env_id`.
    fn strong_birds(&self, env_id: i64) -> PyResult<bool> {
        Ok(self.slot(env_id)?.g.strong_birds)
    }

    /// A copy of the game in slot `env_id` (a `wingspan_core.Game`).
    fn game(&self, env_id: i64) -> PyResult<Game> {
        Ok(Game { s: self.slot(env_id)?.g.clone() })
    }

    /// Actions chosen by a scripted bot (``BOT_NAMES``) for each (env, seat); int64
    /// array. Its randomness comes from one RNG seeded with `seed` and used in row
    /// order. Does not stage or step anything.
    fn bot_act<'py>(&self, py: Python<'py>, env_ids: &Bound<'_, PyAny>, seats: &Bound<'_, PyAny>, bot: &str,
                    seed: u64) -> PyResult<Bound<'py, PyArray1<i64>>> {
        let bot = parse_bot(bot)?;
        let pairs = self.pairs(env_ids, seats)?;
        self.asked(&pairs)?;
        let slots = &self.slots;
        let out: Vec<i64> = py.detach(|| {
            let mut rng = Rng::new(seed);
            let act = |&(e, p): &(usize, u8)| bots::act(bot, &slots[e].g, p, &mut rng).expect("a question") as i64;
            pairs.iter().map(act).collect()
        });
        Ok(PyArray1::from_vec(py, out))
    }
}

pub fn parse_bot(name: &str) -> PyResult<Bot> {
    Bot::parse(name).ok_or_else(|| verr(format!("unknown bot {name:?}; choose from {BOT_NAMES:?}")))
}
