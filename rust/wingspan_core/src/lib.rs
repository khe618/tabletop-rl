//! `wingspan_core`: Wingspan for two to five players (base game) as a Rust rules engine.
//!
//! A game is its seed, one option and the answers given: `State::deal`, then
//! `current` (who is asked what), `legal` (the answers, `answer.rs`) and `apply`,
//! until `is_over`. The state is one flat struct that copies cheaply.
//! `docs/wingspan-rulings.md` has the rulings the code names by number.

pub mod answer;
pub mod bots;
pub mod data;
pub mod facts;
#[cfg(test)]
mod hidden_tests;
pub mod json;
pub mod obs;
mod power;
#[cfg(feature = "python")]
mod python;
pub mod redeal;
pub mod rng;
pub mod score;
pub mod sim;
pub mod state;
#[cfg(test)]
mod tests;
pub mod turn;
#[cfg(feature = "python")]
mod vecenv;
