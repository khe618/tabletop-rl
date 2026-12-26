//! The Python module `terraforming_mars_core`: `VecEnv`, many games behind one numpy-friendly object
//! (`tabletop_rl/rl/vecenv.py` has the contract), which can also show single games, and the
//! cards. One seat acts at a time, so `step` plays every action at once. A finished game
//! stays finished until `reset`.

use numpy::{PyArray1, PyArrayMethods, PyReadwriteArray2, PyUntypedArrayMethods};
use pyo3::exceptions::{PyIndexError, PyValueError};
use pyo3::prelude::*;
use pyo3::types::PyDict;

use crate::bots::{self, BOT_NAMES};
use crate::cards::*;
use crate::map::{map, CELLS, NOCTIS};
use crate::obs::{observe, CELL, ITEM, OBS_DIM, REST};
use crate::rng::Rng;
use crate::state::*;

/// As a list of numbers: Python would get a `Vec<u8>` as bytes.
fn list<T: Copy + Into<i32>>(x: &[T]) -> Vec<i32> {
    x.iter().map(|&n| n.into()).collect()
}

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
    fn new(seed: u64, n: usize, quiet: bool, beginners: bool) -> Self {
        let mut g = if beginners { State::deal_beginners(seed, n) } else { State::deal(seed, n) };
        g.quiet = quiet;
        Slot { g, seed, history: Vec::new() }
    }
}

#[pyclass(module = "terraforming_mars_core")]
pub struct VecEnv {
    slots: Vec<Slot>,
    margin_coef: f64,
    margin_clip: f64,
    quiet: bool,
    n: usize,
    beginners: bool,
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
            if !(0..self.n as i64).contains(&p) {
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
    /// what the last action did. With `beginners`, everyone plays a beginner corporation.
    #[new]
    #[pyo3(signature = (n_envs, seed, margin_coef, margin_clip, events = false, n_players = 2, beginners = false))]
    fn new(n_envs: usize, seed: u64, margin_coef: f64, margin_clip: f64, events: bool, n_players: usize, beginners: bool) -> PyResult<Self> {
        if !(1..=N).contains(&n_players) {
            return Err(verr(format!("1 to {N} players, not {n_players}")));
        }
        let slots = (0..n_envs).map(|i| Slot::new(seed.wrapping_add(i as u64), n_players, !events, beginners)).collect();
        Ok(VecEnv { slots, margin_coef, margin_clip, quiet: !events, n: n_players, beginners })
    }

    /// Start a new game in slot `env_id`, dealt from `seed`.
    fn reset(&mut self, env_id: i64, seed: u64) -> PyResult<()> {
        self.slot(env_id)?;
        self.slots[env_id as usize] = Slot::new(seed, self.n, self.quiet, self.beginners);
        Ok(())
    }

    /// Copy game `src_env` of `src` into slots `env_ids`, each with everything `seat` can't
    /// know dealt anew from its own seed: the other hand, and all draws to come. The
    /// copies have no history or seed of their own, so they can't be exported as logs.
    fn fork(&mut self, src: PyRef<'_, VecEnv>, src_env: i64, seat: usize, env_ids: &Bound<'_, PyAny>,
            seeds: &Bound<'_, PyAny>) -> PyResult<()> {
        let (ids, seeds) = (idx_vec(env_ids)?, idx_vec(seeds)?);
        if ids.len() != seeds.len() || seat >= self.n {
            return Err(verr("env_ids and seeds differ in length, or the seat is out of range"));
        }
        let from = src.slot(src_env)?;
        for (&e, &sd) in ids.iter().zip(&seeds) {
            self.slot(e)?;
            let mut g = from.g.clone();
            g.redeal(seat, Rng(sd as u64));
            self.slots[e as usize] = Slot { g, seed: 0, history: Vec::new() };
        }
        Ok(())
    }

    /// (env_ids, seats): the seat to act in every game that isn't over (int64).
    fn to_act<'py>(&self, py: Python<'py>) -> (Bound<'py, PyArray1<i64>>, Bound<'py, PyArray1<i64>>) {
        let on = self.slots.iter().enumerate().filter(|x| !x.1.g.over);
        let (e, p): (Vec<i64>, Vec<i64>) = on.map(|(i, s)| (i as i64, s.g.turn as i64)).unzip();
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
                row.iter_mut().enumerate().for_each(|(a, x)| *x = p == g.turn && g.is_legal(a));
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
                if s.g.over || s.g.turn != p {
                    return Err(format!("env {e}: seat {p} is not to act"));
                }
                s.g.step(usize::try_from(a).unwrap_or(N_ACTIONS)).map_err(|m| format!("env {e}: {m}"))?;
                s.history.push((p as u8, a as u16));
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
        Ok(PyArray1::from_slice(py, &r[..self.n]))
    }

    /// Points per seat as they stand, by where they come from.
    fn scores<'py>(&self, py: Python<'py>, env_id: i64) -> PyResult<Vec<Bound<'py, PyDict>>> {
        let g = &self.slot(env_id)?.g;
        let one = |p: usize| {
            let (x, d) = (g.points(p), PyDict::new(py));
            for (key, n) in [("rating", x.rating), ("milestones", x.milestones), ("awards", x.awards), ("greeneries", x.greeneries), ("cities", x.cities), ("cards", x.cards), ("total", x.total()), ("megacredits", g.seats[p].goods[MC].into())] {
                d.set_item(key, n)?;
            }
            d.set_item("built", g.count(Place::Built(p as u8)))?;
            Ok(d)
        };
        (0..self.n).map(one).collect()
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

    /// Everything about a game, both hands included; cards by their numbers.
    fn view<'py>(&self, py: Python<'py>, env_id: i64) -> PyResult<Bound<'py, PyDict>> {
        let g = &self.slot(env_id)?.g;
        let cards = |x: Place| g.at(x).collect::<Vec<_>>();
        let d = PyDict::new(py);
        d.set_item("over", g.over)?;
        d.set_item("generation", g.generation)?;
        d.set_item("turn", g.turn)?;
        d.set_item("first", g.first)?;
        // a tile phase has the name of the tile
        let phase = match g.phase {
            Phase::Tile(t, _) => format!("{t:?}"),
            x => format!("{x:?}").split('(').next().unwrap().to_string(),
        };
        d.set_item("phase", phase.to_lowercase())?;
        // the card that the phase is about
        let card = match g.phase {
            Phase::Pay(Pay { bill: Bill::Card(k) | Bill::Use(k, _) | Bill::Buy(k, _), .. }) => Some(k),
            Phase::Enhance(k) => Some(k),
            Phase::Pay(_) => None,
            _ => Some(g.by).filter(|&k| k != NOWHERE),
        };
        d.set_item("by", card)?;
        // the payment being made: M€, steel, titanium, heat, and which of the last three is chosen now
        let pay = if let Phase::Pay(x) = g.phase { Some((g.money_for(g.turn, &x), x.steel, x.titanium, x.heat, x.of)) } else { None };
        d.set_item("pay", pay)?;
        // whose goods or production go, and which
        d.set_item("target", if let Phase::Hit(i, n, _) | Phase::Cut(i, n) = g.phase { Some((i, n)) } else { None })?;
        // what the ways to choose from are, in words
        d.set_item("options", options(g))?;
        d.set_item("acted", g.acted)?;
        d.set_item("gauges", list(&[g.temperature, g.oxygen, g.oceans]))?;
        d.set_item("tiles", g.tiles.iter().map(|x| x.map(|(t, p)| (t as usize, p))).collect::<Vec<_>>())?;
        d.set_item("claims", g.claims.to_vec())?;
        d.set_item("off", g.off.to_vec())?;
        d.set_item("milestones", g.milestones.to_vec())?;
        d.set_item("awards", g.awards.to_vec())?;
        d.set_item("award_price", g.award_price())?;
        d.set_item("deck", g.count(Place::Deck))?;
        d.set_item("leader", g.leader())?;
        let seats = (0..g.n).map(|p| {
            let (q, i, d) = (&g.seats[p], p as u8, PyDict::new(py));
            d.set_item("goods", list(&q.goods))?;
            d.set_item("production", list(&q.production))?;
            d.set_item("rating", q.rating)?;
            d.set_item("passed", q.passed)?;
            d.set_item("points", g.score(p))?;
            d.set_item("reached", (0..MILESTONES).map(|h| g.reached(p, h)).collect::<Vec<_>>())?;
            d.set_item("awards", (0..AWARDS).map(|c| g.rating_in(p, c)).collect::<Vec<_>>())?;
            d.set_item("next_off", q.next_off)?;
            d.set_item("flex", g.flex(p))?;
            d.set_item("planting", g.planting(p))?;
            d.set_item("prices", (0..PRICES.len()).map(|o| g.order_price(p, o)).collect::<Vec<_>>())?;
            d.set_item("worth", g.worth(p).to_vec())?;
            d.set_item("tags", (0..TAGS.len()).map(|t| g.tagged(p, t)).collect::<Vec<_>>())?;
            for (key, x) in [("hand", Place::Hand(i)), ("look", Place::Look(i)), ("built", Place::Built(i)), ("done", Place::Done(i))] {
                d.set_item(key, cards(x))?;
            }
            d.set_item("used", g.at(Place::Built(i)).filter(|&k| g.used[k]).collect::<Vec<_>>())?;
            let marked = PyDict::new(py);
            for k in g.at(Place::Built(i)).filter(|&k| g.markers[k] > 0) {
                marked.set_item(k, g.markers[k])?;
            }
            d.set_item("markers", marked)?;
            // what the cards in hand or looked at cost now, whether their need is met, and how
            // they would be paid: M€, steel, titanium, heat
            let costs = PyDict::new(py);
            for k in g.at(Place::Hand(i)).chain(g.at(Place::Look(i))).filter(|&k| k < PROJECTS) {
                costs.set_item(k, (g.cost(p, k), g.needs_met(p, k), g.payment(p, k)))?;
            }
            d.set_item("costs", costs)?;
            Ok(d)
        }).collect::<PyResult<Vec<_>>>()?;
        d.set_item("seats", seats)?;
        Ok(d)
    }

    /// What the last action did: (what, seat, card or None, which good, cell or tile, number, only
    /// that seat knows the card).
    fn events(&self, env_id: i64) -> PyResult<Vec<(String, u8, Option<u8>, u8, i16, bool)>> {
        Ok(self.slot(env_id)?.g.events.iter().map(|e| (format!("{:?}", e.what).to_lowercase(), e.p, e.card, e.x, e.n, e.secret)).collect())
    }

    /// Which cards a seat was first dealt to choose from, for measuring what they are worth.
    fn first_plans(&self, env_id: i64, seat: u8) -> PyResult<Vec<usize>> {
        Ok(State::deal(self.slot(env_id)?.seed, self.n).at(Place::Look(seat)).collect())
    }

    /// The actions a scripted bot (`BOT_NAMES`) chooses for each (env, seat) (int64). Plays
    /// nothing.
    fn bot_act<'py>(&self, py: Python<'py>, env_ids: &Bound<'_, PyAny>, seats: &Bound<'_, PyAny>, bot: &str,
                    seed: u64) -> PyResult<Bound<'py, PyArray1<i64>>> {
        let bot = BOT_NAMES.iter().position(|&b| b == bot)
            .ok_or_else(|| verr(format!("unknown bot {bot:?}; choose from {BOT_NAMES:?}")))?;
        let pairs = self.pairs(env_ids, seats)?;
        if let Some((e, p)) = pairs.iter().find(|&&(e, p)| self.slots[e].g.over || self.slots[e].g.turn != p) {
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

/// The ways that the seat to act can choose from (`OPTION`).
fn options(g: &State) -> Vec<String> {
    let by = g.by as usize;
    match g.phase {
        Phase::Which => (0..CARDS[by].abilities.len()).map(|i| ability_text(by, i)).collect(),
        Phase::Choice(list) => list.iter().map(|x| does(x, &CARDS[by])).collect(),
        Phase::Gift(n, ..) if n > 0 => vec![format!("get {}", amount(n, PLANTS))],
        Phase::Rob(_, list) => list.iter().map(|&(i, n)| amount(n, i)).collect(),
        Phase::Enhance(k) => vec!["get a plant".into(), format!("add a resource to {}", CARDS[k as usize].name)],
        Phase::Confer => vec!["add a science resource".into(), "spend one to draw a card".into()],
        _ => Vec::new(),
    }
}

/// Every card, in the order of the actions.
#[pyfunction]
fn cards(py: Python<'_>) -> PyResult<Vec<Bound<'_, PyDict>>> {
    let one = |(k, c): (usize, &Card)| {
        let d = PyDict::new(py);
        d.set_item("name", c.name)?;
        d.set_item("tags", c.tags.to_vec())?;
        d.set_item("event", c.event)?;
        d.set_item("cost", c.cost)?;
        d.set_item("corporation", k >= PROJECTS)?;
        d.set_item("need", need_text(k))?;
        d.set_item("text", text(k))?;
        d.set_item("points", c.points)?;
        d.set_item("abilities", (0..c.abilities.len()).map(|i| ability_text(k, i)).collect::<Vec<_>>())?;
        // what lies on it: one, and more
        d.set_item("holds", c.holds.map(|h| [1, 2].map(|n| resource(h, n).split_once(' ').unwrap().1.to_string()).to_vec()))?;
        Ok(d)
    };
    CARDS.iter().enumerate().map(one).collect()
}

/// Every cell of the map: its row, its place in the row, whether it is reserved for an ocean, whether
/// it is a volcano, and what a tile there brings: steel, titanium, plants, cards.
#[pyfunction]
fn cells() -> Vec<(u8, u8, bool, bool, Vec<i32>)> {
    let m = map();
    (0..CELLS).map(|c| {
        let b = &m.bonus[c];
        (m.at[c].0, m.at[c].1, m.reserved[c], m.volcano[c], list(&[b.steel, b.titanium, b.plant, b.card]))
    }).collect()
}

#[pymodule]
fn terraforming_mars_core(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_class::<VecEnv>()?;
    m.add_function(wrap_pyfunction!(cards, m)?)?;
    m.add_function(wrap_pyfunction!(cells, m)?)?;
    for (key, n) in [("OBS_DIM", OBS_DIM), ("OBS_REST", REST), ("OBS_ITEM", ITEM), ("OBS_CELL", CELL), ("KINDS", KINDS), ("PROJECTS", PROJECTS),
        ("CELLS", CELLS), ("N_ACTIONS", N_ACTIONS), ("PLAY", PLAY), ("USE", USES), ("TAKE", TAKE), ("SELL", SELL), ("PLACE", PLACE), ("ORDER", ORDER),
        ("PLANT", PLANT_GREENERY), ("WARM", WARM_UP), ("MILESTONE", MILESTONE), ("AWARD", AWARD), ("DONE", DONE), ("LESS", LESS), ("MORE", MORE), ("ALL", ALL), ("OPTION", OPTION), ("TARGET", TARGET), ("NOCTIS", NOCTIS), ("MAX_PLAYERS", N)] {
        m.add(key, n)?;
    }
    m.add("TOPS", list(&[TEMPERATURE, OXYGEN, OCEANS]))?;
    m.add("PRICES", list(&PRICES))?;
    m.add("MILESTONES", MILESTONE_NAMES.into_iter().zip(MILESTONE_NEEDS).collect::<Vec<_>>())?;
    m.add("AWARDS", AWARD_NAMES.to_vec())?;
    m.add("GOODS", GOODS.to_vec())?;
    m.add("TAGS", TAGS.to_vec())?;
    m.add("BOT_NAMES", BOT_NAMES.to_vec())?;
    Ok(())
}
