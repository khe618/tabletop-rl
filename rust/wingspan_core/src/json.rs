//! The state as JSON with card names, and back: for tests and debugging.
//!
//! `from_json` sets up a position at the start of a turn. Everything may be left
//! out: `{"players": [{"hand": ["mallard"], "food": {"seed": 1}, "board":
//! {"forest": [{"bird": "blue_jay", "eggs": 2}]}}]}` is enough. There are as many
//! players as listed, but at least two. Cards named
//! nowhere go under the named ones in the deck, or where `"rest"` says:
//! "deck", "discard" or "out" (of the game). Lists of the deck start at the top.

use serde_json::{json, Map, Value};
use std::collections::HashMap;

use crate::answer;
use crate::data::*;
use crate::state::*;

type Res<T> = Result<T, String>;

fn names(s: &BirdSet) -> Vec<&'static str> {
    s.iter().map(|b| bird(b).id.as_str()).collect()
}

fn bonus_names(m: u32) -> Vec<&'static str> {
    data().bonus.iter().enumerate().filter(|(i, _)| m >> i & 1 == 1).map(|(_, b)| b.id.as_str()).collect()
}

fn counts(keys: &[&str], n: &[u8]) -> Value {
    keys.iter().zip(n).map(|(k, n)| (k.to_string(), json!(n))).collect::<Map<_, _>>().into()
}

pub fn to_json(s: &State) -> Value {
    let card = |b: u8| if b == NONE { Value::Null } else { json!(bird(b).id) };
    let players: Vec<Value> = (0..s.n as usize)
        .map(|p| {
            let row = |h: usize| -> Vec<Value> {
                (s.board[p][h * 5..][..s.count[p][h] as usize].iter())
                    .map(|x| {
                        json!({"bird": card(x.bird), "eggs": x.eggs, "cached": x.cached, "tucked": x.tucked,
                               "used": x.used})
                    })
                    .collect()
            };
            json!({
                "hand": names(&s.hand[p]), "shown": names(&s.shown[p]), "food": counts(&FOODS, &s.food[p]),
                "board": {"forest": row(0), "grassland": row(1), "wetland": row(2)},
                "tucked_seen": names(&s.tucked_seen[p]), "tucked_hand": names(&s.tucked_hand[p]),
                "flow": s.flow_of(p as u8), "tucked_deck": names(&s.tucked_deck[p]), "bonus": bonus_names(s.bonus[p]),
                "bonus_seen": bonus_names(s.bonus_seen[p]), "goal_points": s.goal_points[p],
                "turns_left": s.cubes[p], "dealt": names(&s.dealt[p]), "dealt_bonus": bonus_names(s.dealt_bonus[p]),
                "setup": s.setup[p],
            })
        })
        .collect();
    let deck: Vec<Value> = s.deck[..s.deck_len as usize].iter().rev().map(|&b| card(b)).collect();
    let bonus_deck: Vec<&str> =
        s.bonus_deck[..s.bonus_len as usize].iter().rev().map(|&b| data().bonus[b as usize].id.as_str()).collect();
    let stack: Vec<String> = s.stack[..s.depth as usize].iter().map(|x| format!("{x:?}")).collect();
    json!({
        "rng": s.rng.s, "strong_birds": s.strong_birds, "round": s.round + 1, "first": s.first, "active": s.active,
        "players": players, "tray": s.tray.map(card), "deck": deck, "discard": names(&s.discard),
        "out": names(&s.out), "draft": names(&s.draft), "bonus_deck": bonus_deck,
        "bonus_discard": bonus_names(s.bonus_discard), "bonus_offer": bonus_names(s.bonus_offer),
        "dice": counts(&FACES, &s.dice), "goals": s.goals.map(|g| data().goals[g as usize].id.as_str()),
        "last_roll": counts(&FACES, &s.last_roll), "last_hunt": card(s.last_hunt),
        "decisions": s.decisions, "reveals": s.reveals, "stack": stack,
        "legal": s.legal().iter().map(answer::name).collect::<Vec<_>>(),
    })
}

/// Fields of `to_json` that a position to set up can't have a say in.
const IGNORED: [&str; 11] = [
    "stack", "legal", "decisions", "reveals", "last_roll", "last_hunt", "draft", "bonus_offer", "dealt", "dealt_bonus",
    "setup",
];

fn fields<'a>(v: &'a Value, what: &str, known: &[&str]) -> Res<&'a Map<String, Value>> {
    let m = v.as_object().ok_or_else(|| format!("{what}: not an object"))?;
    match m.keys().find(|k| !known.contains(&k.as_str()) && !IGNORED.contains(&k.as_str())) {
        Some(k) => Err(format!("{what}: unknown field {k:?}")),
        None => Ok(m),
    }
}

fn number(v: Option<&Value>, default: u8, max: u8) -> Res<u8> {
    let Some(v) = v else { return Ok(default) };
    v.as_u64().filter(|&n| n <= max as u64).map(|n| n as u8).ok_or_else(|| format!("{v} is not a number up to {max}"))
}

fn read_counts(v: &Value, keys: &[&str], out: &mut [u8]) -> Res<()> {
    out.fill(0);
    for (k, n) in v.as_object().ok_or("counts are not an object")? {
        let i = keys.iter().position(|x| x == k).ok_or_else(|| format!("unknown name {k:?}"))?;
        out[i] = number(Some(n), 0, 200)?;
    }
    Ok(())
}

fn ids(v: Option<&Value>, by_id: &HashMap<String, u8>) -> Res<Vec<u8>> {
    let Some(v) = v else { return Ok(Vec::new()) };
    let one = |x: &Value| {
        let known = x.as_str().and_then(|s| by_id.get(s)).copied();
        known.ok_or_else(|| format!("unknown card {x}"))
    };
    v.as_array().ok_or_else(|| format!("{v} is not a list"))?.iter().map(one).collect()
}

pub fn from_json(v: &Value) -> Res<State> {
    let top = fields(v, "state", &[
        "seed", "rng", "strong_birds", "round", "first", "active", "players", "tray", "deck", "discard", "out", "rest",
        "bonus_deck", "bonus_discard", "dice", "goals",
    ])?;
    let d = data();
    let seed = top.get("seed").and_then(Value::as_u64).unwrap_or(0);
    let listed = top.get("players").and_then(Value::as_array).map_or(0, Vec::len);
    if listed > MAX_PLAYERS {
        return Err(format!("{listed} players, the most is {MAX_PLAYERS}"));
    }
    let n = listed.max(MIN_PLAYERS);
    let mut s = State::blank(n as u8, seed, top.get("strong_birds").and_then(Value::as_bool).unwrap_or(false));
    if let Some(r) = top.get("rng") {
        let r: Vec<u64> = r.as_array().into_iter().flatten().filter_map(Value::as_u64).collect();
        s.rng.s = r.try_into().map_err(|_| "rng is not four numbers")?;
    }
    s.round = number(top.get("round"), 1, 4)?.checked_sub(1).ok_or("rounds count from 1")?;
    s.active = number(top.get("active"), 0, n as u8 - 1)?;
    s.first = number(top.get("first"), s.active, n as u8 - 1)?;
    s.setup = [SET_UP; MAX_PLAYERS];

    // Each card may be named once.
    let mut free = BirdSet::default();
    (0..N_BIRDS as u8).for_each(|b| free.add(b));
    let mut bonus_free = (1u32 << N_BONUS) - 1;
    fn take(cards: &[u8], free: &mut BirdSet) -> Res<BirdSet> {
        let mut out = BirdSet::default();
        for &b in cards {
            if !free.has(b) {
                return Err(format!("{} is named twice", bird(b).id));
            }
            free.del(b);
            out.add(b);
        }
        Ok(out)
    }
    fn take_bonus(cards: &[u8], free: &mut u32) -> Res<u32> {
        let mut out = 0;
        for &b in cards {
            if *free >> b & 1 == 0 {
                return Err(format!("{} is named twice", data().bonus[b as usize].id));
            }
            *free &= !(1 << b);
            out |= 1 << b;
        }
        Ok(out)
    }

    let empty = json!({});
    let mut tucks = [0usize; MAX_PLAYERS];
    let turns = TURNS[s.round as usize];
    for p in 0..n {
        let v = top.get("players").and_then(|x| x.get(p)).unwrap_or(&empty);
        let m = fields(v, "player", &[
            "hand", "shown", "food", "board", "tucked_seen", "tucked_hand", "tucked_deck", "flow", "bonus",
            "bonus_seen", "goal_points", "turns_left",
        ])?;
        s.hand[p] = take(&ids(m.get("hand"), &d.bird_by_id)?, &mut free)?;
        s.tucked_seen[p] = take(&ids(m.get("tucked_seen"), &d.bird_by_id)?, &mut free)?;
        s.tucked_hand[p] = take(&ids(m.get("tucked_hand"), &d.bird_by_id)?, &mut free)?;
        s.tucked_deck[p] = take(&ids(m.get("tucked_deck"), &d.bird_by_id)?, &mut free)?;
        for b in ids(m.get("shown"), &d.bird_by_id)? {
            if !s.hand[p].has(b) && !s.tucked_hand[p].has(b) {
                return Err(format!("{} is shown but not in the hand", bird(b).id));
            }
            s.shown[p].add(b);
        }
        // Without a history: every card came first, then the tucks.
        let (hand, shown, tucks_of) = (s.hand[p], s.shown[p], s.tucked_hand[p]);
        let mut flow: Vec<u8> =
            hand.union(&tucks_of).iter().map(|b| if shown.has(b) { b } else { FLOW_CARD }).collect();
        flow.extend(tucks_of.iter().map(|_| FLOW_TUCK));
        if let Some(f) = m.get("flow") {
            flow = f.as_array().into_iter().flatten().filter_map(|x| x.as_u64().map(|x| x as u8)).collect();
        }
        if flow.len() > MAX_FLOW {
            return Err("too many cards in a hand".into());
        }
        s.flow[p][..flow.len()].copy_from_slice(&flow);
        s.flow_len[p] = flow.len() as u8;
        s.bonus[p] = take_bonus(&ids(m.get("bonus"), &d.bonus_by_id)?, &mut bonus_free)?;
        s.bonus_seen[p] = ids(m.get("bonus_seen"), &d.bonus_by_id)?.iter().fold(s.bonus[p], |m, b| m | 1 << b);
        s.cubes[p] = number(m.get("turns_left"), turns, turns)?;
        if let Some(f) = m.get("food") {
            read_counts(f, &FOODS, &mut s.food[p])?;
        }
        for (r, x) in m.get("goal_points").and_then(Value::as_array).into_iter().flatten().take(4).enumerate() {
            s.goal_points[p][r] = number(Some(x), 0, 9)?;
        }
        for (h, row) in m.get("board").unwrap_or(&empty).as_object().ok_or("board: not an object")? {
            let h = HABITATS.iter().position(|x| x == h).ok_or_else(|| format!("unknown habitat {h:?}"))?;
            let row = row.as_array().filter(|r| r.len() <= 5).ok_or("a row is a list of up to 5 birds")?;
            for (c, x) in row.iter().enumerate() {
                // a name alone is a bird with nothing on it
                let x = if x.is_string() { json!({"bird": x}) } else { x.clone() };
                let x = fields(&x, "bird", &["bird", "eggs", "cached", "tucked", "used"])?;
                let b = ids(Some(&json!([x.get("bird")])), &d.bird_by_id)?[0];
                take(&[b], &mut free)?;
                let tucked = number(x.get("tucked"), 0, 99)?;
                tucks[p] += tucked as usize;
                s.board[p][h * 5 + c] = Place {
                    bird: b,
                    eggs: number(x.get("eggs"), 0, bird(b).eggs)?,
                    cached: number(x.get("cached"), 0, 99)?,
                    tucked,
                    used: x.get("used").and_then(Value::as_bool).unwrap_or(false),
                };
            }
            s.count[p][h] = row.len() as u8;
        }
    }
    let tray = match top.get("tray") {
        Some(t) => t.as_array().filter(|t| t.len() <= 3).ok_or("the tray holds up to 3 cards")?.clone(),
        None => Vec::new(),
    };
    for (i, x) in tray.iter().enumerate().filter(|(_, x)| !x.is_null()) {
        s.tray[i] = ids(Some(&json!([x])), &d.bird_by_id)?[0];
        take(&[s.tray[i]], &mut free)?;
    }
    s.discard = take(&ids(top.get("discard"), &d.bird_by_id)?, &mut free)?;
    let mut deck = ids(top.get("deck"), &d.bird_by_id)?;
    take(&deck, &mut free)?;
    s.out = take(&ids(top.get("out"), &d.bird_by_id)?, &mut free)?;
    if !s.strong_birds {
        for b in free.iter().filter(|&b| bird(b).tags & OPTIONAL != 0) {
            s.out.add(b);
        }
        free = free.minus(&s.out);
    }
    // Tucked cards not named are some of the rest, unseen.
    for p in 0..n {
        let named = s.tucked_seen[p].len() + s.tucked_hand[p].len() + s.tucked_deck[p].len();
        for _ in 0..tucks[p].checked_sub(named).ok_or("more tucked cards named than the birds have")? {
            let b = free.iter().next().ok_or("no cards left to tuck")?;
            free.del(b);
            s.tucked_deck[p].add(b);
        }
    }
    match top.get("rest").map_or(Some("deck"), Value::as_str) {
        Some("deck") => deck.extend(free.iter()),
        Some("discard") => s.discard = s.discard.union(&free),
        Some("out") => s.out = s.out.union(&free),
        _ => return Err("rest is \"deck\", \"discard\" or \"out\"".into()),
    }
    s.deck_len = deck.len() as u8;
    deck.iter().rev().enumerate().for_each(|(i, &b)| s.deck[i] = b);

    s.bonus_discard = take_bonus(&ids(top.get("bonus_discard"), &d.bonus_by_id)?, &mut bonus_free)?;
    let mut bonus_deck = ids(top.get("bonus_deck"), &d.bonus_by_id)?;
    take_bonus(&bonus_deck, &mut bonus_free)?;
    bonus_deck.extend((0..N_BONUS as u8).filter(|b| bonus_free >> b & 1 == 1));
    s.bonus_deck = [NONE; N_BONUS];
    s.bonus_len = bonus_deck.len() as u8;
    bonus_deck.iter().rev().enumerate().for_each(|(i, &b)| s.bonus_deck[i] = b);

    s.dice = [1, 1, 1, 1, 1, 0];
    if let Some(x) = top.get("dice") {
        read_counts(x, &FACES, &mut s.dice)?;
        if !(1..=5).contains(&s.dice_inside()) {
            return Err("the birdfeeder holds 1 to 5 dice".into());
        }
    }
    let goals = match top.get("goals") {
        Some(_) => ids(top.get("goals"), &d.goal_by_id)?,
        None => (0..N_GOALS as u8).filter(|&g| g < d.goals[g as usize].back).take(4).collect(),
    };
    s.goals = goals.try_into().map_err(|_| "a game has 4 goals")?;
    if s.cubes[s.active as usize] == 0 {
        return Err("the active player has no turns left".into());
    }
    s.push(Step::Turn { p: s.active });
    s.advance();
    Ok(s)
}
