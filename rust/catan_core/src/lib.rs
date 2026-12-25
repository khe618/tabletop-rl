//! Catan in Rust: the board (`board.rs`), the rules (`state.rs`), what a seat sees (`obs.rs`)
//! and scripted bots (`bots.rs`). `python.rs` is the Python module.

pub mod board;
pub mod bots;
pub mod obs;
pub mod rng;
pub mod state;

#[cfg(feature = "python")]
mod python;
#[cfg(test)]
mod tests;
