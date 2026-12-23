//! Bird powers. None yet: birds are played for their points, nests and eggs.

use crate::state::*;

impl State {
    pub(crate) fn power(&mut self, _p: u8, _slot: u8, _chosen: bool) {}

    pub(crate) fn pink(&mut self, _p: u8, _slot: u8, _event: Event) {}

    pub(crate) fn answer_power(&mut self, step: Step, _a: u8) {
        unreachable!("not a power's question: {step:?}")
    }

    pub(crate) fn eggs_for_power(&self, _p: u8, _slot: u8) -> u16 {
        0
    }

    pub(crate) fn moves(&self, _p: u8, _slot: u8) -> u8 {
        0
    }

    pub(crate) fn repeatable(&self, _p: u8, _slot: u8) -> u16 {
        0
    }
}
