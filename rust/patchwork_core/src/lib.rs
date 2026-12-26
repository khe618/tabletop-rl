//! Patchwork in Rust: the pieces (`patches.rs`), the rules (`state.rs`), what a seat sees and
//! how a placement looks (`obs.rs`), scripted bots (`bots.rs`), and a tree search over a small
//! network (`net.rs`, `search.rs`) for the site's bot and for training (`selfplay.rs`,
//! `learn.rs`). `python.rs` is the Python module, and
//! `page.rs` the bot in a web page.

pub mod bots;
pub mod patches;
pub mod learn;
pub mod net;
pub mod obs;
pub mod rng;
pub mod search;
pub mod selfplay;
pub mod state;

#[cfg(all(target_family = "wasm", not(feature = "python")))]
mod page;
#[cfg(feature = "python")]
mod python;
#[cfg(test)]
mod tests;
