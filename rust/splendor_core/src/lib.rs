//! `splendor_core`: Splendor for 2 to 4 players in Rust, for training and thinking ahead. The Python engine
//! in `tabletop_rl/games/splendor` stays the reference; a seed and the same actions
//! give the same game in both (`tests/test_rust_splendor.py`).

use pyo3::prelude::*;

mod bots;
mod data;
mod obs;
mod rng;
mod state;
mod vecenv;

/// The length of an observation in a game of `n_players`.
#[pyfunction]
fn obs_dim(n_players: usize) -> usize {
    obs::obs_dim(n_players)
}

#[pymodule]
fn splendor_core(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_class::<vecenv::VecEnv>()?;
    m.add_function(wrap_pyfunction!(obs_dim, m)?)?;
    m.add("N_ACTIONS", state::N_ACTIONS)?;
    m.add("BOT_NAMES", bots::BOT_NAMES.to_vec())?;
    Ok(())
}
