//! The Python module `dominion_core`: `VecEnv`, many games behind one numpy-friendly object
//! (`tabletop_rl/rl/vecenv.py` has the contract), which can also show single games, and the
//! cards. One seat acts at a time, so `step` plays every action at once. A finished game
//! stays finished until `reset`.

use numpy::{PyArray1, PyArrayMethods, PyReadwriteArray2, PyUntypedArrayMethods};
use pyo3::exceptions::{PyIndexError, PyValueError};
use pyo3::prelude::*;
use pyo3::types::PyDict;

use crate::bots::{self, BOT_NAMES};
use crate::cards::*;
use crate::obs::{item, obs_dim, observe, rest};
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

/// "SentryTrash" -> "sentrytrash"
fn lower(x: impl std::fmt::Debug) -> String {
    format!("{x:?}").to_lowercase()
}

#[derive(Clone)]
struct Slot {
    g: State,
    seed: u64,
    /// Dealt by `State::deal_varied`.
    varied: bool,
    history: Vec<(u8, u8)>,
}

impl Slot {
    fn new(seed: u64, players: usize, quiet: bool, varied: f64, endless: bool) -> Self {
        let some = varied > 0.0 && (Rng(!seed).below(1000) as f64) < 1000.0 * varied;
        let mut g = if some { State::deal_varied(seed, players) } else { State::deal(seed, players) };
        (g.quiet, g.endless) = (quiet, endless);
        Slot { g, seed, varied: some, history: Vec::new() }
    }
}

#[pyclass(module = "dominion_core")]
pub struct VecEnv {
    slots: Vec<Slot>,
    players: usize,
    margin_coef: f64,
    margin_clip: f64,
    quiet: bool,
    varied: f64,
    endless: bool,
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
            if !(0..self.players as i64).contains(&p) {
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
    /// what the last action did. `varied` is the share of games, picked by seed, that start with
    /// more cards (`State::deal_varied`): for training only. `endless`: no limit of
    /// `TURNS` turns; unless told, the games with `events` have none.
    #[new]
    #[pyo3(signature = (n_envs, seed, margin_coef, margin_clip, events = false, varied = 0.0, n_players = 2, endless = None))]
    fn new(n_envs: usize, seed: u64, margin_coef: f64, margin_clip: f64, events: bool, varied: f64, n_players: usize,
           endless: Option<bool>) -> PyResult<Self> {
        if !(2..=MOST).contains(&n_players) {
            return Err(verr(format!("Dominion is for 2 to {MOST} players, not {n_players}")));
        }
        let endless = endless.unwrap_or(events);
        let slots = (0..n_envs).map(|i| Slot::new(seed.wrapping_add(i as u64), n_players, !events, varied, endless)).collect();
        Ok(VecEnv { slots, players: n_players, margin_coef, margin_clip, quiet: !events, varied, endless })
    }

    /// Start a new game in slot `env_id`, dealt from `seed`.
    fn reset(&mut self, env_id: i64, seed: u64) -> PyResult<()> {
        self.slot(env_id)?;
        self.slots[env_id as usize] = Slot::new(seed, self.players, self.quiet, self.varied, self.endless);
        Ok(())
    }

    /// Copy game `src_env` of `src` into slots `env_ids`, each with everything `seat` can't
    /// know dealt anew from its own seed: where the others' hidden cards are, and all draws to come. The
    /// copies have no history or seed of their own, so they can't be exported as logs.
    fn fork(&mut self, src: PyRef<'_, VecEnv>, src_env: i64, seat: usize, env_ids: &Bound<'_, PyAny>,
            seeds: &Bound<'_, PyAny>) -> PyResult<()> {
        let (ids, seeds) = (idx_vec(env_ids)?, idx_vec(seeds)?);
        if ids.len() != seeds.len() || seat >= self.players || src.players != self.players {
            return Err(verr("env_ids and seeds differ in length, the seat is out of range, or the games are for another number of players"));
        }
        let from = src.slot(src_env)?;
        for (&e, &sd) in ids.iter().zip(&seeds) {
            self.slot(e)?;
            let mut g = from.g.clone();
            g.redeal(seat, Rng(sd as u64));
            self.slots[e as usize] = Slot { g, seed: 0, varied: false, history: Vec::new() };
        }
        Ok(())
    }

    /// (env_ids, seats): the seat to act in every game that isn't over (int64).
    fn to_act<'py>(&self, py: Python<'py>) -> (Bound<'py, PyArray1<i64>>, Bound<'py, PyArray1<i64>>) {
        let on = self.slots.iter().enumerate().filter(|x| !x.1.g.over);
        let (e, p): (Vec<i64>, Vec<i64>) = on.map(|(i, s)| (i as i64, s.g.asked as i64)).unzip();
        (PyArray1::from_vec(py, e), PyArray1::from_vec(py, p))
    }

    /// Write the observation of each (env, seat) into row i of `buf`
    /// (float32, C-contiguous, shape (>= k, `obs_shape(n_players)[2]`)).
    fn observe_into(&self, py: Python<'_>, mut buf: PyReadwriteArray2<'_, f32>, env_ids: &Bound<'_, PyAny>,
                    seats: &Bound<'_, PyAny>) -> PyResult<()> {
        let pairs = self.pairs(env_ids, seats)?;
        let dim = obs_dim(self.players);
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
                row.iter_mut().enumerate().for_each(|(a, x)| *x = p == g.asked && g.is_legal(a));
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
                if s.g.over || s.g.asked != p {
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

    /// Points per seat as they stand, and what they come from.
    fn scores<'py>(&self, py: Python<'py>, env_id: i64) -> PyResult<Vec<Bound<'py, PyDict>>> {
        let g = &self.slot(env_id)?.g;
        let one = |p: usize| {
            let all = g.owned(p);
            let d = PyDict::new(py);
            for (key, k) in [("estates", ESTATE), ("duchies", DUCHY), ("provinces", PROVINCE), ("curses", CURSE)] {
                d.set_item(key, i32::from(all[k]) * i32::from(CARDS[k].vp))?;
            }
            d.set_item("gardens", points(&all).1)?;
            d.set_item("total", g.score(p))?;
            d.set_item("cards", size(&all))?;
            d.set_item("turns", g.seats[p].turns)?;
            Ok(d)
        };
        (0..self.players).map(one).collect()
    }

    /// Every (seat, action) so far.
    fn history(&self, env_id: i64) -> PyResult<Vec<(u8, u8)>> {
        Ok(self.slot(env_id)?.history.clone())
    }

    /// The seed slot `env_id` was last dealt from.
    fn seed(&self, env_id: i64) -> PyResult<u64> {
        Ok(self.slot(env_id)?.seed)
    }

    /// How slot `env_id` was dealt: (with more cards, `varied`; without a limit of turns, `endless`).
    fn dealt(&self, env_id: i64) -> PyResult<(bool, bool)> {
        let s = self.slot(env_id)?;
        Ok((s.varied, s.g.endless))
    }

    /// The legal actions of the seat to act.
    fn legal(&self, env_id: i64) -> PyResult<Vec<usize>> {
        Ok(self.slot(env_id)?.g.legal())
    }

    /// Everything about a game, all hands included; piles as {kind: copies}.
    fn view<'py>(&self, py: Python<'py>, env_id: i64) -> PyResult<Bound<'py, PyDict>> {
        let g = &self.slot(env_id)?.g;
        let pile = |x: &Pile| {
            let d = PyDict::new(py);
            for (k, &n) in x.iter().enumerate().filter(|x| *x.1 > 0) {
                d.set_item(k, n)?;
            }
            PyResult::Ok(d)
        };
        let d = PyDict::new(py);
        d.set_item("over", g.over)?;
        d.set_item("turn", g.turn)?;
        d.set_item("asked", g.asked)?;
        d.set_item("phase", lower(g.phase))?;
        for (key, x) in [("actions", g.actions), ("buys", g.buys), ("coins", g.coins), ("merchants", g.merchants), ("left", g.left), ("limit", g.limit)] {
            d.set_item(key, x)?;
        }
        d.set_item("treasure", g.treasure(g.turn))?;
        d.set_item("look", pile(&g.look)?)?;
        d.set_item("attack", g.attack())?;
        d.set_item("trash", pile(&g.trash)?)?;
        d.set_item("supply", (0..KINDS).filter(|&k| g.kinds[k]).map(|k| (k, g.supply[k])).collect::<Vec<_>>())?;
        d.set_item("empty", g.empty_piles())?;
        d.set_item("winners", g.winners())?;
        let seats = (0..self.players).map(|p| {
            let (q, d) = (&g.seats[p], PyDict::new(py));
            for (key, x) in [("hand", &q.hand), ("discard", &q.discard), ("unseen", &q.unseen), ("played", &q.played), ("aside", &q.aside),
                             ("all", &g.owned(p))] {
                d.set_item(key, pile(x)?)?;
            }
            d.set_item("deck", q.deck_size())?;
            d.set_item("top", q.top.clone())?;       // (kind, everyone saw it), the last is drawn first
            d.set_item("turns", q.turns)?;
            d.set_item("points", g.score(p))?;
            Ok(d)
        }).collect::<PyResult<Vec<_>>>()?;
        d.set_item("seats", seats)?;
        Ok(d)
    }

    /// What the last action did: (what, seat, kind or None, number, only that seat knows the kind).
    fn events(&self, env_id: i64) -> PyResult<Vec<(String, u8, Option<u8>, u8, bool)>> {
        Ok(self.slot(env_id)?.g.events.iter().map(|e| (lower(e.what), e.p, e.card, e.n, e.secret)).collect())
    }

    /// The actions a scripted bot (`BOT_NAMES`) chooses for each (env, seat) (int64). Plays
    /// nothing.
    fn bot_act<'py>(&self, py: Python<'py>, env_ids: &Bound<'_, PyAny>, seats: &Bound<'_, PyAny>, bot: &str,
                    seed: u64) -> PyResult<Bound<'py, PyArray1<i64>>> {
        let bot = BOT_NAMES.iter().position(|&b| b == bot)
            .ok_or_else(|| verr(format!("unknown bot {bot:?}; choose from {BOT_NAMES:?}")))?;
        let pairs = self.pairs(env_ids, seats)?;
        if let Some((e, p)) = pairs.iter().find(|&&(e, p)| self.slots[e].g.over || self.slots[e].g.asked != p) {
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

/// Every kind of card, in the order of the actions.
#[pyfunction]
fn cards(py: Python<'_>) -> PyResult<Vec<Bound<'_, PyDict>>> {
    let one = |c: &Card| {
        let d = PyDict::new(py);
        d.set_item("name", c.name)?;
        d.set_item("type", lower(c.typ))?;
        d.set_item("attack", c.attack)?;
        for (key, x) in [("cost", c.cost), ("cards", c.cards), ("actions", c.actions), ("buys", c.buys), ("coins", c.coins)] {
            d.set_item(key, x)?;
        }
        d.set_item("vp", c.vp)?;
        d.set_item("text", c.text)?;
        Ok(d)
    };
    CARDS.iter().map(one).collect()
}

/// How an observation is laid out: (facts about the table, numbers for each kind of card, all).
#[pyfunction]
fn obs_shape(n_players: usize) -> (usize, usize, usize) {
    (rest(n_players), item(n_players), obs_dim(n_players))
}

#[pymodule]
fn dominion_core(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_class::<VecEnv>()?;
    m.add_function(wrap_pyfunction!(cards, m)?)?;
    m.add_function(wrap_pyfunction!(obs_shape, m)?)?;
    m.add("MOST_PLAYERS", MOST)?;
    m.add("KINDS", KINDS)?;
    m.add("N_ACTIONS", N_ACTIONS)?;
    m.add("BASIC", BASIC)?;
    m.add("TURNS", TURNS)?;
    m.add("BOT_NAMES", BOT_NAMES.to_vec())?;
    Ok(())
}
