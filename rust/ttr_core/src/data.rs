//! The board, compiled in from the Python engine's `data/map.json`, and the actions.

use std::sync::LazyLock;

use serde_json::Value;

pub const N_COLORS: usize = 8;
pub const LOCO: usize = N_COLORS;
pub const N_CARDS: usize = N_COLORS + 1;
/// The color of a route that takes any: the same number as the locomotive's.
pub const GREY: usize = N_COLORS;
pub const N_CITIES: usize = 36;
pub const N_ROUTES: usize = 100;
pub const N_TICKETS: usize = 30;
const COLORS: [&str; N_COLORS] = ["red", "orange", "yellow", "green", "blue", "pink", "white", "black"];

// ---- actions: the same numbers as in Python
pub const DRAW_DECK: usize = 0;
pub const DRAW_OPEN: usize = 1;
pub const DRAW_TICKETS: usize = DRAW_OPEN + N_CARDS;
pub const PASS: usize = DRAW_TICKETS + 1;
pub const KEEP: usize = PASS + 1;
pub const BUILD: usize = KEEP + 7;

pub struct Route {
    pub a: usize,
    pub b: usize,
    pub len: u8,
    pub color: usize,
    /// The other track of a double route.
    pub twin: Option<usize>,
}

pub struct Ticket {
    pub a: usize,
    pub b: usize,
    pub points: u8,
}

/// A way to pay for a route: all locomotives if `color` is `LOCO`.
pub struct Build {
    pub route: usize,
    pub color: usize,
    pub locos: u8,
    pub real: u8,
}

pub struct Map {
    pub routes: Vec<Route>,
    pub tickets: Vec<Ticket>,
    pub builds: Vec<Build>,
}

impl Map {
    pub fn n_actions(&self) -> usize {
        BUILD + self.builds.len()
    }
}

static MAP: LazyLock<Map> = LazyLock::new(|| {
    let v: Value = serde_json::from_str(include_str!("../../../tabletop_rl/games/ticket_to_ride/data/map.json")).unwrap();
    let list = |k: &str| v[k].as_array().unwrap();
    let int = |x: &Value| x.as_u64().unwrap() as u8;
    let city = |x: &Value| list("cities").iter().position(|c| c["name"] == *x).unwrap();
    assert_eq!((list("cities").len(), list("routes").len(), list("tickets").len()), (N_CITIES, N_ROUTES, N_TICKETS));
    let mut routes: Vec<Route> = list("routes").iter().map(|r| Route {
        a: city(&r["a"]),
        b: city(&r["b"]),
        len: int(&r["length"]),
        color: r["color"].as_str().map_or(GREY, |c| COLORS.iter().position(|x| *x == c).unwrap()),
        twin: None,
    }).collect();
    for i in 0..N_ROUTES {
        let ends = |r: &Route| (r.a.min(r.b), r.a.max(r.b));
        routes[i].twin = (0..N_ROUTES).find(|&j| j != i && ends(&routes[j]) == ends(&routes[i]));
    }
    let tickets = list("tickets").iter().map(|t| Ticket { a: city(&t["a"]), b: city(&t["b"]), points: int(&t["points"]) });
    let mut builds = Vec::new();
    for (route, r) in routes.iter().enumerate() {
        let colors = if r.color == GREY { 0..N_COLORS } else { r.color..r.color + 1 };
        for color in colors {
            builds.extend((0..r.len).map(|locos| Build { route, color, locos, real: r.len - locos }));
        }
        builds.push(Build { route, color: LOCO, locos: r.len, real: 0 });
    }
    Map { tickets: tickets.collect(), routes, builds }
});

pub fn map() -> &'static Map {
    &MAP
}
