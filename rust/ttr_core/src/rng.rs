//! Python's `random.Random` (the Mersenne Twister), as far as the engine uses it, so
//! that a seed deals the same game here and in Python.

use sha2::{Digest, Sha512};

const N: usize = 624;
const M: usize = 397;

#[derive(Clone)]
pub struct PyRandom {
    mt: [u32; N],
    at: usize,
}

impl PyRandom {
    /// `random.Random(text)`
    pub fn new(text: &str) -> Self {
        // the text and its hash, read as one large number: its 32-bit digits, the lowest first
        let mut bytes = text.as_bytes().to_vec();
        bytes.extend(Sha512::digest(text));
        let key: Vec<u32> = bytes.rchunks(4).map(|c| c.iter().fold(0, |x, &b| x << 8 | b as u32)).collect();
        let len = key.len();
        let mut mt = [0u32; N];
        mt[0] = 19_650_218;
        for i in 1..N {
            mt[i] = 1_812_433_253u32.wrapping_mul(mt[i - 1] ^ (mt[i - 1] >> 30)).wrapping_add(i as u32);
        }
        let (mut i, mut j) = (1, 0);
        let wrap = |mt: &mut [u32; N], i: &mut usize| {
            *i += 1;
            if *i == N {
                mt[0] = mt[N - 1];
                *i = 1;
            }
        };
        for _ in 0..N.max(len) {
            let x = (mt[i - 1] ^ (mt[i - 1] >> 30)).wrapping_mul(1_664_525);
            mt[i] = (mt[i] ^ x).wrapping_add(key[j]).wrapping_add(j as u32);
            j = (j + 1) % len;
            wrap(&mut mt, &mut i);
        }
        for _ in 1..N {
            let x = (mt[i - 1] ^ (mt[i - 1] >> 30)).wrapping_mul(1_566_083_941);
            mt[i] = (mt[i] ^ x).wrapping_sub(i as u32);
            wrap(&mut mt, &mut i);
        }
        mt[0] = 0x8000_0000;
        PyRandom { mt, at: N }
    }

    fn next_u32(&mut self) -> u32 {
        if self.at == N {
            for k in 0..N {
                let y = (self.mt[k] & 0x8000_0000) | (self.mt[(k + 1) % N] & 0x7fff_ffff);
                self.mt[k] = self.mt[(k + M) % N] ^ (y >> 1) ^ ((y & 1) * 0x9908_b0df);
            }
            self.at = 0;
        }
        let mut y = self.mt[self.at];
        self.at += 1;
        y ^= y >> 11;
        y ^= (y << 7) & 0x9d2c_5680;
        y ^= (y << 15) & 0xefc6_0000;
        y ^ (y >> 18)
    }

    /// `randrange(n)`, for small n > 0
    pub fn below(&mut self, n: usize) -> usize {
        let bits = usize::BITS - n.leading_zeros();
        loop {
            let r = (self.next_u32() >> (32 - bits)) as usize;
            if r < n {
                return r;
            }
        }
    }

    /// `shuffle(v)`
    pub fn shuffle(&mut self, v: &mut [u8]) {
        for i in (1..v.len()).rev() {
            v.swap(i, self.below(i + 1));
        }
    }
}

/// splitmix64
#[derive(Clone)]
pub struct Rng(pub u64);

impl Rng {
    pub fn next(&mut self) -> u64 {
        self.0 = self.0.wrapping_add(0x9e37_79b9_7f4a_7c15);
        let mut z = self.0;
        z = (z ^ (z >> 30)).wrapping_mul(0xbf58_476d_1ce4_e5b9);
        z = (z ^ (z >> 27)).wrapping_mul(0x94d0_49bb_1331_11eb);
        z ^ (z >> 31)
    }

    /// A number below `n` (small, so the bias is negligible).
    pub fn below(&mut self, n: usize) -> usize {
        (self.next() % n as u64) as usize
    }

    pub fn shuffle(&mut self, v: &mut [u8]) {
        for i in (1..v.len()).rev() {
            v.swap(i, self.below(i + 1));
        }
    }
}

/// What a game shuffles with: Python's generator, or a small one in the redealt copies.
#[derive(Clone)]
pub enum Shuffler {
    Python(Box<PyRandom>),
    Fast(Rng),
}

impl Shuffler {
    pub fn shuffle(&mut self, v: &mut [u8]) {
        match self {
            Shuffler::Python(r) => r.shuffle(v),
            Shuffler::Fast(r) => r.shuffle(v),
        }
    }
}
