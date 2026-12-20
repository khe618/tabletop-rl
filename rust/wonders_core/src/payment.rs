//! Payment options: every distinct (coins to left, coins to right) split that
//! legally pays a resource cost. Same semantics as `tabletop_rl/games/seven_wonders/engine/payment.py`
//! (`_canon` + `_options`):
//!
//! * own production is used as fully as possible; when own "one of" producers
//!   can be assigned in several ways covering equally many units, each leaves a
//!   different missing set and all of them count;
//! * the missing units are bought exactly from the neighbours' tradable
//!   production, one unit per neighbour symbol, at that direction's price;
//! * the coin budget (start-of-turn coins minus the coin cost) is applied by
//!   the caller.
//!
//! Results are memoised per thread on the canonical input (own fixed
//! production subtracted, producers cut to the missing resources, neighbour
//! fixed counts capped), exactly as Python's cache key.

use crate::data::N_RES;
use std::cell::RefCell;
use std::collections::{HashMap, HashSet};
use std::hash::{BuildHasherDefault, Hasher};
use std::rc::Rc;

#[derive(Default)]
pub struct Fx(u64);

impl Hasher for Fx {
    #[inline]
    fn write(&mut self, bytes: &[u8]) {
        let mut chunks = bytes.chunks_exact(8);
        for c in &mut chunks {
            let x = u64::from_le_bytes(c.try_into().unwrap());
            self.0 = (self.0.rotate_left(5) ^ x).wrapping_mul(0x517c_c1b7_2722_0a95);
        }
        for &b in chunks.remainder() {
            self.0 = (self.0.rotate_left(5) ^ b as u64).wrapping_mul(0x517c_c1b7_2722_0a95);
        }
    }
    #[inline]
    fn write_u64(&mut self, x: u64) {
        self.0 = (self.0.rotate_left(5) ^ x).wrapping_mul(0x517c_c1b7_2722_0a95);
    }
    #[inline]
    fn finish(&self) -> u64 {
        self.0
    }
}

pub type FxBuild = BuildHasherDefault<Fx>;
pub type Splits = Rc<[(u8, u8)]>;

const CACHE_CAP: usize = 1 << 16;

thread_local! {
    static CACHE: RefCell<HashMap<Box<[u8]>, Splits, FxBuild>> = RefCell::new(HashMap::default());
    static KEYBUF: RefCell<Vec<u8>> = RefCell::new(Vec::with_capacity(64));
    static ZERO: Splits = Rc::from(vec![(0u8, 0u8)]);
}

/// Inputs as in Python's `_solver_key`: the cost's resource vector, the
/// buyer's own production, each neighbour's tradable production (flex
/// producers as resource bitmasks) and the buyer's (common, rare) prices.
pub struct Market<'a> {
    pub own_fixed: &'a [u8; N_RES],
    pub own_flex: &'a [u8],
    pub lfix: &'a [u8; N_RES],
    pub lflex: &'a [u8],
    pub rfix: &'a [u8; N_RES],
    pub rflex: &'a [u8],
    pub lprice: [u8; 2],
    pub rprice: [u8; 2],
}

/// All splits for `need`, sorted by (total, right); budget not applied.
pub fn splits(need: &[u8; N_RES], m: &Market) -> Splits {
    let mut rem = [0u8; N_RES];
    let mut any = false;
    for i in 0..N_RES {
        if need[i] > m.own_fixed[i] {
            rem[i] = need[i] - m.own_fixed[i];
            any = true;
        }
    }
    if !any {
        return ZERO.with(|z| z.clone());
    }
    let mut remmask = 0u8;
    for i in 0..N_RES {
        if rem[i] > 0 {
            remmask |= 1 << i;
        }
    }
    KEYBUF.with(|kb| {
        let mut key = kb.borrow_mut();
        key.clear();
        key.extend_from_slice(&rem);
        for i in 0..N_RES {
            key.push(m.lfix[i].min(rem[i]));
        }
        for i in 0..N_RES {
            key.push(m.rfix[i].min(rem[i]));
        }
        key.extend_from_slice(&m.lprice);
        key.extend_from_slice(&m.rprice);
        for flex in [m.own_flex, m.lflex, m.rflex] {
            let start = key.len();
            key.push(0);
            let mut n = 0u8;
            for &o in flex {
                let k = o & remmask;
                if k != 0 {
                    key.push(k);
                    n += 1;
                }
            }
            key[start + 1..].sort_unstable();
            key[start] = n;
        }
        CACHE.with(|c| {
            if let Some(v) = c.borrow().get(&key[..]) {
                return v.clone();
            }
            let v: Splits = Rc::from(compute(&key));
            let mut c = c.borrow_mut();
            if c.len() >= CACHE_CAP {
                c.clear();
            }
            c.insert(key[..].into(), v.clone());
            v
        })
    })
}

#[inline]
fn pack(rem: &[u8; N_RES]) -> u32 {
    let mut x = 0u32;
    for (i, &r) in rem.iter().enumerate() {
        x |= (r as u32) << (4 * i);
    }
    x
}

/// `_options` on a canonical key (see `splits` for the layout).
fn compute(key: &[u8]) -> Vec<(u8, u8)> {
    let mut rem0 = [0u8; N_RES];
    rem0.copy_from_slice(&key[0..7]);
    let mut lfix = [0u8; N_RES];
    lfix.copy_from_slice(&key[7..14]);
    let mut rfix = [0u8; N_RES];
    rfix.copy_from_slice(&key[14..21]);
    let lprice = [key[21], key[22]];
    let rprice = [key[23], key[24]];
    let mut pos = 25;
    let mut take = || {
        let n = key[pos] as usize;
        let s = &key[pos + 1..pos + 1 + n];
        pos += 1 + n;
        s
    };
    let own = take();
    let lflex = take();
    let rflex = take();

    // 1) own "one of" producers: every assignment; keep the fewest-missing ones
    let mut missing: HashSet<u32, FxBuild> = HashSet::default();
    let mut seen: HashSet<(usize, u32), FxBuild> = HashSet::default();
    fn own_rec(k: usize, rem: &mut [u8; N_RES], own: &[u8], seen: &mut HashSet<(usize, u32), FxBuild>,
               missing: &mut HashSet<u32, FxBuild>) {
        let pk = pack(rem);
        if !seen.insert((k, pk)) {
            return;
        }
        if k == own.len() {
            missing.insert(pk);
            return;
        }
        for r in 0..N_RES {
            if own[k] & (1 << r) != 0 && rem[r] > 0 {
                rem[r] -= 1;
                own_rec(k + 1, rem, own, seen, missing);
                rem[r] += 1;
            }
        }
        own_rec(k + 1, rem, own, seen, missing);
    }
    let mut r0 = rem0;
    own_rec(0, &mut r0, own, &mut seen, &mut missing);
    let unpack = |x: u32| -> [u8; N_RES] {
        let mut r = [0u8; N_RES];
        for (i, v) in r.iter_mut().enumerate() {
            *v = ((x >> (4 * i)) & 15) as u8;
        }
        r
    };
    let total = |x: u32| -> u32 { unpack(x).iter().map(|&v| v as u32).sum() };
    let fewest = missing.iter().map(|&m| total(m)).min().unwrap();
    if fewest == 0 {
        return vec![(0, 0)];
    }

    // 2) buy exactly the missing units from neighbours' tradable production
    let mut lp = [0u8; N_RES];
    let mut rp = [0u8; N_RES];
    for i in 0..N_RES {
        lp[i] = if i < 4 { lprice[0] } else { lprice[1] };
        rp[i] = if i < 4 { rprice[0] } else { rprice[1] };
    }
    let mut flex: Vec<(bool, u8)> = Vec::with_capacity(lflex.len() + rflex.len());
    flex.extend(lflex.iter().map(|&o| (true, o)));
    flex.extend(rflex.iter().map(|&o| (false, o)));

    struct Ctx<'a> {
        flex: &'a [(bool, u8)],
        lp: [u8; N_RES],
        rp: [u8; N_RES],
        lfix: [u8; N_RES],
        rfix: [u8; N_RES],
        visited: HashSet<u64, FxBuild>,
        out: Vec<(u8, u8)>,
        acc: Vec<(u8, u8)>,
        nxt: Vec<(u8, u8)>,
    }

    fn finish(c: &mut Ctx, rem: &[u8; N_RES], lpay: u8, rpay: u8) {
        c.acc.clear();
        c.acc.push((lpay, rpay));
        for i in 0..N_RES {
            let n = rem[i];
            if n == 0 {
                continue;
            }
            let lo = n.saturating_sub(c.rfix[i]);
            let hi = n.min(c.lfix[i]);
            if lo > hi {
                return;
            }
            c.nxt.clear();
            for &(x, y) in &c.acc {
                for t in lo..=hi {
                    c.nxt.push((x + t * c.lp[i], y + (n - t) * c.rp[i]));
                }
            }
            c.nxt.sort_unstable();
            c.nxt.dedup();
            std::mem::swap(&mut c.acc, &mut c.nxt);
        }
        c.out.extend_from_slice(&c.acc);
    }

    fn nb(c: &mut Ctx, k: usize, rem: &mut [u8; N_RES], lpay: u8, rpay: u8) {
        let key = (k as u64) | ((pack(rem) as u64) << 8) | ((lpay as u64) << 40) | ((rpay as u64) << 48);
        if !c.visited.insert(key) {
            return;
        }
        if k == c.flex.len() || rem.iter().all(|&x| x == 0) {
            finish(c, rem, lpay, rpay);
            return;
        }
        let (left, opts) = c.flex[k];
        for r in 0..N_RES {
            if opts & (1 << r) != 0 && rem[r] > 0 {
                rem[r] -= 1;
                if left {
                    let p = c.lp[r];
                    nb(c, k + 1, rem, lpay + p, rpay);
                } else {
                    let p = c.rp[r];
                    nb(c, k + 1, rem, lpay, rpay + p);
                }
                rem[r] += 1;
            }
        }
        nb(c, k + 1, rem, lpay, rpay);
    }

    let mut ctx = Ctx {
        flex: &flex, lp, rp, lfix, rfix,
        visited: HashSet::default(), out: Vec::new(), acc: Vec::new(), nxt: Vec::new(),
    };
    let mut ms: Vec<u32> = missing.into_iter().filter(|&m| total(m) == fewest).collect();
    ms.sort_unstable();
    for m in ms {
        let mut r = unpack(m);
        nb(&mut ctx, 0, &mut r, 0, 0);
    }
    let mut out = ctx.out;
    out.sort_unstable_by_key(|&(l, r)| (l as u16 + r as u16, r));
    out.dedup();
    let max_side = 2 * crate::data::data().max_cost_units;
    for &(l, r) in &out {
        assert!(l as u32 <= max_side && r as u32 <= max_side, "split ({l}, {r}) exceeds MAX_SIDE_PAY={max_side}");
    }
    out
}
