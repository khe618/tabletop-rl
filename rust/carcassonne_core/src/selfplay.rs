//! Games for training and for measuring strength, on several threads.

use std::sync::atomic::{AtomicUsize, Ordering};

use crate::net::{Cache, Net};
use crate::obs::{encode, Encoded};
use crate::players::{bot_move, margin_target, moves, play, total, value, Bot};
use crate::rng::Rng;
use crate::search::{deepen, Depth};
use crate::state::State;

/// Who sits in a seat.
#[derive(Clone, Copy)]
pub enum Player<'a> {
    Bot(Bot),
    Net(&'a Net, Depth),
}

pub fn spread<T: Send>(jobs: usize, threads: usize, f: impl Fn(usize, &mut Cache) -> T + Sync) -> Vec<T> {
    let next = AtomicUsize::new(0);
    let mut all: Vec<(usize, T)> = std::thread::scope(|sc| {
        let work = || {
            let (mut out, mut c) = (Vec::new(), Cache::default());
            loop {
                let i = next.fetch_add(1, Ordering::Relaxed);
                if i >= jobs {
                    return out;
                }
                c.clear();
                out.push((i, f(i, &mut c)));
            }
        };
        let hs: Vec<_> = (0..threads.max(1)).map(|_| sc.spawn(work)).collect();
        hs.into_iter().flat_map(|h| h.join().unwrap()).collect()
    });
    all.sort_by_key(|x| x.0);
    all.into_iter().map(|x| x.1).collect()
}

/// The move `who` makes: its index, the values found (empty for a bot), and the moves
/// that were followed ahead.
fn choose(who: Player, s: &State, ms: &[crate::players::Move], rng: &mut Rng, c: &mut Cache)
          -> (usize, Vec<(f32, f32)>, Vec<usize>) {
    match who {
        Player::Bot(b) => (bot_move(b, s, ms, rng), Vec::new(), Vec::new()),
        Player::Net(net, d) => {
            let mut v: Vec<_> = ms.iter().map(|m| value(net, &m.after, s.turn, c)).collect();
            let followed = if d.sims > 0 { deepen(net, s, ms, &mut v, d, rng, c, None) } else { Vec::new() };
            let k = (0..v.len()).max_by(|&a, &b| total(v[a]).total_cmp(&total(v[b]))).unwrap();
            (k, v, followed)
        }
    }
}

/// One game between `who`, finished.
pub fn game(who: &[Player], seed: u64, c: &mut Cache) -> State {
    let mut s = State::deal(seed, who.len());
    let mut rng = Rng(seed ^ 0x5bd1_e995);
    while !s.is_over() {
        let ms = moves(&s);
        // the networks in a game may differ, and the cache belongs to one
        if matches!(who[s.turn], Player::Net(..)) {
            c.clear();
        }
        let k = choose(who[s.turn], &s, &ms, &mut rng, c).0;
        play(&mut s, &ms[k]);
    }
    s
}

#[derive(Clone, Copy)]
pub struct Learn {
    /// Share of moves picked at random by value (softmax at `temp`) instead of the best.
    pub explore: f32,
    pub temp: f32,
    /// How much of a target comes from later on instead of the next own turn's value.
    pub lambda: f32,
    /// Share of moves thought through (if the player has `sims`); the rest go by the network.
    pub ahead: f32,
}

/// What thinking ahead found for the moves it followed from one position: the same
/// futures for each, so the differences between them are what counts.
pub type Compared = Vec<Sample>;

pub struct Sample {
    pub at: Encoded,
    pub target: (f32, f32),
}

/// One game with `who` in all `n` seats, and what to learn from it: for each seat and
/// each of its turns the position it left and what became of it.
pub fn lesson(who: Player, n: usize, seed: u64, l: Learn, c: &mut Cache) -> (Vec<Sample>, Vec<Compared>, State) {
    let mut s = State::deal(seed, n);
    let mut rng = Rng(seed ^ 0x9e37_79b9);
    // (position left, best value there was, whether that was played)
    type Turn = (Encoded, (f32, f32), bool);
    let mut turns: Vec<Vec<Turn>> = (0..n).map(|_| Vec::new()).collect();
    let mut compared = Vec::new();
    while !s.is_over() {
        let ms = moves(&s);
        let think = match who {
            Player::Net(net, d) if d.sims > 0 && rng.unit() >= l.ahead => Player::Net(net, Depth { sims: 0, ..d }),
            _ => who,
        };
        let (top, v, followed) = choose(think, &s, &ms, &mut rng, c);
        if followed.len() > 1 {
            let one = |&i: &usize| Sample { at: encode(&ms[i].after, s.turn), target: v[i] };
            compared.push(followed.iter().map(one).collect());
        }
        let mut k = top;
        if !v.is_empty() && rng.unit() < l.explore {
            let w: Vec<f32> = v.iter().map(|&x| ((total(x) - total(v[top])) / l.temp).exp()).collect();
            let mut u = rng.unit() * w.iter().sum::<f32>();
            k = w.iter().position(|x| { u -= x; u <= 0.0 }).unwrap_or(top);
        }
        let p = s.turn;
        if !ms[k].after.is_over() {
            turns[p].push((encode(&ms[k].after, p), v.get(top).copied().unwrap_or_default(), k == top));
        }
        play(&mut s, &ms[k]);
    }
    let bot = matches!(who, Player::Bot(_));
    let mut out = Vec::with_capacity(72);
    for (p, seat) in turns.into_iter().enumerate() {
        let mut g = (s.placing()[p], margin_target(&s, p));
        for (at, best, was_best) in seat.into_iter().rev() {
            out.push(Sample { at, target: g });
            if !bot {
                let k = if was_best { l.lambda } else { 0.0 };
                g = (best.0 + k * (g.0 - best.0), best.1 + k * (g.1 - best.1));
            }
        }
    }
    (out, compared, s)
}
