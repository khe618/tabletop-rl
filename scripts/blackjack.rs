// The blackjack bot in the blog's introduction: learns when to hit, stand or
// double from the results of its hands alone, and is marked against the exact answer.
//   rustc -O scripts/blackjack.rs -o runs/blackjack.exe
//   runs/blackjack.exe [hands] [seed] > tabletop_rl/ui/static/blog/blackjack.json
//
// Rules: every card is equally likely every time (an endless shoe); the dealer
// stands on all 17s and checks for blackjack first; blackjack pays 3 to 2; double on any first two
// cards; no splitting or surrender. So a situation is: first two cards or later,
// soft or hard, the total, and the dealer's card.
//
// Learning: the bot keeps the average result of each move in each situation
// (recent hands count for more) and plays the best so far. In each hand one decision, picked
// at random, is a random move; only that move and the ones after it are learned
// from, since they show how the hand goes when the bot plays its best from there.
use std::fmt::Write;
use std::sync::OnceLock;
use std::thread;

const S: usize = 2 * 2 * 22 * 11;
const LETTER: [char; 3] = ['s', 'h', 'd'];
type Table = Vec<[f64; 3]>;

fn id(first: bool, soft: bool, total: usize, up: usize) -> usize { ((first as usize * 2 + soft as usize) * 22 + total) * 11 + up }
fn moves(first: bool) -> usize { if first { 3 } else { 2 } }

struct Rng(u64);
impl Rng {
    fn next(&mut self) -> u64 { // splitmix64
        self.0 = self.0.wrapping_add(0x9E37_79B9_7F4A_7C15);
        let mut z = self.0;
        z = (z ^ (z >> 30)).wrapping_mul(0xBF58_476D_1CE4_E5B9);
        z = (z ^ (z >> 27)).wrapping_mul(0x94D0_49BB_1331_11EB);
        z ^ (z >> 31)
    }
    fn below(&mut self, n: u64) -> usize { (((self.next() >> 32) * n) >> 32) as usize }
}

#[derive(Clone, Copy)]
struct Hand { hard: usize, ace: bool } // aces counted as 1
impl Hand {
    fn add(&mut self, rank: usize) { self.hard += (rank + 1).min(10); self.ace |= rank == 0; }
    fn soft(&self) -> bool { self.ace && self.hard <= 11 }
    fn total(&self) -> usize { if self.soft() { self.hard + 10 } else { self.hard } }
}

fn best(q: &Table, s: usize, first: bool, r: &mut Rng) -> usize {
    let (mut a, mut ties) = (0, 1);
    for b in 1..moves(first) {
        if q[s][b] > q[s][a] { a = b; ties = 1; }
        else if q[s][b] == q[s][a] { ties += 1; if r.below(ties) == 0 { a = b; } }
    }
    a
}

static PAIRS: OnceLock<Vec<Vec<(usize, usize)>>> = OnceLock::new();
/// For each row of the card (hard 4-20, soft 12-20), the pairs of ranks that make it.
fn pairs() -> Vec<Vec<(usize, usize)>> {
    let mut rows = vec![vec![]; 26];
    for a in 0..13 { for b in 0..13 {
        let mut h = Hand { hard: 0, ace: false };
        h.add(a); h.add(b);
        if h.total() < 21 { rows[if h.soft() { h.total() + 5 } else { h.total() - 4 }].push((a, b)); }
    }}
    rows
}

/// One hand. Calls `learn(situation, move, result)`. `log` gets our two cards, the dealer's, each
/// move (s, h, d) with the card it drew, a slash and the dealer's hand unless we bust, and + - or =.
fn play(q: &Table, r: &mut Rng, mut learn: impl FnMut(usize, usize, f64), mut log: Option<&mut String>) {
    const RANK: &[u8] = b"A23456789TJQK";
    let mut say = |c: char| if let Some(l) = log.as_deref_mut() { l.push(c) };
    let (mut me, mut dealer) = (Hand { hard: 0, ace: false }, Hand { hard: 0, ace: false });
    // Every square of the card is dealt equally often, so rare hands get practice too. Hands
    // with a blackjack on either side are over before there is a decision.
    let pairs = &PAIRS.get_or_init(pairs)[r.below(26)];
    let two_cards = pairs[r.below(pairs.len() as u64)];
    for c in [two_cards.0, two_cards.1] { me.add(c); say(RANK[c] as char); }
    let up = [r.below(10), 9 + r.below(4)];
    let up = if up[0] == 9 { up[1] } else { up[0] };
    dealer.add(up);
    say(RANK[up] as char);
    let upv = (up + 1).min(10);
    let (two, hole) = loop { let (mut h, c) = (dealer, r.below(13)); h.add(c); if h.total() != 21 { break (h, c); } };
    let explore = [0, 0, 0, 0, 0, 0, 1, 2][r.below(8)];
    let (mut path, mut n) = ([(0, 0); 24], 0);
    let mut stake = 1.0;
    let mut first = true;
    while me.total() < 21 {
        let s = id(first, me.soft(), me.total(), upv);
        let a = if n == explore { r.below(moves(first) as u64) } else { best(q, s, first, r) };
        path[n] = (s, a);
        n += 1;
        say(LETTER[a]);
        if a == 0 { break; }
        let c = r.below(13);
        me.add(c);
        say(RANK[c] as char);
        if a == 2 { stake = 2.0; break; }
        first = false;
    }
    let result = if me.total() > 21 { -stake } else {
        dealer = two;
        for c in ['/', RANK[up] as char, RANK[hole] as char] { say(c); }
        while dealer.total() < 17 { let c = r.below(13); dealer.add(c); say(RANK[c] as char); }
        let (m, d) = (me.total(), dealer.total());
        if d > 21 || m > d { stake } else if m == d { 0.0 } else { -stake }
    };
    say(if result > 0.0 { '+' } else if result < 0.0 { '-' } else { '=' });
    // a hand that ended before its random move teaches nothing: counting it would favour short hands
    for &(s, a) in &path[explore.min(n)..n] { learn(s, a, result); }
}

// ------------------------------------------------------------------ the exact answer
/// Chance the dealer ends on 17..21 or busts (index 5), given the card shown and no blackjack.
fn dealer_ends(up: usize) -> [f64; 6] {
    fn go(h: Hand, p: f64, out: &mut [f64; 6]) {
        if h.total() >= 17 { out[(h.total() - 17).min(5)] += p; return; }
        for c in 0..13 { let mut n = h; n.add(c); go(n, p / 13.0, out); }
    }
    let mut out = [0.0; 6];
    let mut h = Hand { hard: 0, ace: false };
    h.add(up - 1);
    let mut all = 0.0;
    for c in 0..13 { let mut n = h; n.add(c); if n.total() != 21 { all += 1.0; } }
    for c in 0..13 { let mut n = h; n.add(c); if n.total() != 21 { go(n, 1.0 / all, &mut out); } }
    out
}

/// What each move is worth if the hand is then played by `policy` (or perfectly).
fn worth(policy: Option<&dyn Fn(usize) -> usize>) -> Table {
    let mut v = vec![[f64::NEG_INFINITY; 3]; S];
    for up in 1..=10 {
        let ends = dealer_ends(up);
        let stand = |t: usize| (0..6).map(|i| ends[i] * if i == 5 || t > i + 17 { 1.0 } else if t == i + 17 { 0.0 } else { -1.0 }).sum::<f64>();
        // hard totals from the top, then soft ones: a card never leads back
        for (soft, total) in (4..21).rev().map(|t| (false, t)).filter(|&(_, t)| t >= 11)
            .chain((12..21).rev().map(|t| (true, t))).chain((4..11).rev().map(|t| (false, t))) {
            let (mut hit, mut double) = (0.0, 0.0);
            for c in 0..13 {
                let mut h = Hand { hard: if soft { total - 10 } else { total }, ace: soft };
                h.add(c);
                let t = h.total();
                if t > 21 { hit -= 1.0; double -= 2.0; continue; }
                double += 2.0 * stand(t);
                hit += if t == 21 { stand(21) } else {
                    let s = id(false, h.soft(), t, up);
                    match policy { Some(p) => v[s][p(s)], None => v[s][0].max(v[s][1]) }
                };
            }
            v[id(false, soft, total, up)] = [stand(total), hit / 13.0, f64::NEG_INFINITY];
            v[id(true, soft, total, up)] = [stand(total), hit / 13.0, double / 13.0];
        }
    }
    v
}

/// Average result per hand, all deals counted.
fn per_hand(v: &Table, pick: &dyn Fn(usize) -> usize) -> f64 {
    let mut sum = 0.0;
    for a in 0..13 { for b in 0..13 { for up in 0..13 { for hole in 0..13 {
        let (mut me, mut d) = (Hand { hard: 0, ace: false }, Hand { hard: 0, ace: false });
        me.add(a); me.add(b); d.add(up); d.add(hole);
        sum += match (me.total() == 21, d.total() == 21) {
            (true, true) => 0.0, (true, false) => 1.5, (false, true) => -1.0,
            _ => { let s = id(true, me.soft(), me.total(), (up + 1).min(10)); v[s][pick(s)] }
        };
    }}}}
    sum / 28561.0
}

fn main() {
    let args: Vec<String> = std::env::args().collect();
    let total: u64 = args.get(1).map_or(20_000_000_000, |a| a.replace('_', "").parse().unwrap());
    let seed: u64 = args.get(2).map_or(1, |a| a.parse().unwrap());
    let top = |v: &[f64; 3], n: usize| (1..n).fold(0, |a, b| if v[b] > v[a] { b } else { a });
    let exact = worth(None);
    // the card: hard 4-20 then soft 12-20, against 2-10 and an ace
    let cells: Vec<usize> = (4..21).map(|t| (false, t)).chain((12..21).map(|t| (true, t)))
        .flat_map(|(soft, t)| (2..11).chain([1]).map(move |up| id(true, soft, t, up))).collect();
    let perfect = per_hand(&exact, &|s| top(&exact[s], 3));
    eprintln!("perfect play: {:.4} per 100 hands", 100.0 * perfect);

    let (mut q, mut n): (Table, Vec<[f64; 3]>) = (vec![[0.0; 3]; S], vec![[0.0; 3]; S]);
    let mut r = Rng(seed << 40);
    let threads = 16u64;
    let steps = 90;
    let marks: Vec<u64> = { let mut m: Vec<u64> = (0..=steps).map(|i| ((total as f64).powf(i as f64 / steps as f64)).round() as u64).collect(); m.insert(0, 0); m.dedup(); m };
    let (mut played, mut out) = (0u64, String::new());
    for &mark in &marks {
        while played < mark {
            // the table is brought up to date after every hand at first, then every 0.5%
            let k = (played / 200).clamp(1, 40_000_000).min(mark - played);
            let sums: Vec<([f64; 3], [f64; 3])> = if k < 20_000 {
                let mut t = vec![([0.0; 3], [0.0; 3]); S];
                for _ in 0..k { play(&q, &mut r, |s, a, x| { t[s].0[a] += x; t[s].1[a] += 1.0; }, None); }
                t
            } else {
                let base = r.next();
                let parts: Vec<Vec<([f64; 3], [f64; 3])>> = thread::scope(|sc| {
                    let q = &q;
                    let hs: Vec<_> = (0..threads).map(|i| sc.spawn(move || {
                        let mut r = Rng(base.wrapping_add(i.wrapping_mul(0xD1B5_4A32_D192_ED03)));
                        let mut t = vec![([0.0; 3], [0.0; 3]); S];
                        for _ in 0..k / threads + u64::from(i < k % threads) { play(q, &mut r, |s, a, x| { t[s].0[a] += x; t[s].1[a] += 1.0; }, None); }
                        t
                    })).collect();
                    hs.into_iter().map(|h| h.join().unwrap()).collect()
                });
                let mut t = vec![([0.0; 3], [0.0; 3]); S];
                for p in parts { for s in 0..S { for a in 0..3 { t[s].0[a] += p[s].0[a]; t[s].1[a] += p[s].1[a]; } } }
                t
            };
            for s in 0..S { for a in 0..3 {
                let (x, c) = (sums[s].0[a], sums[s].1[a]);
                if c > 0.0 { // hand i of a square counts i times: early ones were played badly
                    let old = n[s][a];
                    n[s][a] = old + c;
                    let w = 1.0 - (old * (old + 1.0)) / (n[s][a] * (n[s][a] + 1.0));
                    q[s][a] += w * (x / c - q[s][a]);
                }
            }}
            played += k;
        }
        let policy = |s: usize| { let m = if s >= S / 2 { 3 } else { 2 }; top(&q[s], m) };
        let ev = per_hand(&worth(Some(&policy)), &policy);
        let card: String = cells.iter().map(|&s| if n[s].iter().sum::<f64>() == 0.0 { '.' } else { LETTER[policy(s)] }).collect();
        let wrong: Vec<usize> = (0..260).filter(|&i| card.as_bytes()[i] as char != LETTER[top(&exact[cells[i]], 3)]).collect();
        let hands: Vec<String> = (0..12).map(|_| { let mut l = String::new(); play(&q, &mut r, |_, _, _| (), Some(&mut l)); format!("\"{l}\"") }).collect();
        write!(out, "{}{{\"at\":{mark},\"right\":{},\"per100\":{:.3},\"card\":\"{card}\",\"hands\":[{}]}}", if mark == 0 { "" } else { "," }, 260 - wrong.len(), 100.0 * ev, hands.join(",")).unwrap();
        let names: Vec<String> = wrong.iter().rev().take(6).map(|i| format!("{}{} v {}", if i / 10 < 17 { "hard " } else { "soft " }, if i / 10 < 17 { i / 10 + 4 } else { i / 10 - 5 }, i % 10 + 2)).collect();
        eprintln!("{mark:>14} right {:>3}/260  {:>8.3} per 100  {}", 260 - wrong.len(), 100.0 * ev, if wrong.len() < 20 { names.join(", ") } else { String::new() });
    }
    let show = |t: &Table| cells.iter().map(|&s| format!("[{:.4},{:.4},{:.4}]", t[s][0], t[s][1], t[s][2])).collect::<Vec<_>>().join(",");
    println!("{{\"total\":{total},\"perfect\":{:.3},\"steps\":[{out}],\"learned\":[{}],\"exact\":[{}]}}", 100.0 * perfect, show(&q), show(&exact));
    // the closest calls
    let mut gaps: Vec<(f64, usize)> = cells.iter().enumerate().map(|(i, &s)| { let mut v = exact[s]; v.sort_by(|a, b| b.total_cmp(a)); (v[0] - v[1], i) }).collect();
    gaps.sort_by(|a, b| a.0.total_cmp(&b.0));
    for (g, i) in &gaps[..8] { eprintln!("gap {g:.5} row {} dealer {}", if i / 10 < 17 { format!("hard {}", i / 10 + 4) } else { format!("soft {}", i / 10 - 5) }, i % 10 + 2); }
    for row in 0..26 { eprintln!("{:>8} {}", if row < 17 { format!("hard {}", row + 4) } else { format!("soft {}", row - 5) }, (0..10).map(|c| LETTER[top(&exact[cells[row * 10 + c]], 3)]).collect::<String>()); }
}
