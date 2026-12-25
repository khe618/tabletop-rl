//! The Python module `catan_core`: `VecEnv`, many games behind one numpy-friendly object
//! (`tabletop_rl/rl/vecenv.py` has the contract), which can also show single games, and the
//! island. One seat acts at a time, so `step` plays every action at once. A finished game
//! stays finished until `reset`.

use numpy::{PyArray1, PyArrayMethods, PyReadwriteArray2, PyUntypedArrayMethods};
use pyo3::exceptions::{PyIndexError, PyValueError};
use pyo3::prelude::*;
use pyo3::types::PyDict;

use crate::bots::{self, BOT_NAMES};
use crate::board::*;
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
    history: Vec<(u8, u16)>,
}

impl Slot {
    fn new(seed: u64, quiet: bool, n: usize) -> Self {
        let mut g = State::deal(seed, n);
        g.quiet = quiet;
        Slot { g, seed, history: Vec::new() }
    }
}

#[pyclass(module = "catan_core")]
pub struct VecEnv {
    slots: Vec<Slot>,
    margin_coef: f64,
    margin_clip: f64,
    quiet: bool,
    hurry: bool,
    vain_cost: f64,
    n_players: usize,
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
            if !(0..self.slot(e)?.g.n as i64).contains(&p) {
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
    /// what the last action did. With `hurry`, `step` goes on by itself while there is only one
    /// legal action, such as to roll the dice: nothing to learn there. `vain_cost` is taken off the
    /// final reward for every offer that nobody took.
    #[new]
    #[pyo3(signature = (n_envs, seed, margin_coef, margin_clip, events = false, hurry = false, vain_cost = 0.0,
                        n_players = 4))]
    fn new(n_envs: usize, seed: u64, margin_coef: f64, margin_clip: f64, events: bool, hurry: bool,
           vain_cost: f64, n_players: usize) -> PyResult<Self> {
        if !(3..=N).contains(&n_players) {
            return Err(verr("Catan is for 3 or 4 players"));
        }
        let slots = (0..n_envs).map(|i| Slot::new(seed.wrapping_add(i as u64), !events, n_players)).collect();
        Ok(VecEnv { slots, margin_coef, margin_clip, quiet: !events, hurry, vain_cost, n_players })
    }

    /// Start a new game in slot `env_id`, dealt from `seed`.
    fn reset(&mut self, env_id: i64, seed: u64) -> PyResult<()> {
        self.slot(env_id)?;
        self.slots[env_id as usize] = Slot::new(seed, self.quiet, self.n_players);
        Ok(())
    }

    /// Copy game `src_env` of `src` into slots `env_ids`, each with its own guess at
    /// what `seat` can't know (`State::redeal`), from its seed; with no seat, all cards stay as
    /// they are, and only the luck to come is new. The copies have no history or seed of their own, so they can't be exported as logs.
    fn fork(&mut self, src: PyRef<'_, VecEnv>, src_env: i64, seat: Option<usize>, env_ids: &Bound<'_, PyAny>,
            seeds: &Bound<'_, PyAny>) -> PyResult<()> {
        let (ids, seeds) = (idx_vec(env_ids)?, idx_vec(seeds)?);
        if ids.len() != seeds.len() || seat.is_some_and(|p| p >= src.slots.first().map_or(0, |s| s.g.n)) {
            return Err(verr("env_ids and seeds differ in length, or the seat is out of range"));
        }
        let from = src.slot(src_env)?;
        for (&e, &sd) in ids.iter().zip(&seeds) {
            self.slot(e)?;
            let mut g = from.g.clone();
            match seat {
                Some(p) => g.redeal(p, Rng(sd as u64)),
                None => g.reseed(Rng(sd as u64)),
            }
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
    /// C-contiguous, shape (>= k, N_ACTIONS)): all False if that seat isn't to act. These are the
    /// moves for bots (`State::for_bots`); `legal` has them all.
    fn masks_into(&self, py: Python<'_>, mut buf: PyReadwriteArray2<'_, bool>, env_ids: &Bound<'_, PyAny>,
                  seats: &Bound<'_, PyAny>) -> PyResult<()> {
        let pairs = self.pairs(env_ids, seats)?;
        fits(buf.shape(), pairs.len(), N_ACTIONS)?;
        let out = buf.as_slice_mut().map_err(|_| verr("buffer must be C-contiguous"))?;
        let slots = &self.slots;
        py.detach(|| {
            for (row, &(e, p)) in out.chunks_exact_mut(N_ACTIONS).zip(&pairs) {
                let g = &slots[e].g;
                row.iter_mut().enumerate().for_each(|(a, x)| *x = p == g.actor && g.for_bots(a));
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
        let (slots, hurry) = (&mut self.slots, self.hurry);
        let res: Result<Vec<i64>, String> = py.detach(|| {
            let mut finished = Vec::new();
            for (&(e, p), &a) in pairs.iter().zip(&acts) {
                let s = &mut slots[e];
                if s.g.over || s.g.actor != p {
                    return Err(format!("env {e}: seat {p} is not to act"));
                }
                s.g.step(usize::try_from(a).unwrap_or(N_ACTIONS)).map_err(|m| format!("env {e}: {m}"))?;
                s.history.push((p as u8, a as u16));
                while let Some(a) = s.g.only().filter(|_| hurry) {
                    let q = s.g.actor;
                    s.g.step(a)?;
                    s.history.push((q as u8, a as u16));
                }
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
        let g = &self.slot(env_id)?.g;
        let mut r = g.rewards(self.margin_coef, self.margin_clip);
        r.iter_mut().zip(g.vain).for_each(|(r, n)| *r -= (self.vain_cost * f64::from(n)) as f32);
        Ok(PyArray1::from_slice(py, &r[..g.n]))
    }

    /// Points per seat as they stand, by where they came from.
    fn scores<'py>(&self, py: Python<'py>, env_id: i64) -> PyResult<Vec<Bound<'py, PyDict>>> {
        let g = &self.slot(env_id)?.g;
        let one = |p: usize| {
            let d = PyDict::new(py);
            let (houses, cities, _) = g.built(p);
            d.set_item("settlements", houses)?;
            d.set_item("cities", 2 * cities)?;
            d.set_item("road", if g.longest == p as u8 { 2 } else { 0 })?;
            d.set_item("army", if g.army == p as u8 { 2 } else { 0 })?;
            d.set_item("cards", g.points(p) - g.open_points(p))?;
            d.set_item("total", g.points(p))?;
            Ok(d)
        };
        (0..g.n).map(one).collect()
    }

    /// Every (seat, action) so far.
    fn history(&self, env_id: i64) -> PyResult<Vec<(u8, u16)>> {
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

    /// Everything about a game, hidden cards too. Seats are numbers and nobody is None.
    fn view<'py>(&self, py: Python<'py>, env_id: i64) -> PyResult<Bound<'py, PyDict>> {
        let g = &self.slot(env_id)?.g;
        let some = |x: u8| (x != NONE).then_some(u32::from(x));
        let list = |c: &[u8]| c.iter().map(|&x| u32::from(x)).collect::<Vec<_>>();
        let d = PyDict::new(py);
        d.set_item("over", g.over)?;
        d.set_item("turns", g.turns)?;
        d.set_item("turn", g.turn)?;
        d.set_item("actor", g.actor)?;
        d.set_item("phase", format!("{:?}", g.phase).to_lowercase())?;
        d.set_item("rolled", g.rolled)?;
        d.set_item("dice", list(&g.dice))?;
        d.set_item("terrain", list(&g.board.terrain))?;
        d.set_item("tokens", list(&g.board.token))?;
        d.set_item("harbors", list(&g.board.harbor))?;
        d.set_item("robber", g.robber)?;
        d.set_item("houses", g.house.map(some).to_vec())?;
        d.set_item("cities", g.city.to_vec())?;
        d.set_item("roads", g.road.map(some).to_vec())?;
        d.set_item("bank", list(&g.bank))?;
        d.set_item("deck", g.deck.iter().map(|&n| u32::from(n)).sum::<u32>())?;
        d.set_item("longest", some(g.longest))?;
        d.set_item("army", some(g.army))?;
        d.set_item("give", list(&g.give))?;
        d.set_item("get", list(&g.get))?;
        // the offers already made this turn
        d.set_item("made", g.made.iter().map(|(a, b)| (list(a), list(b))).collect::<Vec<_>>())?;
        d.set_item("yes", g.yes[..g.n].to_vec())?;
        d.set_item("more", g.more)?;
        d.set_item("dev_played", g.dev_played)?;
        d.set_item("last_house", (g.phase == Phase::Lay).then(|| g.last_house()))?;
        let seats = (0..g.n).map(|p| {
            let d = PyDict::new(py);
            let (houses, cities, roads) = g.built(p);
            d.set_item("hand", list(&g.hand[p]))?;
            d.set_item("dev", list(&g.dev[p]))?;
            d.set_item("fresh", if p == g.turn { list(&g.fresh) } else { vec![0; DEVS] })?;
            d.set_item("played", list(&g.played[p]))?;
            d.set_item("rates", (0..RES).map(|r| u32::from(g.rate(p, r))).collect::<Vec<_>>())?;
            d.set_item("road_len", g.road_len[p])?;
            d.set_item("left", [SETTLEMENTS - houses, CITIES - cities, ROADS - roads].map(u32::from).to_vec())?;
            d.set_item("discard", if g.phase == Phase::Discard { g.discard[p] } else { 0 })?;
            d.set_item("open_points", g.open_points(p))?;
            d.set_item("points", g.points(p))?;
            Ok(d)
        }).collect::<PyResult<Vec<_>>>()?;
        d.set_item("seats", seats)?;
        Ok(d)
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

/// What is the same in every game: the places on the island, the costs and the cards.
#[pyfunction]
fn island(py: Python<'_>) -> PyResult<Bound<'_, PyDict>> {
    let list = |c: &[u8]| c.iter().map(|&x| u32::from(x)).collect::<Vec<_>>();
    let (g, d) = (geo(), PyDict::new(py));
    // axial coordinates (q, r), and the numbers of the corners clockwise from the top
    d.set_item("hexes", g.hex.to_vec())?;
    d.set_item("hex_nodes", g.hex_nodes.iter().map(|n| n.to_vec()).collect::<Vec<_>>())?;
    // in half widths and half sides of a hex, from the middle of the island
    d.set_item("nodes", g.node.to_vec())?;
    d.set_item("edges", g.edge.to_vec())?;
    d.set_item("harbors", g.harbor.to_vec())?;
    d.set_item("resources", RES_NAMES.to_vec())?;
    d.set_item("each", EACH)?;
    d.set_item("devs", DEV_NAMES.to_vec())?;
    d.set_item("dev_cards", list(&DEV_CARDS))?;
    for (key, c) in [("road", ROAD_COST), ("settlement", SETTLEMENT_COST), ("city", CITY_COST), ("dev", DEV_COST)] {
        d.set_item(key, list(&c))?;
    }
    d.set_item("win", WIN)?;
    d.set_item("turns", TURNS)?;
    d.set_item("side", SIDE)?;
    Ok(d)
}

#[pymodule]
fn catan_core(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_class::<VecEnv>()?;
    m.add_function(wrap_pyfunction!(island, m)?)?;
    m.add("OBS_DIM", OBS_DIM)?;
    m.add("OBS_REST", REST)?;
    m.add("OBS_SETS", SETS.iter().map(|&(at, n, width, acts)| (at, n, width, acts.to_vec())).collect::<Vec<_>>())?;
    m.add("N_ACTIONS", N_ACTIONS)?;
    for (name, at) in [("HOUSE", A_HOUSE), ("CITY", A_CITY), ("ROAD", A_ROAD), ("ROBBER", A_ROBBER), ("STEAL", A_STEAL),
        ("RES", A_RES), ("ROLL", A_ROLL), ("BUY", A_BUY), ("PLAY", A_PLAY), ("BANK", A_BANK), ("GIVE", A_GIVE), ("GET", A_GET),
        ("PROPOSE", A_PROPOSE), ("CANCEL", A_CANCEL), ("YES", A_YES), ("NO", A_NO), ("PICK", A_PICK), ("END", A_END), ("QUICK", A_QUICK)] {
        m.add(name, at)?;
    }
    m.add("DEALS", QUICK.to_vec())?;
    m.add("BOT_NAMES", BOT_NAMES.to_vec())?;
    Ok(())
}
