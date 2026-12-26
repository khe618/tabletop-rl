//! The longest continuous path (`engine._longest` in Python).

use std::collections::HashSet;

use crate::data::{map, N_CITIES};
use crate::state::Owner;

struct Walk {
    /// Per city, its routes: (number among the seat's, other city, length).
    ends: Vec<Vec<(u8, u8, u8)>>,
    seen: HashSet<(u8, u64)>,
    best: u8,
    total: u8,
}

impl Walk {
    fn go(&mut self, x: u8, used: u64, len: u8) {
        self.best = self.best.max(len);
        for i in 0..self.ends[x as usize].len() {
            let (r, y, n) = self.ends[x as usize][i];
            if self.best == self.total {
                return;
            }
            let now = used | 1 << r;
            if used >> r & 1 == 0 && self.seen.insert((y, now)) {
                self.go(y, now, len + n);
            }
        }
    }
}

/// Trains in seat `p`'s longest continuous path, which uses no route twice.
pub fn longest(owner: &Owner, p: usize) -> u8 {
    let mut ends = vec![Vec::new(); N_CITIES];
    let mine = map().routes.iter().zip(owner).filter(|x| *x.1 == p as u8);
    for (i, (r, _)) in mine.enumerate() {
        // at most 45 trains, so at most 45 routes
        ends[r.a].push((i as u8, r.b as u8, r.len));
        ends[r.b].push((i as u8, r.a as u8, r.len));
    }
    let (mut done, mut best) = ([false; N_CITIES], 0);
    for start in 0..N_CITIES {
        if done[start] || ends[start].is_empty() {
            continue;
        }
        done[start] = true;
        let (mut part, mut at) = (vec![start], 0); // one connected part
        while at < part.len() {
            for &(_, y, _) in &ends[part[at]] {
                if !std::mem::replace(&mut done[y as usize], true) {
                    part.push(y as usize);
                }
            }
            at += 1;
        }
        let total = part.iter().flat_map(|&x| &ends[x]).map(|e| e.2).sum::<u8>() / 2;
        if total <= best {
            continue;
        }
        // A longest path that isn't a loop starts where an odd number of routes meet:
        // with at most two such cities it can use every route.
        let odd: Vec<usize> = part.into_iter().filter(|&x| ends[x].len() % 2 == 1).collect();
        if odd.len() <= 2 {
            best = total;
            continue;
        }
        let mut w = Walk { ends, seen: HashSet::new(), best, total };
        odd.into_iter().for_each(|x| w.go(x as u8, 0, 0));
        (best, ends) = (w.best, w.ends);
    }
    best
}
