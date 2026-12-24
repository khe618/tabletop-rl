//! The cards and nobles, compiled in from the Python engine's `data/cards.json`.

use std::sync::LazyLock;

use serde_json::Value;

pub const NC: usize = 5;
pub const GOLD: usize = NC;
pub const N_CARDS: usize = 90;
pub const N_NOBLES: usize = 10;

pub struct Card {
    pub level: usize,
    pub color: usize,
    pub points: u8,
    pub cost: [u8; NC],
}

pub struct Data {
    pub cards: [Card; N_CARDS],
    pub nobles: [[u8; NC]; N_NOBLES],
}

static DATA: LazyLock<Data> = LazyLock::new(|| {
    let v: Value = serde_json::from_str(include_str!("../../../tabletop_rl/games/splendor/data/cards.json")).unwrap();
    let int = |x: &Value| x.as_u64().unwrap() as u8;
    let five = |x: &Value| std::array::from_fn(|c| int(&x[c]));
    let colors = v["colors"].as_array().unwrap();
    assert_eq!((v["cards"].as_array().unwrap().len(), v["nobles"].as_array().unwrap().len()), (N_CARDS, N_NOBLES));
    Data {
        cards: std::array::from_fn(|i| {
            let c = &v["cards"][i];
            Card {
                level: int(&c["level"]) as usize - 1,
                color: colors.iter().position(|x| *x == c["color"]).unwrap(),
                points: int(&c["points"]),
                cost: five(&c["cost"]),
            }
        }),
        nobles: std::array::from_fn(|i| five(&v["nobles"][i]["cards"])),
    }
});

pub fn card(i: u8) -> &'static Card {
    &DATA.cards[i as usize]
}

pub fn noble(i: u8) -> &'static [u8; NC] {
    &DATA.nobles[i as usize]
}
