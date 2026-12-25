//! The Python module `fairweather_core`: `VecEnv`, many games behind one numpy-friendly object
//! (`tabletop_rl/rl/vecenv.py` has the contract), which can also show single games, and the
//! chart. One seat acts at a time, so `step` plays every action at once. A finished game
//! stays finished until `reset`.

use numpy::{PyArray1, PyArrayMethods, PyReadwriteArray2, PyUntypedArrayMethods};
use pyo3::exceptions::{PyIndexError, PyValueError};
use pyo3::prelude::*;
use pyo3::types::PyDict;

use crate::bots::{self, BOT_NAMES};
use crate::chart::*;
use crate::obs::{observe, OBS_DIM, REST, SETS};
use crate::rng::Rng;
use crate::state::*;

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

#[derive(Clone)]
struct Slot {
    g: State,
    seed: u64,
    history: Vec<(u8, u8)>,
}

impl Slot {
    fn new(seed: u64, quiet: bool) -> Self {
        let mut g = State::deal(seed);
        g.quiet = quiet;
        Slot { g, seed, history: Vec::new() }
    }
}

#[pyclass(module = "fairweather_core")]
pub struct VecEnv {
    slots: Vec<Slot>,
    margin_coef: f64,
    margin_clip: f64,
    quiet: bool,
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
    /// `n_envs` games; game `i` starts from seed `seed + i`. With `events`, `events(i)` tells
    /// what the last action did.
    #[new]
    #[pyo3(signature = (n_envs, seed, margin_coef, margin_clip, events = false))]
    fn new(n_envs: usize, seed: u64, margin_coef: f64, margin_clip: f64, events: bool) -> Self {
        let slots = (0..n_envs).map(|i| Slot::new(seed.wrapping_add(i as u64), !events)).collect();
        VecEnv { slots, margin_coef, margin_clip, quiet: !events }
    }

    /// Start a new game in slot `env_id`, dealt from `seed`.
    fn reset(&mut self, env_id: i64, seed: u64) -> PyResult<()> {
        self.slot(env_id)?;
        self.slots[env_id as usize] = Slot::new(seed, self.quiet);
        Ok(())
    }

    /// Copy game `src_env` of `src` into slots `env_ids`, each with its own weather
    /// and orders to come, from its seed (all seats know the same, so `seat` changes nothing). The
    /// copies have no history or seed of their own, so they can't be exported as logs.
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
            g.redeal(Rng(sd as u64));
            self.slots[e as usize] = Slot { g, seed: 0, history: Vec::new() };
        }
        Ok(())
    }

    /// (env_ids, seats): the seat to act in every game that isn't over (int64).
    fn to_act<'py>(&self, py: Python<'py>) -> (Bound<'py, PyArray1<i64>>, Bound<'py, PyArray1<i64>>) {
        let on = self.slots.iter().enumerate().filter(|x| !x.1.g.over);
        let (e, p): (Vec<i64>, Vec<i64>) = on.map(|(i, s)| (i as i64, s.g.actor as i64)).unzip();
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
        fits(buf.shape(), pairs.len(), N_ACTIONS)?;
        let out = buf.as_slice_mut().map_err(|_| verr("buffer must be C-contiguous"))?;
        let slots = &self.slots;
        py.detach(|| {
            for (row, &(e, p)) in out.chunks_exact_mut(N_ACTIONS).zip(&pairs) {
                let g = &slots[e].g;
                row.iter_mut().enumerate().for_each(|(a, x)| *x = p == g.actor && g.is_legal(a));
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
                if s.g.over || s.g.actor != p {
                    return Err(format!("env {e}: seat {p} is not to act"));
                }
                s.g.step(usize::try_from(a).unwrap_or(N_ACTIONS)).map_err(|m| format!("env {e}: {m}"))?;
                s.history.push((p as u8, a as u8));
                if s.g.over {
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
            None => self.slots.iter().map(|s| s.g.over).collect(),
            Some(ids) => idx_vec(ids)?.iter().map(|&e| Ok(self.slot(e)?.g.over)).collect::<PyResult<_>>()?,
        };
        Ok(PyArray1::from_vec(py, v))
    }

    /// Final reward per seat (float32).
    fn rewards<'py>(&self, py: Python<'py>, env_id: i64) -> PyResult<Bound<'py, PyArray1<f32>>> {
        let r = self.slot(env_id)?.g.rewards(self.margin_coef, self.margin_clip);
        Ok(PyArray1::from_slice(py, &r))
    }

    /// Renown per seat as it stands, by where it came from, and the goods left.
    fn scores<'py>(&self, py: Python<'py>, env_id: i64) -> PyResult<Vec<Bound<'py, PyDict>>> {
        let g = &self.slot(env_id)?.g;
        let one = |p: usize| {
            let d = PyDict::new(py);
            for (key, n) in ["houses", "lights", "orders", "range"].iter().zip(g.renown(p)) {
                d.set_item(key, n)?;
            }
            d.set_item("total", g.score(p))?;
            d.set_item("goods", count(&g.goods[p]))?;
            Ok(d)
        };
        (0..N).map(one).collect()
    }

    /// Every (seat, action) so far.
    fn history(&self, env_id: i64) -> PyResult<Vec<(u8, u8)>> {
        Ok(self.slot(env_id)?.history.clone())
    }

    /// The seed slot `env_id` was last dealt from.
    fn seed(&self, env_id: i64) -> PyResult<u64> {
        Ok(self.slot(env_id)?.seed)
    }

    /// The legal actions of the seat to act.
    fn legal(&self, env_id: i64) -> PyResult<Vec<usize>> {
        Ok(self.slot(env_id)?.g.legal())
    }

    /// Everything about a game. Seats are numbers and nobody is None; an island's houses are in
    /// the order they were built.
    fn view<'py>(&self, py: Python<'py>, env_id: i64) -> PyResult<Bound<'py, PyDict>> {
        let g = &self.slot(env_id)?.g;
        let some = |x: u8| (x != NONE).then_some(u32::from(x));
        let d = PyDict::new(py);
        d.set_item("over", g.over)?;
        d.set_item("day", g.day)?;
        d.set_item("round", g.round())?;
        d.set_item("turn", g.turn)?;
        d.set_item("actor", g.actor)?;
        d.set_item("phase", format!("{:?}", g.phase).to_lowercase())?;
        d.set_item("weather", g.weather.iter().filter_map(|&x| some(x)).collect::<Vec<_>>())?;
        d.set_item("deck", g.deck.map(u32::from).to_vec())?;
        d.set_item("offers", g.offers)?;
        // (good given, how many, good asked for, how many)
        d.set_item("offer", g.offer.map(|o| (o.give, o.gives, o.get, o.gets)))?;
        d.set_item("yes", g.yes.to_vec())?;
        d.set_item("toll", some(g.toll))?;
        d.set_item("ferries", g.ferry.map(some).to_vec())?;
        d.set_item("orders", g.orders.map(some).to_vec())?;
        d.set_item("placing", g.placing().to_vec())?;
        let isles = (0..ISLES).map(|i| {
            let d = PyDict::new(py);
            d.set_item("good", g.good[i])?;
            d.set_item("signs", g.signs[i].map(u32::from).to_vec())?;
            d.set_item("houses", g.houses[i].iter().filter_map(|&x| some(x)).collect::<Vec<_>>())?;
            d.set_item("light", some(g.light[i]))?;
            Ok(d)
        }).collect::<PyResult<Vec<_>>>()?;
        d.set_item("isles", isles)?;
        let seats = (0..N).map(|p| {
            let d = PyDict::new(py);
            d.set_item("goods", g.goods[p].map(u32::from).to_vec())?;
            d.set_item("rates", (0..GOODS).map(|k| u32::from(g.rate(p, k))).collect::<Vec<_>>())?;
            d.set_item("filled", g.filled[p].iter().map(|&o| u32::from(o)).collect::<Vec<_>>())?;
            d.set_item("range", g.range[p])?;
            d.set_item("renown", g.score(p))?;
            Ok(d)
        }).collect::<PyResult<Vec<_>>>()?;
        d.set_item("seats", seats)?;
        Ok(d)
    }

    /// Who would be paid if `seat` went to an island: None if there is no way, -1 for nobody.
    fn way(&self, env_id: i64, seat: usize, isle: usize) -> PyResult<Option<i64>> {
        let g = &self.slot(env_id)?.g;
        if seat >= N || isle >= ISLES {
            return Err(PyIndexError::new_err("no such seat or island"));
        }
        Ok(g.way(seat, isle).map(|q| if q == NONE { -1 } else { i64::from(q) }))
    }

    /// What the last action did: (what, seat, a, b, n); `What` in `state.rs` explains a, b and n.
    fn events(&self, env_id: i64) -> PyResult<Vec<(String, u8, u8, u8, u8)>> {
        Ok(self.slot(env_id)?.g.events.iter().map(|e| (format!("{:?}", e.what).to_lowercase(), e.p, e.a, e.b, e.n)).collect())
    }

    /// The actions a scripted bot (`BOT_NAMES`) chooses for each (env, seat) (int64). Plays
    /// nothing.
    fn bot_act<'py>(&self, py: Python<'py>, env_ids: &Bound<'_, PyAny>, seats: &Bound<'_, PyAny>, bot: &str,
                    seed: u64) -> PyResult<Bound<'py, PyArray1<i64>>> {
        let bot = BOT_NAMES.iter().position(|&b| b == bot)
            .ok_or_else(|| verr(format!("unknown bot {bot:?}; choose from {BOT_NAMES:?}")))?;
        let pairs = self.pairs(env_ids, seats)?;
        if let Some((e, p)) = pairs.iter().find(|&&(e, p)| self.slots[e].g.over || self.slots[e].g.actor != p) {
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

/// What is the same in every game: the chart, the goods and signs, the costs and the orders.
#[pyfunction]
fn chart(py: Python<'_>) -> PyResult<Bound<'_, PyDict>> {
    let list = |g: &Goods| g.map(u32::from).to_vec();
    let d = PyDict::new(py);
    d.set_item("isles", ISLE.to_vec())?;
    d.set_item("lanes", LANE.to_vec())?;
    d.set_item("goods", GOOD_NAMES.to_vec())?;
    d.set_item("signs", SIGN_NAMES.to_vec())?;
    d.set_item("sign_cards", SIGN_CARDS.map(u32::from).to_vec())?;
    for (key, c) in [("ferry", FERRY_COST), ("house", HOUSE_COST), ("light", LIGHT_COST)] {
        d.set_item(key, list(&c))?;
    }
    let orders: Vec<(&str, Vec<u32>, u8)> = ORDER.iter().map(|o| (o.name, list(&o.needs), o.worth)).collect();
    d.set_item("orders", orders)?;
    d.set_item("target", TARGET)?;
    d.set_item("rounds", ROUNDS)?;
    d.set_item("store", STORE)?;
    d.set_item("offers", OFFERS)?;
    Ok(d)
}

#[pymodule]
fn fairweather_core(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_class::<VecEnv>()?;
    m.add_function(wrap_pyfunction!(chart, m)?)?;
    m.add("OBS_DIM", OBS_DIM)?;
    m.add("OBS_REST", REST)?;
    m.add("OBS_SETS", SETS.iter().map(|&(at, n, width, acts)| (at, n, width, acts.to_vec())).collect::<Vec<_>>())?;
    m.add("N_ACTIONS", N_ACTIONS)?;
    for (name, at) in [("SETTLE", SETTLE), ("LIGHT", LIGHT), ("FERRY", FERRY), ("FILL", FILL), ("BANK", BANK), ("OFFER", OFFER),
        ("GOOD", GOOD), ("YES", YES), ("NO", NO), ("PICK", PICK), ("END", END), ("PAIRS", PAIRS)] {
        m.add(name, at)?;
    }
    m.add("BOT_NAMES", BOT_NAMES.to_vec())?;
    Ok(())
}
