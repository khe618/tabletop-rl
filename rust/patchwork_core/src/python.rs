//! The Python module: `Game` (one game, for the site), and `Net` with `Memory` (the tree
//! search, self-play, matches, and drawing positions to learn from).

use numpy::{PyArray1, PyArrayMethods, PyReadonlyArray1, PyReadonlyArray2, PyUntypedArrayMethods};
use pyo3::exceptions::{PyIndexError, PyValueError};
use pyo3::prelude::*;
use pyo3::types::{PyBytes, PyDict};

use crate::bots::{self, Bot, BOT_NAMES};
use crate::patches::{cells_of, CELLS, PIECES, LEATHER, PATCHES, SIDE};
use crate::learn::{self, PLACE_DIM};
use crate::net::{self, Layer, HEAD};
use crate::obs::{layout, obs_dim, observe};
use crate::rng::Rng;
use crate::search::{now, Search, Settings, MARGIN_CLIP, MARGIN_COEF};
use crate::selfplay::{self, Player};
use crate::state::{self, n_actions, Event, State, FIRST_PLACE, NOBODY, NOTHING};

fn verr(s: impl Into<String>) -> PyErr {
    PyValueError::new_err(s.into())
}

fn bot_of(name: &str) -> PyResult<Bot> {
    Bot::parse(name).ok_or_else(|| verr(format!("unknown bot {name:?}; choose from {BOT_NAMES:?}")))
}

fn ints(x: &[u8]) -> Vec<i64> {
    x.iter().map(|&v| i64::from(v)).collect()
}

fn event<'py>(py: Python<'py>, e: Event) -> PyResult<Bound<'py, PyDict>> {
    let d = PyDict::new(py);
    let put = |kind: &str, seat: u8, xs: &[(&str, u8)]| {
        d.set_item("kind", kind)?;
        d.set_item("p", seat)?;
        xs.iter().try_for_each(|(k, v)| d.set_item(*k, *v))
    };
    match e {
        Event::Advance { seat, spaces } => put("advance", seat, &[("spaces", spaces)])?,
        Event::Buy { seat, patch, slot } => put("buy", seat, &[("patch", patch), ("slot", slot)])?,
        Event::Place { seat, piece, place } => {
            put("place", seat, &[("piece", piece)])?;
            d.set_item("cells", ints(&PIECES[piece as usize].places[place as usize].cells))?;
        }
        Event::Income { seat, buttons } => put("income", seat, &[("buttons", buttons)])?,
        Event::Leather { seat, lost } => {
            put("leather", seat, &[])?;
            d.set_item("lost", lost)?;
        }
        Event::Square { seat } => put("square", seat, &[])?,
        Event::End { seat } => put("end", seat, &[])?,
    }
    Ok(d)
}

/// One game. A seed and the actions decide everything.
#[pyclass(module = "patchwork_core")]
struct Game {
    g: State,
}

#[pymethods]
impl Game {
    #[new]
    fn new(seed: u64) -> Self {
        Game { g: State::new(seed) }
    }

    fn copy(&self) -> Self {
        Game { g: self.g }
    }

    /// Everything about the position, for the bot in a web page (`page.rs`).
    fn position<'py>(&self, py: Python<'py>) -> Bound<'py, PyBytes> {
        PyBytes::new(py, &self.g.to_bytes())
    }

    #[getter]
    fn done(&self) -> bool {
        self.g.is_over()
    }

    #[getter]
    fn turn(&self) -> usize {
        self.g.seat()
    }

    /// Play an action; returns what happened, as dicts with a `kind`.
    fn step<'py>(&mut self, py: Python<'py>, seat: usize, action: i64) -> PyResult<Vec<Bound<'py, PyDict>>> {
        if self.g.is_over() || seat != self.g.seat() {
            return Err(verr(format!("seat {seat} is not to act")));
        }
        let Some(a) = usize::try_from(action).ok().filter(|&a| self.g.is_legal(a)) else {
            return Err(verr(format!("illegal action {action} for seat {seat}")));
        };
        let mut log = Vec::new();
        self.g.step(a, &mut |e| log.push(e));
        log.into_iter().map(|e| event(py, e)).collect()
    }

    /// The legal actions of the seat to act.
    fn legal(&self) -> Vec<usize> {
        self.g.legal()
    }

    fn observe<'py>(&self, py: Python<'py>, seat: usize) -> PyResult<Bound<'py, PyArray1<f32>>> {
        if seat > 1 {
            return Err(PyIndexError::new_err("seat out of range"));
        }
        let mut row = vec![0.0; obs_dim()];
        observe(&self.g, seat, [0, 0], &mut row);
        Ok(PyArray1::from_vec(py, row))
    }

    fn rewards<'py>(&self, py: Python<'py>, coef: f64, clip: f64) -> Bound<'py, PyArray1<f32>> {
        PyArray1::from_slice(py, &self.g.rewards(coef, clip))
    }

    fn scores<'py>(&self, py: Python<'py>) -> PyResult<Vec<Bound<'py, PyDict>>> {
        let one = |p: usize| {
            let (g, d) = (&self.g, PyDict::new(py));
            d.set_item("buttons", g.buttons[p])?;
            d.set_item("square", if g.square == p as u8 { state::SQUARE_POINTS } else { 0 })?;
            d.set_item("open", -state::OPEN_COST * g.open(p))?;
            d.set_item("total", g.score(p))?;
            d.set_item("first", g.first == p as u8)?;
            Ok(d)
        };
        (0..2).map(one).collect()
    }

    fn bot_act(&self, bot: &str, seed: u64) -> PyResult<usize> {
        if self.g.is_over() {
            return Err(verr("the game is over"));
        }
        Ok(bots::act(bot_of(bot)?, &self.g, &mut Rng(seed)))
    }

    /// The whole table as plain numbers.
    fn view<'py>(&self, py: Python<'py>) -> PyResult<Bound<'py, PyDict>> {
        let (g, d) = (&self.g, PyDict::new(py));
        let seat = |x: u8| (x != NOBODY).then_some(x);
        d.set_item("circle", ints(g.circle()))?;
        d.set_item("hand", (g.hand != NOTHING).then_some(g.hand))?;
        d.set_item("turn", g.turn)?;
        d.set_item("leathers", state::LEATHERS[g.leathers as usize..].iter().map(|&x| i64::from(x)).collect::<Vec<_>>())?;
        d.set_item("square", seat(g.square))?;
        d.set_item("first", seat(g.first))?;
        let one = |p: usize| {
            let s = PyDict::new(py);
            s.set_item("time", g.time[p])?;
            s.set_item("buttons", g.buttons[p])?;
            s.set_item("income", g.income[p])?;
            s.set_item("open", g.open(p))?;
            s.set_item("score", g.score(p))?;
            s.set_item("filled", ints(&cells_of(g.filled[p])))?;
            Ok(s)
        };
        d.set_item("players", (0..2).map(one).collect::<PyResult<Vec<_>>>()?)?;
        Ok(d)
    }
}

type Weights<'py> = (PyReadonlyArray2<'py, f32>, PyReadonlyArray1<'py, f32>);

fn layer(x: &Weights<'_>) -> PyResult<Layer> {
    let flat = |e: numpy::AsSliceError| verr(e.to_string());
    if x.0.shape()[1] != x.1.shape()[0] {
        return Err(verr("weights and bias don't fit"));
    }
    Layer::new(x.0.as_slice().map_err(flat)?.to_vec(), x.1.as_slice().map_err(flat)?.to_vec()).map_err(verr)
}

/// The latest positions of self-play, for the trainer.
#[pyclass(module = "patchwork_core")]
struct Memory {
    m: learn::Memory,
    most: usize,
}

#[pymethods]
impl Memory {
    #[new]
    fn new(most: usize) -> Self {
        Memory { m: learn::Memory::default(), most: most.max(1) }
    }

    fn __len__(&self) -> usize {
        self.m.rows.len()
    }

    /// `n` positions at random as arrays (see `learn::Batch`), each turned or mirrored.
    fn draw<'py>(&self, py: Python<'py>, n: usize, seed: u64) -> PyResult<Bound<'py, PyDict>> {
        if self.m.rows.is_empty() {
            return Err(verr("nothing to draw from"));
        }
        let b = py.detach(|| self.m.draw(n, &mut Rng(seed)));
        let (d, places) = (PyDict::new(py), b.of.len());
        d.set_item("obs", PyArray1::from_vec(py, b.obs).reshape([n, obs_dim()])?)?;
        d.set_item("choices", PyArray1::from_vec(py, b.choices).reshape([n, FIRST_PLACE])?)?;
        d.set_item("choice_policy", PyArray1::from_vec(py, b.choice_policy).reshape([n, FIRST_PLACE])?)?;
        d.set_item("places", PyArray1::from_vec(py, b.places).reshape([places, PLACE_DIM])?)?;
        d.set_item("of", PyArray1::from_vec(py, b.of))?;
        d.set_item("place_policy", PyArray1::from_vec(py, b.place_policy))?;
        d.set_item("result", PyArray1::from_vec(py, b.result))?;
        d.set_item("value", PyArray1::from_vec(py, b.value))?;
        Ok(d)
    }
}

/// A trained network, and what can be done with it at the engine's speed.
#[pyclass(module = "patchwork_core", frozen)]
struct Net {
    net: net::Net,
}

#[pymethods]
impl Net {
    #[new]
    fn new(trunk: Vec<Weights<'_>>, pi: Weights<'_>, v: Weights<'_>) -> PyResult<Self> {
        let trunk = trunk.iter().map(layer).collect::<PyResult<_>>()?;
        Ok(Net { net: net::Net::new(trunk, layer(&pi)?, layer(&v)?).map_err(verr)? })
    }

    /// (value for the seat to act, [(action, logit)]), without looking ahead.
    fn eval(&self, game: &Game) -> PyResult<(f32, Vec<(u16, f32)>)> {
        if game.g.is_over() {
            return Err(verr("the game is over"));
        }
        let mut x = net::Scratch::default();
        Ok((self.net.eval(&game.g, &mut x), x.moves))
    }

    /// Search `game` for the seat to act. Returns (action, [(action, log-odds, result or
    /// None)], value, positions looked at). It stops after `seconds`, if given, with what it has.
    #[pyo3(signature = (game, sims, seed = 0, top = 16, scale = 0.25, seconds = None))]
    #[allow(clippy::type_complexity, clippy::too_many_arguments)]
    fn search(&self, py: Python<'_>, game: &Game, sims: usize, seed: u64, top: usize, scale: f32,
              seconds: Option<f64>) -> PyResult<(usize, Vec<(usize, f32, Option<f32>)>, f32, usize)> {
        let g = game.g;
        if g.is_over() {
            return Err(verr("the game is over"));
        }
        let deadline = seconds.map(|s| now() + 1000.0 * s.max(0.0));
        let x = py.detach(|| {
            let cfg = Settings { sims, top, scale, noise: 0.0, deadline };
            Search::new(&self.net, cfg).run(&g, &mut Rng(seed))
        });
        Ok((x.action, x.moves, x.value, x.sims))
    }

    /// Games against itself, whose positions go to `memory`. Returns totals.
    #[pyo3(signature = (memory, games, sims, quick, full, seed, threads, top = 16, scale = 0.25, noise = 1.0))]
    #[allow(clippy::too_many_arguments)]
    fn selfplay<'py>(&self, py: Python<'py>, memory: &mut Memory, games: usize, sims: usize, quick: usize, full: f32,
                     seed: u64, threads: usize, top: usize, scale: f32, noise: f32) -> PyResult<Bound<'py, PyDict>> {
        let cfg = Settings { sims, top, scale, noise, deadline: None };
        let t = py.detach(|| selfplay::play(&self.net, games, cfg, quick, full, seed, threads));
        let missed: f32 = t.rows.iter().map(|r| (r.value - r.result).powi(2)).sum::<f32>() / t.rows.len().max(1) as f32;
        let d = PyDict::new(py);
        d.set_item("rows", t.rows.len())?;
        d.set_item("moves", t.moves)?;
        d.set_item("points", t.points)?;
        d.set_item("open", t.open)?;
        d.set_item("starts", t.starts)?;
        d.set_item("squares", t.squares)?;
        d.set_item("surprise", missed)?;
        memory.m.add(t.rows, memory.most);
        Ok(d)
    }

    /// Play `game` to its end `n` times after each of `actions` (-1: the network's choice):
    /// did seat 0 win, as (actions, n). See `selfplay::playouts`.
    #[pyo3(signature = (game, actions, n, seed, sharp = 1.0))]
    fn playouts<'py>(&self, py: Python<'py>, game: &Game, actions: Vec<i64>, n: usize, seed: u64,
                     sharp: f32) -> PyResult<Bound<'py, PyAny>> {
        let g = game.g;
        let first = |&a: &i64| usize::try_from(a).ok().filter(|&a| g.is_legal(a));
        if g.is_over() || actions.iter().any(|a| *a != -1 && first(a).is_none()) {
            return Err(verr("playouts need an unfinished game and legal actions"));
        }
        let first: Vec<_> = actions.iter().map(first).collect();
        let out = py.detach(|| selfplay::playouts(&self.net, &g, &first, n, sharp, seed));
        Ok(PyArray1::from_vec(py, out).reshape([first.len(), n])?.into_any())
    }

    /// This network against `other` (a `Net` or a scripted bot's name): per game, 1 for a win,
    /// own points, and the other's. Pairs of games share a seed and swap seats.
    /// `sims` 0: no search, just the likeliest move.
    #[pyo3(signature = (other, games, sims = 0, other_sims = 0, seed = 1, threads = 4, top = 16, scale = 0.25,
                        other_scale = 0.25))]
    #[allow(clippy::too_many_arguments)]
    fn matches<'py>(&self, py: Python<'py>, other: &Bound<'py, PyAny>, games: usize, sims: usize, other_sims: usize,
                    seed: u64, threads: usize, top: usize, scale: f32,
                    other_scale: f32) -> PyResult<Bound<'py, PyAny>> {
        let a = Player::Net(&self.net, Settings { sims, top, scale, ..Default::default() });
        let rival: Option<PyRef<'_, Net>> = other.extract().ok();
        let rival = rival.as_deref();
        let b = match rival {
            Some(x) => Player::Net(&x.net, Settings { sims: other_sims, top, scale: other_scale, ..Default::default() }),
            None => Player::Bot(bot_of(&other.extract::<String>()?)?),
        };
        let out = py.detach(|| selfplay::matches(&a, &b, games, seed, threads));
        Ok(PyArray1::from_vec(py, out.into_iter().flatten().collect()).reshape([games, 3])?.into_any())
    }
}

/// Every piece: cost, time, income, size and shape (rows of `#` and `.`). The last is the leather patch.
#[pyfunction]
fn pieces(py: Python<'_>) -> PyResult<Vec<Bound<'_, PyDict>>> {
    let one = |g: &crate::patches::Patch| {
        let d = PyDict::new(py);
        for (k, v) in [("cost", g.cost), ("time", g.time), ("income", g.income), ("size", g.size)] {
            d.set_item(k, v)?;
        }
        d.set_item("shape", g.shape.to_vec())?;
        Ok(d)
    };
    PIECES.iter().map(one).collect()
}

/// The cells (row by row, from 0) of every place of a piece; action `FIRST_PLACE + i` is the `i`-th.
#[pyfunction]
fn places(piece: usize) -> PyResult<Vec<Vec<i64>>> {
    let g = PIECES.get(piece).ok_or_else(|| PyIndexError::new_err("no such piece"))?;
    Ok(g.places.iter().map(|x| ints(&x.cells)).collect())
}

#[pymodule]
fn patchwork_core(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_class::<Game>()?;
    m.add_class::<Memory>()?;
    m.add_class::<Net>()?;
    m.add_function(wrap_pyfunction!(pieces, m)?)?;
    m.add_function(wrap_pyfunction!(places, m)?)?;
    m.add("BOT_NAMES", BOT_NAMES.to_vec())?;
    m.add("OBS_DIM", obs_dim())?;
    m.add("OBS_LAYOUT", layout())?;
    m.add("N_ACTIONS", n_actions())?;
    m.add("FIRST_PLACE", FIRST_PLACE)?;
    m.add("HEAD_DIM", HEAD)?;
    m.add("PLACE_DIM", PLACE_DIM)?;
    m.add("PATCHES", PATCHES)?;
    m.add("LEATHER", LEATHER)?;
    m.add("SIDE", SIDE)?;
    m.add("CELLS", CELLS)?;
    m.add("END", state::END)?;
    m.add("INCOMES", ints(&state::INCOMES))?;
    m.add("LEATHERS", ints(&state::LEATHERS))?;
    m.add("SQUARE", (state::SQUARE, state::SQUARE_POINTS))?;
    m.add("OPEN_COST", state::OPEN_COST)?;
    m.add("MARGIN", (MARGIN_COEF, MARGIN_CLIP))?;
    Ok(())
}
