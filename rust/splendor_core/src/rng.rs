//! Python's `random.Random` (the Mersenne Twister), as far as the engine uses it, so
//! that a seed deals the same game here and in Python.

const N: usize = 624;
const M: usize = 397;

pub struct PyRandom {
    mt: [u32; N],
    at: usize,
}

impl PyRandom {
    /// `random.Random(seed)`
    pub fn new(seed: u64) -> Self {
        let mut mt = [0u32; N];
        mt[0] = 19_650_218;
        for i in 1..N {
            mt[i] = 1_812_433_253u32.wrapping_mul(mt[i - 1] ^ (mt[i - 1] >> 30)).wrapping_add(i as u32);
        }
        // the seed's 32-bit digits, without leading zeros
        let key = [seed as u32, (seed >> 32) as u32];
        let len = if key[1] != 0 { 2 } else { 1 };
        let (mut i, mut j) = (1, 0);
        let wrap = |mt: &mut [u32; N], i: &mut usize| {
            *i += 1;
            if *i == N {
                mt[0] = mt[N - 1];
                *i = 1;
            }
        };
        for _ in 0..N {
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

    /// `sample(range(n), K)`, for n up to 21 (Python has another way for more)
    pub fn sample<const K: usize>(&mut self, n: usize) -> [u8; K] {
        let mut pool: Vec<u8> = (0..n as u8).collect();
        std::array::from_fn(|_| {
            let j = self.below(pool.len());
            pool.swap_remove(j)
        })
    }
}
