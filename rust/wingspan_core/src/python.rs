//! The Python module: one game at a time, with answers by name or number.
//! Batches are in `vecenv.rs`.

use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::PyDict;
use numpy::{PyArray1, PyArrayMethods};

use crate::answer::{self, answers_for, Mask, N_ANSWERS};
use crate::data::{data, FOODS};
use crate::json;
use crate::obs;
use crate::rng::Rng;
use crate::score::CATEGORIES;
use crate::sim;
use crate::state::{strong_by_seed, State, MAX_PLAYERS, MIN_PLAYERS, NONE};
use crate::turn::{Decision, KINDS};
use crate::vecenv::{joint_step, parse_bot, VecEnv, PRIV_DIM};
use crate::{bots, facts};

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

/// The `strong_birds` option: True, False, or "mix" for half of all seeds.
#[derive(Clone, Copy)]
pub enum Deck {
    Fixed(bool),
    Mix,
}

impl Deck {
    pub fn strong(self, seed: u64) -> bool {
        match self {
            Deck::Fixed(x) => x,
            Deck::Mix => strong_by_seed(seed),
        }
    }
}

impl<'py> FromPyObject<'_, 'py> for Deck {
    type Error = PyErr;
    fn extract(obj: Borrowed<'_, 'py, PyAny>) -> PyResult<Self> {
        if let Ok(x) = obj.extract::<bool>() {
            return Ok(Deck::Fixed(x));
        }
        match obj.extract::<String>() {
            Ok(s) if s == "mix" => Ok(Deck::Mix),
            _ => Err(verr("strong_birds is True, False or \"mix\"")),
        }
    }
}

/// Points by category and in total, for each seat.
pub fn score_dicts<'py>(py: Python<'py>, s: &State) -> PyResult<Vec<Bound<'py, PyDict>>> {
    let one = |p: u8| {
        let d = PyDict::new(py);
        for (k, v) in CATEGORIES.iter().zip(s.score(p)) {
            d.set_item(*k, v)?;
        }
        d.set_item("total", s.total(p))?;
        Ok(d)
    };
    s.seats().map(one).collect()
}

/// A number of players the game can be played with.
pub fn players(n: usize) -> PyResult<u8> {
    if (MIN_PLAYERS..=MAX_PLAYERS).contains(&n) {
        return Ok(n as u8);
    }
    Err(verr(format!("Wingspan is for {MIN_PLAYERS} to {MAX_PLAYERS} players here, not {n}")))
}

#[pyclass(module = "wingspan_core")]
#[derive(Clone)]
pub struct Game {
    pub s: State,
}

impl Game {
    fn seat(&self, seat: u8) -> PyResult<u8> {
        if seat >= self.s.n { Err(verr("seat out of range")) } else { Ok(seat) }
    }
}

#[pymethods]
impl Game {
    #[new]
    #[pyo3(signature = (seed, strong_birds = Deck::Fixed(false), n_players = 2))]
    fn new(seed: u64, strong_birds: Deck, n_players: usize) -> PyResult<Self> {
        Ok(Game { s: State::deal(players(n_players)?, seed, strong_birds.strong(seed)) })
    }

    #[getter]
    fn n_players(&self) -> usize {
        self.s.n as usize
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
    /// the one waiting for that seat: all have one during setup.
    #[pyo3(signature = (seat = None))]
    fn current<'py>(&self, py: Python<'py>, seat: Option<u8>) -> PyResult<Option<Bound<'py, PyDict>>> {
        let d = match seat {
            Some(p) => self.s.pending(self.seat(p)?),
            None => self.s.current(),
        };
        d.map(|d| decision(py, d)).transpose()
    }

    /// Names of the legal answers to `current(seat)`.
    #[pyo3(signature = (seat = None))]
    fn legal(&self, seat: Option<u8>) -> PyResult<Vec<String>> {
        match seat {
            Some(p) => Ok(answer_names(self.s.legal_for(self.seat(p)?))),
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
        score_dicts(py, &self.s)
    }

    /// The seats that win; several if the tie-break ties too.
    fn winners(&self) -> Vec<usize> {
        let w = self.s.winners();
        (0..w.len()).filter(|&p| w[p]).collect()
    }

    /// Cards whose place `seat` can't know.
    fn unseen_by(&self, seat: u8) -> PyResult<Vec<&'static str>> {
        Ok(self.s.unseen_by(self.seat(seat)?).iter().map(|b| data().birds[b as usize].id.as_str()).collect())
    }

    // ---- by number, for the environment ----

    /// The seats with a question: all during setup, none when the game is over.
    fn to_act(&self) -> Vec<usize> {
        self.s.asked().map(usize::from).collect()
    }

    /// What `seat` sees, as `obs_dim(n_players)` numbers (float32).
    pub fn observe<'py>(&self, py: Python<'py>, seat: u8) -> PyResult<Bound<'py, PyArray1<f32>>> {
        let out = PyArray1::zeros(py, obs::obs_dim(self.s.n), false);
        obs::observe(&self.s, self.seat(seat)?, out.readwrite().as_slice_mut()?);
        Ok(out)
    }

    /// Which of the `action_dim(n_players)` answers `seat` may give (bool).
    pub fn legal_mask<'py>(&self, py: Python<'py>, seat: u8) -> PyResult<Bound<'py, PyArray1<bool>>> {
        let m = self.s.legal_for(self.seat(seat)?);
        Ok(PyArray1::from_vec(py, (0..answers_for(self.s.n) as u8).map(|a| m.has(a)).collect()))
    }

    /// One answer by number for every seat in `to_act()`. ValueError and no change if one isn't legal.
    fn step(&mut self, actions: std::collections::BTreeMap<u8, u8>) -> PyResult<()> {
        let joint: Vec<(u8, u8)> = actions.into_iter().collect();
        joint_step(&mut self.s, &joint).map_err(verr)
    }

    /// Final reward per seat, as `VecEnv.rewards`.
    fn rewards<'py>(&self, py: Python<'py>, margin_coef: f64, margin_clip: f64) -> Bound<'py, PyArray1<f32>> {
        PyArray1::from_slice(py, &self.s.rewards(margin_coef, margin_clip))
    }

    #[getter]
    fn strong_birds(&self) -> bool {
        self.s.strong_birds
    }

    /// The answer (a number) of a scripted bot (`BOT_NAMES`) for `seat`.
    fn bot_act(&self, py: Python<'_>, bot: &str, seat: u8, seed: u64) -> PyResult<u8> {
        let bot = parse_bot(bot)?;
        self.seat(seat)?;
        let a = py.detach(|| bots::act(bot, &self.s, seat, &mut Rng::new(seed)));
        a.ok_or_else(|| verr(format!("seat {seat} is not to act")))
    }

    /// A copy with everything `seat` can't see dealt again from `seed`.
    fn redeal(&self, seat: u8, seed: u64) -> PyResult<Self> {
        let mut g = self.clone();
        g.s.redeal(self.seat(seat)?, &mut Rng::new(seed));
        Ok(g)
    }

    /// Answer at random to the end; returns the number of questions asked.
    fn play_random(&mut self, seed: u64) -> u32 {
        sim::play_random(&mut self.s, &mut Rng::new(seed))
    }
}

/// `n` random games in Rust: (questions asked, the most in one game).
#[pyfunction]
#[pyo3(signature = (n, seed = 0, strong_birds = false, n_players = 2))]
fn simulate_random(py: Python<'_>, n: usize, seed: u64, strong_birds: bool, n_players: usize) -> PyResult<(u64, u32)> {
    let seats = players(n_players)?;
    Ok(py.detach(|| {
        let mut rng = Rng::new(seed);
        let (mut all, mut most) = (0, 0);
        for _ in 0..n {
            let k = sim::play_random(&mut State::deal(seats, rng.next_u64(), strong_birds), &mut rng);
            all += k as u64;
            most = most.max(k);
        }
        (all, most)
    }))
}

/// One game per seed between scripted bots, one for each seat, in Rust: points
/// (int32, (games, seats, 7): the categories, then the total), wins (float32,
/// (games, seats), a shared win is shared out) and questions asked (int64, (games,)).
#[pyfunction]
#[pyo3(signature = (bots, seeds, strong_birds = Deck::Mix))]
#[allow(clippy::type_complexity)]
fn play_bot_games<'py>(py: Python<'py>, bots: Vec<String>, seeds: Vec<u64>, strong_birds: Deck)
                       -> PyResult<(Bound<'py, PyAny>, Bound<'py, PyAny>, Bound<'py, PyArray1<i64>>)> {
    let n = players(bots.len())?;
    let bots = bots.iter().map(|b| parse_bot(b)).collect::<PyResult<Vec<_>>>()?;
    let (mut points, mut wins, mut asked) = (Vec::new(), Vec::new(), Vec::new());
    py.detach(|| {
        for &seed in &seeds {
            let mut s = State::deal(n, seed, strong_birds.strong(seed));
            asked.push(sim::play_bots(&mut s, &bots, &mut Rng::new(!seed)) as i64);
            for p in s.seats() {
                points.extend(s.score(p).map(i32::from));
                points.push(s.total(p) as i32);
            }
            let w = s.winners();
            let shared = w.iter().filter(|&&x| x).count() as f32;
            wins.extend(w.iter().map(|&x| f32::from(x) / shared));
        }
    });
    let (games, n) = (seeds.len(), n as usize);
    Ok((PyArray1::from_vec(py, points).reshape([games, n, 7])?.into_any(),
        PyArray1::from_vec(py, wins).reshape([games, n])?.into_any(), PyArray1::from_vec(py, asked)))
}

/// How many numbers a seat sees at a table of `n_players`.
#[pyfunction]
fn obs_dim(n_players: usize) -> PyResult<usize> {
    Ok(obs::obs_dim(players(n_players)?))
}

/// How many answers there are at a table of `n_players`: the first of `ANSWERS`.
#[pyfunction]
fn action_dim(n_players: usize) -> PyResult<usize> {
    Ok(answers_for(players(n_players)?))
}

/// The observation's parts: {name: (from, to)}.
#[pyfunction]
fn obs_layout(py: Python<'_>, n_players: usize) -> PyResult<Bound<'_, PyDict>> {
    let d = PyDict::new(py);
    obs::layout(players(n_players)?).iter().try_for_each(|(k, a, b)| d.set_item(k, (*a, *b)))?;
    Ok(d)
}

#[pymodule]
fn wingspan_core(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_class::<VecEnv>()?;
    m.add_function(wrap_pyfunction!(play_bot_games, m)?)?;
    m.add_function(wrap_pyfunction!(obs_dim, m)?)?;
    m.add_function(wrap_pyfunction!(action_dim, m)?)?;
    m.add_function(wrap_pyfunction!(obs_layout, m)?)?;
    m.add("PLAYER_COUNTS", (MIN_PLAYERS..=MAX_PLAYERS).collect::<Vec<_>>())?;
    // what the numbers in the parts that repeat are, in order
    let d = PyDict::new(m.py());
    d.set_item("place", obs::PLACE_FACTS)?;
    d.set_item("card", obs::CARD_FACTS)?;
    d.set_item("row", obs::ROW_FACTS)?;
    d.set_item("goal", obs::GOAL_FACTS)?;
    d.set_item("stats", obs::STATS)?;
    d.set_item("pinks", obs::PINKS)?;
    d.set_item("yields", facts::YIELDS)?;
    m.add("OBS_FACTS", d)?;
    m.add("PRIV_DIM", PRIV_DIM)?;
    m.add("BOT_NAMES", bots::BOT_NAMES.to_vec())?;
    m.add("CATEGORIES", CATEGORIES.to_vec())?;
    m.add_class::<Game>()?;
    m.add_function(wrap_pyfunction!(simulate_random, m)?)?;
    m.add("N_ANSWERS", N_ANSWERS)?;
    m.add("ANSWERS", (0..N_ANSWERS as u8).map(answer::name).collect::<Vec<_>>())?;
    m.add("DECISIONS", KINDS.to_vec())?;
    m.add("FOODS", FOODS.to_vec())?;
    Ok(())
}
