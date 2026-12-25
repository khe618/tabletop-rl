//! `carcassonne_core`: Carcassonne, a tile-laying game, for 2 to 5 players. This is the only
//! copy of the rules: the site and the trainer both play through it.

pub mod net;
pub mod obs;
pub mod players;
#[cfg(feature = "python")]
mod python;
pub mod rng;
pub mod search;
pub mod selfplay;
pub mod state;
#[cfg(test)]
mod tests;
pub mod tiles;
pub mod view;
