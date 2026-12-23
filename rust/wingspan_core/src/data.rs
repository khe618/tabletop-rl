//! Card data, embedded from the Python package's JSON files (the only copy)
//! and parsed once into compact structs. `README.md` beside those files says
//! what every field and effect means. Anything not known here is an error, so
//! new data can't be ignored by mistake.

use serde_json::{Map, Value};
use std::collections::HashMap;
use std::sync::OnceLock;

const BIRDS_JSON: &str = include_str!("../../../tabletop_rl/games/wingspan/data/birds.json");
const BONUS_JSON: &str = include_str!("../../../tabletop_rl/games/wingspan/data/bonus_cards.json");
const GOALS_JSON: &str = include_str!("../../../tabletop_rl/games/wingspan/data/goals.json");

pub const N_BIRDS: usize = 180;
pub const N_BONUS: usize = 26;
pub const N_GOALS: usize = 16;
pub const N_FOODS: usize = 5;

pub const FOODS: [&str; N_FOODS] = ["invertebrate", "seed", "fish", "fruit", "rodent"];
pub const INVERTEBRATE: u8 = 0;
pub const SEED: u8 = 1;
pub const RODENT: u8 = 4;
/// Die faces: the five foods, then the face that is either of the first two.
pub const FACES: [&str; 6] = ["invertebrate", "seed", "fish", "fruit", "rodent", "invertebrate_or_seed"];
pub const TWO_FOOD: usize = 5;
pub const HABITATS: [&str; 3] = ["forest", "grassland", "wetland"];
pub const FOREST: u8 = 0;
pub const GRASSLAND: u8 = 1;
pub const WETLAND: u8 = 2;
/// `star` counts as each of the first four.
pub const NESTS: [&str; 6] = ["platform", "bowl", "cavity", "ground", "star", "none"];
pub const STAR: u8 = 4;
/// Nest filter "any bird".
pub const ANY_NEST: u8 = 255;
const TAGS: [&str; 7] = ["predator", "flocking", "body_part", "color", "geography", "optional", "new"];
pub const PREDATOR: u8 = 1;
pub const OPTIONAL: u8 = 1 << 5;
pub const ALL_FOODS: u8 = 0b11111;

/// A set of bird cards.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct BirdSet(pub [u64; 3]);

impl BirdSet {
    #[inline]
    pub fn has(&self, b: u8) -> bool {
        self.0[b as usize >> 6] >> (b & 63) & 1 == 1
    }
    #[inline]
    pub fn add(&mut self, b: u8) {
        self.0[b as usize >> 6] |= 1 << (b & 63);
    }
    #[inline]
    pub fn del(&mut self, b: u8) {
        self.0[b as usize >> 6] &= !(1 << (b & 63));
    }
    #[inline]
    pub fn len(&self) -> usize {
        self.0.iter().map(|w| w.count_ones() as usize).sum()
    }
    #[inline]
    pub fn is_empty(&self) -> bool {
        self.0 == [0; 3]
    }
    pub fn union(&self, o: &BirdSet) -> BirdSet {
        BirdSet([self.0[0] | o.0[0], self.0[1] | o.0[1], self.0[2] | o.0[2]])
    }
    pub fn minus(&self, o: &BirdSet) -> BirdSet {
        BirdSet([self.0[0] & !o.0[0], self.0[1] & !o.0[1], self.0[2] & !o.0[2]])
    }
    /// Lowest id first.
    pub fn iter(&self) -> impl Iterator<Item = u8> {
        let s = self.0;
        (0..3).flat_map(move |i| {
            let mut w = s[i];
            std::iter::from_fn(move || {
                if w == 0 {
                    return None;
                }
                let b = w.trailing_zeros() as u8;
                w &= w - 1;
                Some(b + 64 * i as u8)
            })
        })
    }
}

/// `need` of each food and `wild` of any; or, when `any` is not 0, one food out of that mask.
#[derive(Clone, Copy, Debug, Default, PartialEq)]
pub struct Cost {
    pub need: [u8; N_FOODS],
    pub wild: u8,
    pub any: u8,
}

#[derive(Clone, Copy, Debug, PartialEq)]
pub enum Color {
    Brown,
    White,
    Pink,
}

/// What follows a card tucked from the hand. Foods are masks.
#[derive(Clone, Copy, Debug, PartialEq)]
pub enum Then {
    Draw,
    EggHere,
    EggAnywhere,
    Food(u8),
}

/// One variant per effect of the data README, in its order. Foods are masks
/// where a card allows several, else an index.
#[derive(Clone, Copy, Debug, PartialEq)]
pub enum Effect {
    FeederFood { foods: u8, all: bool, may_cache: bool },
    SupplyFood { foods: u8, count: u8, everyone: bool },
    EachGainsDie,
    FewestGain { habitat: u8, die: bool },
    TradeFood,
    CacheSupply { count: u8 },
    RollDice { food: u8 },
    Hunt { below: u16 },
    TuckHand { then: Then },
    PayTuckDeck { food: u8, count: u8 },
    DiscardEgg { others: bool, cards: bool, count: u8 },
    Draw { count: u8, discard: u8 },
    AllDraw { count: u8 },
    Draft { extra: u8 },
    DrawTray,
    DrawBonus { draw: u8, keep: u8 },
    LayEgg { here: bool, count: u8 },
    LayEach { nest: u8, count: u8 },
    AllLay { nest: u8, extra: u8 },
    /// `habitat` 255: the one this bird is in.
    PlayAnother { habitat: u8 },
    Move,
    Repeat { predator: bool },
    PinkPredator { count: u8 },
    PinkLay { nest: u8, count: u8 },
    PinkFood { food: u8, count: u8 },
    /// `foods` 0: tuck a card from the hand instead.
    PinkPlayed { habitat: u8, foods: u8 },
}

/// Effect names in the README's order (`Effect::index`).
pub const EFFECTS: [&str; 26] = [
    "gain_food_from_birdfeeder", "gain_food_from_supply", "each_player_gains_die", "fewest_birds_gain", "trade_food",
    "cache_from_supply", "roll_dice_cache", "hunt_deck", "tuck_from_hand", "discard_food_tuck_from_deck",
    "discard_egg", "draw_cards", "all_players_draw", "draft_cards", "draw_tray", "draw_bonus_cards", "lay_egg",
    "lay_egg_on_each", "all_players_lay_egg", "play_another_bird", "move_if_rightmost", "repeat_power",
    "pink_predator_success", "pink_lay_eggs", "pink_gain_food", "pink_bird_played",
];

impl Effect {
    pub fn index(&self) -> usize {
        use Effect::*;
        match self {
            FeederFood { .. } => 0,
            SupplyFood { .. } => 1,
            EachGainsDie => 2,
            FewestGain { .. } => 3,
            TradeFood => 4,
            CacheSupply { .. } => 5,
            RollDice { .. } => 6,
            Hunt { .. } => 7,
            TuckHand { .. } => 8,
            PayTuckDeck { .. } => 9,
            DiscardEgg { .. } => 10,
            Draw { .. } => 11,
            AllDraw { .. } => 12,
            Draft { .. } => 13,
            DrawTray => 14,
            DrawBonus { .. } => 15,
            LayEgg { .. } => 16,
            LayEach { .. } => 17,
            AllLay { .. } => 18,
            PlayAnother { .. } => 19,
            Move => 20,
            Repeat { .. } => 21,
            PinkPredator { .. } => 22,
            PinkLay { .. } => 23,
            PinkFood { .. } => 24,
            PinkPlayed { .. } => 25,
        }
    }
}

#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Power {
    pub color: Color,
    pub effect: Effect,
}

#[derive(Debug)]
pub struct Bird {
    pub id: String,
    pub name: String,
    /// Bit h set: may be played in habitat h.
    pub habitats: u8,
    pub cost: Cost,
    pub points: u8,
    pub nest: u8,
    pub eggs: u8,
    pub wingspan: u16,
    /// Bit i set: has `TAGS[i]`.
    pub tags: u8,
    pub power: Option<Power>,
}

impl Bird {
    #[inline]
    pub fn nests(&self, nest: u8) -> bool {
        nest == ANY_NEST || self.nest == nest || self.nest == STAR
    }
}

#[derive(Clone, Copy, Debug)]
pub enum Condition {
    /// Birds on the mat in this set, worked out from the printed facts.
    Birds(BirdSet),
    EggsAtLeast(u8),
    FewestBirdsHabitat,
    CardsInHand,
}

#[derive(Clone, Copy, Debug)]
pub enum Scoring {
    PerBird(u8),
    /// (at least, points), rising; the highest reached counts.
    Tiers([(u8, u8); 2]),
}

#[derive(Debug)]
pub struct Bonus {
    pub id: String,
    pub name: String,
    pub condition: Condition,
    pub scoring: Scoring,
}

#[derive(Clone, Copy, Debug, PartialEq)]
pub enum Count {
    Birds { habitat: Option<u8> },
    EggsIn(u8),
    EggsOn(u8),
    BirdsWithEggs(u8),
    EggSets,
}

#[derive(Debug)]
pub struct Goal {
    pub id: String,
    pub count: Count,
    /// The goal on the other side of the tile.
    pub back: u8,
}

#[derive(Clone, Copy, Debug, Default)]
pub struct GoalPoints {
    pub first: u8,
    pub second: u8,
    pub tied: u8,
}

#[derive(Debug)]
pub struct Data {
    pub birds: Vec<Bird>,
    pub bonus: Vec<Bonus>,
    pub goals: Vec<Goal>,
    pub goal_points: [GoalPoints; 4],
    pub bird_by_id: HashMap<String, u8>,
    pub bonus_by_id: HashMap<String, u8>,
    pub goal_by_id: HashMap<String, u8>,
}

static DATA: OnceLock<Data> = OnceLock::new();

pub fn data() -> &'static Data {
    DATA.get_or_init(|| load(BIRDS_JSON, BONUS_JSON, GOALS_JSON).expect("wingspan card data"))
}

#[inline]
pub fn bird(b: u8) -> &'static Bird {
    &data().birds[b as usize]
}

type Res<T> = Result<T, String>;

/// A JSON object whose fields must all be read.
struct Obj<'a> {
    map: &'a Map<String, Value>,
    read: Vec<&'static str>,
    what: String,
}

impl<'a> Obj<'a> {
    fn new(v: &'a Value, what: impl Into<String>) -> Res<Self> {
        let what = what.into();
        let map = v.as_object().ok_or_else(|| format!("{what}: not an object"))?;
        Ok(Obj { map, read: Vec::new(), what })
    }
    fn opt(&mut self, k: &'static str) -> Option<&'a Value> {
        self.read.push(k);
        self.map.get(k)
    }
    fn get(&mut self, k: &'static str) -> Res<&'a Value> {
        self.opt(k).ok_or_else(|| format!("{}: no {k:?}", self.what))
    }
    fn str(&mut self, k: &'static str) -> Res<&'a str> {
        self.get(k)?.as_str().ok_or_else(|| format!("{}: {k:?} is not a string", self.what))
    }
    fn int(&mut self, k: &'static str) -> Res<u8> {
        let v = self.get(k)?.as_u64().and_then(|x| u8::try_from(x).ok());
        v.ok_or_else(|| format!("{}: {k:?} is not a small number", self.what))
    }
    fn flag(&mut self, k: &'static str) -> Res<bool> {
        self.get(k)?.as_bool().ok_or_else(|| format!("{}: {k:?} is not true or false", self.what))
    }
    fn one_of(&mut self, k: &'static str, names: &[&str]) -> Res<u8> {
        let s = self.str(k)?;
        index(names, s).map_err(|e| format!("{}: {k}: {e}", self.what))
    }
    /// A list of names as a bit mask.
    fn mask(&mut self, k: &'static str, names: &[&str]) -> Res<u8> {
        let v = self.get(k)?;
        mask(v, names).map_err(|e| format!("{}: {k}: {e}", self.what))
    }
    fn end(self) -> Res<()> {
        match self.map.keys().find(|k| !self.read.contains(&k.as_str())) {
            Some(k) => Err(format!("{}: unknown field {k:?}", self.what)),
            None => Ok(()),
        }
    }
}

fn index(names: &[&str], s: &str) -> Res<u8> {
    names.iter().position(|x| *x == s).map(|i| i as u8).ok_or_else(|| format!("unknown name {s:?}"))
}

fn mask(v: &Value, names: &[&str]) -> Res<u8> {
    let mut m = 0;
    for x in v.as_array().ok_or("not a list")? {
        m |= 1 << index(names, x.as_str().ok_or("not a string")?)?;
    }
    Ok(m)
}

fn parse_cost(v: &Value, what: &str) -> Res<Cost> {
    let mut o = Obj::new(v, format!("{what} food"))?;
    let mut c = Cost::default();
    match (o.opt("all"), o.opt("any")) {
        (Some(all), None) => {
            for (k, n) in all.as_object().ok_or("food: not an object")? {
                let n = n.as_u64().filter(|n| *n <= 9).ok_or("food: not a small number")? as u8;
                if k == "wild" {
                    c.wild = n;
                } else {
                    c.need[index(&FOODS, k)? as usize] = n;
                }
            }
        }
        (None, Some(any)) => {
            c.any = mask(any, &FOODS)?;
            if c.any == 0 {
                return Err(format!("{what}: an empty choice of food"));
            }
        }
        _ => return Err(format!("{what}: food needs \"all\" or \"any\"")),
    }
    o.end()?;
    Ok(c)
}

fn parse_power(v: &Value, what: &str) -> Res<Option<Power>> {
    if v.is_null() {
        return Ok(None);
    }
    const PLAYERS: [&str; 2] = ["you", "all"];
    let nests = &NESTS[..4];
    let mut o = Obj::new(v, format!("{what} power"))?;
    let color = [Color::Brown, Color::White, Color::Pink][o.one_of("color", &["brown", "white", "pink"])? as usize];
    let name = o.str("effect")?;
    let effect = match name {
        "gain_food_from_birdfeeder" => {
            let n = o.get("count")?;
            if n != "all" && n != 1 {
                return Err(format!("{what}: count {n} from the birdfeeder"));
            }
            Effect::FeederFood { foods: o.mask("food", &FOODS)?, all: n == "all", may_cache: o.flag("may_cache")? }
        }
        "gain_food_from_supply" => Effect::SupplyFood {
            foods: o.mask("food", &FOODS)?,
            count: o.int("count")?,
            everyone: o.one_of("who", &PLAYERS)? == 1,
        },
        "each_player_gains_die" => Effect::EachGainsDie,
        "fewest_birds_gain" => Effect::FewestGain {
            habitat: o.one_of("habitat", &HABITATS)?,
            die: o.one_of("gain", &["die", "card"])? == 0,
        },
        "trade_food" => match o.int("count")? {
            1 => Effect::TradeFood,
            n => return Err(format!("{what}: trades {n} food, only 1 is known")),
        },
        "cache_from_supply" => {
            o.one_of("food", &FOODS)?;
            Effect::CacheSupply { count: o.int("count")? }
        }
        "roll_dice_cache" => Effect::RollDice { food: o.one_of("food", &FOODS)? },
        "hunt_deck" => Effect::Hunt { below: o.int("wingspan_below")? as u16 },
        "tuck_from_hand" => Effect::TuckHand {
            then: match o.str("then")? {
                "draw_card" => Then::Draw,
                "lay_egg_on_this" => Then::EggHere,
                "lay_egg_on_any" => Then::EggAnywhere,
                "gain_food" => Then::Food(o.mask("food", &FOODS)?),
                x => return Err(format!("{what}: unknown follow-up {x:?}")),
            },
        },
        "discard_food_tuck_from_deck" => {
            Effect::PayTuckDeck { food: o.one_of("food", &FOODS)?, count: o.int("count")? }
        }
        "discard_egg" => Effect::DiscardEgg {
            others: o.one_of("source", &["any_bird", "other_birds"])? == 1,
            cards: o.one_of("gain", &["food", "cards"])? == 1,
            count: o.int("count")?,
        },
        "draw_cards" => Effect::Draw { count: o.int("count")?, discard: o.int("discard_at_end_of_turn")? },
        "all_players_draw" => Effect::AllDraw { count: o.int("count")? },
        "draft_cards" => Effect::Draft { extra: o.int("extra")? },
        "draw_tray" => Effect::DrawTray,
        "draw_bonus_cards" => Effect::DrawBonus { draw: o.int("draw")?, keep: o.int("keep")? },
        "lay_egg" => Effect::LayEgg { here: o.one_of("on", &["any", "this"])? == 1, count: o.int("count")? },
        "lay_egg_on_each" => Effect::LayEach { nest: o.one_of("nest", nests)?, count: o.int("count")? },
        "all_players_lay_egg" => Effect::AllLay { nest: o.one_of("nest", nests)?, extra: o.int("extra_for_you")? },
        "play_another_bird" => Effect::PlayAnother {
            habitat: match o.str("habitat")? {
                "same" => 255,
                h => index(&HABITATS, h)?,
            },
        },
        "move_if_rightmost" => Effect::Move,
        "repeat_power" => Effect::Repeat { predator: o.one_of("kind", &["brown", "predator"])? == 1 },
        "pink_predator_success" => {
            o.one_of("gain", &["die"])?;
            Effect::PinkPredator { count: o.int("count")? }
        }
        "pink_lay_eggs" => Effect::PinkLay { nest: o.one_of("nest", nests)?, count: o.int("count")? },
        "pink_gain_food" => Effect::PinkFood { food: o.one_of("food", &FOODS)?, count: o.int("count")? },
        "pink_bird_played" => Effect::PinkPlayed {
            habitat: o.one_of("habitat", &HABITATS)?,
            foods: match o.str("then")? {
                "gain_food" => o.mask("food", &FOODS)?,
                "tuck_from_hand" => 0,
                x => return Err(format!("{what}: unknown follow-up {x:?}")),
            },
        },
        x => return Err(format!("{what}: unknown effect {x:?}")),
    };
    o.end()?;
    // The engine runs brown powers with a row, white ones on play, pink ones on a trigger.
    if (color == Color::Pink) != (effect.index() >= 22) {
        return Err(format!("{what}: {name} can't be {color:?}"));
    }
    Ok(Some(Power { color, effect }))
}

fn parse_bird(v: &Value) -> Res<Bird> {
    let mut o = Obj::new(v, "bird")?;
    let id = o.str("id")?.to_string();
    o.what = id.clone();
    let b = Bird {
        name: o.str("name")?.to_string(),
        habitats: o.mask("habitats", &HABITATS)?,
        cost: parse_cost(o.get("food")?, &id)?,
        points: o.int("points")?,
        nest: o.one_of("nest", &NESTS)?,
        eggs: o.int("eggs")?,
        // `null` (a flightless bird) has no rule here, so it is an error
        wingspan: o.get("wingspan")?.as_u64().ok_or_else(|| format!("{id}: no wingspan"))? as u16,
        tags: o.mask("tags", &TAGS)?,
        power: parse_power(o.get("power")?, &id)?,
        id,
    };
    o.end()?;
    Ok(b)
}

fn parse_bonus(v: &Value, birds: &[Bird]) -> Res<Bonus> {
    let mut o = Obj::new(v, "bonus card")?;
    let id = o.str("id")?.to_string();
    o.what = id.clone();
    let name = o.str("name")?.to_string();
    let mut c = Obj::new(o.get("condition")?, format!("{id} condition"))?;
    let set = |f: &dyn Fn(&Bird) -> bool| {
        let mut s = BirdSet::default();
        birds.iter().enumerate().filter(|(_, b)| f(b)).for_each(|(i, _)| s.add(i as u8));
        Condition::Birds(s)
    };
    let condition = match c.str("type")? {
        "tag" => {
            let t = c.one_of("tag", &TAGS)?;
            set(&|b| b.tags >> t & 1 == 1)
        }
        "name_contains" => {
            let t = c.str("text")?;
            set(&|b| b.name.contains(t))
        }
        "food_includes" => match c.str("food")? {
            "wild" => set(&|b| b.cost.wild > 0),
            f => {
                let f = index(&FOODS, f)?;
                set(&|b| b.cost.need[f as usize] > 0 || b.cost.any >> f & 1 == 1)
            }
        },
        "food_only" => {
            let f = c.one_of("food", &FOODS)? as usize;
            set(&|b| {
                b.cost.any == 0 && b.cost.wild == 0 && (0..N_FOODS).all(|i| (b.cost.need[i] > 0) == (i == f))
            })
        }
        "habitat_only" => {
            let h = c.one_of("habitat", &HABITATS)?;
            set(&|b| b.habitats == 1 << h)
        }
        "nest" => {
            let n = c.one_of("nest", &NESTS[..4])?;
            set(&|b| b.nests(n))
        }
        "points_below" => {
            let n = c.int("points")?;
            set(&|b| b.points < n)
        }
        "wingspan_above" => {
            let n = c.int("wingspan")? as u16;
            set(&|b| b.wingspan > n)
        }
        "wingspan_at_most" => {
            let n = c.int("wingspan")? as u16;
            set(&|b| b.wingspan <= n)
        }
        "eggs_at_least" => Condition::EggsAtLeast(c.int("eggs")?),
        "fewest_birds_habitat" => Condition::FewestBirdsHabitat,
        "cards_in_hand" => Condition::CardsInHand,
        x => return Err(format!("{id}: unknown condition {x:?}")),
    };
    c.end()?;
    let mut s = Obj::new(o.get("scoring")?, format!("{id} scoring"))?;
    let scoring = match s.str("type")? {
        "per_bird" => Scoring::PerBird(s.int("points")?),
        "tiers" => {
            let mut t = [(0, 0); 2];
            let rows = s.get("tiers")?.as_array().filter(|x| x.len() == 2).ok_or(format!("{id}: not two tiers"))?;
            for (out, row) in t.iter_mut().zip(rows) {
                let mut r = Obj::new(row, format!("{id} tier"))?;
                *out = (r.int("min")?, r.int("points")?);
                r.end()?;
            }
            Scoring::Tiers(t)
        }
        x => return Err(format!("{id}: unknown scoring {x:?}")),
    };
    s.end()?;
    // Checked by the Python data tests; not used in play.
    for k in ["qualifying_birds", "qualifying_birds_original", "printed_percent"] {
        o.get(k)?;
    }
    o.end()?;
    Ok(Bonus { id, name, condition, scoring })
}

fn parse_goals(v: &Value) -> Res<(Vec<Goal>, [GoalPoints; 4])> {
    let mut o = Obj::new(v, "goals")?;
    let rows = o.get("goals")?.as_array().ok_or("goals: not a list")?;
    let ids: Vec<&str> = rows.iter().filter_map(|g| g["id"].as_str()).collect();
    let mut goals = Vec::new();
    for row in rows {
        let mut g = Obj::new(row, "goal")?;
        let id = g.str("id")?.to_string();
        g.what = id.clone();
        let mut c = Obj::new(g.get("count")?, format!("{id} count"))?;
        let habitat = c.map.contains_key("habitat");
        let count = match c.str("type")? {
            "birds" => Count::Birds { habitat: if habitat { Some(c.one_of("habitat", &HABITATS)?) } else { None } },
            "eggs" if habitat => Count::EggsIn(c.one_of("habitat", &HABITATS)?),
            "eggs" => Count::EggsOn(c.one_of("nest", &NESTS[..4])?),
            "birds_with_eggs" => Count::BirdsWithEggs(c.one_of("nest", &NESTS[..4])?),
            "egg_sets" => Count::EggSets,
            x => return Err(format!("{id}: unknown count {x:?}")),
        };
        c.end()?;
        let back = g.one_of("tile_with", &ids)?;
        g.end()?;
        goals.push(Goal { id, count, back });
    }
    let mut points = [GoalPoints::default(); 4];
    let rows = o.get("two_player_scores")?.as_array().filter(|x| x.len() == 4).ok_or("not four rounds of goal points")?;
    for (i, row) in rows.iter().enumerate() {
        let mut r = Obj::new(row, "goal points")?;
        if r.int("round")? as usize != i + 1 {
            return Err("goal points: rounds out of order".into());
        }
        points[i] = GoalPoints { first: r.int("first")?, second: r.int("second")?, tied: r.int("tied_first")? };
        r.end()?;
    }
    o.end()?;
    Ok((goals, points))
}

fn by_id<'a>(ids: impl Iterator<Item = &'a String>, n: usize, what: &str) -> Res<HashMap<String, u8>> {
    let m: HashMap<String, u8> = ids.enumerate().map(|(i, s)| (s.clone(), i as u8)).collect();
    if m.len() == n { Ok(m) } else { Err(format!("{} {what} instead of {n}", m.len())) }
}

pub fn load(birds: &str, bonus: &str, goals: &str) -> Res<Data> {
    let parse = |s: &str| serde_json::from_str::<Value>(s).map_err(|e| e.to_string());
    let list = |v: &Value| v.as_array().cloned().ok_or_else(|| "not a list".to_string());
    let birds = list(&parse(birds)?)?.iter().map(parse_bird).collect::<Res<Vec<_>>>()?;
    let bird_by_id = by_id(birds.iter().map(|b| &b.id), N_BIRDS, "birds")?;
    let bonus = list(&parse(bonus)?)?.iter().map(|v| parse_bonus(v, &birds)).collect::<Res<Vec<_>>>()?;
    let bonus_by_id = by_id(bonus.iter().map(|b| &b.id), N_BONUS, "bonus cards")?;
    let (goals, goal_points) = parse_goals(&parse(goals)?)?;
    let goal_by_id = by_id(goals.iter().map(|g| &g.id), N_GOALS, "goals")?;
    Ok(Data { birds, bonus, goals, goal_points, bird_by_id, bonus_by_id, goal_by_id })
}

#[cfg(test)]
mod tests {
    use super::*;

    fn birds_with(from: &str, to: &str) -> String {
        assert!(BIRDS_JSON.contains(from));
        load(&BIRDS_JSON.replacen(from, to, 1), BONUS_JSON, GOALS_JSON).unwrap_err()
    }

    #[test]
    fn unknown_effects_and_fields_are_errors() {
        assert!(birds_with("\"effect\": \"move_if_rightmost\"", "\"effect\": \"fly_away\"").contains("unknown effect"));
        assert!(birds_with("\"effect\": \"draw_tray\"", "\"effect\": \"draw_tray\", \"count\": 2").contains("unknown field"));
        assert!(birds_with("\"effect\": \"trade_food\", \"count\": 1", "\"effect\": \"trade_food\"").contains("no \"count\""));
        assert!(birds_with("\"then\": \"draw_card\"", "\"then\": \"sing\"").contains("unknown follow-up"));
        assert!(birds_with("\"points\": 5", "\"points\": 5, \"weight\": 3").contains("unknown field"));
        assert!(birds_with("\"nest\": \"cavity\"", "\"nest\": \"cave\"").contains("unknown name"));
        assert!(birds_with("\"color\": \"white\"", "\"color\": \"pink\"").contains("can't be"));
        let b = BONUS_JSON.replacen("\"type\": \"cards_in_hand\"", "\"type\": \"luck\"", 1);
        assert!(load(BIRDS_JSON, &b, GOALS_JSON).unwrap_err().contains("unknown condition"));
        let g = GOALS_JSON.replacen("\"type\": \"egg_sets\"", "\"type\": \"egg_sets\", \"nest\": \"bowl\"", 1);
        assert!(load(BIRDS_JSON, BONUS_JSON, &g).unwrap_err().contains("unknown field"));
    }

    #[test]
    fn every_effect_is_on_some_card() {
        let mut seen = [false; 26];
        data().birds.iter().filter_map(|b| b.power).for_each(|p| seen[p.effect.index()] = true);
        assert_eq!(seen, [true; 26]);
    }

    /// The conditions agree with the counts in the data (checked by the Python tests).
    #[test]
    fn bonus_cards_match_their_qualifying_birds() {
        let rows: Value = serde_json::from_str(BONUS_JSON).unwrap();
        for (b, row) in data().bonus.iter().zip(rows.as_array().unwrap()) {
            if let Condition::Birds(s) = b.condition {
                assert_eq!(s.len() as u64, row["qualifying_birds"].as_u64().unwrap(), "{}", b.id);
            }
        }
    }

    #[test]
    fn bird_sets() {
        let mut s = BirdSet::default();
        for b in [179, 0, 64, 63, 128] {
            s.add(b);
        }
        s.del(64);
        assert_eq!(s.iter().collect::<Vec<_>>(), [0, 63, 128, 179]);
        assert!(s.has(63) && !s.has(64) && s.len() == 4);
    }
}
