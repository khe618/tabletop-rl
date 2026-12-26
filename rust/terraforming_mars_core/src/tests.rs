use crate::bots;
use crate::cards::*;
use crate::map::{map, near, CELLS, NOCTIS};
use crate::obs::{observe, OBS_DIM};
use crate::rng::Rng;
use crate::state::*;

fn card(name: &str) -> usize {
    CARDS.iter().position(|c| c.name == name).unwrap()
}
fn go(s: &mut State, acts: &[usize]) {
    acts.iter().for_each(|&a| s.step(a).unwrap_or_else(|e| panic!("{e}")));
}

/// The first generation's actions of two players (or more) with a corporation that does nothing,
/// 100 M€, no production, and these cards in the first player's hand.
fn tables(n: usize, hand: &[&str]) -> State {
    let mut s = State::deal(5, n);
    s.place = std::array::from_fn(|k| if k < PROJECTS { Place::Deck } else { Place::Out });
    hand.iter().for_each(|x| s.place[card(x)] = Place::Hand(0));
    for q in &mut s.seats[..n] {
        q.goods = [100, 0, 0, 0, 0, 0];
    }
    s.phase = Phase::Work;
    s
}
fn table(hand: &[&str]) -> State {
    tables(2, hand)
}
/// Play a card, with the payment that is proposed.
fn play(s: &mut State, name: &str) {
    s.place[card(name)] = Place::Hand(0);
    turn(s);
    go(s, &[PLAY + card(name)]);
    while let Phase::Pay(_) = s.phase {
        go(s, &[DONE]);
    }
}
fn turn(s: &mut State) {
    (s.turn, s.acted) = (0, 0);
}
fn first(s: &mut State) {
    let a = s.legal()[0];
    go(s, &[a]);
}
/// The first seat takes this corporation, and nobody buys a card.
fn with(corporation: &str) -> State {
    let mut s = State::deal(5, 2);
    s.place[PROJECTS..].fill(Place::Out);
    let mut rest = (PROJECTS..KINDS).filter(|&k| k != card(corporation) && CARDS[k].first.is_none());
    for (k, p) in [(card(corporation), 0), (rest.next().unwrap(), 0), (rest.next().unwrap(), 1), (rest.next().unwrap(), 1)] {
        s.place[k] = Place::Look(p);
    }
    go(&mut s, &[TAKE + card(corporation), DONE]);
    let other = s.legal()[0];
    go(&mut s, &[other, DONE]);
    s
}

#[test]
fn the_deal() {
    let mut s = State::deal(1, 2);
    assert_eq!((s.count(Place::Look(0)), s.count(Place::Look(1)), s.phase), (12, 12, Phase::Corporation));
    let a = s.legal();
    assert!(a.len() == 2 && a.iter().all(|&a| a >= TAKE + PROJECTS));
    go(&mut s, &a[..1]);
    assert_eq!(s.count(Place::Built(0)), 1);
    let money = s.seats[0].goods[MC];
    let a = s.legal();
    assert_eq!(a.len(), 11);
    go(&mut s, &[a[0], a[1], DONE]);
    assert_eq!((money - s.seats[0].goods[MC], s.count(Place::Look(0)), s.turn, s.phase), (6, 0, 1, Phase::Corporation));
}

#[test]
fn turns_and_generations() {
    let mut s = table(&[]);
    s.seats[0].goods[ENERGY] = 3;
    s.seats[0].production = [2, 1, 0, 0, 1, 0];
    go(&mut s, &[ORDER, ORDER, ORDER, DONE]); // two actions, then one
    assert_eq!((s.turn, s.seats[0].goods[MC], s.seats[0].production[ENERGY]), (0, 78, 3));
    go(&mut s, &[DONE, ORDER, ORDER, ORDER]); // the other goes on alone
    assert_eq!(s.turn, 1);
    go(&mut s, &[DONE, DONE]);
    assert_eq!((s.generation, s.first, s.turn, s.phase), (2, 1, 1, Phase::Research));
    assert_eq!(s.seats[0].goods, [78 + 22, 1, 0, 0, 3, 3]);
    assert_eq!((s.count(Place::Look(0)), s.count(Place::Look(1))), (4, 4));
    go(&mut s, &[DONE, DONE]);
    assert_eq!((s.turn, s.phase, s.count(Place::Deck)), (1, Phase::Work, PROJECTS - 8));
}

#[test]
fn paying() {
    let mut s = table(&["Space Elevator", "Development Center", "Lichen"]); // 27, Space and Building; 11, Building; 7
    let (lift, lab) = (card("Space Elevator"), card("Development Center"));
    assert_eq!(s.payment(0, lab), Some((11, 0, 0, 0)));
    s.seats[0].goods = [1, 9, 9, 0, 0, 0];
    assert_eq!((s.payment(0, lab), s.payment(0, lift)), (Some((1, 5, 0, 0)), Some((0, 0, 9, 0))));
    s.seats[0].goods = [0, 9, 0, 0, 0, 0]; // more than it costs, rather than nothing
    assert_eq!((s.payment(0, lab), s.payment(0, lift)), (Some((0, 6, 0, 0)), None));
    s.seats[0].goods = [50, 0, 0, 0, 0, 0];
    assert!(!s.can_play(0, card("Lichen"))); // too cold
    s.temperature = 3;
    assert!(s.can_play(0, card("Lichen")));
    play(&mut s, "Space Station");
    assert_eq!((s.seats[0].goods[MC], s.cost(0, lift)), (40, 25));
}

#[test]
fn choosing_how_to_pay() {
    let mut s = table(&["Space Elevator", "Development Center"]);
    let (lift, lab) = (card("Space Elevator"), card("Development Center"));
    s.seats[0].goods = [40, 9, 8, 0, 0, 0];
    let mut t = s.clone();
    go(&mut t, &[PLAY + lift]);
    assert_eq!(t.legal(), [DONE, LESS]);
    go(&mut t, &[LESS, DONE]); // 7 titanium; 6 left: 3 steel, or fewer
    assert_eq!(t.legal(), [DONE, LESS]);
    go(&mut t, &[LESS, DONE]);
    assert_eq!((t.seats[0].goods, t.place[lift], t.acted), ([38, 7, 1, 0, 0, 0], Place::Built(0), 1));
    let mut t = s.clone();
    go(&mut t, &[PLAY + lab, MORE]); // 6 steel, worth 12: nothing left to choose
    assert_eq!((t.seats[0].goods, t.place[lab]), ([40, 3, 8, 0, 0, 0], Place::Built(0)));
    go(&mut s, &[PLAY + lab, LESS, LESS, LESS, LESS, LESS]); // no steel at all
    assert_eq!((s.seats[0].goods[..2].to_vec(), s.place[lab]), (vec![29, 9], Place::Built(0)));
    // an action that titanium can pay for
    let mut s = table(&[]);
    play(&mut s, "Water Import from Europa");
    s.seats[0].goods = [1, 5, 4, 0, 0, 0];
    turn(&mut s);
    go(&mut s, &[USES + card("Water Import from Europa")]);
    assert_eq!((s.seats[0].goods[TITANIUM], s.phase), (0, Phase::Tile(Tile::Ocean, Spot::Free)));
}

#[test]
fn the_map() {
    let m = map();
    assert_eq!((m.reserved.iter().filter(|&&x| x).count(), m.volcano.iter().filter(|&&x| x).count()), (12, 4));
    let n: Vec<usize> = (0..CELLS).map(|c| near(c).count()).collect();
    assert_eq!((n.iter().sum::<usize>(), n[0], n[30]), (312, 3, 6));
    assert!((0..CELLS).all(|c| near(c).all(|b| near(b).any(|x| x == c))));
}

#[test]
fn tiles() {
    let s_free = |b: usize| !map().reserved[b] && b != NOCTIS;
    let mut s = table(&[]);
    let reserved = (0..CELLS).find(|&c| map().reserved[c] && near(c).any(|b| s_free(b))).unwrap();
    let a = near(reserved).find(|&b| s_free(b)).unwrap();
    go(&mut s, &[ORDER + 2]);
    assert!(!s.is_legal(PLACE + a) && s.legal().len() == 12);
    go(&mut s, &[PLACE + reserved]);
    assert_eq!((s.oceans, s.seats[0].rating), (1, 21));
    let before = s.seats[0].goods[MC];
    go(&mut s, &[ORDER + 4, PLACE + a]);
    assert_eq!((s.seats[0].goods[MC], s.seats[0].production[MC], s.turn), (before - 25 + 2, 1, 1));
    // no city beside another; a greenery beside one's own, where there is room
    go(&mut s, &[ORDER + 4]);
    assert!(near(a).all(|b| !s.is_legal(PLACE + b)));
    let far = *s.legal().iter().find(|&&c| near(c - PLACE).all(|b| near(a).all(|x| x != b))).unwrap();
    go(&mut s, &[far, DONE, ORDER + 3]);
    assert!(s.legal().iter().all(|&b| near(a).any(|c| c == b - PLACE)));
    let b = s.legal()[0];
    go(&mut s, &[b]);
    assert_eq!((s.oxygen, s.points(0).greeneries, s.points(0).cities, s.points(1).cities), (1, 1, 1, 0));
}

#[test]
fn gauges() {
    let mut s = table(&[]);
    s.seats[0].goods[HEAT] = 24;
    s.temperature = 2;
    go(&mut s, &[WARM_UP]);
    assert_eq!((s.temperature, s.seats[0].production[HEAT], s.seats[0].rating), (3, 1, 21));
    s.temperature = 14;
    go(&mut s, &[WARM_UP]);
    assert_eq!(s.phase, Phase::Tile(Tile::Ocean, Spot::Free)); // 0 degrees... and the ice gives an ocean
    let a = s.legal()[0];
    go(&mut s, &[a]);
    assert_eq!((s.oceans, s.turn, s.seats[0].rating), (1, 1, 23));
    (s.oxygen, s.seats[1].goods[PLANTS]) = (7, 8);
    go(&mut s, &[PLANT_GREENERY]);
    let a = s.legal()[0];
    go(&mut s, &[a]);
    assert_eq!((s.oxygen, s.temperature, s.seats[1].rating), (8, 16, 22));
}

#[test]
fn milestones_and_awards() {
    let mut s = table(&[]);
    assert!(!s.is_legal(MILESTONE));
    s.seats[0].rating = 35;
    s.seats[0].production[MC] = 5;
    go(&mut s, &[MILESTONE, AWARD + 1]);
    assert_eq!((s.seats[0].goods[MC], s.points(0).milestones, s.points(0).awards, s.points(1).awards), (84, 5, 5, 0));
    assert_eq!(s.award_price(), Some(14));
    s.seats[1].production[MC] = 5;
    assert_eq!(s.points(1).awards, 5); // level: both
}

#[test]
fn the_end() {
    let mut s = table(&[]);
    (s.temperature, s.oxygen, s.oceans) = (TEMPERATURE, OXYGEN, OCEANS);
    s.seats[1].goods[PLANTS] = 17;
    s.seats[1].production[PLANTS] = 7;
    go(&mut s, &[DONE, DONE]);
    assert_eq!((s.phase, s.turn, s.generation), (Phase::Last, 0, 1));
    go(&mut s, &[DONE, PLANT_GREENERY]);
    let a = s.legal()[0];
    go(&mut s, &[a, PLANT_GREENERY]);
    let a = s.legal()[0];
    go(&mut s, &[a]);
    assert!(s.is_legal(DONE) && s.seats[1].rating == START);
    if s.is_legal(PLANT_GREENERY) {
        go(&mut s, &[PLANT_GREENERY]);
        let a = s.legal()[0];
        go(&mut s, &[a]);
    }
    go(&mut s, &[DONE]);
    assert!(s.over && s.leader() == 1 && s.legal().is_empty());
    assert_eq!(s.rewards(0.0, 1.0)[..2], [-1.0, 1.0]);
}

#[test]
fn turns_of_three() {
    let mut s = tables(3, &[]);
    assert_eq!((s.turn, s.phase), (0, Phase::Work));
    go(&mut s, &[ORDER, DONE, DONE, ORDER, ORDER]); // the second passes
    assert_eq!(s.turn, 0);
    go(&mut s, &[DONE]);
    assert_eq!(s.turn, 2);
    go(&mut s, &[ORDER, DONE, DONE]);
    assert_eq!((s.generation, s.first, s.turn, s.phase), (2, 1, 1, Phase::Research));
    go(&mut s, &[DONE, DONE, DONE]);
    assert_eq!((s.turn, s.phase), (1, Phase::Work));
}

#[test]
fn second_prizes() {
    let mut s = tables(3, &[]);
    s.awards[1] = Some(0);
    let prizes = |s: &State| [0, 1, 2].map(|p| s.points(p).awards);
    (s.seats[0].production[MC], s.seats[1].production[MC]) = (4, 2);
    assert_eq!(prizes(&s), [5, 2, 0]);
    s.seats[2].production[MC] = 2;
    assert_eq!(prizes(&s), [5, 2, 2]);
    s.seats[2].production[MC] = 4;
    assert_eq!(prizes(&s), [5, 0, 5]);
}

#[test]
fn alone() {
    let mut s = State::deal(3, 1);
    let tiles = |s: &State, t: Tile| s.tiles.iter().filter(|x| **x == Some((t, NOBODY))).count();
    assert_eq!((s.seats[0].rating, tiles(&s, Tile::City), tiles(&s, Tile::Greenery), s.oxygen), (14, 2, 2, 0));
    let a = s.legal()[0];
    go(&mut s, &[a, DONE]);
    if let Phase::Tile(..) = s.phase {
        first(&mut s);
        go(&mut s, &[DONE]);
    }
    s.seats[0].goods = [100; 6];
    s.seats[0].rating = 40;
    assert!(!s.is_legal(MILESTONE) && !s.is_legal(AWARD));
    for generation in 1..=ALONE_GENERATIONS {
        assert_eq!(s.generation, generation);
        go(&mut s, &[DONE]);
        if s.phase == Phase::Research {
            go(&mut s, &[DONE]);
        }
    }
    assert_eq!(s.phase, Phase::Last);
    go(&mut s, &[DONE]);
    assert!(s.over && s.rewards(0.0, 1.0)[0] == -1.0);
}

#[test]
fn others_lose() {
    // plants: anyone's but one's own, or nobody's
    let mut s = tables(3, &["Asteroid"]);
    s.seats[1].goods[PLANTS] = 2;
    s.seats[2].goods[PLANTS] = 5;
    let mut t = s.clone();
    play(&mut t, "Asteroid");
    assert_eq!((t.legal(), t.temperature, t.seats[0].goods[TITANIUM]), (vec![DONE, TARGET + 1, TARGET + 2], 1, 2));
    go(&mut t, &[TARGET + 2]);
    assert_eq!((t.seats[1].goods[PLANTS], t.seats[2].goods[PLANTS], t.acted), (2, 2, 1));
    s.seats[2].built.push(card("Protected Habitats") as u8);
    play(&mut s, "Asteroid");
    assert_eq!(s.legal(), [DONE, TARGET + 1]);
    // production: somebody's, even one's own
    let mut s = tables(3, &["Fish"]);
    s.temperature = 16;
    assert!(!s.can_play(0, card("Fish")));
    s.seats[0].production[PLANTS] = 1;
    s.seats[2].production[PLANTS] = 1;
    play(&mut s, "Fish");
    assert_eq!(s.legal(), [TARGET, TARGET + 2]);
    go(&mut s, &[TARGET + 2]);
    assert_eq!((s.seats[2].production[PLANTS], s.acted), (0, 1));
    turn(&mut s);
    go(&mut s, &[USES + card("Fish")]);
    assert_eq!((s.markers[card("Fish")], s.card_points(0, card("Fish"))), (1, 1));
    // one of three goods, taken or only lost
    let mut s = table(&[]);
    s.seats[1].goods = [5, 1, 0, 0, 0, 0];
    let mut t = s.clone();
    play(&mut t, "Sabotage");
    assert_eq!(t.legal(), [DONE, OPTION + 1, OPTION + 2]);
    go(&mut t, &[OPTION + 2]);
    assert_eq!((t.seats[1].goods[MC], t.seats[0].goods[MC], t.acted), (0, 99, 1));
    play(&mut s, "Hired Raiders");
    go(&mut s, &[OPTION + 1]);
    assert_eq!((s.seats[1].goods[MC], s.seats[0].goods[MC]), (2, 102));
}

#[test]
fn animals_and_microbes() {
    let mut s = table(&[]);
    (s.oxygen, s.temperature) = (11, 12);
    for (p, k, n) in [(0, "Tardigrades", 3), (0, "Pets", 1), (1, "Herbivores", 2), (1, "Decomposers", 1)] {
        s.place[card(k)] = Place::Built(p);
        s.seats[p as usize].built.push(card(k) as u8);
        s.markers[card(k)] = n;
    }
    play(&mut s, "Predators");
    turn(&mut s);
    go(&mut s, &[USES + card("Predators")]); // the pets are safe, so only one animal can be taken
    assert_eq!((s.markers[card("Herbivores")], s.markers[card("Predators")]), (1, 1));
    play(&mut s, "Ants");
    turn(&mut s);
    go(&mut s, &[USES + card("Ants")]);
    assert_eq!(s.legal(), { let mut x = [TAKE + card("Tardigrades"), TAKE + card("Decomposers")]; x.sort(); x });
    go(&mut s, &[TAKE + card("Decomposers")]);
    play(&mut s, "Imported Hydrogen"); // plants, microbes or animals, then an ocean
    assert_eq!(s.legal().len(), 5);
    go(&mut s, &[TAKE + card("Pets")]);
    assert_eq!((s.markers[card("Pets")], s.phase), (3, Phase::Tile(Tile::Ocean, Spot::Free)));
    first(&mut s);
    play(&mut s, "Imported Nitrogen"); // both, one after the other
    go(&mut s, &[TAKE + card("Tardigrades"), TAKE + card("Predators")]);
    assert_eq!((s.markers[card("Tardigrades")], s.markers[card("Predators")]), (6, 3));
    play(&mut s, "Virus");
    go(&mut s, &[TAKE + card("Herbivores")]);
    assert_eq!(s.markers[card("Herbivores")], 0);
    play(&mut s, "CEO's Favorite Project");
    go(&mut s, &[TAKE + card("Pets")]);
    play(&mut s, "Symbiotic Fungus");
    turn(&mut s);
    go(&mut s, &[USES + card("Symbiotic Fungus"), TAKE + card("Ants")]);
    assert_eq!((s.markers[card("Pets")], s.markers[card("Ants")]), (4, 2));
    // two abilities: the second as soon as there is enough
    play(&mut s, "Nitrite Reducing Bacteria");
    let (k, rating) = (card("Nitrite Reducing Bacteria"), s.seats[0].rating);
    turn(&mut s);
    go(&mut s, &[USES + k]);
    assert_eq!((s.phase, s.legal()), (Phase::Which, vec![OPTION, OPTION + 1]));
    go(&mut s, &[OPTION + 1]);
    assert_eq!((s.markers[k], s.seats[0].rating, s.usable(0, k)), (0, rating + 1, false));
}

#[test]
fn tags_answer() {
    let mut s = table(&["Trees"]);
    play(&mut s, "Viral Enhancers"); // its own microbe tag brings a plant
    assert_eq!(s.seats[0].goods[PLANTS], 1);
    play(&mut s, "Tardigrades");
    go(&mut s, &[OPTION + 1]);
    assert_eq!(s.markers[card("Tardigrades")], 1);
    play(&mut s, "Olympus Conference");
    assert_eq!(s.markers[card("Olympus Conference")], 1);
    play(&mut s, "Research"); // two Science tags, two answers
    assert_eq!(s.phase, Phase::Confer);
    go(&mut s, &[OPTION + 1]);
    assert_eq!((s.markers[card("Olympus Conference")], s.count(Place::Hand(0)), s.tagged(0, SCIENCE)), (1, 4, 4));
    play(&mut s, "Mars University");
    assert_eq!(s.phase, Phase::Confer);
    go(&mut s, &[OPTION]);
    assert_eq!((s.phase, s.legal().len()), (Phase::Swap, 5));
    go(&mut s, &[SELL + card("Trees")]);
    assert_eq!((s.place[card("Trees")], s.count(Place::Hand(0))), (Place::Discard, 4));
    s.seats[1].built.push(card("Saturn Systems") as u8);
    play(&mut s, "Miranda Resort");
    assert_eq!((s.seats[1].production[MC], s.points(0).cards), (1, 4));
    play(&mut s, "Media Group");
    let money = s.seats[0].goods[MC];
    play(&mut s, "Bribed Committee");
    assert_eq!((s.seats[0].goods[MC], s.seats[0].rating, s.tagged(0, EARTH), s.points(0).cards), (money - 4, 22, 2, 2)); // an event's tag is gone, its points stay
}

#[test]
fn special_tiles() {
    let mut s = table(&["Noctis City", "Capital", "Industrial Center", "Urbanized Area"]);
    assert!(!s.can_play(0, card("Noctis City"))); // no energy production to give up
    (s.seats[0].goods[MC], s.seats[0].production[ENERGY]) = (300, 5);
    assert!(!s.can_play(0, card("Industrial Center"))); // no city yet
    play(&mut s, "Noctis City");
    assert_eq!(s.legal(), [PLACE + NOCTIS]);
    first(&mut s);
    assert!(near(NOCTIS).all(|c| !s.can_place(0, Tile::City, Spot::Free, c)));
    play(&mut s, "Industrial Center");
    let c = near(NOCTIS).find(|&c| s.is_legal(PLACE + c)).unwrap();
    assert_eq!(s.legal().len(), near(NOCTIS).filter(|&c| !map().reserved[c]).count());
    go(&mut s, &[PLACE + c]);
    assert_eq!((s.tiles_of(0, Tile::Special), s.rating_in(0, 0)), (1, 2));
    // mining: production of what the map gives
    play(&mut s, "Mining Rights");
    assert_eq!(s.legal(), [0, 6, 17, 18, 50, 55, 56, 57].map(|c| PLACE + c));
    go(&mut s, &[PLACE + 18]);
    assert_eq!((s.seats[0].goods[TITANIUM], s.seats[0].production[TITANIUM]), (1, 1));
    play(&mut s, "Lava Flows");
    assert!(s.legal().iter().all(|&a| map().volcano[a - PLACE]) && s.legal().len() == 3 && s.temperature == 2);
    first(&mut s);
    play(&mut s, "Artificial Photosynthesis");
    go(&mut s, &[OPTION + 1]);
    assert_eq!(s.seats[0].production[ENERGY], 6);
    // again, what mining brought
    play(&mut s, "Robotic Workforce");
    assert!(s.is_legal(TAKE + card("Mining Rights")) && s.is_legal(TAKE + card("Noctis City")));
    go(&mut s, &[TAKE + card("Mining Rights")]);
    assert_eq!(s.seats[0].production[TITANIUM], 2);
    play(&mut s, "Natural Preserve");
    assert!(s.legal().iter().all(|&a| near(a - PLACE).all(|b| s.tiles[b].is_none())));
    first(&mut s);
    play(&mut s, "Mohole Area");
    assert!(s.legal().len() == 12);
    first(&mut s);
    assert_eq!(s.oceans, 0);
    s.temperature = 12;
    play(&mut s, "Artificial Lake");
    assert!(s.legal().iter().all(|&a| !map().reserved[a - PLACE]));
    first(&mut s);
    assert_eq!(s.oceans, 1);
    play(&mut s, "Phobos Space Haven");
    assert_eq!((s.cities(), s.reached(0, 1), s.off), (2, 2, [Some(0), None]));
    play(&mut s, "Commercial District");
    let by = s.legal().into_iter().find(|&a| near(a - PLACE).any(|b| b == NOCTIS)).unwrap();
    go(&mut s, &[by]);
    assert_eq!(s.card_points(0, card("Commercial District")), 1);
}

#[test]
fn claims_and_floods() {
    let mut s = table(&[]);
    play(&mut s, "Land Claim");
    go(&mut s, &[PLACE + 30 + 5]);
    let c = 35;
    assert!(s.can_place(0, Tile::City, Spot::Free, c) && !s.can_place(1, Tile::City, Spot::Free, c));
    assert!(!s.can_place(1, Tile::Special, Spot::Free, c));
    let sea = (0..CELLS).find(|&c| map().reserved[c] && near(c).any(|b| !map().reserved[b])).unwrap();
    let shore = near(sea).find(|&b| !map().reserved[b]).unwrap();
    s.tiles[shore] = Some((Tile::City, 1));
    play(&mut s, "Flooding");
    go(&mut s, &[PLACE + sea]);
    assert_eq!(s.legal(), [DONE, TARGET + 1]);
    go(&mut s, &[TARGET + 1]);
    assert_eq!((s.seats[1].goods[MC], s.points(0).cards), (96, -1));
}

#[test]
fn looking_at_cards() {
    let mut s = table(&[]);
    play(&mut s, "Business Contacts");
    assert_eq!((s.phase, s.legal().len()), (Phase::Pick(2), 4));
    first(&mut s);
    first(&mut s);
    assert_eq!((s.count(Place::Hand(0)), s.count(Place::Look(0)), s.count(Place::Discard), s.acted), (2, 0, 2, 1));
    play(&mut s, "Inventors' Guild");
    let money = s.seats[0].goods[MC];
    turn(&mut s);
    go(&mut s, &[USES + card("Inventors' Guild")]);
    assert_eq!((s.phase, s.legal().len()), (Phase::Inspect, 2));
    let mut t = s.clone();
    go(&mut t, &[DONE]);
    assert_eq!((t.count(Place::Hand(0)), t.seats[0].goods[MC], t.count(Place::Look(0)), t.acted), (2, money, 0, 1));
    first(&mut s);
    assert_eq!((s.count(Place::Hand(0)), s.seats[0].goods[MC], s.count(Place::Look(0)), s.acted), (3, money - 3, 0, 1));
    play(&mut s, "Search for Life");
    for k in 0..PROJECTS {
        if s.place[k] == Place::Deck && !CARDS[k].has(MICROBE) {
            s.place[k] = Place::Out;
        }
    }
    turn(&mut s);
    go(&mut s, &[USES + card("Search for Life")]);
    assert_eq!(s.card_points(0, card("Search for Life")), 3);
}

#[test]
fn amounts() {
    let mut s = table(&[]);
    s.seats[0].production[HEAT] = 4;
    play(&mut s, "Insulation");
    go(&mut s, &[MORE, MORE, DONE]);
    assert_eq!((s.seats[0].production, s.acted), ([2, 0, 0, 0, 0, 2], 1));
    play(&mut s, "Power Infrastructure");
    (s.seats[0].goods[MC], s.seats[0].goods[ENERGY]) = (0, 5);
    turn(&mut s);
    let mut t = s.clone();
    go(&mut t, &[USES + card("Power Infrastructure"), ALL]);
    assert_eq!((t.seats[0].goods[..5].to_vec(), t.acted), (vec![5, 0, 0, 0, 0], 1));
    go(&mut s, &[USES + card("Power Infrastructure"), MORE, DONE]);
    assert_eq!(s.seats[0].goods[..5], [2, 0, 0, 0, 3]);
}

#[test]
fn corporations() {
    let mut s = with("CrediCor");
    s.seats[0].goods[MC] = 60;
    go(&mut s, &[ORDER + 4, PLACE + 2]);
    assert_eq!(s.seats[0].goods[MC], 39);
    let mut s = with("EcoLine");
    assert_eq!((s.seats[0].goods, s.seats[0].production[PLANTS]), ([36, 0, 0, 3, 0, 0], 2));
    s.seats[0].goods[PLANTS] = 7;
    go(&mut s, &[PLANT_GREENERY]);
    assert_eq!(s.seats[0].goods[PLANTS], 0);
    let mut s = with("Helion");
    s.seats[0].goods = [10, 0, 0, 0, 0, 9];
    assert!(s.is_legal(ORDER + 2) && !s.is_legal(ORDER + 3));
    go(&mut s, &[ORDER + 1]); // 14: 4 heat at least
    assert_eq!(s.legal(), [DONE, MORE, ALL]);
    go(&mut s, &[MORE, DONE]);
    assert_eq!((s.seats[0].goods, s.temperature), ([1, 0, 0, 0, 0, 4], 1));
    let mut s = with("Mining Guild");
    assert_eq!((s.seats[0].goods[STEEL], s.seats[0].production[STEEL], s.tagged(0, BUILDING)), (5, 1, 2));
    s.seats[0].goods[MC] = 25;
    go(&mut s, &[ORDER + 4, PLACE]);
    assert_eq!((s.seats[0].goods[STEEL], s.seats[0].production[STEEL]), (7, 2));
    let s = with("Interplanetary Cinematics");
    assert_eq!(s.seats[0].goods, [30, 20, 0, 0, 0, 0]);
    let s = with("Inventrix"); // three cards are the first action
    assert_eq!((s.count(Place::Hand(0)), s.acted, s.flex(0), s.turn), (3, 1, 2, 0));
    let s = with("PhoboLog");
    assert_eq!((s.seats[0].goods, s.worth(0)), ([23, 0, 10, 0, 0, 0], [2, 4]));
    let mut s = with("Tharsis Republic"); // so is a city
    assert_eq!(s.phase, Phase::Tile(Tile::City, Spot::Free));
    go(&mut s, &[PLACE + 2]);
    assert_eq!((s.seats[0].goods[MC], s.seats[0].production[MC], s.acted), (43, 1, 1));
    go(&mut s, &[DONE, ORDER + 4, PLACE + 50]);
    assert_eq!((s.seats[0].goods[MC], s.seats[0].production[MC]), (43, 2));
    let mut s = with("ThorGate");
    assert_eq!((s.order_price(0, 0), s.cost(0, card("Power Grid"))), (8, 15));
    go(&mut s, &[ORDER]);
    assert_eq!((s.seats[0].goods[MC], s.seats[0].production[ENERGY]), (40, 2));
    let mut s = with("United Nations Mars Initiative");
    let k = card("United Nations Mars Initiative");
    assert!(!s.usable(0, k)); // the rating has to go up first
    go(&mut s, &[ORDER + 1, USES + k]);
    assert_eq!((s.seats[0].goods[MC], s.seats[0].rating), (23, 22));
    let s = with("Teractor");
    assert_eq!((s.seats[0].goods[MC], s.cost(0, card("Cartel"))), (60, 5));
    let s = with("Saturn Systems");
    assert_eq!((s.seats[0].goods[MC], s.seats[0].production), (42, [1, 0, 1, 0, 0, 0]));
}

#[test]
fn limits_and_next_cards() {
    let mut s = table(&["Lichen", "Birds", "Dust Seals"]);
    s.temperature = 1;
    assert!(!s.needs_met(0, card("Lichen")));
    play(&mut s, "Special Design");
    assert!(s.needs_met(0, card("Lichen")) && !s.needs_met(0, card("Birds")));
    play(&mut s, "Indentured Workers");
    assert!(!s.needs_met(0, card("Lichen")) && s.cost(0, card("Birds")) == 2);
    play(&mut s, "Adaptation Technology");
    assert!(s.needs_met(0, card("Lichen")) && s.cost(0, card("Birds")) == 10 && s.seats[0].goods[MC] == 92);
    s.oceans = 5;
    assert!(s.needs_met(0, card("Dust Seals")));
}

/// Whole games by every bot and for every number of players: always something to do, always
/// over, and what a seat sees doesn't change when what it can't know is dealt anew.
fn games(n_players: usize) {
    let (mut rng, mut a, mut b) = (Rng(3), vec![7.0; OBS_DIM], vec![8.0; OBS_DIM]);
    for bot in 0..3 {
        for seed in 0..20 {
            let mut s = State::deal(seed, n_players);
            let mut n = 0;
            while !s.over {
                assert!(!s.legal().is_empty(), "{:?}", s.phase);
                if n % 11 == 0 {
                    for p in 0..n_players {
                        let mut t = s.clone();
                        t.redeal(p, Rng(n));
                        observe(&s, p, &mut a);
                        observe(&t, p, &mut b);
                        let i = (0..OBS_DIM).find(|&i| a[i] != b[i] || a[i].abs() >= 40.0);
                        assert!(i.is_none(), "{:?} {i:?} {} {}", s.phase, a[i.unwrap()], b[i.unwrap()]);
                    }
                }
                let x = bots::act(bot, &s, &mut rng);
                go(&mut s, &[x]);
                assert!(s.seats.iter().all(|q| q.goods.iter().all(|&g| g >= 0)), "{:?}", s.events);
                assert!(s.seats.iter().all(|q| q.production[MC] >= -5 && q.production[1..].iter().all(|&g| g >= 0)));
                n += 1;
                assert!(n < 9000);
            }
            assert!(n_players == 1 || s.generation == GENERATIONS || s.full());
            if seed < 2 {
                println!("{n_players} players, bot {bot}: {n} actions, {} generations, full {}, {:?}", s.generation, s.full(), (0..n_players).map(|p| s.score(p)).collect::<Vec<_>>());
            }
        }
    }
}
#[test]
fn games_alone() {
    games(1);
}
#[test]
fn games_of_two() {
    games(2);
}
#[test]
fn games_of_three() {
    games(3);
}
#[test]
fn games_of_four() {
    games(4);
}
#[test]
fn games_of_five() {
    games(5);
}

#[test]
fn texts() {
    for k in 0..KINDS {
        println!("{} [{}] {}: {}", CARDS[k].name, CARDS[k].cost, need_text(k), text(k));
        assert!(!text(k).is_empty());
    }
}

#[test]
fn beginner_corporations() {
    let g = State::deal_beginners(3, 4);
    assert!(g.phase == Phase::Work && g.generation == 1 && g.turn == 0);
    for p in 0..4 {
        assert_eq!((g.seats[p].goods[MC], g.count(Place::Hand(p as u8)), g.count(Place::Look(p as u8))), (42, 10, 0));
        assert!(g.seats[p].built.is_empty());
    }
    assert!(g.place[PROJECTS..].iter().all(|x| *x == Place::Out));
}
