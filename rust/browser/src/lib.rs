//! A game's bot in a web page. The game implements [`Brain`] and calls [`export!`], and is built
//! for WebAssembly; `tabletop_rl/ui/static/thinker_worker.js` runs it, whatever the game.
//!
//! The page and the engine share one buffer: `room(n)` makes it `n` bytes long and says where it
//! is. `load(n)` reads the network from it, `think(n, positions, ms)` a position, and leaves a
//! move there as 32-bit floats: the action, the expected result, the positions looked at, and
//! then every action worth showing with its share. The page provides the clock.

/// A move, with what the replay shows of it.
pub struct Thought {
    pub action: usize,
    /// The result expected for the seat to act, +1 to -1.
    pub value: f32,
    pub positions: usize,
    /// (action, how much it is preferred), adding up to 1 or less.
    pub shares: Vec<(usize, f32)>,
}

pub trait Brain: Sized {
    /// From the file that the site makes of the bot (`tabletop_rl/rl/browser.py`).
    fn load(file: &[u8]) -> Option<Self>;
    /// The move at `position` (written by the game's Python side), after looking at that many
    /// positions or when `now()` reaches `deadline`. None: no such position, or the game is over.
    fn think(&self, position: &[u8], positions: usize, deadline: f64) -> Option<Thought>;
}

/// Weights (inputs x outputs) and biases of a layer.
pub type Layer = (Vec<f32>, Vec<f32>);

/// The layers in a file of `rl/browser.py`: how many, the inputs and outputs of each (all as
/// 32-bit integers), then the numbers of each, weights first, as 16-bit floats.
pub fn layers(file: &[u8]) -> Option<Vec<Layer>> {
    let int = |i: usize| Some(u32::from_le_bytes(file.get(4 * i..4 * i + 4)?.try_into().ok()?) as usize);
    let n = int(0).filter(|&n| n <= 64)?;
    let mut rest = file.get(4 * (1 + 2 * n)..)?;
    let mut take = |k: usize| {
        let (now, later) = rest.split_at_checked(k.checked_mul(2)?)?;
        rest = later;
        Some(now.chunks_exact(2).map(|x| half(u16::from_le_bytes([x[0], x[1]]))).collect())
    };
    let mut out = Vec::with_capacity(n);
    for i in 0..n {
        let (a, b) = (int(1 + 2 * i)?, int(2 + 2 * i)?);
        out.push((take(a.checked_mul(b)?)?, take(b)?));
    }
    rest.is_empty().then_some(out)
}

/// A 16-bit float (none of the site's are infinite).
fn half(x: u16) -> f32 {
    let (sign, exp, frac) = (u32::from(x >> 15) << 31, u32::from(x >> 10 & 31), u32::from(x & 1023));
    if exp == 0 {
        let small = frac as f32 / (1 << 24) as f32;
        return if sign == 0 { small } else { -small };
    }
    f32::from_bits(sign | (exp + 112) << 23 | frac << 13)
}

#[cfg(target_family = "wasm")]
mod page {
    #[link(wasm_import_module = "page")]
    extern "C" {
        pub fn now() -> f64;
    }
}

/// Milliseconds on the page's clock.
#[cfg(target_family = "wasm")]
pub fn now() -> f64 {
    // SAFETY: takes and changes nothing.
    unsafe { page::now() }
}

pub fn write(t: &Thought, out: &mut Vec<u8>) {
    out.clear();
    let mut put = |x: f32| out.extend(x.to_le_bytes());
    [t.action as f32, t.value, t.positions as f32].into_iter().for_each(&mut put);
    t.shares.iter().for_each(|&(a, p)| {
        put(a as f32);
        put(p);
    });
}

/// Exports `room`, `load` and `think` (see the top) for a [`Brain`].
#[macro_export]
macro_rules! export {
    ($brain:ty) => {
        struct Page {
            buffer: Vec<u8>,
            brain: Option<$brain>,
        }
        thread_local! {
            static PAGE: std::cell::RefCell<Page> = const { std::cell::RefCell::new(Page { buffer: Vec::new(), brain: None }) };
        }

        #[no_mangle]
        pub extern "C" fn room(n: usize) -> *mut u8 {
            PAGE.with_borrow_mut(|p| {
                p.buffer.resize(n, 0);
                p.buffer.as_mut_ptr()
            })
        }

        /// 1 if the network fits this engine.
        #[no_mangle]
        pub extern "C" fn load(n: usize) -> u32 {
            PAGE.with_borrow_mut(|p| {
                p.brain = p.buffer.get(..n).and_then(<$brain as $crate::Brain>::load);
                p.buffer = Vec::new();
                p.brain.is_some().into()
            })
        }

        /// How many bytes the answer has, at `room` of that size; 0 if there is none.
        #[no_mangle]
        pub extern "C" fn think(n: usize, positions: usize, ms: f64) -> usize {
            PAGE.with_borrow_mut(|p| {
                let deadline = $crate::now() + ms;
                let found = p.brain.as_ref().zip(p.buffer.get(..n))
                    .and_then(|(b, at)| $crate::Brain::think(b, at, positions, deadline));
                let Some(t) = found else { return 0 };
                $crate::write(&t, &mut p.buffer);
                p.buffer.len()
            })
        }
    };
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn halves() {
        for (x, y) in [(0, 0.0), (0x3c00, 1.0), (0xc000, -2.0), (0x3555, 0.333_251_95), (1, 5.960_464_5e-8), (0x7bff, 65504.0),
                       (0x8400, -6.103_515_6e-5)] {
            assert_eq!(half(x), y);
        }
    }

    #[test]
    fn files() {
        let mut f: Vec<u8> = [1u32, 1, 2].iter().flat_map(|x| x.to_le_bytes()).collect();
        f.extend([0x3c00u16, 0xc000, 0, 0x3c00].iter().flat_map(|x| x.to_le_bytes()));
        assert_eq!(layers(&f), Some(vec![(vec![1.0, -2.0], vec![0.0, 1.0])]));
        assert_eq!(layers(&f[..f.len() - 1]), None);
        assert_eq!(layers(&[]), None);
        f.push(0);
        assert_eq!(layers(&f), None);
    }
}
