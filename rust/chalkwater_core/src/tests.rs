use crate::bots;
use crate::cards::*;
use crate::map::{map, near, CELLS};
use crate::obs::{observe, OBS_DIM};
use crate::rng::Rng;
use crate::state::*;

fn card(name: &str) -> usize {
    CARDS.iter().position(|c| c.name == name).unwrap()
}
fn go(s: &mut State, acts: &[usize]) {
    acts.iter().for_each(|&a| s.step(a).unwrap_or_else(|e| panic!("{e}")));
}

/// The first year's work, both as benefactors, with nothing bought and these cards in the
/// first player's hand.
fn table(hand: &[&str]) -> State {
    let mut s = State::deal(5, 2);
    for _ in 0..2 {
        let a = s.legal()[0];
        go(&mut s, &[a, DONE]);
    }
    s.place = std::array::from_fn(|k| if k < PROJECTS { Place::Deck } else { Place::Out });
    hand.iter().for_each(|n| s.place[card(n)] = Place::Hand(0));
    for q in &mut s.seats[..2] {
        (q.goods, q.yields, q.standing) = ([100, 0, 0, 0, 0, 0], [0; 6], START);
    }
    s
}
fn play(s: &mut State, name: &str) {
    (s.turn, s.acted) = (0, 0);
    go(s, &[PLAY + card(name)]);
    while let Phase::Pay(_) = s.phase {
        go(s, &[DONE]);
    }
}

#[test]
fn the_deal() {
    let mut s = State::deal(1, 2);
    assert_eq!((s.count(Place::Look(0)), s.count(Place::Look(1)), s.phase), (12, 12, Phase::Founder));
    let a = s.legal();
    assert!(a.len() == 2 && a.iter().all(|&a| a >= TAKE + PROJECTS));
    go(&mut s, &a[..1]);
    assert_eq!(s.count(Place::Built(0)), 1);
    let coins = s.seats[0].goods[COIN];
    let a = s.legal();
    assert_eq!(a.len(), 11);
    go(&mut s, &[a[0], a[1], DONE]);
    assert_eq!((s.seats[0].goods[COIN], s.count(Place::Look(0)), s.turn, s.phase), (coins - 6, 0, 1, Phase::Founder));
    let a = s.legal();
    go(&mut s, &[a[1], DONE]);
    assert_eq!((s.turn, s.phase, s.year), (0, Phase::Work, 1));
}

#[test]
fn turns_and_years() {
    let mut s = table(&[]);
    s.seats[0].goods[POWER] = 3;
    s.seats[0].yields = [2, 1, 0, 0, 1, 0];
    go(&mut s, &[ORDER, ORDER, ORDER, DONE]); // two actions, then one
    assert_eq!((s.turn, s.seats[0].goods[COIN], s.seats[0].yields[POWER]), (0, 78, 3));
    go(&mut s, &[DONE, ORDER, ORDER, ORDER]); // the other goes on alone
    assert_eq!(s.turn, 1);
    go(&mut s, &[DONE, DONE]);
    assert_eq!((s.year, s.first, s.turn, s.phase), (2, 1, 1, Phase::Research));
    assert_eq!(s.seats[0].goods, [78 + 22, 1, 0, 0, 3, 3]);
    assert_eq!((s.count(Place::Look(0)), s.count(Place::Look(1))), (4, 4));
    go(&mut s, &[DONE, DONE]);
    assert_eq!((s.turn, s.phase, s.count(Place::Deck)), (1, Phase::Work, PROJECTS - 8));
}

#[test]
fn paying() {
    let mut s = table(&["Quarry Railway", "Rope Crane", "Star Moss"]);
    let (rail, crane) = (card("Quarry Railway"), card("Rope Crane"));
    assert_eq!(s.payment(0, crane), Some((11, 0, 0)));
    s.seats[0].goods = [1, 9, 9, 0, 0, 0];
    assert_eq!((s.payment(0, crane), s.payment(0, rail)), (Some((1, 5, 0)), Some((1, 0, 4))));
    s.seats[0].goods = [0, 9, 0, 0, 0, 0]; // more than it costs, rather than nothing
    assert_eq!((s.payment(0, crane), s.payment(0, rail)), (Some((0, 6, 0)), Some((0, 7, 0))));
    s.seats[0].goods = [2, 0, 1, 0, 0, 0];
    assert_eq!(s.payment(0, rail), None);
    s.seats[0].goods = [50, 0, 0, 0, 0, 0];
    assert!(!s.can_play(0, card("Star Moss"))); // too cold
    s.warmth = 3;
    assert!(s.can_play(0, card("Star Moss")));
    play(&mut s, "Quarry Railway");
    s.place[card("Dining Car")] = Place::Hand(0);
    assert_eq!((s.seats[0].goods[COIN], s.cost(0, card("Dining Car"))), (37, 10));
}

#[test]
fn choosing_how_to_pay() {
    let mut s = table(&["Quarry Railway", "Rope Crane"]); // 13, Rail and Works; 11, Works
    let (rail, crane) = (card("Quarry Railway"), card("Rope Crane"));
    s.seats[0].goods = [20, 9, 9, 0, 0, 0];
    let mut t = s.clone();
    go(&mut t, &[PLAY + rail]);
    assert_eq!(t.legal(), [DONE, LESS, MORE]);
    go(&mut t, &[LESS]);
    assert_eq!(t.legal(), [DONE, LESS]); // 3 iron: one more would only undo it
    go(&mut t, &[DONE]); // 4 left: 2 stone, or fewer
    assert_eq!(t.legal(), [DONE, LESS]);
    go(&mut t, &[LESS, DONE]);
    assert_eq!((t.seats[0].goods, t.place[rail], t.acted), ([18, 8, 6, 0, 0, 0], Place::Built(0), 1));
    let mut t = s.clone();
    go(&mut t, &[PLAY + rail, MORE]); // 5 iron, worth 15: nothing left to choose
    assert_eq!((t.seats[0].goods, t.place[rail]), ([20, 9, 4, 0, 0, 0], Place::Built(0)));
    go(&mut s, &[PLAY + crane, LESS, LESS, LESS, LESS, LESS]); // no stone at all
    assert_eq!((s.seats[0].goods[..2].to_vec(), s.place[crane]), (vec![9, 11], Place::Built(0)));
}

#[test]
fn the_map() {
    let m = map();
    assert_eq!(m.hollow.iter().filter(|&&x| x).count(), 12);
    let n: Vec<usize> = (0..CELLS).map(|c| near(c).count()).collect();
    assert_eq!((n.iter().sum::<usize>(), n[0], n[30]), (312, 3, 6));
    assert!((0..CELLS).all(|c| near(c).all(|b| near(b).any(|x| x == c))));
}

#[test]
fn tiles() {
    let mut s = table(&[]);
    let hollow = (0..CELLS).find(|&c| map().hollow[c] && near(c).any(|b| !map().hollow[b])).unwrap();
    let a = near(hollow).find(|&b| !map().hollow[b]).unwrap();
    go(&mut s, &[ORDER + 2]);
    assert!(!s.is_legal(PLACE + a) && s.legal().len() == 12);
    go(&mut s, &[PLACE + hollow]);
    assert_eq!((s.pools, s.seats[0].standing), (1, 21));
    let before = s.seats[0].goods[COIN];
    go(&mut s, &[ORDER + 4, PLACE + a]);
    assert_eq!((s.seats[0].goods[COIN], s.seats[0].yields[COIN], s.turn), (before - 25 + 2, 1, 1));
    // no village beside another; a grove beside one's own, where there is room
    go(&mut s, &[ORDER + 4]);
    assert!(near(a).all(|b| !s.is_legal(PLACE + b)));
    let far = s.legal()[20];
    go(&mut s, &[far, DONE, ORDER + 3]);
    assert!(s.legal().iter().all(|&b| near(a).any(|c| c == b - PLACE)));
    let b = s.legal()[0];
    go(&mut s, &[b]);
    assert_eq!((s.cover, s.points(0).groves, s.points(0).villages, s.points(1).villages), (1, 1, 1, 0));
}

#[test]
fn gauges() {
    let mut s = table(&[]);
    s.seats[0].goods[HEAT] = 24;
    s.warmth = 2;
    go(&mut s, &[WARM_UP]);
    assert_eq!((s.warmth, s.seats[0].yields[HEAT], s.seats[0].standing), (3, 1, 21));
    s.warmth = 14;
    go(&mut s, &[WARM_UP]);
    assert_eq!(s.phase, Phase::Tile(Tile::Pool)); // 0 degrees... and the ice gives a pool
    let a = s.legal()[0];
    go(&mut s, &[a]);
    assert_eq!((s.pools, s.turn, s.seats[0].standing), (1, 1, 23));
    (s.cover, s.seats[1].goods[SEED]) = (7, 8);
    go(&mut s, &[PLANT_GROVE]);
    let a = s.legal()[0];
    go(&mut s, &[a]);
    assert_eq!((s.cover, s.warmth, s.seats[1].standing), (8, 16, 22));
}

#[test]
fn cards_answer() {
    let mut s = table(&["Fungus Threads", "Fern Gully", "Bumblebees", "Hazel Coppice", "Last Blast", "Old Maps"]);
    play(&mut s, "Fungus Threads");
    assert_eq!(s.seats[0].goods[SEED], 0);
    play(&mut s, "Bumblebees");
    play(&mut s, "Fern Gully");
    assert_eq!((s.seats[0].goods[SEED], s.markers[card("Bumblebees")], s.cost(0, card("Hazel Coppice"))), (3, 1, 9));
    play(&mut s, "Hazel Coppice");
    let coins = s.seats[0].goods[COIN];
    (s.turn, s.acted) = (0, 0);
    go(&mut s, &[USES + card("Hazel Coppice")]);
    assert_eq!((s.seats[0].goods[SEED], s.seats[0].goods[COIN]), (5, coins + 5));
    assert!(!s.is_legal(USES + card("Hazel Coppice")));
    s.seats[1].goods[SEED] = 2;
    play(&mut s, "Last Blast");
    assert_eq!((s.seats[1].goods[SEED], s.warmth, s.tagged(0, PLANT)), (0, 1, 3));
    play(&mut s, "Old Maps");
    assert_eq!((s.count(Place::Hand(0)), s.tagged(0, STUDY)), (3, 1)); // a job's tag is gone
}

#[test]
fn honours_and_contests() {
    let mut s = table(&[]);
    assert!(!s.is_legal(HONOUR));
    s.seats[0].standing = 35;
    s.seats[0].yields[COIN] = 5;
    go(&mut s, &[HONOUR, CONTEST + 1]);
    assert_eq!((s.seats[0].goods[COIN], s.points(0).honours, s.points(0).contests, s.points(1).contests), (84, 5, 5, 0));
    assert_eq!(s.contest_price(), Some(14));
    s.seats[1].yields[COIN] = 5;
    assert_eq!(s.points(1).contests, 5); // level: both
}

#[test]
fn the_end() {
    let mut s = table(&[]);
    (s.warmth, s.cover, s.pools) = (WARMTH, COVER, POOLS);
    s.seats[1].goods[SEED] = 17;
    s.seats[1].yields[SEED] = 7;
    go(&mut s, &[DONE, DONE]);
    assert_eq!((s.phase, s.turn, s.year), (Phase::Last, 0, 1));
    go(&mut s, &[DONE, PLANT_GROVE]);
    let a = s.legal()[0];
    go(&mut s, &[a, PLANT_GROVE]);
    let a = s.legal()[0];
    go(&mut s, &[a]);
    assert!(s.is_legal(DONE) && s.seats[1].standing == START);
    if s.is_legal(PLANT_GROVE) {
        go(&mut s, &[PLANT_GROVE]);
        let a = s.legal()[0];
        go(&mut s, &[a]);
    }
    go(&mut s, &[DONE]);
    assert!(s.over && s.leader() == 1 && s.legal().is_empty());
    assert_eq!(s.rewards(0.0, 1.0)[..2], [-1.0, 1.0]);
}

/// Whole games by every bot: always something to do, always over, all cards accounted for, and
/// what a seat sees doesn't change when what it can't know is dealt anew.
/// Three benefactors-to-be, with nothing bought.
fn three() -> State {
    let mut s = State::deal(7, 3);
    for _ in 0..3 {
        let a = s.legal()[0];
        go(&mut s, &[a, DONE]);
    }
    s.place = std::array::from_fn(|k| if k < PROJECTS { Place::Deck } else { Place::Out });
    for q in &mut s.seats[..3] {
        (q.goods, q.yields) = ([100, 0, 0, 0, 0, 0], [0; 6]);
    }
    s
}

#[test]
fn turns_of_three() {
    let mut s = three();
    assert_eq!((s.turn, s.phase), (0, Phase::Work));
    go(&mut s, &[ORDER, DONE, DONE, ORDER, ORDER]); // the second passes
    assert_eq!(s.turn, 0);
    go(&mut s, &[DONE]);
    assert_eq!(s.turn, 2);
    go(&mut s, &[ORDER, DONE, DONE]);
    assert_eq!((s.year, s.first, s.turn, s.phase), (2, 1, 1, Phase::Research));
    go(&mut s, &[DONE, DONE, DONE]);
    assert_eq!((s.turn, s.phase), (1, Phase::Work));
}

#[test]
fn someone_loses() {
    let mut s = three();
    let blast = card("Last Blast");
    s.place[blast] = Place::Hand(0);
    s.seats[1].goods[SEED] = 2;
    s.seats[2].goods[SEED] = 5;
    let mut t = s.clone();
    go(&mut t, &[PLAY + blast]);
    assert_eq!((t.legal(), t.turn), (vec![TARGET, TARGET + 1], 0));
    go(&mut t, &[TARGET + 1]);
    assert_eq!((t.seats[1].goods[SEED], t.seats[2].goods[SEED], t.acted), (2, 2, 1));
    s.seats[2].goods[SEED] = 0;
    go(&mut s, &[PLAY + blast]); // only one can lose anything
    assert_eq!((s.seats[1].goods[SEED], s.acted), (0, 1));
}

#[test]
fn second_prizes() {
    let mut s = three();
    s.contests[1] = Some(0);
    let prizes = |s: &State| [0, 1, 2].map(|p| s.points(p).contests);
    (s.seats[0].yields[COIN], s.seats[1].yields[COIN]) = (4, 2);
    assert_eq!(prizes(&s), [5, 2, 0]);
    s.seats[2].yields[COIN] = 2;
    assert_eq!(prizes(&s), [5, 2, 2]);
    s.seats[2].yields[COIN] = 4;
    assert_eq!(prizes(&s), [5, 0, 5]);
}

#[test]
fn alone() {
    let mut s = State::deal(3, 1);
    let tiles = |s: &State, t: Tile| s.tiles.iter().filter(|x| **x == Some((t, NOBODY))).count();
    assert_eq!((s.seats[0].standing, tiles(&s, Tile::Village), tiles(&s, Tile::Grove), s.cover), (14, 2, 2, 0));
    let a = s.legal()[0];
    go(&mut s, &[a, DONE]);
    s.seats[0].goods = [100; 6];
    s.seats[0].standing = 40;
    assert!(!s.is_legal(HONOUR) && !s.is_legal(CONTEST));
    for year in 1..=ALONE_YEARS {
        assert_eq!(s.year, year);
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
fn metals_and_tags() {
    let mut s = table(&["Scaffolding", "Rope Crane", "Pylons", "Town Charter"]);
    play(&mut s, "Scaffolding");
    s.seats[0].goods[STONE] = 9;
    assert_eq!(s.payment(0, card("Rope Crane")), Some((2, 3, 0))); // 3 each
    s.place[card("Kite Generator")] = Place::Built(0);
    s.seats[0].goods[STONE] = 0;
    play(&mut s, "Pylons"); // two Power tags with its own
    play(&mut s, "Town Charter");
    assert_eq!((s.seats[0].yields[POWER], s.seats[0].yields[COIN]), (1, 1));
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
                        assert!(a == b && a.iter().all(|x| x.abs() < 40.0), "{:?}", s.phase);
                    }
                }
                let x = bots::act(bot, &s, &mut rng);
                go(&mut s, &[x]);
                assert!(s.seats.iter().all(|q| q.goods.iter().all(|&g| g >= 0)));
                assert!(s.seats.iter().all(|q| q.yields[COIN] >= -5 && q.yields[1..].iter().all(|&g| g >= 0)));
                n += 1;
                assert!(n < 9000);
            }
            assert!(n_players == 1 || s.year == YEARS || s.full());
            if seed < 2 {
                println!("{n_players} players, bot {bot}: {n} actions, {} years, full {}, {:?}", s.year, s.full(), (0..n_players).map(|p| s.score(p)).collect::<Vec<_>>());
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
