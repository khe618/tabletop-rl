//! The trained bot in a web page (see `rust/browser`).

use browser::{layers, Brain, Thought};

use crate::net::{Layer, Net};
use crate::rng::Rng;
use crate::search::{Search, Settings};
use crate::state::State;

/// Moves whose shares are kept, as in `tabletop_rl/games/patchwork/agent.py`.
const SHOWN: usize = 24;

struct Bot(Net);

impl Brain for Bot {
    /// The trunk's layers, the policy's and the value's.
    fn load(file: &[u8]) -> Option<Self> {
        let mut all = layers(file)?.into_iter().map(|(w, b)| Layer::new(w, b)).collect::<Result<Vec<_>, _>>().ok()?;
        let (v, pi) = (all.pop()?, all.pop()?);
        Net::new(all, pi, v).ok().map(Bot)
    }

    fn think(&self, position: &[u8], positions: usize, deadline: f64) -> Option<Thought> {
        let state = State::from_bytes(position).filter(|s| !s.is_over())?;
        let cfg = Settings { sims: positions, deadline: Some(deadline), ..Default::default() };
        let mut x = Search::new(&self.0, cfg).run(&state, &mut Rng(0));
        let top = x.moves.iter().fold(f32::NEG_INFINITY, |a, m| a.max(m.1));
        x.moves.iter_mut().for_each(|m| m.1 = (m.1 - top).exp());
        // the search's choice comes first, even if a move it hardly tried looks as good
        x.moves.iter_mut().filter(|m| m.0 == x.action).for_each(|m| m.1 = 1.0);
        let sum: f32 = x.moves.iter().map(|m| m.1).sum();
        x.moves.sort_by(|a, b| b.1.total_cmp(&a.1).then((b.0 == x.action).cmp(&(a.0 == x.action))));
        x.moves.truncate(SHOWN);
        let shares = x.moves.iter().map(|m| (m.0, m.1 / sum)).collect();
        Some(Thought { action: x.action, value: x.value.clamp(-1.0, 1.0), positions: x.sims, shares })
    }
}

browser::export!(Bot);
