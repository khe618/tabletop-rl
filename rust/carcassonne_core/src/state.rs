//! The rules.
//!
//! A turn: draw a tile and lay it so that every side matches its neighbours; if you
//! like, put one of your meeples on a part of that tile whose whole feature has nobody on
//! it yet; then whatever the tile finished scores and its meeples go home. A tile that fits
//! nowhere is set aside and another is drawn. When the last tile is down, everything
//! still occupied scores.

use crate::rng::Rng;
use crate::tiles::{tables, Tile, COUNTS, ROAD, MAX_SEGS, FIELD, MONASTERY, NO_SEG, N_KINDS, N_TILES, OPEN, START, CITY};

pub const MAX_PLAYERS: usize = 5;
pub const MEEPLES: u8 = 7;
/// Room for all tiles in one line, in any direction from the start.
pub const W: usize = 147;
const CENTER: u8 = 73;
const NODES: usize = N_TILES * MAX_SEGS;
/// Places round 72 tiles, times four ways round: more than there can ever be.
pub const N_ACTIONS: usize = 600;
/// Points by kind: fields, roads, cities, monasteries.
pub const CATEGORIES: [&str; 4] = ["fields", "roads", "cities", "monasteries"];

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum Phase {
    Lay,
    Settle,
    Over,
}

#[derive(Clone, Copy, Debug)]
pub struct Laid {
    pub x: u8,
    pub y: u8,
    pub kind: u8,
    pub turn: u8,
}

/// Everything known of a connected feature, kept at its root.
#[derive(Clone, Copy, Debug)]
pub struct Feat {
    /// A bit per tile: two parts of one tile can belong to the same feature.
    pub tiles: u128,
    /// Sides still without a neighbour (cities and roads).
    pub open: u8,
    pub pennants: u8,
    pub kind: u8,
    pub meeples: [u8; MAX_PLAYERS],
}

const NO_FEAT: Feat = Feat { tiles: 0, open: 0, pennants: 0, kind: 0, meeples: [0; MAX_PLAYERS] };

impl Feat {
    pub fn size(&self) -> i32 {
        self.tiles.count_ones() as i32
    }

    pub fn empty(&self) -> bool {
        self.meeples == [0; MAX_PLAYERS]
    }

    /// Whether seat `p` has the most meeples here, alone or tied.
    pub fn leads(&self, p: usize) -> bool {
        self.meeples[p] > 0 && self.meeples[p] == *self.meeples.iter().max().unwrap()
    }
}

#[derive(Clone, Copy, Debug)]
pub struct Meeple {
    pub seat: u8,
    pub node: u16,
}

#[derive(Clone, Debug, PartialEq)]
pub enum Event {
    Laid { seat: u8, tile: u8 },
    Settled { seat: u8, tile: u8, seg: u8 },
    Scored { seat: u8, kind: u8, points: i32, tile: u8, seg: u8, end: bool },
    SetAside { kind: u8 },
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Place {
    pub x: u8,
    pub y: u8,
    pub turn: u8,
}

#[derive(Clone)]
pub struct State {
    pub n: usize,
    /// Tile number + 1 by place, 0 where there is none.
    grid: [u8; W * W],
    pub tiles: [Laid; N_TILES],
    pub n_tiles: usize,
    parent: [u16; NODES],
    feat: [Feat; NODES],
    /// Empty places beside a tile, in reading order.
    pub edge: Vec<(u8, u8)>,
    pub meeples: Vec<Meeple>,
    pub supply: [u8; MAX_PLAYERS],
    pub score: [i32; MAX_PLAYERS],
    pub by_kind: [[i32; 4]; MAX_PLAYERS],
    /// The draw order; what is left is `bag[drawn..]`.
    bag: [u8; N_TILES],
    drawn: usize,
    bag_len: usize,
    /// Copies of each kind not drawn yet: anyone can work this out.
    pub left: [u8; N_KINDS],
    pub now: u8,
    pub turn: usize,
    pub phase: Phase,
    pub aside: Vec<u8>,
    /// What the last step did, if `record`.
    pub events: Vec<Event>,
    pub record: bool,
}

impl State {
    pub fn deal(seed: u64, n: usize) -> State {
        let mut bag = [0u8; N_TILES];
        let mut m = 0;
        for (k, &c) in COUNTS.iter().enumerate() {
            for _ in 0..c - (k == START as usize) as u8 {
                bag[m] = k as u8;
                m += 1;
            }
        }
        Rng(seed).shuffle(&mut bag[..m]);
        State::with_bag(&bag[..m], n)
    }

    /// A game with this draw order.
    pub fn with_bag(order: &[u8], n: usize) -> State {
        assert!((2..=MAX_PLAYERS).contains(&n) && order.len() < N_TILES);
        let mut bag = [0u8; N_TILES];
        bag[..order.len()].copy_from_slice(order);
        let mut left = [0u8; N_KINDS];
        order.iter().for_each(|&k| left[k as usize] += 1);
        let mut supply = [0; MAX_PLAYERS];
        supply[..n].fill(MEEPLES);
        let mut s = State {
            n, grid: [0; W * W], tiles: [Laid { x: 0, y: 0, kind: 0, turn: 0 }; N_TILES], n_tiles: 0,
            parent: std::array::from_fn(|i| i as u16), feat: [NO_FEAT; NODES], edge: Vec::with_capacity(96),
            meeples: Vec::with_capacity(MEEPLES as usize * n), supply, score: [0; MAX_PLAYERS],
            by_kind: [[0; 4]; MAX_PLAYERS], bag, drawn: 0, bag_len: order.len(), left, now: START, turn: 0,
            phase: Phase::Lay, aside: Vec::new(), events: Vec::new(), record: false,
        };
        s.put(Place { x: CENTER, y: CENTER, turn: 0 });
        s.draw();
        s
    }

    // -------------------------------------------------------------- looking
    pub fn tile_at(&self, x: u8, y: u8) -> Option<usize> {
        (self.grid[y as usize * W + x as usize] as usize).checked_sub(1)
    }

    pub fn shape(&self, i: usize) -> &'static Tile {
        &tables().tile[self.tiles[i].kind as usize][self.tiles[i].turn as usize]
    }

    pub fn root(&self, tile: usize, seg: usize) -> usize {
        self.find(tile * MAX_SEGS + seg)
    }

    pub fn find(&self, mut a: usize) -> usize {
        while self.parent[a] as usize != a {
            a = self.parent[a] as usize;
        }
        a
    }

    pub fn feat(&self, root: usize) -> &Feat {
        &self.feat[root]
    }

    pub fn tiles_left(&self) -> usize {
        self.bag_len - self.drawn
    }

    pub fn is_over(&self) -> bool {
        self.phase == Phase::Over
    }

    /// The place beside `(x, y)` over side `s`.
    pub fn beside(x: u8, y: u8, s: usize) -> (u8, u8) {
        match s {
            0 => (x, y - 1),
            1 => (x + 1, y),
            2 => (x, y + 1),
            _ => (x - 1, y),
        }
    }

    /// What the four neighbours of an empty place show: two bits a side.
    pub fn pattern(&self, x: u8, y: u8) -> u8 {
        (0..4).fold(0, |m, s| {
            let (a, b) = State::beside(x, y, s);
            m | self.tile_at(a, b).map_or(OPEN, |i| self.shape(i).edge[(s + 2) % 4]) << (2 * s)
        })
    }

    /// Tiles around a place (0 to 8).
    pub fn around(&self, x: u8, y: u8) -> i32 {
        let mut c = 0;
        for b in y - 1..=y + 1 {
            for a in x - 1..=x + 1 {
                c += (self.grid[b as usize * W + a as usize] != 0) as i32;
            }
        }
        c - (self.grid[y as usize * W + x as usize] != 0) as i32
    }

    /// Where the drawn tile can go; an action is an index into this list.
    pub fn places(&self) -> Vec<Place> {
        let (t, k) = (tables(), self.now as usize);
        let mut out = Vec::with_capacity(48);
        for &(x, y) in &self.edge {
            let pat = self.pattern(x, y);
            if t.fit[pat as usize] >> k & 1 == 1 {
                let ways = t.turns[k].iter().filter(|&&r| t.tile[k][r as usize].fits(pat));
                out.extend(ways.map(|&turn| Place { x, y, turn }));
            }
        }
        out
    }

    fn placeable(&self) -> bool {
        let t = tables();
        self.edge.iter().any(|&(x, y)| t.fit[self.pattern(x, y) as usize] >> self.now & 1 == 1)
    }

    /// Whether the mover may settle on part `seg` of the tile just laid.
    pub fn can_settle(&self, seg: usize) -> bool {
        let i = self.n_tiles - 1;
        self.supply[self.turn] > 0 && seg < self.shape(i).n && self.feat[self.root(i, seg)].empty()
    }

    /// The legal actions now. Laying: an index into `places`. Settling: 0 for nobody,
    /// or 1 + the part of the tile.
    pub fn legal(&self) -> Vec<usize> {
        match self.phase {
            Phase::Lay => (0..self.places().len()).collect(),
            Phase::Settle => {
                std::iter::once(0).chain((0..MAX_SEGS).filter(|&g| self.can_settle(g)).map(|g| g + 1)).collect()
            }
            Phase::Over => Vec::new(),
        }
    }

    // -------------------------------------------------------------- playing
    pub fn step(&mut self, action: usize) -> Result<(), String> {
        self.events.clear();
        match self.phase {
            Phase::Over => Err("the game is over".into()),
            Phase::Lay => {
                let place = *self.places().get(action).ok_or("no such place for this tile")?;
                self.lay(place);
                if !(0..MAX_SEGS).any(|g| self.can_settle(g)) {
                    self.settle(None);          // nothing to choose
                    self.draw();
                }
                Ok(())
            }
            Phase::Settle => {
                let seg = action.checked_sub(1);
                if seg.is_some_and(|g| !self.can_settle(g)) {
                    return Err("nobody can settle there".into());
                }
                self.settle(seg);
                self.draw();
                Ok(())
            }
        }
    }

    /// Lay the drawn tile (`place` must be one of `places`).
    pub fn lay(&mut self, place: Place) {
        self.put(place);
        self.phase = Phase::Settle;
        if self.record {
            self.events.push(Event::Laid { seat: self.turn as u8, tile: self.n_tiles as u8 - 1 });
        }
    }

    /// Settle (or not), score what the new tile finished, and pass the turn. The next
    /// tile isn't drawn yet: `draw` does that.
    pub fn settle(&mut self, seg: Option<usize>) {
        let i = self.n_tiles - 1;
        if let Some(g) = seg {
            let r = self.root(i, g);
            self.feat[r].meeples[self.turn] += 1;
            self.supply[self.turn] -= 1;
            self.meeples.push(Meeple { seat: self.turn as u8, node: (i * MAX_SEGS + g) as u16 });
            if self.record {
                self.events.push(Event::Settled { seat: self.turn as u8, tile: i as u8, seg: g as u8 });
            }
        }
        for g in 0..self.shape(i).n {
            let r = self.root(i, g);
            let f = self.feat[r];
            if (f.kind == CITY || f.kind == ROAD) && f.open == 0 && !f.empty() {
                self.pay(r, if f.kind == CITY { 2 * (f.size() + f.pennants as i32) } else { f.size() }, false);
            }
        }
        let Laid { x, y, .. } = self.tiles[i];
        for k in (0..self.meeples.len()).rev() {
            let Some(&Meeple { node, .. }) = self.meeples.get(k) else { continue };
            let t = self.tiles[node as usize / MAX_SEGS];
            if self.feat[node as usize].kind == MONASTERY && t.x.abs_diff(x) <= 1 && t.y.abs_diff(y) <= 1
                && self.around(t.x, t.y) == 8
            {
                self.pay(node as usize, 9, false);
            }
        }
        self.turn = (self.turn + 1) % self.n;
        self.phase = Phase::Lay;
    }

    /// Draw the next tile that fits somewhere, or end the game.
    pub fn draw(&mut self) {
        while self.drawn < self.bag_len {
            self.now = self.bag[self.drawn];
            self.drawn += 1;
            self.left[self.now as usize] -= 1;
            self.phase = Phase::Lay;
            if self.placeable() {
                return;
            }
            self.aside.push(self.now);
            if self.record {
                self.events.push(Event::SetAside { kind: self.now });
            }
        }
        self.finish();
    }

    /// Score everything still occupied.
    fn finish(&mut self) {
        while let Some(&Meeple { node, .. }) = self.meeples.first() {
            let r = self.find(node as usize);
            self.pay(r, self.worth(r), true);
        }
        self.phase = Phase::Over;
    }

    /// What feature `r` would score if the game ended now.
    pub fn worth(&self, r: usize) -> i32 {
        let f = &self.feat[r];
        match f.kind {
            CITY => f.size() + f.pennants as i32,
            ROAD => f.size(),
            MONASTERY => {
                let t = self.tiles[r / MAX_SEGS];
                1 + self.around(t.x, t.y)
            }
            _ => 3 * self.cities_by(r).iter().filter(|&&c| self.feat[c].open == 0).count() as i32,
        }
    }

    /// The cities that touch field `r`, each once.
    pub fn cities_by(&self, r: usize) -> Vec<usize> {
        let (mut out, mut tiles) = (Vec::new(), self.feat[r].tiles);
        while tiles != 0 {
            let i = tiles.trailing_zeros() as usize;
            tiles &= tiles - 1;
            for (g, seg) in self.shape(i).parts().iter().enumerate() {
                if seg.cities != 0 && self.root(i, g) == r {
                    for c in (0..MAX_SEGS).filter(|c| seg.cities >> c & 1 == 1) {
                        let c = self.root(i, c);
                        if !out.contains(&c) {
                            out.push(c);
                        }
                    }
                }
            }
        }
        out
    }

    /// Points to whoever has the most meeples on `r` (all of them if tied); its meeples go home.
    fn pay(&mut self, r: usize, points: i32, end: bool) {
        let f = self.feat[r];
        for p in (0..self.n).filter(|&p| f.leads(p)) {
            self.score[p] += points;
            self.by_kind[p][f.kind as usize] += points;
            if self.record {
                let at = self.meeples.iter().find(|m| m.seat as usize == p && self.find(m.node as usize) == r).unwrap();
                self.events.push(Event::Scored { seat: p as u8, kind: f.kind, points, end,
                    tile: (at.node as usize / MAX_SEGS) as u8, seg: (at.node as usize % MAX_SEGS) as u8 });
            }
        }
        for p in 0..self.n {
            self.supply[p] += f.meeples[p];
        }
        self.feat[r].meeples = [0; MAX_PLAYERS];
        let parent = &self.parent;
        self.meeples.retain(|m| {
            let mut a = m.node as usize;
            while parent[a] as usize != a {
                a = parent[a] as usize;
            }
            a != r
        });
    }

    /// Put the current tile on the table and join it to its neighbours.
    fn put(&mut self, Place { x, y, turn }: Place) {
        let i = self.n_tiles;
        self.tiles[i] = Laid { x, y, kind: self.now, turn };
        self.n_tiles += 1;
        self.grid[y as usize * W + x as usize] = i as u8 + 1;
        let t = self.shape(i);
        for (g, seg) in t.parts().iter().enumerate() {
            self.feat[i * MAX_SEGS + g] = Feat { tiles: 1 << i, open: seg.sides.count_ones() as u8,
                pennants: seg.pennant as u8, kind: seg.kind, meeples: [0; MAX_PLAYERS] };
        }
        let at = |v: &[(u8, u8)], p: (u8, u8)| v.binary_search_by_key(&(p.1, p.0), |q| (q.1, q.0));
        if let Ok(k) = at(&self.edge, (x, y)) {
            self.edge.remove(k);
        }
        for s in 0..4 {
            let (a, b) = State::beside(x, y, s);
            let Some(j) = self.tile_at(a, b) else {
                if let Err(k) = at(&self.edge, (a, b)) {
                    self.edge.insert(k, (a, b));
                }
                continue;
            };
            let (u, o) = (self.shape(j), (s + 2) % 4);
            debug_assert_eq!(t.edge[s], u.edge[o]);
            if t.at_side[s] != NO_SEG {
                let r = self.join(i * MAX_SEGS + t.at_side[s] as usize, j * MAX_SEGS + u.at_side[o] as usize);
                self.feat[r].open -= 2;
            }
            if t.edge[s] == FIELD || t.edge[s] == ROAD {
                for h in 0..2 {
                    self.join(i * MAX_SEGS + t.at_half[2 * s + h] as usize,
                              j * MAX_SEGS + u.at_half[2 * o + 1 - h] as usize);
                }
            }
        }
    }

    fn join(&mut self, a: usize, b: usize) -> usize {
        let (mut a, mut b) = (self.find(a), self.find(b));
        if a == b {
            return a;
        }
        if self.feat[a].size() < self.feat[b].size() {
            std::mem::swap(&mut a, &mut b);
        }
        let f = self.feat[b];
        let g = &mut self.feat[a];
        g.tiles |= f.tiles;
        g.open += f.open;
        g.pennants += f.pennants;
        (0..MAX_PLAYERS).for_each(|p| g.meeples[p] += f.meeples[p]);
        self.parent[b] = a as u16;
        a
    }

    // -------------------------------------------------------------- results
    /// Put the tiles not drawn yet in a new order.
    pub fn reshuffle(&mut self, rng: &mut Rng) {
        rng.shuffle(&mut self.bag[self.drawn..self.bag_len]);
    }

    /// +1 for the first place to -1 for the last; players level on points share.
    pub fn placing(&self) -> [f32; MAX_PLAYERS] {
        let mut out = [0.0; MAX_PLAYERS];
        for p in 0..self.n {
            let ahead = (0..self.n).filter(|&q| self.score[q] > self.score[p]).count() as f32;
            let level = (0..self.n).filter(|&q| self.score[q] == self.score[p]).count() as f32;
            out[p] = 1.0 - 2.0 * (ahead + (level - 1.0) / 2.0) / (self.n as f32 - 1.0);
        }
        out
    }

    /// Points ahead of the best other seat (negative: behind).
    pub fn margin(&self, p: usize) -> i32 {
        self.score[p] - (0..self.n).filter(|&q| q != p).map(|q| self.score[q]).max().unwrap()
    }
}
