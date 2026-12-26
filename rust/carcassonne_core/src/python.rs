//! The Python module: `Game` (one game, for the site and tests), `Net` (the trained
//! network as a player) and batches of games on all cores (`lessons`, `arena`).

use numpy::ndarray::{Array2, Array4};
use numpy::{IntoPyArray, PyArray1, PyArray2, PyArray4, PyReadonlyArray1, PyReadonlyArray2};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::PyDict;
use std::time::Duration;

use crate::net::{Cache, Layer, Net as Weights};
use crate::obs::{encode, F, G, H};
use crate::players::{bot_move, moves, total, value, Bot, Move, BOT_NAMES};
use crate::rng::Rng;
use crate::search::{deepen, outlook, trace, Depth};
use crate::selfplay::{game, lesson, spread, Learn, Player, Sample};
use crate::state::{Phase, State, CATEGORIES, MAX_PLAYERS, N_ACTIONS};
use crate::view;

fn verr(s: impl Into<String>) -> PyErr {
    PyValueError::new_err(s.into())
}

fn seats(n: usize) -> PyResult<()> {
    if (2..=MAX_PLAYERS).contains(&n) { Ok(()) } else { Err(verr("2 to 5 players")) }
}

fn bot(name: &str) -> PyResult<Bot> {
    Bot::parse(name).ok_or_else(|| verr(format!("unknown bot {name:?}; choose from {BOT_NAMES:?}")))
}

#[pyclass(module = "carcassonne_core")]
#[derive(Clone)]
pub struct Game {
    s: Box<State>,
}

impl Game {
    /// The action now that starts move `m`.
    fn action(&self, m: &Move) -> usize {
        if self.s.phase == Phase::Lay { m.lay } else { m.settle }
    }
}

#[pymethods]
impl Game {
    #[new]
    #[pyo3(signature = (seed, players = 3))]
    fn new(seed: u64, players: usize) -> PyResult<Self> {
        seats(players)?;
        let mut s = Box::new(State::deal(seed, players));
        s.record = true;
        Ok(Game { s })
    }

    fn copy(&self) -> Self {
        self.clone()
    }

    #[getter]
    fn done(&self) -> bool {
        self.s.is_over()
    }

    /// The seat to move (None once the game is over).
    #[getter]
    fn turn(&self) -> Option<usize> {
        (!self.s.is_over()).then_some(self.s.turn)
    }

    /// The legal actions of the seat to move.
    fn legal(&self) -> Vec<usize> {
        self.s.legal()
    }

    fn step(&mut self, action: usize) -> PyResult<()> {
        self.s.step(action).map_err(verr)
    }

    /// Everything public, as JSON; with `choices` also what the seat to move can do.
    #[pyo3(signature = (choices = false))]
    fn view(&self, choices: bool) -> String {
        view::view(&self.s, choices).to_string()
    }

    /// +1 for first place to -1 for last, per seat.
    fn placing(&self) -> Vec<f32> {
        self.s.placing()[..self.s.n].to_vec()
    }

    fn scores<'py>(&self, py: Python<'py>) -> PyResult<Vec<Bound<'py, PyDict>>> {
        let one = |p: usize| {
            let d = PyDict::new(py);
            for (k, v) in CATEGORIES.iter().zip(self.s.by_kind[p]) {
                d.set_item(*k, v)?;
            }
            d.set_item("total", self.s.score[p])?;
            Ok(d)
        };
        (0..self.s.n).map(one).collect()
    }

    /// The action a scripted bot takes now.
    fn bot_act(&self, name: &str, seed: u64) -> PyResult<usize> {
        let b = bot(name)?;
        if self.s.is_over() {
            return Err(verr("the game is over"));
        }
        let ms = moves(&self.s);
        Ok(self.action(&ms[bot_move(b, &self.s, &ms, &mut Rng(seed))]))
    }

    /// The network's inputs with the game as it stands, from seat `p`: (global,
    /// features, empty places).
    fn features<'py>(&self, py: Python<'py>, p: usize) -> PyResult<(Bound<'py, PyArray1<f32>>, Bound<'py, PyArray2<f32>>, Bound<'py, PyArray2<f32>>)> {
        if p >= self.s.n {
            return Err(verr("no such seat"));
        }
        let e = encode(&self.s, p);
        let t = Array2::from_shape_vec((e.tokens.len(), F), e.tokens.concat()).unwrap();
        let h = Array2::from_shape_vec((e.places.len(), H), e.places.concat()).unwrap();
        Ok((PyArray1::from_slice(py, &e.global), t.into_pyarray(py), h.into_pyarray(py)))
    }
}

/// The trained network. `layers`: (weights, biases) pairs, inputs along the first axis.
#[pyclass(module = "carcassonne_core", frozen)]
pub struct Net {
    w: Weights,
}

#[pymethods]
impl Net {
    #[new]
    fn new(layers: Vec<(PyReadonlyArray2<'_, f32>, PyReadonlyArray1<'_, f32>)>) -> PyResult<Self> {
        let ls = layers.iter()
            .map(|(w, b)| {
                let a = w.as_array();
                Layer { n_in: a.shape()[0], n_out: a.shape()[1], w: a.iter().copied().collect(),
                        b: b.as_array().iter().copied().collect() }
            })
            .collect();
        Ok(Net { w: Weights::new(ls).map_err(verr)? })
    }

    /// (placing, margin) as the network sees the game as it stands, for seat `p`: the
    /// answer to `Game.features(p)`.
    fn value(&self, game: &Game, p: usize) -> PyResult<(f32, f32)> {
        if p >= game.s.n {
            return Err(verr("no such seat"));
        }
        Ok(self.w.eval(&encode(&game.s, p), &mut Cache::default()))
    }

    /// The seat to move's options: `[(action, value, placing)]`, an action's value being
    /// that of the best way to go on with the turn. `sims` futures are followed for each
    /// of the `top` moves, for at most `seconds`.
    #[pyo3(signature = (game, sims = 0, top = 6, rounds = 1, seconds = 1.5, seed = 0))]
    fn think(&self, py: Python<'_>, game: &Game, sims: usize, top: usize, rounds: usize, seconds: f64, seed: u64)
             -> PyResult<Vec<(usize, f32, f32)>> {
        if game.s.is_over() {
            return Err(verr("the game is over"));
        }
        let limit = Duration::try_from_secs_f64(seconds).map_err(|e| verr(e.to_string()))?;
        Ok(py.detach(|| {
            let (s, ms, mut c) = (&game.s, moves(&game.s), Cache::default());
            let mut v: Vec<_> = ms.iter().map(|m| value(&self.w, &m.after, s.turn, &mut c)).collect();
            if sims > 0 {
                let d = Depth { top, sims, rounds: rounds.max(1) };
                deepen(&self.w, s, &ms, &mut v, d, &mut Rng(seed), &mut c, Some(limit));
            }
            let mut out: Vec<(usize, f32, f32)> = Vec::new();
            for (m, &x) in ms.iter().zip(&v) {
                let a = game.action(m);
                match out.iter_mut().find(|o| o.0 == a) {
                    Some(o) => if total(x) > o.1 { *o = (a, total(x), x.0) },
                    None => out.push((a, total(x), x.0)),
                }
            }
            out
        }))
    }

    /// Where every seat stands after each of `actions` (-1: the network's choice) and `turns`
    /// more turns, in `n` futures, the network in every seat: (actions, n, seats, 3), the
    /// last being `search::Standing`. Every action meets the same futures.
    fn outlook<'py>(&self, py: Python<'py>, game: &Game, actions: Vec<i64>, turns: usize, n: usize, seed: u64)
                    -> PyResult<Bound<'py, PyArray4<f32>>> {
        if game.s.is_over() {
            return Err(verr("the game is over"));
        }
        let out: Option<Vec<f32>> = py.detach(|| {
            let (s, ms, mut c, mut rng) = (&game.s, moves(&game.s), Cache::default(), Rng(seed));
            let v: Vec<f32> = ms.iter().map(|m| total(value(&self.w, &m.after, s.turn, &mut c))).collect();
            let seeds: Vec<u64> = (0..n).map(|_| rng.next()).collect();
            let mut out = Vec::with_capacity(actions.len() * n * s.n * 3);
            for &a in &actions {
                // the best way to go on with the turn
                let k = (0..ms.len()).filter(|&i| a == -1 || game.action(&ms[i]) as i64 == a)
                    .max_by(|&i, &j| v[i].total_cmp(&v[j]))?;
                for &sd in &seeds {
                    out.extend(outlook(&self.w, &ms[k].after, s.turn, turns, sd, &mut c).concat());
                }
            }
            Some(out)
        });
        let out = out.ok_or_else(|| verr("illegal action"))?;
        Ok(Array4::from_shape_vec((actions.len(), n, game.s.n, 3), out).unwrap().into_pyarray(py))
    }

    /// `games` games of the network against itself, `players` at the table: a row per turn, how the mover stood
    /// after it (placing, margin, tiles left) and its share of first place in the end.
    #[pyo3(signature = (games, seed, players = 3, threads = 4))]
    fn trace<'py>(&self, py: Python<'py>, games: usize, seed: u64, players: usize, threads: usize)
                  -> PyResult<Bound<'py, PyArray2<f32>>> {
        seats(players)?;
        let rows = py.detach(|| spread(games, threads, |i, c| trace(&self.w, players, seed.wrapping_add(i as u64), c))).concat();
        Ok(Array2::from_shape_vec((rows.len(), 4), rows.concat()).unwrap().into_pyarray(py))
    }
}

type Flat<'py> = (Bound<'py, PyArray2<f32>>, Bound<'py, PyArray2<f32>>, Bound<'py, PyArray1<i64>>,
                  Bound<'py, PyArray2<f32>>, Bound<'py, PyArray1<i64>>, Bound<'py, PyArray2<f32>>);

/// Positions side by side: `(globals, features, features per row, empty places,
/// places per row, targets)`.
fn flat<'py>(py: Python<'py>, rows: &[Sample]) -> Flat<'py> {
    let (mut g, mut t) = (Vec::with_capacity(rows.len() * G), Vec::new());
    let (mut h, mut m) = (Vec::new(), Vec::with_capacity(rows.len()));
    let (mut k, mut y) = (Vec::with_capacity(rows.len()), Vec::with_capacity(rows.len() * 2));
    for x in rows {
        g.extend_from_slice(&x.at.global);
        x.at.tokens.iter().for_each(|o| t.extend_from_slice(o));
        k.push(x.at.tokens.len() as i64);
        x.at.places.iter().for_each(|o| h.extend_from_slice(o));
        m.push(x.at.places.len() as i64);
        y.extend([x.target.0, x.target.1]);
    }
    let two = |v: Vec<f32>, w: usize| Array2::from_shape_vec((v.len() / w, w), v).unwrap().into_pyarray(py);
    (two(g, G), two(t, F), k.into_pyarray(py), two(h, H), m.into_pyarray(py), two(y, 2))
}

/// Self-play for the trainer: `(positions, compared, moves per comparison, final scores)`,
/// the first two as `flat` gives them. A share `ahead` of the moves is thought through
/// (`sims`, `top`, `rounds`), and what that found for each move followed is in `compared`.
/// `who` is a network or a scripted bot's name.
#[pyfunction]
#[pyo3(signature = (who, games, seed, players = 3, explore = 0.1, temp = 0.05, lam = 0.7, ahead = 1.0, sims = 0, top = 4, rounds = 1, threads = 4))]
#[allow(clippy::too_many_arguments)]
fn lessons<'py>(py: Python<'py>, who: &Bound<'py, PyAny>, games: usize, seed: u64, players: usize, explore: f32, temp: f32, lam: f32, ahead: f32,
                sims: usize, top: usize, rounds: usize, threads: usize) -> PyResult<(Flat<'py>, Flat<'py>, Vec<usize>, Vec<Vec<i32>>)> {
    seats(players)?;
    let net = who.cast::<Net>().ok().map(|n| n.get());
    let b = if net.is_none() { Some(bot(&who.extract::<String>()?)?) } else { None };
    let l = Learn { explore, temp, lambda: lam, ahead };
    let d = Depth { top, sims, rounds };
    let res = py.detach(|| spread(games, threads, |i, c| {
        let p = net.map_or_else(|| Player::Bot(b.unwrap()), |n| Player::Net(&n.w, d));
        let (v, cmp, s) = lesson(p, players, seed.wrapping_add(i as u64), l, c);
        (v, cmp, s.score[..players].to_vec())
    }));
    let (mut rows, mut pairs, mut sizes, mut scores) = (Vec::new(), Vec::new(), Vec::new(), Vec::new());
    for (samples, compared, sc) in res {
        rows.extend(samples);
        for one in compared {
            sizes.push(one.len());
            pairs.extend(one);
        }
        scores.push(sc);
    }
    Ok((flat(py, &rows), flat(py, &pairs), sizes, scores))
}

/// One seat of `a` against `b` in the others (networks or bots' names), `a` in each seat in
/// turn: per game (a's seat, final scores). `a_sims`, `b_sims`: futures per move.
#[pyfunction]
#[pyo3(signature = (a, b, games, seed, players = 3, a_sims = 0, b_sims = 0, top = 6, rounds = 1, threads = 4))]
#[allow(clippy::too_many_arguments)]
fn arena(py: Python<'_>, a: &Bound<'_, PyAny>, b: &Bound<'_, PyAny>, games: usize, seed: u64, players: usize, a_sims: usize,
         b_sims: usize, top: usize, rounds: usize, threads: usize) -> PyResult<Vec<(usize, Vec<i32>)>> {
    seats(players)?;
    let (na, nb) = (a.cast::<Net>().ok().map(|n| n.get()), b.cast::<Net>().ok().map(|n| n.get()));
    let name = |n: Option<&Net>, x: &Bound<'_, PyAny>| match n {
        Some(_) => Ok(Bot::Random),
        None => bot(&x.extract::<String>()?),
    };
    let (ba, bb) = (name(na, a)?, name(nb, b)?);
    Ok(py.detach(|| spread(games, threads, |i, c| {
        let pa = match na { Some(n) => Player::Net(&n.w, Depth { top, sims: a_sims, rounds }), None => Player::Bot(ba) };
        let pb = match nb { Some(n) => Player::Net(&n.w, Depth { top, sims: b_sims, rounds }), None => Player::Bot(bb) };
        let me = i % players;
        // the same deal for each seat a takes
        let who: Vec<Player> = (0..players).map(|p| if p == me { pa } else { pb }).collect();
        let s = game(&who, seed.wrapping_add((i / players) as u64), c);
        (me, s.score[..players].to_vec())
    })))
}

/// The kinds of tile, as JSON.
#[pyfunction]
fn kinds() -> String {
    view::kinds().to_string()
}

#[pymodule]
fn carcassonne_core(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_class::<Game>()?;
    m.add_class::<Net>()?;
    m.add_function(wrap_pyfunction!(lessons, m)?)?;
    m.add_function(wrap_pyfunction!(arena, m)?)?;
    m.add_function(wrap_pyfunction!(kinds, m)?)?;
    m.add("N_ACTIONS", N_ACTIONS)?;
    m.add("MAX_PLAYERS", MAX_PLAYERS)?;
    m.add("GLOBAL_DIM", G)?;
    m.add("TOKEN_DIM", F)?;
    m.add("PLACE_DIM", H)?;
    m.add("BOT_NAMES", BOT_NAMES.to_vec())?;
    m.add("CATEGORIES", CATEGORIES.to_vec())?;
    Ok(())
}
