//! `wonders_core`: the 7 Wonders rules engine in Rust, exposed to Python.
//!
//! The Python engine (`tabletop_rl/games/seven_wonders/engine`) is the reference; this crate is a
//! second implementation for fast simulation, checked against it by
//! differential tests (`tests/test_rust_engine.py`). Actions use the same flat
//! encoding as Python (`action_index`): card actions `kind * N_NAMES + name`,
//! pay actions `PAY_BASE + left * PAY_K + right`.

pub mod bots;
pub mod data;
pub mod game;
pub mod obs;
pub mod payment;
pub mod rng;
pub mod vecenv;

use std::collections::HashMap;

use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::{PyBytes, PyDict};
use numpy::{PyArray1, PyArrayMethods};

use data::{data, SIDES};
use game::{ActKind, Act, CardAct, Decision, LastEntry, CATEGORIES};

fn verr(s: impl Into<String>) -> PyErr {
    PyValueError::new_err(s.into())
}

fn card_idx(id: &str) -> PyResult<u8> {
    data().card_by_id.get(id).copied().ok_or_else(|| verr(format!("unknown card id {id:?}")))
}

fn card_id(i: u8) -> &'static str {
    &data().cards[i as usize].id
}

fn ids(v: &[u8]) -> Vec<&'static str> {
    v.iter().map(|&c| card_id(c)).collect()
}

fn idx_list(v: &[String]) -> PyResult<Vec<u8>> {
    v.iter().map(|s| card_idx(s)).collect()
}

fn item<'py>(d: &Bound<'py, PyDict>, k: &str) -> PyResult<Bound<'py, PyAny>> {
    d.get_item(k)?.ok_or_else(|| verr(format!("state dict has no {k:?}")))
}

fn wonder_idx(id: &str) -> PyResult<u8> {
    data().wonder_by_id.get(id).copied().ok_or_else(|| verr(format!("unknown wonder id {id:?}")))
}

fn side_idx(s: &str) -> PyResult<u8> {
    SIDES.iter().position(|x| *x == s).map(|i| i as u8).ok_or_else(|| verr(format!("unknown side {s:?}")))
}

fn pays(v: Vec<game::Pay>) -> Vec<(u8, u8, i32)> {
    v.into_iter().map(|p| (p.left, p.right, p.bank)).collect()
}

/// One 7 Wonders game. Mutable: `step` changes it in place.
#[pyclass(module = "wonders_core")]
#[derive(Clone)]
pub struct Game {
    g: game::Game,
}

#[pymethods]
impl Game {
    /// A new game dealt by the Rust RNG (not Python's: see `initial_deal`).
    /// `wonders` / `sides` default to a random draw.
    #[staticmethod]
    #[pyo3(signature = (seed, n_players = 3, wonders = None, sides = None))]
    fn new(seed: u64, n_players: usize, wonders: Option<Vec<String>>, sides: Option<Vec<String>>) -> PyResult<Self> {
        let w = match wonders {
            Some(v) => Some(v.iter().map(|s| wonder_idx(s)).collect::<PyResult<Vec<u8>>>()?),
            None => None,
        };
        let s = match sides {
            Some(v) => Some(v.iter().map(|s| side_idx(s)).collect::<PyResult<Vec<u8>>>()?),
            None => None,
        };
        Ok(Game { g: game::Game::new(seed, n_players, w, s).map_err(verr)? })
    }

    /// Build from Python `State.to_dict()` output.
    #[staticmethod]
    fn from_state_dict(d: &Bound<'_, PyDict>) -> PyResult<Self> {
        let n: usize = item(d, "n_players")?.extract()?;
        if !(game::MIN_PLAYERS..=game::MAX_PLAYERS).contains(&n) {
            return Err(verr("n_players out of range"));
        }
        let per_seat = |k: &str| -> PyResult<Vec<Vec<u8>>> {
            let v: Vec<Vec<String>> = item(d, k)?.extract()?;
            if v.len() != n {
                return Err(verr(format!("{k} must have one entry per seat")));
            }
            v.iter().map(|x| idx_list(x)).collect()
        };
        let wonders: Vec<String> = item(d, "wonders")?.extract()?;
        let sides: Vec<String> = item(d, "sides")?.extract()?;
        let decks_s: Vec<Vec<String>> = item(d, "decks")?.extract()?;
        if decks_s.len() != 3 || wonders.len() != n || sides.len() != n {
            return Err(verr("bad decks / wonders / sides"));
        }
        let pend = item(d, "pending")?;
        let pend = pend.cast::<PyDict>().map_err(|_| verr("pending must be a dict"))?;
        let pkind: String = item(pend, "kind")?.extract()?;
        let pending = Decision::parse(&pkind).ok_or_else(|| verr(format!("unknown decision {pkind:?}")))?;
        let players: Vec<u8> = item(pend, "players")?.extract()?;
        let held_raw: Vec<Option<Vec<String>>> = item(d, "held")?.extract()?;
        let mut held = Vec::with_capacity(held_raw.len());
        for h in &held_raw {
            held.push(match h {
                None => None,
                Some(v) if v.len() == 2 => Some(CardAct {
                    kind: ActKind::parse(&v[0]).ok_or_else(|| verr(format!("bad held kind {:?}", v[0])))?,
                    card: card_idx(&v[1])?,
                }),
                Some(_) => return Err(verr("held entries must be [kind, card_id]")),
            });
        }
        let hk: String = item(d, "held_kind")?.extract()?;
        let held_kind = if hk.is_empty() {
            None
        } else {
            Some(Decision::parse(&hk).ok_or_else(|| verr(format!("unknown held_kind {hk:?}")))?)
        };
        let mut last = Vec::new();
        for e in item(d, "last")?.try_iter()? {
            let e = e?;
            let e = e.cast::<PyDict>().map_err(|_| verr("last entries must be dicts"))?;
            let kind: String = item(e, "kind")?.extract()?;
            let card: String = item(e, "card")?.extract()?;
            let pay: Vec<i32> = item(e, "pay")?.extract()?;
            last.push(LastEntry {
                player: item(e, "player")?.extract()?,
                kind: ActKind::parse(&kind).ok_or_else(|| verr("bad last kind"))?,
                card: card_idx(&card)?,
                pay: [pay[0], pay[1], pay[2]],
                gain: match e.get_item("gain")? { Some(x) => x.extract()?, None => 0 },
                stage: match e.get_item("stage")? { Some(x) => Some(x.extract()?), None => None },
                from_discard: match e.get_item("from_discard")? { Some(x) => x.extract()?, None => false },
            });
        }
        let military: Vec<Vec<i32>> = item(d, "military")?.extract()?;
        let coins: Vec<i32> = item(d, "coins")?.extract()?;
        if military.len() != n || coins.len() != n {
            return Err(verr("coins / military must have one entry per seat"));
        }
        let mut g = game::Game {
            n,
            seed: item(d, "seed")?.extract()?,
            wonders: wonders.iter().map(|s| wonder_idx(s)).collect::<PyResult<_>>()?,
            sides: sides.iter().map(|s| side_idx(s)).collect::<PyResult<_>>()?,
            age: item(d, "age")?.extract()?,
            turn: item(d, "turn")?.extract()?,
            coins,
            hands: per_seat("hands")?,
            cities: per_seat("cities")?,
            wonder_cards: per_seat("wonder_cards")?,
            military,
            discard: idx_list(&item(d, "discard")?.extract::<Vec<String>>()?)?,
            decks: [idx_list(&decks_s[0])?, idx_list(&decks_s[1])?, idx_list(&decks_s[2])?],
            removed: idx_list(&item(d, "removed")?.extract::<Vec<String>>()?)?,
            pending,
            players,
            hal_queue: item(d, "hal_queue")?.extract()?,
            seventh_queue: item(d, "seventh_queue")?.extract()?,
            held,
            held_kind,
            decisions: item(d, "decisions")?.extract()?,
            last,
            info: vec![game::Info::default(); n],
            initial_decks: None,
        };
        if g.players.iter().any(|&p| p as usize >= n) {
            return Err(verr("pending player out of range"));
        }
        g.refresh_all();
        Ok(Game { g })
    }

    /// The state in Python `State.to_dict()` form (compare directly).
    fn to_state_dict<'py>(&self, py: Python<'py>) -> PyResult<Bound<'py, PyDict>> {
        let g = &self.g;
        let dt = data();
        let d = PyDict::new(py);
        d.set_item("n_players", g.n)?;
        d.set_item("seed", g.seed)?;
        d.set_item("wonders", g.wonders.iter().map(|&w| dt.wonders[w as usize].id.as_str()).collect::<Vec<_>>())?;
        d.set_item("sides", g.sides.iter().map(|&s| SIDES[s as usize]).collect::<Vec<_>>())?;
        d.set_item("age", g.age)?;
        d.set_item("turn", g.turn)?;
        d.set_item("coins", g.coins.clone())?;
        d.set_item("hands", g.hands.iter().map(|h| ids(h)).collect::<Vec<_>>())?;
        d.set_item("cities", g.cities.iter().map(|h| ids(h)).collect::<Vec<_>>())?;
        d.set_item("wonder_cards", g.wonder_cards.iter().map(|h| ids(h)).collect::<Vec<_>>())?;
        d.set_item("military", g.military.clone())?;
        d.set_item("discard", ids(&g.discard))?;
        d.set_item("decks", g.decks.iter().map(|h| ids(h)).collect::<Vec<_>>())?;
        d.set_item("removed", ids(&g.removed))?;
        let pend = PyDict::new(py);
        pend.set_item("kind", g.pending.name())?;
        pend.set_item("players", g.players.iter().map(|&p| p as usize).collect::<Vec<_>>())?;
        d.set_item("pending", pend)?;
        d.set_item("hal_queue", g.hal_queue.iter().map(|&p| p as usize).collect::<Vec<_>>())?;
        d.set_item("seventh_queue", g.seventh_queue.iter().map(|&p| p as usize).collect::<Vec<_>>())?;
        d.set_item("held", g.held.iter()
            .map(|h| h.map(|a| vec![a.kind.name(), card_id(a.card)]))
            .collect::<Vec<_>>())?;
        d.set_item("held_kind", g.held_kind.map_or("", |k| k.name()))?;
        d.set_item("decisions", g.decisions)?;
        let mut last = Vec::with_capacity(g.last.len());
        for e in &g.last {
            let x = PyDict::new(py);
            x.set_item("player", e.player as usize)?;
            x.set_item("kind", e.kind.name())?;
            x.set_item("card", card_id(e.card))?;
            x.set_item("pay", e.pay.to_vec())?;
            x.set_item("gain", e.gain)?;
            if let Some(s) = e.stage {
                x.set_item("stage", s as usize)?;
            }
            if e.from_discard {
                x.set_item("from_discard", true)?;
            }
            last.push(x);
        }
        d.set_item("last", last)?;
        Ok(d)
    }

    /// The deal of a game (log v3 ``initial`` block): wonders, sides, the full
    /// Age decks in deal order (seat p gets cards 7p..7p+7), the hands they
    /// give, and the cards removed from the game (unused guilds).
    fn initial_deal<'py>(&self, py: Python<'py>) -> PyResult<Bound<'py, PyDict>> {
        let g = &self.g;
        let dt = data();
        let decks = g.initial_decks().ok_or_else(|| verr("initial deal unknown (state not at the start of the game)"))?;
        let d = PyDict::new(py);
        d.set_item("n_players", g.n)?;
        d.set_item("wonders", g.wonders.iter().map(|&w| dt.wonders[w as usize].id.as_str()).collect::<Vec<_>>())?;
        d.set_item("sides", g.sides.iter().map(|&s| SIDES[s as usize]).collect::<Vec<_>>())?;
        d.set_item("decks", decks.iter().map(|x| ids(x)).collect::<Vec<_>>())?;
        let hands: Vec<Vec<Vec<&str>>> = decks.iter()
            .map(|deck| (0..g.n).map(|p| ids(&deck[p * game::HAND_SIZE..(p + 1) * game::HAND_SIZE])).collect())
            .collect();
        d.set_item("hands", hands)?;
        d.set_item("removed", ids(&g.removed))?;
        Ok(d)
    }

    fn copy(&self) -> Self {
        self.clone()
    }

    /// Legal action indices for seat `p`, in Python `legal_actions` order.
    fn legal_actions(&self, p: usize) -> Vec<u16> {
        self.g.legal_indices(p)
    }

    /// ACTION_SIZE bytes, 1 where the action is legal (``np.frombuffer(m, bool)``).
    fn legal_mask<'py>(&self, py: Python<'py>, p: usize) -> Bound<'py, PyBytes> {
        let mut m = vec![0u8; game::action_size()];
        for i in self.g.legal_indices(p) {
            m[i as usize] = 1;
        }
        PyBytes::new(py, &m)
    }

    /// Python ``payment.payment_options(state, p, card.cost)``: (left, right, bank) per option.
    fn payment_options(&self, p: usize, card_id: &str) -> PyResult<Vec<(u8, u8, i32)>> {
        if p >= self.g.n {
            return Err(verr("seat out of range"));
        }
        let c = card_idx(card_id)?;
        Ok(pays(self.g.pay_options(p, &data().cards[c as usize].cost)))
    }

    /// Python ``payment.stage_options(state, p)``.
    fn stage_options(&self, p: usize) -> PyResult<Vec<(u8, u8, i32)>> {
        if p >= self.g.n {
            return Err(verr("seat out of range"));
        }
        Ok(pays(self.g.stage_options(p)))
    }

    /// Python ``game.payment_choices(state, p, a)`` with ``a`` an action index
    /// (omit it in a ``pay`` decision).
    #[pyo3(signature = (p, action = None))]
    fn payment_choices(&self, p: usize, action: Option<usize>) -> PyResult<Vec<(u8, u8, i32)>> {
        if p >= self.g.n {
            return Ok(Vec::new());
        }
        let a = match action {
            None => None,
            Some(i) => match self.g.decode(p, i) {
                Some(Act::Card(a)) => Some(a),
                _ => return Ok(Vec::new()),
            },
        };
        Ok(pays(self.g.payment_choices(p, a)))
    }

    /// (decision kind, players to act).
    fn pending(&self) -> (&'static str, Vec<usize>) {
        (self.g.pending.name(), self.g.players.iter().map(|&p| p as usize).collect())
    }

    /// Apply ``{seat: action_index}``; ValueError (state unchanged) if illegal.
    fn step(&mut self, actions: HashMap<usize, usize>) -> PyResult<()> {
        let acts: Vec<(usize, usize)> = actions.into_iter().collect();
        self.g.step(&acts).map_err(verr)
    }

    /// Score breakdown per seat (Python ``score(state)[p].to_dict()``).
    fn score<'py>(&self, py: Python<'py>) -> PyResult<Vec<Bound<'py, PyDict>>> {
        let mut out = Vec::new();
        for b in self.g.score() {
            let d = PyDict::new(py);
            for (k, v) in CATEGORIES.iter().zip(b.0.iter()) {
                d.set_item(*k, *v)?;
            }
            d.set_item("total", b.total())?;
            out.push(d);
        }
        Ok(out)
    }

    fn placing(&self) -> Vec<usize> {
        self.g.placing()
    }

    fn ranks(&self) -> Vec<usize> {
        self.g.ranks()
    }

    /// Play to the end with uniformly random legal actions; returns the
    /// number of decisions taken.
    fn play_random(&mut self, seed: u64) -> u64 {
        let mut rng = rng::Rng::new(seed);
        let mut buf = Vec::new();
        let mut k = 0;
        while !self.g.is_terminal() {
            self.g.random_step(&mut rng, &mut buf);
            k += 1;
        }
        k
    }

    /// The action a scripted bot picks for seat `p` now: (action index,
    /// whether the RNG decided it -- a tie break, noise or the random bot).
    fn bot_act(&self, p: usize, bot: &str, seed: u64) -> PyResult<(usize, bool)> {
        let b = bots::Bot::parse(bot).ok_or_else(|| verr(format!("unknown bot {bot:?}")))?;
        if !self.g.players.contains(&(p as u8)) {
            return Err(verr(format!("seat {p} is not to act")));
        }
        let mut rng = rng::Rng::new(seed);
        let c = bots::act(b, &self.g, p, &mut rng, &mut bots::Scratch::default());
        Ok((c.action, c.random))
    }

    /// Debug: (card id, value) of each card in seat `p`'s hand as seat
    /// `ev_seat`'s greedy evaluator values building it (None: cannot build).
    fn _card_values(&self, p: usize, ev_seat: usize, bot: &str) -> PyResult<Vec<(&'static str, Option<f64>)>> {
        let w = match bots::Bot::parse(bot) {
            Some(bots::Bot::Greedy(w)) => w,
            _ => return Err(verr("a greedy-family bot name")),
        };
        if p >= self.g.n || ev_seat >= self.g.n {
            return Err(verr("seat out of range"));
        }
        Ok(bots::card_values(&w, &self.g, p, ev_seat).into_iter().map(|(c, v)| (card_id(c), v)).collect())
    }

    #[getter]
    fn is_terminal(&self) -> bool {
        self.g.is_terminal()
    }
    #[getter]
    fn n_players(&self) -> usize {
        self.g.n
    }
    #[getter]
    fn age(&self) -> u8 {
        self.g.age
    }
    #[getter]
    fn turn(&self) -> u8 {
        self.g.turn
    }
    #[getter]
    fn decisions(&self) -> i64 {
        self.g.decisions
    }
    #[getter]
    fn coins(&self) -> Vec<i32> {
        self.g.coins.clone()
    }
}

/// Play `n_games` games with uniformly random legal actions entirely in Rust
/// (Rust-dealt, random wonders and sides). Returns (games, decisions, sum of
/// winners' totals) so the work cannot be optimised away.
#[pyfunction]
#[pyo3(signature = (n_games, seed = 0, n_players = 3))]
fn simulate_random(py: Python<'_>, n_games: usize, seed: u64, n_players: usize) -> PyResult<(usize, u64, i64)> {
    py.detach(|| {
        let mut rng = rng::Rng::new(seed);
        let mut buf = Vec::new();
        let mut decisions = 0u64;
        let mut check = 0i64;
        for _ in 0..n_games {
            let mut g = game::Game::new(rng.next_u64(), n_players, None, None).map_err(verr)?;
            while !g.is_terminal() {
                g.random_step(&mut rng, &mut buf);
                decisions += 1;
            }
            let pl = g.placing();
            check += g.player_score(pl[0]).total() as i64;
        }
        Ok((n_games, decisions, check))
    })
}

/// Play one Rust-dealt game per seed with scripted bots (`bots[seat]`),
/// entirely in Rust. Seat `p`'s bot draws from an RNG seeded with
/// `seed * 1_000_003 + 7919 * p + 1` (as `tabletop_rl.games.seven_wonders.sim.run_game`). Returns
/// (scores int32 (games, n, 8): the categories then total, ranks int64
/// (games, n): 1 = first, ties share, decisions int64 (games,)).
#[pyfunction]
#[pyo3(signature = (bots, seeds, wonders = None, sides = None))]
#[allow(clippy::type_complexity)]
fn play_bot_games<'py>(py: Python<'py>, bots: Vec<String>, seeds: Vec<u64>, wonders: Option<Vec<String>>,
                       sides: Option<Vec<String>>)
                       -> PyResult<(Bound<'py, PyAny>, Bound<'py, PyAny>, Bound<'py, PyArray1<i64>>)> {
    let n = bots.len();
    let bs: Vec<bots::Bot> = bots.iter()
        .map(|b| bots::Bot::parse(b).ok_or_else(|| verr(format!("unknown bot {b:?}"))))
        .collect::<PyResult<_>>()?;
    let w = match wonders {
        Some(v) => Some(v.iter().map(|s| wonder_idx(s)).collect::<PyResult<Vec<u8>>>()?),
        None => None,
    };
    let sd = match sides {
        Some(v) => Some(v.iter().map(|s| side_idx(s)).collect::<PyResult<Vec<u8>>>()?),
        None => None,
    };
    let res: Result<(Vec<i32>, Vec<i64>, Vec<i64>), String> = py.detach(|| {
        let mut scores = Vec::with_capacity(seeds.len() * n * 8);
        let mut ranks = Vec::with_capacity(seeds.len() * n);
        let mut decisions = Vec::with_capacity(seeds.len());
        let mut sc = bots::Scratch::default();
        let mut acts: Vec<(usize, usize)> = Vec::new();
        for &seed in &seeds {
            let mut g = game::Game::new(seed, n, w.clone(), sd.clone())?;
            let mut rngs: Vec<rng::Rng> = (0..n as u64)
                .map(|p| rng::Rng::new(seed.wrapping_mul(1_000_003).wrapping_add(7919 * p + 1)))
                .collect();
            while !g.is_terminal() {
                acts.clear();
                for &p in &g.players {
                    let p = p as usize;
                    acts.push((p, bots::act(bs[p], &g, p, &mut rngs[p], &mut sc).action));
                }
                g.step(&acts)?;
            }
            for b in g.score() {
                scores.extend_from_slice(&b.0);
                scores.push(b.total());
            }
            ranks.extend(g.ranks().into_iter().map(|r| r as i64));
            decisions.push(g.decisions);
        }
        Ok((scores, ranks, decisions))
    });
    let (scores, ranks, decisions) = res.map_err(verr)?;
    let k = seeds.len();
    let scores = PyArray1::from_vec(py, scores).reshape([k, n, 8])?.into_any();
    let ranks = PyArray1::from_vec(py, ranks).reshape([k, n])?.into_any();
    Ok((scores, ranks, PyArray1::from_vec(py, decisions)))
}

/// Python ``OBS_LAYOUT`` as ``{name: (start, stop)}``.
#[pyfunction]
#[pyo3(signature = (n_players = 3))]
fn obs_layout(n_players: usize) -> PyResult<Vec<(String, usize, usize)>> {
    if !(game::MIN_PLAYERS..=game::MAX_PLAYERS).contains(&n_players) {
        return Err(verr("n_players out of range"));
    }
    Ok(obs::layout(n_players).parts.clone())
}

#[pymodule]
fn wonders_core(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_class::<Game>()?;
    m.add_class::<vecenv::VecEnv>()?;
    m.add_function(wrap_pyfunction!(simulate_random, m)?)?;
    m.add_function(wrap_pyfunction!(play_bot_games, m)?)?;
    m.add_function(wrap_pyfunction!(obs_layout, m)?)?;
    m.add("OBS_DIM", obs::obs_dim(game::MIN_PLAYERS))?;
    m.add("BOT_NAMES", bots::BOT_NAMES.to_vec())?;
    m.add("ACTION_SIZE", game::action_size())?;
    m.add("PAY_BASE", game::pay_base())?;
    m.add("PAY_K", game::pay_k())?;
    m.add("N_NAMES", game::n_names())?;
    m.add("CARD_NAMES", data().names.clone())?;
    Ok(())
}
