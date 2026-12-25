//! Azul in Rust: the rules (`state.rs`), what a seat sees (`obs.rs`), scripted bots
//! (`bots.rs`), and a tree search over a small network (`net.rs`, `search.rs`) for the
//! site's bots and for training. `python.rs` is the Python module.

pub mod bots;
pub mod net;
pub mod obs;
pub mod rng;
pub mod search;
pub mod selfplay;
pub mod state;

#[cfg(feature = "python")]
mod python;
#[cfg(test)]
mod tests;
