//! `splendor_core`: three-player Splendor in Rust, for training. The Python engine
//! in `tabletop_rl/games/splendor` stays the reference; a seed and the same actions
//! give the same game in both (`tests/test_rust_splendor.py`).

use pyo3::prelude::*;

mod bots;
mod data;
mod obs;
mod rng;
mod state;
mod vecenv;

#[pymodule]
fn splendor_core(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_class::<vecenv::VecEnv>()?;
    m.add("OBS_DIM", obs::OBS_DIM)?;
    m.add("N_ACTIONS", state::N_ACTIONS)?;
    m.add("BOT_NAMES", bots::BOT_NAMES.to_vec())?;
    Ok(())
}
