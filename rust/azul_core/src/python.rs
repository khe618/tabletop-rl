//! The Python module: `Game` (one game, for the site), `VecEnv` (many, for the ordinary
//! trainer) and `Net` (the tree search, self-play and matches).

use std::time::{Duration, Instant};

use numpy::{PyArray1, PyArrayMethods, PyReadonlyArray1, PyReadonlyArray2, PyReadwriteArray2, PyUntypedArrayMethods};
use pyo3::exceptions::{PyIndexError, PyValueError};
use pyo3::prelude::*;
use pyo3::types::{PyDict, PyList};

use crate::bots::{self, Bot, BOT_NAMES};
use crate::net::{self, Between, Layer};
use crate::obs::{layout, obs_dim, observe};
use crate::rng::Rng;
use crate::search::{n_values, Search, Settings, MARGIN_CLIP, MARGIN_COEF};
use crate::selfplay::{self, Player};
use crate::state::{self, n_actions, Event, Phase, State, COLORS, FLOOR, MARKER, MAX_SEATS, ROWS};

fn verr(s: impl Into<String>) -> PyErr {
    PyValueError::new_err(s.into())
}

fn players_ok(n: usize) -> PyResult<usize> {
    if (2..=MAX_SEATS).contains(&n) { Ok(n) } else { Err(verr("Azul is for 2 to 4 players")) }
}

fn bot_of(name: &str) -> PyResult<Bot> {
    Bot::parse(name).ok_or_else(|| verr(format!("unknown bot {name:?}; choose from {BOT_NAMES:?}")))
}

fn play(g: &mut State, seat: usize, a: i64, log: impl FnMut(Event)) -> PyResult<()> {
    if g.is_over() || seat != g.turn {
        return Err(verr(format!("seat {seat} is not to act")));
    }
    match usize::try_from(a).ok().filter(|&a| g.is_legal(a)) {
        Some(a) => g.step(a, log),
        None => return Err(verr(format!("illegal action {a} for seat {seat}"))),
    }
    Ok(())
}

fn scores<'py>(py: Python<'py>, g: &State) -> PyResult<Vec<Bound<'py, PyDict>>> {
    let one = |q: &state::Seat| {
        let d = PyDict::new(py);
        let over = i16::from(g.is_over());
        d.set_item("tiles", q.placed)?;
        d.set_item("floor", -q.lost)?;
        d.set_item("rows", over * state::ROW_BONUS * q.full_rows())?;
        d.set_item("columns", over * state::COLUMN_BONUS * q.full_columns())?;
        d.set_item("colors", over * state::COLOR_BONUS * q.full_colors())?;
        d.set_item("total", q.score)?;
        d.set_item("full_rows", q.full_rows())?;
        Ok(d)
    };
    g.seats[..g.n].iter().map(one).collect()
}

fn event<'py>(py: Python<'py>, e: Event) -> PyResult<Bound<'py, PyDict>> {
    let d = PyDict::new(py);
    let put = |kind: &str, xs: &[(&str, i16)]| {
        d.set_item("kind", kind)?;
        xs.iter().try_for_each(|(k, v)| d.set_item(*k, *v))
    };
    let i = i16::from;
    match e {
        Event::Take { seat, source, color, n, line, fallen, marker } => put("take", &[
            ("p", i(seat)), ("source", i(source)), ("color", i(color)), ("n", i(n)), ("line", i(line)),
            ("fallen", i(fallen)), ("marker", i16::from(marker))])?,
        Event::Place { seat, row, color, across, down } => put("place", &[
            ("p", i(seat)), ("row", i(row)), ("color", i(color)), ("across", across), ("down", down),
            ("points", (across + down).max(1))])?,
        Event::Floor { seat, lost } => put("floor", &[("p", i(seat)), ("lost", lost)])?,
        Event::Bonus { seat, rows, columns, colors } => put("bonus", &[
            ("p", i(seat)), ("rows", rows), ("columns", columns), ("colors", colors)])?,
        Event::Deal { round } => put("deal", &[("round", i(round))])?,
    }
    Ok(d)
}

/// One game. A seed and the actions decide everything.
#[pyclass(module = "azul_core")]
struct Game {
    g: State,
}

#[pymethods]
impl Game {
    #[new]
    #[pyo3(signature = (seed, n_players = 2))]
    fn new(seed: u64, n_players: usize) -> PyResult<Self> {
        Ok(Game { g: State::new(players_ok(n_players)?, seed) })
    }

    fn copy(&self) -> Self {
        Game { g: self.g }
    }

    /// Make the tiles of later rounds a new random draw.
    fn reseed(&mut self, seed: u64) {
        self.g.reseed(seed);
    }

    #[getter]
    fn done(&self) -> bool {
        self.g.is_over()
    }

    #[getter]
    fn turn(&self) -> usize {
        self.g.turn
    }

    #[getter]
    fn round(&self) -> u8 {
        self.g.round
    }

    /// Play a turn; returns what happened, as dicts with a `kind`.
    fn step<'py>(&mut self, py: Python<'py>, seat: usize, action: i64) -> PyResult<Vec<Bound<'py, PyDict>>> {
        let mut log = Vec::new();
        play(&mut self.g, seat, action, |e| log.push(e))?;
        log.into_iter().map(|e| event(py, e)).collect()
    }

    /// The legal actions of the seat to act.
    fn legal(&self) -> Vec<usize> {
        self.g.legal()
    }

    fn observe<'py>(&self, py: Python<'py>, seat: usize) -> PyResult<Bound<'py, PyArray1<f32>>> {
        if seat >= self.g.n {
            return Err(PyIndexError::new_err("seat out of range"));
        }
        let mut row = vec![0.0; obs_dim(self.g.n)];
        observe(&self.g, seat, &mut row);
        Ok(PyArray1::from_vec(py, row))
    }

    fn rewards<'py>(&self, py: Python<'py>, coef: f64, clip: f64) -> Bound<'py, PyArray1<f32>> {
        PyArray1::from_slice(py, &self.g.rewards(coef, clip)[..self.g.n])
    }

    fn scores<'py>(&self, py: Python<'py>) -> PyResult<Vec<Bound<'py, PyDict>>> {
        scores(py, &self.g)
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
        let ints = |x: &[u8]| x.iter().map(|&v| i64::from(v)).collect::<Vec<_>>();
        d.set_item("center", ints(&g.sources[0]))?;
        d.set_item("factories", g.sources[1..g.n_sources()].iter().map(|x| ints(x)).collect::<Vec<_>>())?;
        d.set_item("marker", g.marker)?;
        d.set_item("bag", ints(&g.bag))?;
        d.set_item("lid", ints(&g.lid))?;
        d.set_item("turn", g.turn)?;
        d.set_item("next", g.next)?;
        d.set_item("round", g.round)?;
        let seats = PyList::empty(py);
        for q in &g.seats[..g.n] {
            let s = PyDict::new(py);
            let row = |r: usize| (0..COLORS).map(|c| state::has(&q.wall, r, c)).collect::<Vec<_>>();
            s.set_item("wall", (0..ROWS).map(row).collect::<Vec<_>>())?;
            s.set_item("lines", q.lines.iter().map(|l| (i64::from(l.color), i64::from(l.n))).collect::<Vec<_>>())?;
            s.set_item("floor", ints(&q.floor[..q.n_floor as usize]))?;
            s.set_item("score", q.score)?;
            seats.append(s)?;
        }
        d.set_item("players", seats)?;
        Ok(d)
    }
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
    history: Vec<(u8, u16)>,
}

/// Many games behind one numpy-friendly object (`tabletop_rl.rl.vecenv`). One seat acts at a
/// time, so `step` plays every action at once. A finished game stays finished until `reset`.
#[pyclass(module = "azul_core")]
struct VecEnv {
    slots: Vec<Slot>,
    players: usize,
    margin_coef: f64,
    margin_clip: f64,
}

impl VecEnv {
    fn slot(&self, e: i64) -> PyResult<&Slot> {
        let slot = usize::try_from(e).ok().and_then(|e| self.slots.get(e));
        slot.ok_or_else(|| PyIndexError::new_err(format!("env id {e} out of range")))
    }

    fn start(&self, seed: u64) -> Slot {
        Slot { g: State::new(self.players, seed), seed, history: Vec::new() }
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
    /// `n_envs` games; game `i` starts from seed `seed + i`.
    #[new]
    fn new(n_envs: usize, seed: u64, margin_coef: f64, margin_clip: f64, n_players: usize) -> PyResult<Self> {
        let mut v = VecEnv { slots: Vec::new(), players: players_ok(n_players)?, margin_coef, margin_clip };
        v.slots = (0..n_envs).map(|i| v.start(seed.wrapping_add(i as u64))).collect();
        Ok(v)
    }

    /// Start a new game in slot `env_id`, dealt from `seed`.
    fn reset(&mut self, env_id: i64, seed: u64) -> PyResult<()> {
        self.slot(env_id)?;
        self.slots[env_id as usize] = self.start(seed);
        Ok(())
    }

    /// Copy game `src_env` of `src` into slots `env_ids`, each with the tiles of later rounds
    /// drawn from its own seed. The copies have no history or seed of their own, so they can't
    /// be exported as logs. (`seat` is there because other games hide things from each seat.)
    fn fork(&mut self, src: PyRef<'_, VecEnv>, src_env: i64, seat: usize, env_ids: &Bound<'_, PyAny>,
            seeds: &Bound<'_, PyAny>) -> PyResult<()> {
        let (ids, seeds) = (idx_vec(env_ids)?, idx_vec(seeds)?);
        if ids.len() != seeds.len() || seat >= self.players || src.players != self.players {
            return Err(verr("env_ids and seeds differ in length, or the seat is out of range"));
        }
        let from = src.slot(src_env)?;
        for (&e, &sd) in ids.iter().zip(&seeds) {
            self.slot(e)?;
            let mut g = from.g;
            g.reseed(sd as u64);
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
    /// (float32, C-contiguous, shape (>= k, obs_dim)).
    fn observe_into(&self, py: Python<'_>, mut buf: PyReadwriteArray2<'_, f32>, env_ids: &Bound<'_, PyAny>,
                    seats: &Bound<'_, PyAny>) -> PyResult<()> {
        let (pairs, dim) = (self.pairs(env_ids, seats)?, obs_dim(self.players));
        fits(buf.shape(), pairs.len(), dim)?;
        let out = buf.as_slice_mut().map_err(|_| verr("buffer must be C-contiguous"))?;
        let slots = &self.slots;
        py.detach(|| out.chunks_exact_mut(dim).zip(&pairs).for_each(|(row, &(e, p))| observe(&slots[e].g, p, row)));
        Ok(())
    }

    /// Write the legal mask of each (env, seat) into row i of `buf` (bool, C-contiguous,
    /// shape (>= k, n_actions)): all False if that seat isn't to act.
    fn masks_into(&self, py: Python<'_>, mut buf: PyReadwriteArray2<'_, bool>, env_ids: &Bound<'_, PyAny>,
                  seats: &Bound<'_, PyAny>) -> PyResult<()> {
        let (pairs, dim) = (self.pairs(env_ids, seats)?, n_actions(self.players));
        fits(buf.shape(), pairs.len(), dim)?;
        let out = buf.as_slice_mut().map_err(|_| verr("buffer must be C-contiguous"))?;
        let slots = &self.slots;
        py.detach(|| {
            for (row, &(e, p)) in out.chunks_exact_mut(dim).zip(&pairs) {
                row.fill(false);
                if p == slots[e].g.turn {
                    slots[e].g.each_legal(|a| row[a] = true);
                }
            }
        });
        Ok(())
    }

    /// Play one action per (env, seat). Returns the ids (int64) of the games that finished.
    /// ValueError if a seat isn't to act or its action isn't legal; earlier rows are played.
    fn step<'py>(&mut self, py: Python<'py>, env_ids: &Bound<'_, PyAny>, seats: &Bound<'_, PyAny>,
                 actions: &Bound<'_, PyAny>) -> PyResult<Bound<'py, PyArray1<i64>>> {
        let (pairs, actions) = (self.pairs(env_ids, seats)?, idx_vec(actions)?);
        if pairs.len() != actions.len() {
            return Err(verr("actions and env_ids differ in length"));
        }
        let mut over = Vec::new();
        for (&(e, p), &a) in pairs.iter().zip(&actions) {
            let s = &mut self.slots[e];
            play(&mut s.g, p, a, |_| ()).map_err(|x| verr(format!("env {e}: {x}")))?;
            s.history.push((p as u8, a as u16));
            if s.g.is_over() {
                over.push(e as i64);
            }
        }
        Ok(PyArray1::from_vec(py, over))
    }

    #[pyo3(signature = (env_ids = None))]
    fn done<'py>(&self, py: Python<'py>, env_ids: Option<&Bound<'_, PyAny>>) -> PyResult<Bound<'py, PyArray1<bool>>> {
        let ids = env_ids.map_or_else(|| Ok((0..self.slots.len() as i64).collect()), idx_vec)?;
        let out: PyResult<Vec<bool>> = ids.into_iter().map(|e| Ok(self.slot(e)?.g.is_over())).collect();
        Ok(PyArray1::from_vec(py, out?))
    }

    /// Final reward per seat (float32).
    fn rewards<'py>(&self, py: Python<'py>, env_id: i64) -> PyResult<Bound<'py, PyArray1<f32>>> {
        let r = self.slot(env_id)?.g.rewards(self.margin_coef, self.margin_clip);
        Ok(PyArray1::from_slice(py, &r[..self.players]))
    }

    fn scores<'py>(&self, py: Python<'py>, env_id: i64) -> PyResult<Vec<Bound<'py, PyDict>>> {
        scores(py, &self.slot(env_id)?.g)
    }

    /// Every (seat, action) so far.
    fn history(&self, env_id: i64) -> PyResult<Vec<(u8, u16)>> {
        Ok(self.slot(env_id)?.history.clone())
    }

    /// The seed slot `env_id` was last dealt from.
    fn seed(&self, env_id: i64) -> PyResult<u64> {
        Ok(self.slot(env_id)?.seed)
    }

    /// The actions a scripted bot (`BOT_NAMES`) chooses for each (env, seat) (int64). Plays nothing.
    fn bot_act<'py>(&self, py: Python<'py>, env_ids: &Bound<'_, PyAny>, seats: &Bound<'_, PyAny>, bot: &str,
                    seed: u64) -> PyResult<Bound<'py, PyArray1<i64>>> {
        let (bot, pairs) = (bot_of(bot)?, self.pairs(env_ids, seats)?);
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

type Weights<'py> = (PyReadonlyArray2<'py, f32>, PyReadonlyArray1<'py, f32>);
/// The network for positions between rounds: trunk, value head, and a row for each seat.
type BetweenWeights<'py> = (Vec<Weights<'py>>, Weights<'py>, PyReadonlyArray2<'py, f32>);

fn layer(x: &Weights<'_>) -> PyResult<Layer> {
    let flat = |e: numpy::AsSliceError| verr(e.to_string());
    if x.0.shape()[1] != x.1.shape()[0] {
        return Err(verr("weights and bias don't fit"));
    }
    Layer::new(x.0.as_slice().map_err(flat)?.to_vec(), x.1.as_slice().map_err(flat)?.to_vec()).map_err(verr)
}

/// A trained network (the weights as in `tabletop_rl.rl.npolicy`, without residual blocks; the
/// value head as in `search::n_values`) for one number of players, `n_players`, and what can be
/// done with it at the engine's speed. `between`: see `net::Between`.
#[pyclass(module = "azul_core", frozen)]
struct Net {
    net: net::Net,
    #[pyo3(get)]
    n_players: usize,
}

#[pymethods]
impl Net {
    #[new]
    #[pyo3(signature = (trunk, pi, v, between = None))]
    fn new(trunk: Vec<Weights<'_>>, pi: Weights<'_>, v: Weights<'_>, between: Option<BetweenWeights<'_>>) -> PyResult<Self> {
        let layers = |x: Vec<Weights<'_>>| x.iter().map(layer).collect::<PyResult<Vec<_>>>();
        let trunk = layers(trunk)?;
        let mut net = net::Net::new(trunk, layer(&pi)?, layer(&v)?).map_err(verr)?;
        let fits = |&n: &usize| (net.inputs(), net.pi.b.len(), net.v.b.len()) == (obs_dim(n), n_actions(n), n_values(n));
        let Some(n_players) = (2..=MAX_SEATS).find(fits) else {
            return Err(verr("the network is for other observations, actions or values"));
        };
        if let Some((trunk, v, seat)) = between {
            let seat = seat.as_array().rows().into_iter().map(|r| r.to_vec()).collect();
            let b = Between::new(layers(trunk)?, layer(&v)?, seat).map_err(verr)?;
            if (b.trunk[0].inputs(), b.v.b.len(), b.seat.len()) != (net.inputs(), net.v.b.len(), n_players) {
                return Err(verr("the network between rounds is for other observations, values or seats"));
            }
            net.between = Some(b);
        }
        Ok(Net { net, n_players })
    }

    /// Search `game` for the seat to act. Returns (action, [(action, log-odds, result or
    /// None)], value, positions looked at). It stops after `seconds`, if given, with what it has.
    #[pyo3(signature = (game, sims, seed = 0, top = 16, scale = 0.25, seconds = None))]
    #[allow(clippy::type_complexity, clippy::too_many_arguments)]
    fn search(&self, py: Python<'_>, game: &Game, sims: usize, seed: u64, top: usize, scale: f32,
              seconds: Option<f64>) -> PyResult<(usize, Vec<(usize, f32, Option<f32>)>, f32, usize)> {
        let g = game.g;
        if g.n != self.n_players || g.phase != Phase::Take {
            return Err(verr(format!("the network plays games for {} that aren't over", self.n_players)));
        }
        let deadline = seconds.map(|s| Instant::now() + Duration::from_secs_f64(s.max(0.0)));
        let x = py.detach(|| {
            let cfg = Settings { sims, top, scale, noise: 0.0, deadline };
            Search::new(&self.net, cfg).run(&g, &mut Rng(seed))
        });
        Ok((x.action, x.moves, x.values[g.turn], x.sims))
    }

    /// Games against itself, as flat arrays to learn from (see `selfplay::Rows`).
    #[pyo3(signature = (games, sims, quick, full, seed, threads, top = 16, scale = 0.25, noise = 1.0))]
    #[allow(clippy::too_many_arguments)]
    fn selfplay<'py>(&self, py: Python<'py>, games: usize, sims: usize, quick: usize, full: f32, seed: u64,
                     threads: usize, top: usize, scale: f32, noise: f32) -> PyResult<Bound<'py, PyDict>> {
        let cfg = Settings { sims, top, scale, noise, deadline: None };
        let t = py.detach(|| selfplay::play(&self.net, self.n_players, games, cfg, quick, full, seed, threads));
        let (d, r) = (PyDict::new(py), t.rows);
        let (n, outs) = (r.searched.len(), n_values(self.n_players));
        let (dim, actions) = (obs_dim(self.n_players), n_actions(self.n_players));
        d.set_item("obs", PyArray1::from_vec(py, r.obs).reshape([n, dim])?)?;
        d.set_item("mask", PyArray1::from_vec(py, r.mask).reshape([n, actions])?)?;
        d.set_item("policy", PyArray1::from_vec(py, r.policy).reshape([n, actions])?)?;
        d.set_item("searched", PyArray1::from_vec(py, r.searched))?;
        d.set_item("result", PyArray1::from_vec(py, r.result).reshape([n, outs])?)?;
        d.set_item("value", PyArray1::from_vec(py, r.value).reshape([n, outs])?)?;
        d.set_item("rounds", t.rounds)?;
        d.set_item("moves", t.moves)?;
        d.set_item("points", t.points)?;
        Ok(d)
    }

    /// Positions between rounds, one of each game, and how each ends `reps` times (see `selfplay::redeals`).
    #[pyo3(signature = (games, reps, sims, seed, threads, at = 0, top = 16, scale = 0.25, noise = 0.5))]
    #[allow(clippy::too_many_arguments, clippy::type_complexity)]
    fn redeals<'py>(&self, py: Python<'py>, games: usize, reps: usize, sims: usize, seed: u64, threads: usize, at: u8,
                    top: usize, scale: f32, noise: f32) -> PyResult<(Bound<'py, PyAny>, Bound<'py, PyAny>)> {
        let (cfg, n) = (Settings { sims, top, scale, noise, deadline: None }, self.n_players);
        let (obs, res) = py.detach(|| selfplay::redeals(&self.net, n, games, reps, at, cfg, seed, threads));
        let rows = obs.len() / obs_dim(n);
        Ok((PyArray1::from_vec(py, obs).reshape([rows, obs_dim(n)])?.into_any(),
            PyArray1::from_vec(py, res).reshape([rows, reps, n_values(n)])?.into_any()))
    }

    /// Play `game` to its end `deals` times after each of `actions` (-1: the network's choice);
    /// each seat's share of the win, as (actions, deals, players). See `selfplay::playouts`.
    fn playouts<'py>(&self, py: Python<'py>, game: &Game, actions: Vec<i64>, deals: usize,
                     seed: u64) -> PyResult<Bound<'py, PyAny>> {
        let g = game.g;
        let first = |&a: &i64| usize::try_from(a).ok().filter(|&a| g.is_legal(a));
        if g.n != self.n_players || g.is_over() || actions.iter().any(|a| *a != -1 && first(a).is_none()) {
            return Err(verr("playouts need an unfinished game for as many as the network plays, and legal actions"));
        }
        let first: Vec<_> = actions.iter().map(first).collect();
        let out = py.detach(|| selfplay::playouts(&self.net, &g, &first, deals, seed));
        let flat = out.iter().flat_map(|x| &x[..g.n]).copied().collect();
        Ok(PyArray1::from_vec(py, flat).reshape([first.len(), deals, g.n])?.into_any())
    }

    /// This network in one seat against `other` (a `Net` or a scripted bot's name) in all the
    /// others: per game, the share of the win, own points, and the others' average. Groups of
    /// `n_players` games share a seed, and this network takes each seat once.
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
        if rival.is_some_and(|x| x.n_players != self.n_players) {
            return Err(verr("the networks are for different numbers of players"));
        }
        let b = match rival {
            Some(x) => Player::Net(&x.net, Settings { sims: other_sims, top, scale: other_scale, ..Default::default() }),
            None => Player::Bot(bot_of(&other.extract::<String>()?)?),
        };
        let out = py.detach(|| selfplay::matches(&a, &b, self.n_players, games, seed, threads));
        Ok(PyArray1::from_vec(py, out.into_iter().flatten().collect()).reshape([games, 3])?.into_any())
    }
}

#[pymodule]
fn azul_core(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_class::<Game>()?;
    m.add_class::<VecEnv>()?;
    m.add_class::<Net>()?;
    m.add_function(wrap_pyfunction!(sizes, m)?)?;
    m.add("BOT_NAMES", BOT_NAMES.to_vec())?;
    m.add("FLOOR_COSTS", (1..=FLOOR).map(|i| state::PENALTY[i] - state::PENALTY[i - 1]).collect::<Vec<_>>())?;
    m.add("BONUS", (state::ROW_BONUS, state::COLUMN_BONUS, state::COLOR_BONUS))?;
    m.add("MARKER", MARKER)?;
    m.add("MAX_ROUNDS", state::MAX_ROUNDS)?;
    m.add("MARGIN", (MARGIN_COEF, MARGIN_CLIP))?;
    Ok(())
}

/// (length of an observation, number of actions, {part: (start, end)}) for so many players.
#[pyfunction]
fn sizes(py: Python<'_>, n_players: usize) -> PyResult<(usize, usize, Bound<'_, PyDict>)> {
    let n = players_ok(n_players)?;
    let d = PyDict::new(py);
    layout(n).into_iter().try_for_each(|(k, a, b)| d.set_item(k, (a, b)))?;
    Ok((obs_dim(n), n_actions(n), d))
}
