//! Card and wonder data, embedded from the Python package's JSON files (the
//! single source of truth) and parsed once into compact structs.
//!
//! The JSON is validated by the Python loader (`tabletop_rl/games/seven_wonders/engine/cards.py`); here
//! it is only decoded. A malformed file panics at first use.

use serde_json::Value;
use std::collections::HashMap;
use std::sync::OnceLock;

const CARDS_JSON: &str = include_str!("../../../tabletop_rl/games/seven_wonders/engine/data/cards.json");
const WONDERS_JSON: &str = include_str!("../../../tabletop_rl/games/seven_wonders/engine/data/wonders.json");

pub const N_RES: usize = 7;
pub const RESOURCES: [&str; N_RES] = ["wood", "stone", "clay", "ore", "glass", "loom", "papyrus"];
pub const COLORS: [&str; 7] = ["brown", "grey", "blue", "yellow", "red", "green", "purple"];
pub const BROWN: u8 = 0;
pub const GREY: u8 = 1;
pub const BLUE: u8 = 2;
pub const YELLOW: u8 = 3;
pub const PURPLE: u8 = 6;
pub const SCIENCE: [&str; 3] = ["compass", "gear", "tablet"];
pub const SIDES: [&str; 2] = ["day", "night"];

/// Wonder-only powers, as bits of `PlayerInfo::powers`.
pub const P_SEVENTH: u8 = 1;
pub const P_DISCARD_BUILD: u8 = 2;
pub const P_FREE_COLOR: u8 = 4;
pub const P_FREE_FIRST: u8 = 8;
pub const P_FREE_LAST: u8 = 16;

#[derive(Clone, Copy, Debug)]
pub enum Of {
    Color(u8),
    Stages,
}

#[derive(Clone, Copy, Debug)]
pub enum Scope {
    Own,
    Neighbors,
    Both,
}

#[derive(Clone, Copy, Debug)]
pub enum Effect {
    /// `single` is the resource index when the effect produces one resource,
    /// else -1 and `mask` lists the "one of" options.
    Produce { mask: u8, single: i8, tradable: bool },
    Vp(i32),
    Coins(i32),
    Shields(i32),
    Science(u8),
    ScienceChoice,
    TradeDiscount { rare: bool, left: bool, right: bool },
    CoinsPer { of: Of, scope: Scope, n: i32 },
    VpPer { of: Of, scope: Scope, n: i32 },
    Decorators,
    Power(u8),
}

#[derive(Clone, Copy, Debug, Default)]
pub struct Cost {
    pub coin: i32,
    pub res: [u8; N_RES],
}

#[derive(Debug)]
pub struct Card {
    pub id: String,
    pub name: String,
    pub name_idx: u8,
    pub age: u8,
    pub color: u8,
    pub min_players: Vec<u8>,
    pub cost: Cost,
    pub chain_in: u32,
    pub chain_out: u32,
    /// `chain_out` symbols one bit each, in JSON order (bots iterate them in order).
    pub chain_out_list: Vec<u32>,
    pub effects: Vec<Effect>,
}

impl Card {
    pub fn copies(&self, n: usize) -> usize {
        self.min_players.iter().filter(|&&m| (m as usize) <= n).count()
    }
}

#[derive(Debug)]
pub struct Stage {
    pub cost: Cost,
    pub effects: Vec<Effect>,
    pub powers: u8,
}

#[derive(Debug)]
pub struct Side {
    pub resource: u8,
    pub stages: Vec<Stage>,
}

#[derive(Debug)]
pub struct Wonder {
    pub id: String,
    pub sides: [Side; 2],
}

#[derive(Debug)]
pub struct Data {
    pub cards: Vec<Card>,
    pub wonders: Vec<Wonder>,
    /// Distinct card names, sorted (Python `CARD_NAMES`).
    pub names: Vec<String>,
    pub card_by_id: HashMap<String, u8>,
    pub wonder_by_id: HashMap<String, u8>,
    /// Position of each card in id-sorted order (for Python's `sorted(ids)`).
    pub id_rank: Vec<u16>,
    /// The largest number of resource units in any cost (Python `MAX_COST_UNITS`).
    pub max_cost_units: u32,
}

static DATA: OnceLock<Data> = OnceLock::new();

pub fn data() -> &'static Data {
    DATA.get_or_init(load)
}

fn res_index(s: &str) -> u8 {
    RESOURCES.iter().position(|r| *r == s).unwrap_or_else(|| panic!("unknown resource {s}")) as u8
}

fn color_index(s: &str) -> u8 {
    COLORS.iter().position(|r| *r == s).unwrap_or_else(|| panic!("unknown colour {s}")) as u8
}

fn int(v: &Value) -> i32 {
    v.as_i64().expect("integer") as i32
}

fn parse_cost(v: &Value) -> Cost {
    let mut c = Cost::default();
    for (k, n) in v.as_object().expect("cost object") {
        if k == "coin" {
            c.coin = int(n);
        } else {
            c.res[res_index(k) as usize] = int(n) as u8;
        }
    }
    c
}

fn parse_of(s: &str) -> Of {
    if s == "wonder_stages" {
        Of::Stages
    } else {
        Of::Color(color_index(s))
    }
}

fn parse_scope(s: &str) -> Scope {
    match s {
        "self" => Scope::Own,
        "neighbors" => Scope::Neighbors,
        "self_and_neighbors" => Scope::Both,
        _ => panic!("unknown scope {s}"),
    }
}

fn parse_effect(v: &Value) -> Effect {
    let t = v["type"].as_str().expect("effect type");
    match t {
        "produce" => {
            let res: Vec<u8> = v["resources"].as_array().unwrap().iter()
                .map(|r| res_index(r.as_str().unwrap())).collect();
            let mut mask = 0u8;
            for &r in &res {
                mask |= 1 << r;
            }
            Effect::Produce {
                mask,
                single: if res.len() == 1 { res[0] as i8 } else { -1 },
                tradable: v["tradable"].as_bool().unwrap(),
            }
        }
        "vp" => Effect::Vp(int(&v["n"])),
        "coins" => Effect::Coins(int(&v["n"])),
        "shields" => Effect::Shields(int(&v["n"])),
        "science" => {
            let s = v["symbol"].as_str().unwrap();
            Effect::Science(SCIENCE.iter().position(|x| *x == s).unwrap() as u8)
        }
        "science_choice" => Effect::ScienceChoice,
        "trade_discount" => {
            let dirs: Vec<&str> = v["directions"].as_array().unwrap().iter()
                .map(|d| d.as_str().unwrap()).collect();
            Effect::TradeDiscount {
                rare: v["kinds"].as_str().unwrap() == "rare",
                left: dirs.contains(&"left"),
                right: dirs.contains(&"right"),
            }
        }
        "coins_per" | "vp_per" => {
            let of = parse_of(v["of"].as_str().unwrap());
            let scope = parse_scope(v["scope"].as_str().unwrap());
            let n = int(&v["n"]);
            if t == "coins_per" {
                Effect::CoinsPer { of, scope, n }
            } else {
                Effect::VpPer { of, scope, n }
            }
        }
        "decorators" => Effect::Decorators,
        "play_seventh_card" => Effect::Power(P_SEVENTH),
        "build_from_discard" => Effect::Power(P_DISCARD_BUILD),
        "free_first_of_each_color" => Effect::Power(P_FREE_COLOR),
        "free_first_of_age" => Effect::Power(P_FREE_FIRST),
        "free_last_of_age" => Effect::Power(P_FREE_LAST),
        _ => panic!("unknown effect type {t}"),
    }
}

fn units(c: &Cost) -> u32 {
    c.res.iter().map(|&x| x as u32).sum()
}

fn load() -> Data {
    let cj: Value = serde_json::from_str(CARDS_JSON).expect("cards.json");
    let wj: Value = serde_json::from_str(WONDERS_JSON).expect("wonders.json");
    let raw_cards = cj["cards"].as_array().expect("cards list");

    let mut names: Vec<String> = raw_cards.iter().map(|c| c["name"].as_str().unwrap().to_string()).collect();
    names.sort();
    names.dedup();
    assert!(names.len() <= 128, "name bitset holds 128 names");

    let mut symbols: Vec<String> = Vec::new();
    let mut sym = |s: &str| -> u32 {
        let i = match symbols.iter().position(|x| x == s) {
            Some(i) => i,
            None => {
                symbols.push(s.to_string());
                symbols.len() - 1
            }
        };
        assert!(i < 32, "chain symbol bitset holds 32 symbols");
        1u32 << i
    };

    let mut cards = Vec::new();
    for c in raw_cards {
        let name = c["name"].as_str().unwrap().to_string();
        let name_idx = names.iter().position(|n| *n == name).unwrap() as u8;
        let mut chain_in = 0u32;
        for s in c["chain_in"].as_array().unwrap() {
            chain_in |= sym(s.as_str().unwrap());
        }
        let mut chain_out = 0u32;
        let mut chain_out_list = Vec::new();
        for s in c["chain_out"].as_array().unwrap() {
            let b = sym(s.as_str().unwrap());
            chain_out |= b;
            chain_out_list.push(b);
        }
        cards.push(Card {
            id: c["id"].as_str().unwrap().to_string(),
            name,
            name_idx,
            age: c["age"].as_u64().unwrap() as u8,
            color: color_index(c["color"].as_str().unwrap()),
            min_players: c["min_players"].as_array().unwrap().iter().map(|m| m.as_u64().unwrap() as u8).collect(),
            cost: parse_cost(&c["cost"]),
            chain_in,
            chain_out,
            chain_out_list,
            effects: c["effects"].as_array().unwrap().iter().map(parse_effect).collect(),
        });
    }
    assert!(cards.len() < 256, "card index is a u8");

    let mut wonders = Vec::new();
    for w in wj["wonders"].as_array().expect("wonders list") {
        let side = |s: &str| -> Side {
            let sd = &w["sides"][s];
            Side {
                resource: res_index(sd["resource"].as_str().unwrap()),
                stages: sd["stages"].as_array().unwrap().iter().map(|st| {
                    let effects: Vec<Effect> = st["effects"].as_array().unwrap().iter().map(parse_effect).collect();
                    let powers = effects.iter().fold(0u8, |acc, e| match e {
                        Effect::Power(b) => acc | b,
                        _ => acc,
                    });
                    Stage { cost: parse_cost(&st["cost"]), effects, powers }
                }).collect(),
            }
        };
        wonders.push(Wonder {
            id: w["id"].as_str().unwrap().to_string(),
            sides: [side("day"), side("night")],
        });
    }

    let card_by_id = cards.iter().enumerate().map(|(i, c)| (c.id.clone(), i as u8)).collect();
    let wonder_by_id = wonders.iter().enumerate().map(|(i, w)| (w.id.clone(), i as u8)).collect();
    let mut order: Vec<usize> = (0..cards.len()).collect();
    order.sort_by(|&a, &b| cards[a].id.cmp(&cards[b].id));
    let mut id_rank = vec![0u16; cards.len()];
    for (rank, &i) in order.iter().enumerate() {
        id_rank[i] = rank as u16;
    }
    let max_cost_units = cards.iter().map(|c| units(&c.cost))
        .chain(wonders.iter().flat_map(|w| w.sides.iter().flat_map(|s| s.stages.iter().map(|st| units(&st.cost)))))
        .max()
        .unwrap_or(0);
    Data { cards, wonders, names, card_by_id, wonder_by_id, id_rank, max_cost_units }
}
