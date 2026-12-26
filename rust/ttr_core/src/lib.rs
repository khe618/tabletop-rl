//! `ttr_core`: Ticket to Ride for 2 to 5 players in Rust, for training and for thinking ahead.
//! The Python engine in `tabletop_rl/games/ticket_to_ride` stays the reference; a seed and
//! the same actions give the same game in both (`tests/test_rust_ttr.py`).

use pyo3::prelude::*;

mod bots;
mod data;
mod obs;
mod paths;
mod rng;
mod state;
mod vecenv;

#[pymodule]
fn ttr_core(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_class::<vecenv::VecEnv>()?;
    m.add("OBS_DIMS", (2..=state::MAX).map(|n| (n, obs::obs_dim(n))).collect::<std::collections::HashMap<_, _>>())?;
    m.add("N_ACTIONS", data::map().n_actions())?;
    m.add("BOT_NAMES", bots::BOT_NAMES.to_vec())?;
    Ok(())
}
