//! A position as JSON, for the site and for logs. Nothing about the draw order: the
//! only secret in the game.

use serde_json::{json, Value};

use crate::state::{Event, Phase, Place, State, CATEGORIES};
use crate::tiles::{tables, COUNTS, ROAD, MAX_SEGS, FIELD, MONASTERY, CITY};

const KIND: [&str; 4] = ["field", "road", "city", "monastery"];
/// Tiles are numbered from the first one, which lies at 0, 0; y grows southwards.
const O: i32 = 73;

fn place(p: &Place) -> Value {
    json!({"x": p.x as i32 - O, "y": p.y as i32 - O, "turn": p.turn})
}

fn bits(m: u8) -> Vec<u8> {
    (0..8).filter(|i| m >> i & 1 == 1).collect()
}

/// The kinds of tile: their parts as they lie unturned, how many there are, and which
/// quarter turns differ.
pub fn kinds() -> Value {
    let t = tables();
    let one = |k: usize| {
        let parts: Vec<Value> = t.tile[k][0].parts().iter()
            .map(|g| json!({"kind": KIND[g.kind as usize], "sides": bits(g.sides), "halves": bits(g.halves),
                            "pennant": g.pennant, "cities": bits(g.cities)}))
            .collect();
        json!({"parts": parts, "count": COUNTS[k], "turns": t.turns[k]})
    };
    (0..COUNTS.len()).map(one).collect()
}

pub fn event(e: &Event) -> Value {
    match *e {
        Event::Laid { seat, tile } => json!({"what": "laid", "seat": seat, "tile": tile}),
        Event::Settled { seat, tile, seg } => json!({"what": "settled", "seat": seat, "tile": tile, "part": seg}),
        Event::Scored { seat, kind, points, tile, seg, end } => json!({"what": "scored", "seat": seat,
            "kind": KIND[kind as usize], "points": points, "tile": tile, "part": seg, "end": end}),
        Event::SetAside { kind } => json!({"what": "aside", "tile_kind": kind}),
    }
}

/// `choices`: also what the seat to move can do.
pub fn view(s: &State, choices: bool) -> Value {
    let tiles: Vec<Value> = (0..s.n_tiles)
        .map(|i| {
            let t = s.tiles[i];
            json!([t.x as i32 - O, t.y as i32 - O, t.kind, t.turn])
        })
        .collect();
    let meeples: Vec<Value> =
        s.meeples.iter().map(|m| json!([m.seat, m.node as usize / MAX_SEGS, m.node as usize % MAX_SEGS])).collect();
    let mut seen: Vec<usize> = Vec::new();
    let mut held = Vec::new();
    for m in &s.meeples {
        let r = s.find(m.node as usize);
        if seen.contains(&r) {
            continue;
        }
        seen.push(r);
        let f = s.feat(r);
        let parts: Vec<Value> = (0..s.n_tiles)
            .flat_map(|i| (0..s.shape(i).n).map(move |g| (i, g)))
            .filter(|&(i, g)| s.root(i, g) == r).map(|(i, g)| json!([i, g])).collect();
        held.push(json!({"kind": KIND[f.kind as usize], "worth": s.worth(r), "tiles": f.size(),
            "meeples": &f.meeples[..s.n], "leads": (0..s.n).filter(|&p| f.leads(p)).collect::<Vec<_>>(), "parts": parts}));
    }
    let players: Vec<Value> = (0..s.n)
        .map(|p| {
            let by: serde_json::Map<String, Value> =
                CATEGORIES.iter().zip(s.by_kind[p]).map(|(k, v)| (k.to_string(), json!(v))).collect();
            json!({"score": s.score[p], "supply": s.supply[p], "by": by})
        })
        .collect();
    let mut v = json!({
        "tiles": tiles, "meeples": meeples, "held": held, "players": players, "left": s.tiles_left(),
        "left_by_kind": s.left, "aside": s.aside, "turn": s.turn,
        "phase": match s.phase { Phase::Lay => "lay", Phase::Settle => "settle", Phase::Over => "over" },
        "now": (s.phase == Phase::Lay).then_some(s.now),
        "events": s.events.iter().map(event).collect::<Vec<_>>(),
    });
    if choices {
        match s.phase {
            Phase::Lay => v["places"] = s.places().iter().map(place).collect(),
            Phase::Settle => v["parts"] = s.legal().iter().skip(1).map(|a| json!(a - 1)).collect(),
            Phase::Over => {}
        }
    }
    v
}

const _: () = assert!(FIELD == 0 && ROAD == 1 && CITY == 2 && MONASTERY == 3);
