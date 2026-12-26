//! Terraforming Mars in Rust: the cards (`cards.rs`), the map (`map.rs`), the rules (`state.rs`),
//! what a seat sees (`obs.rs`) and scripted bots (`bots.rs`). `python.rs` is the Python module.

pub mod bots;
pub mod cards;
pub mod map;
pub mod obs;
pub mod rng;
pub mod state;

#[cfg(feature = "python")]
mod python;
#[cfg(test)]
mod tests;
