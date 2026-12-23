"""Wingspan's rules, on positions worked out by hand.

There is no second engine to compare with, so the expected results here come from
the data README and the rulings, not from running the engine. A test that holds
ruling 12 has ``r12`` in its name. What must hold in any game (cards conserved, 26 turns, no dead
ends...) is checked over random games in ``rust/wingspan_core/src/tests.rs``.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

wc = pytest.importorskip(
    "wingspan_core", reason="wingspan_core is not built (see rust/wingspan_core/README.md)")

ROOT = Path(__file__).resolve().parent.parent
BIRDS = {b["id"]: b for b in json.loads(
    (ROOT / "tabletop_rl/games/wingspan/data/birds.json").read_text(encoding="utf-8"))}
HABITATS = ("forest", "grassland", "wetland")
ONE_EACH = {"invertebrate": 1, "seed": 1, "fish": 1, "fruit": 1, "rodent": 1}
F, G, W = "place:forest:", "place:grassland:", "place:wetland:"
EITHER = "invertebrate_or_seed"


class Table:
    """A position at the start of seat 0's turn. The tray is empty unless given, so
    a draw takes the top of the deck unasked; seat 1 has nothing unless given."""

    def __init__(self, me=None, opp=None, **top):
        self.g = wc.Game.from_state(json.dumps({"players": [me or {}, opp or {}], **top}))

    def do(self, *answers):
        for a in answers:
            assert a in self.legal, (a, self.asked, self.legal)
            self.g.apply(a)
        return self

    @property
    def s(self) -> dict:
        return json.loads(self.g.state())

    @property
    def legal(self) -> list[str]:
        return self.g.legal()

    @property
    def asked(self) -> tuple[int, str]:
        d = self.g.current()
        return d["seat"], d["kind"]

    @property
    def turn_over(self) -> bool:
        return self.asked == (1, "turn")

    def food(self, p=0) -> dict:
        return {k: n for k, n in self.s["players"][p]["food"].items() if n}

    def dice(self) -> dict:
        return {k: n for k, n in self.s["dice"].items() if n}

    def row(self, habitat, key="bird", p=0) -> list:
        return [b[key] for b in self.s["players"][p]["board"][habitat]]

    def hand(self, p=0) -> set:
        return set(self.s["players"][p]["hand"])


def on(*birds, **rows):
    """A mat: ``on(forest=["blue_jay", ("osprey", {"eggs": 1})])``."""
    def one(b):
        return {"bird": b} if isinstance(b, str) else {"bird": b[0], **b[1]}
    return {h: [one(b) for b in row] for h, row in rows.items()}


def eggs(bird, n):
    return bird, {"eggs": n}


def bird(b):
    return f"bird:{b}"


# ---- setup ----

def test_setup_keeps_cards_for_food():
    g = wc.Game(11)
    s = json.loads(g.state())
    dealt = s["players"][0]["dealt"]
    assert len(dealt) == 5 and len(s["players"][0]["dealt_bonus"]) == 2 and len([c for c in s["tray"] if c]) == 3
    assert len(s["deck"]) == 180 - 4 - 10 - 3
    assert g.current()["kind"] == "setup_birds"
    assert set(g.legal()) == {"done"} | {bird(b) for b in dealt}
    for a in (bird(dealt[0]), bird(dealt[3]), "done"):
        g.apply(a)
    assert g.current() == {"seat": 0, "kind": "setup_food", "bird": None, "place": None, "owner": 0, "n": 2}
    g.apply("food:fish")
    assert "food:fish" not in g.legal()
    g.apply("food:rodent")
    keep, drop = s["players"][0]["dealt_bonus"]
    assert g.legal() == [f"bonus:{keep}", f"bonus:{drop}"]
    g.apply(f"bonus:{keep}")
    # seat 1 keeps all five: the food goes without a question
    for b in json.loads(g.state())["players"][1]["dealt"]:
        g.apply(bird(b))
    assert g.current()["seat"] == 1 and g.current()["kind"] == "setup_bonus"
    g.apply(g.legal()[0])
    s = json.loads(g.state())
    me, opp = s["players"]
    assert set(me["hand"]) == {dealt[0], dealt[3]} and me["bonus"] == [keep]
    assert me["food"] == {"invertebrate": 1, "seed": 1, "fish": 0, "fruit": 1, "rodent": 0}
    assert len(opp["hand"]) == 5 and sum(opp["food"].values()) == 0
    assert set(s["discard"]) == {dealt[1], dealt[2], dealt[4]} and drop in s["bonus_discard"]
    assert g.current()["kind"] == "turn"


def test_setup_seats_can_answer_in_any_order():
    g = wc.Game(5)
    g.apply("done", seat=1)
    assert g.current(1)["kind"] == "setup_bonus" and g.current(0)["kind"] == "setup_birds"
    with pytest.raises(ValueError):
        g.apply("done", seat=1)


def test_strong_birds_option():
    four = {b for b in BIRDS if "optional" in BIRDS[b]["tags"]}
    assert len(four) == 4
    assert set(json.loads(wc.Game(1).state())["out"]) == four
    assert json.loads(wc.Game(1, strong_birds=True).state())["out"] == []


def test_goals_are_four_different_tiles():
    tiles = {g["id"]: min(g["id"], g["tile_with"]) for g in json.loads(
        (ROOT / "tabletop_rl/games/wingspan/data/goals.json").read_text(encoding="utf-8"))["goals"]}
    seen = set()
    for seed in range(200):
        goals = json.loads(wc.Game(seed).state())["goals"]
        assert len({tiles[g] for g in goals}) == 4
        seen |= set(goals)
    assert seen == set(tiles)


def test_r58_first_player_is_drawn_after_setup():
    firsts = set()
    for seed in range(30):
        g = wc.Game(seed)
        while g.current()["kind"].startswith("setup"):
            g.apply(g.legal()[-1])
        firsts.add(g.current()["seat"])
        # the draw doesn't depend on what was kept
        h = wc.Game(seed)
        while h.current()["kind"].startswith("setup"):
            h.apply(h.legal()[0])
        assert h.current()["seat"] == g.current()["seat"]
    assert firsts == {0, 1}


# ---- the four actions ----

@pytest.mark.parametrize("n, dice, trade", [(0, 1, 0), (1, 1, 1), (2, 2, 0), (3, 2, 1), (4, 3, 0), (5, 3, 1)])
def test_mat_gains(n, dice, trade):
    """The mat as pictured in the rulebook (p. 4): 1 to 3 food or cards and 2 to 4
    eggs, with a trade for one more in every second column."""
    plain = ["american_woodcock", "blue_winged_warbler", "hooded_warbler", "prothonotary_warbler", "wild_turkey"]
    plain = plain[:n]

    t = Table({"board": on(forest=plain), "hand": ["mallard"]}, dice={"seed": 5}).do("gain_food")
    for left in range(dice, 0, -1):
        assert t.g.current()["n"] == left and t.asked == (0, "take_die")
        t.do("die:seed")
    if trade:
        assert t.asked == (0, "card_for_die") and t.legal == ["done", bird("mallard")]
        t.do(bird("mallard"), "die:seed")
        assert t.s["discard"] == ["mallard"]
    assert t.turn_over and t.food() == {"seed": dice + trade}

    room = [eggs("trumpeter_swan", 0), eggs("house_finch", 0), eggs("scaled_quail", 0)]
    t = Table({"board": on(grassland=plain, wetland=room), "food": {"fish": 1}}).do("lay_eggs")
    for left in range(dice + 1, 0, -1):
        assert t.g.current()["n"] == left and t.asked == (0, "lay_egg")
        t.do(W + "1")
    if trade:
        assert t.asked == (0, "food_for_egg") and t.legal == ["food:fish", "done"]
        t.do("food:fish", W + "2")
    assert t.turn_over and t.row("wetland", "eggs") == [0, dice + 1, trade]
    assert t.food() == ({} if trade else {"fish": 1})

    t = Table({"board": on(wetland=plain, forest=[eggs("mallard", 1)])}, deck=["osprey", "willet", "brant", "blue_jay"])
    t.do("draw_cards")
    if trade:
        assert t.asked == (0, "egg_for_card") and t.legal == [F + "0", "done"]
        t.do(F + "0")
    assert t.turn_over and len(t.hand()) == dice + trade
    assert t.row("forest", "eggs") == [1 - trade]


def test_the_trade_can_be_declined():
    t = Table({"board": on(forest=["hooded_warbler"]), "hand": ["mallard"]}).do("gain_food", "die:fish", "done")
    assert t.turn_over and t.hand() == {"mallard"} and t.food() == {"fish": 1}


def test_playing_a_bird():
    """Third bird of the wetland: 1 egg, and its printed food."""
    t = Table({"hand": ["trumpeter_swan", "osprey"], "food": {"seed": 2, "fruit": 1},
               "board": on(wetland=[eggs("mallard", 1), "willet"], forest=[eggs("blue_jay", 2)])})
    # one fish for the osprey: two other foods stand in for it
    assert t.legal == ["gain_food", "lay_eggs", "draw_cards", bird("osprey"), bird("trumpeter_swan")]
    t.do(bird("trumpeter_swan"))
    assert t.asked == (0, "pay_eggs") and t.legal == [F + "0", W + "0"]
    t.do(F + "0")
    assert t.turn_over and t.food() == {}
    assert t.row("wetland") == ["mallard", "willet", "trumpeter_swan"] and t.row("forest", "eggs") == [1]
    assert t.s["players"][0]["turns_left"] == 7 and t.hand() == {"osprey"}


@pytest.mark.parametrize("have, cost", [(0, 0), (1, 1), (2, 1), (3, 2), (4, 2)])
def test_egg_cost_by_column(have, cost):
    row = ["american_woodcock", "blue_winged_warbler", "hooded_warbler", "prothonotary_warbler"][:have]
    for n in (cost - 1, cost):
        if n < 0:
            continue
        t = Table({"hand": ["carolina_chickadee"], "food": {"seed": 1},
                   "board": on(forest=row, wetland=[eggs("mallard", n)])})
        assert (bird("carolina_chickadee") in t.legal) == (n == cost)
    t.do(bird("carolina_chickadee"))
    assert t.turn_over and len(t.row("forest")) == have + 1 and t.row("wetland", "eggs") == [0]


def test_a_full_row_takes_no_bird():
    row = ["american_woodcock", "blue_winged_warbler", "hooded_warbler", "prothonotary_warbler", "wild_turkey"]
    me = {"hand": ["blue_jay", "bushtit"], "food": {"seed": 9, "invertebrate": 9},
          "board": on(forest=row, wetland=[eggs("mallard", 4)])}
    t = Table(me)
    assert bird("blue_jay") not in t.legal
    t.do(bird("bushtit"))
    assert t.asked == (0, "habitat") and t.legal == ["habitat:grassland", "habitat:wetland"]


def test_a_free_bird_needs_no_food():
    t = Table({"hand": ["turkey_vulture"]}).do(bird("turkey_vulture"), "habitat:wetland")
    assert t.turn_over and t.row("wetland") == ["turkey_vulture"]


def test_r50_r65_two_foods_stand_in_for_one():
    # 1 invertebrate + 1 rodent, with 3 seeds and a rodent: two seeds for the invertebrate
    t = Table({"hand": ["american_kestrel"], "food": {"seed": 3, "rodent": 1}}).do(bird("american_kestrel"))
    assert t.turn_over and t.food() == {"seed": 1}
    # two of the four foods must be kept for the rodent
    t = Table({"hand": ["american_kestrel"], "food": {"seed": 2, "fish": 2}}).do(bird("american_kestrel"))
    assert t.legal == ["food:seed", "food:fish"]
    t.do("food:fish")
    assert t.legal == ["food:seed", "food:fish"]
    t.do("food:fish")
    assert t.turn_over and t.food() == {}
    # one short
    assert bird("american_kestrel") not in Table({"hand": ["american_kestrel"], "food": {"seed": 3}}).legal


def test_r50_replacing_a_food_you_have():
    t = Table({"hand": ["american_kestrel"], "food": {"invertebrate": 1, "rodent": 1, "fruit": 2}})
    t.do(bird("american_kestrel"))
    # "yes" pays as printed; an invertebrate alone leads to the choice about the rodent
    assert t.asked == (0, "pay_food") and t.legal == ["food:invertebrate", "food:fruit", "yes"]
    printed = t.g.copy()
    printed.apply("yes")
    assert json.loads(printed.state())["players"][0]["food"]["fruit"] == 2
    t.do("food:invertebrate")
    assert t.legal == ["food:fruit", "food:rodent"]
    t.do("food:fruit")  # and the other fruit with it
    assert t.turn_over and t.food() == {"rodent": 1}


def test_r50_not_for_the_cost_of_a_power():
    t = Table({"board": on(grassland=["canada_goose"]), "food": {"fish": 2, "fruit": 2}}).do("lay_eggs")
    t.do("done") if t.asked == (0, "food_for_egg") else None
    assert t.turn_over and t.row("grassland", "tucked") == [0]


def test_wild_and_either_costs():
    t = Table({"hand": ["american_coot"], "food": {"seed": 1, "fish": 1}}).do(bird("american_coot"))
    assert t.turn_over and t.food() == {}
    # invertebrate or fruit: either, or two others together
    t = Table({"hand": ["american_robin"], "food": {"invertebrate": 1, "fruit": 1, "seed": 2}})
    t.do(bird("american_robin"), "habitat:forest")
    assert t.legal == ["food:invertebrate", "food:seed", "food:fruit"]
    t.do("food:seed")
    assert t.turn_over and t.food() == {"invertebrate": 1, "fruit": 1}


def test_r51_cached_food_cannot_be_spent():
    t = Table({"hand": ["red_crossbill"], "food": {"seed": 1}, "board": on(forest=[("juniper_titmouse", {"cached": 3, "eggs": 1})])})
    assert bird("red_crossbill") not in t.legal


# ---- rounds ----

def test_round_end():
    """The goal is scored, the tray is changed, the other player starts, cubes come back."""
    tray = ["mallard", "osprey", "willet"]
    t = Table({"turns_left": 1, "board": on(forest=["hooded_warbler"])}, {"turns_left": 0}, first=1, tray=tray,
              deck=["blue_jay", "brant", "bushtit"], goals=["birds_in_forest", "eggs_in_wetland", "total_birds", "eggs_in_bowl_nests"])
    t.do("lay_eggs")
    s = t.s
    assert s["round"] == 2 and s["active"] == s["first"] == 0
    assert s["tray"] == ["blue_jay", "brant", "bushtit"] and set(s["discard"]) == set(tray)
    assert [p["turns_left"] for p in s["players"]] == [7, 7]
    assert s["players"][0]["goal_points"] == [4, 0, 0, 0] and s["players"][1]["goal_points"] == [0, 0, 0, 0]


def last_turn(me, opp, answer="gain_food", rnd=4, **top):
    """Seat 0 takes the last turn of a round."""
    t = Table({**me, "turns_left": 1}, {**opp, "turns_left": 0}, round=rnd, **top)
    return t.do(answer)


@pytest.mark.parametrize("rnd, first, second, tied", [(1, 4, 1, 2), (2, 5, 2, 3), (3, 6, 3, 4), (4, 7, 4, 5)])
def test_r53_r54_goal_points(rnd, first, second, tied):
    goals = ["birds_in_wetland"] * 4
    plain = [["trumpeter_swan"], ["prothonotary_warbler"], []]
    two = ["trumpeter_swan", "mallard"]

    def points(mine, theirs):
        t = last_turn({"board": on(wetland=mine)}, {"board": on(wetland=theirs)}, rnd=rnd, goals=goals, dice={"fish": 5})
        t.do("die:fish")
        return [p["goal_points"][rnd - 1] for p in t.s["players"]]

    assert points(two, plain[1]) == [first, second]
    assert points(plain[1], two) == [second, first]
    assert points(plain[0], plain[1]) == [tied, tied]
    assert points(plain[0], []) == [first, 0]  # none of the item: no second place either
    assert points([], []) == [0, 0]


def test_goal_counts():
    me = {"board": on(forest=[eggs("hooded_warbler", 2), eggs("black_vulture", 1)],  # bowl, cavity
                      grassland=[eggs("bushtit", 3), "american_goldfinch"],  # star, bowl
                      wetland=[eggs("mallard", 1), "bald_eagle"])}  # ground, platform
    want = {"birds_in_forest": 2, "eggs_in_forest": 3, "birds_in_grassland": 2, "eggs_in_grassland": 3,
            "birds_in_wetland": 2, "eggs_in_wetland": 1, "bowl_birds_with_eggs": 2, "eggs_in_bowl_nests": 5,
            "cavity_birds_with_eggs": 2, "eggs_in_cavity_nests": 4, "ground_birds_with_eggs": 2,
            "eggs_in_ground_nests": 4, "platform_birds_with_eggs": 1, "eggs_in_platform_nests": 3,
            "total_birds": 6, "egg_sets": 1}
    # The opponent has n eggs or birds of every kind that count for the goal; the
    # sign of the difference shows on which side of n the count lies.
    fill = {
        "birds_in_forest": lambda n: on(forest=["american_robin", "blue_jay", "barred_owl"][:n]),
        "birds_in_grassland": lambda n: on(grassland=["american_robin", "bobolink", "horned_lark"][:n]),
        "birds_in_wetland": lambda n: on(wetland=["willet", "brant", "anhinga"][:n]),
        "total_birds": lambda n: on(forest=["american_robin", "blue_jay", "barred_owl"], wetland=["willet", "brant", "anhinga", "sandhill_crane"][:n - 3]),
        "egg_sets": lambda n: on(forest=[eggs("house_finch", n)], grassland=[eggs("california_quail", n)], wetland=[eggs("king_rail", n)]),
    }
    nests = {"bowl": "house_finch", "cavity": "house_wren", "ground": "scaled_quail", "platform": "king_rail"}

    def rival(goal, n):
        if goal in fill:
            return fill[goal](n)
        habitat = goal.removeprefix("eggs_in_")
        if habitat in HABITATS:
            return on(**{habitat: [eggs("house_finch", n)]})
        nest = next(k for k in nests if k in goal)
        if goal.startswith("eggs"):
            return on(forest=[eggs(nests[nest], n)])
        stars = ["bells_vireo", "barn_swallow", "black_tern"]
        return on(forest=[eggs(b, 1) for b in stars[:n]])

    for goal, n in want.items():
        for theirs, points in ((n, [5, 5]), (n + 1, [4, 7])):
            t = last_turn(me, {"board": rival(goal, theirs)}, goals=[goal] * 4, answer="draw_cards")
            assert [p["goal_points"][3] for p in t.s["players"]] == points, (goal, theirs)


def test_r55_a_star_nest_counts_for_several_goals():
    t = last_turn({"board": on(forest=[eggs("bushtit", 1)])}, {}, rnd=1, answer="draw_cards",
                  goals=["bowl_birds_with_eggs", "cavity_birds_with_eggs", "ground_birds_with_eggs", "eggs_in_platform_nests"])
    assert t.s["round"] == 2
    for _ in range(14):
        t.do("draw_cards")
        if t.asked[1] == "draw":
            t.do("deck")
        while t.asked[1] == "egg_for_card":
            t.do("done")
    assert t.s["round"] == 3 and t.s["players"][0]["goal_points"][:2] == [4, 5]


def test_final_score():
    me = {"board": on(forest=[("juniper_titmouse", {"eggs": 2, "cached": 3})], wetland=[("mallard", {"eggs": 1, "tucked": 4})]),
          "bonus": ["visionary_leader"], "goal_points": [4, 2, 0, 0], "hand": ["osprey", "brant", "willet", "bushtit"]}
    t = last_turn(me, {}, "draw_cards", goals=["birds_in_grassland"] * 4)
    # the mat gives a fifth card, and the egg can stay
    t.do("done")
    assert t.g.done and t.g.current() is None and t.legal == []
    # the mallard draws a sixth card; 5 to 7 cards in hand give 4 points
    assert t.g.scores()[0] == {"birds": 4, "bonus_cards": 4, "goals": 6, "eggs": 3, "cached_food": 3, "tucked_cards": 4, "total": 24}
    assert t.g.winners() == [0]


def test_r57_ties():
    same = {"board": on(wetland=["trumpeter_swan"])}, {"board": on(forest=["american_woodcock"])}
    goals = ["birds_in_grassland"] * 4
    def end(mine, theirs):
        return last_turn({**same[0], "food": {"seed": mine}}, {**same[1], "food": {"fruit": theirs}}, "lay_eggs", goals=goals)
    # 9 points each, plus 2 eggs on the swan: give the other two eggs as well
    same[1]["board"] = on(forest=[eggs("american_woodcock", 2)])
    for mine, theirs, winners in ((2, 1, [0]), (1, 2, [1]), (2, 2, [0, 1])):
        t = end(mine, theirs)
        assert [x["total"] for x in t.g.scores()] == [11, 11] and t.g.winners() == winners


# ---- bonus cards ----

def bonus(card, board, **me):
    t = Table({"bonus": [card], "board": board, **me})
    return t.g.scores()[0]["bonus_cards"]


@pytest.mark.parametrize("card, birds, points", [
    ("anatomist", ["blue_winged_warbler"], 0),
    ("anatomist", ["blue_winged_warbler", "cedar_waxwing"], 3),
    ("historian", ["steller's jay", "cooper's hawk"], 4),
    ("falconer", ["barred_owl", "american_kestrel", "blue_jay"], 4),
    ("bird_counter", ["bushtit", "pine_siskin", "blue_jay"], 4),
    ("rodentologist", ["american_kestrel", "eastern_screech_owl"], 4),  # with others, or as a choice
    ("omnivore_expert", ["blue_jay", "american_robin"], 2),  # a choice is not the any-food symbol
    ("food_web_expert", ["hooded_warbler", "american_robin", "house_wren"], 4),
    ("viticulturalist", ["american_robin", "cedar_waxwing"], 3),
    ("forester", ["blue_jay", "barred_owl", "american_robin"], 0),  # the robin also lives in grassland
    ("forester", ["blue_jay", "barred_owl", "hooded_warbler"], 4),
    ("backyard_birder", ["blue_jay", "barred_owl", "house_wren", "song_sparrow", "american_robin"], 3),
    ("passerine_specialist", ["blue_winged_warbler", "downy_woodpecker", "house_wren", "bushtit"], 3),  # 30 cm counts
    ("large_bird_specialist", ["barred_owl", "coopers_hawk", "spotted_owl", "broad_winged_hawk"], 3),
])
def test_bonus_cards_on_printed_facts(card, birds, points):
    birds = [b.replace("'", "").replace(" ", "_") for b in birds]
    assert bonus(card, on(forest=birds)) == points


def test_r25_star_nests_count_for_bonus_cards():
    board = on(forest=["hooded_warbler", "blue_jay", "bushtit", "chimney_swift"])  # bowl, bowl, star, star
    assert bonus("wildlife_gardener", board) == 4
    assert bonus("nest_box_builder", board) == 0  # two only


def test_r56_bonus_cards_on_the_state_of_play():
    # Ecologist: 2 birds in each of the two smallest rows count once
    board = on(forest=["blue_jay", "barred_owl"], grassland=["bushtit", "bobolink"], wetland=["mallard", "brant", "willet"])
    assert bonus("ecologist", board) == 4
    assert bonus("ecologist", on(forest=["blue_jay"], wetland=["brant"])) == 0
    laid = on(forest=[eggs("house_wren", 4), eggs("carolina_wren", 5), eggs("blue_jay", 2), eggs("pygmy_nuthatch", 3)])
    assert bonus("breeding_manager", laid) == 2
    seven = on(forest=[eggs("house_wren", 1), eggs("carolina_wren", 5), eggs("blue_jay", 2), eggs("pygmy_nuthatch", 3)],
               wetland=[eggs("mallard", 1), eggs("willet", 1), "brant"])
    assert bonus("oologist", seven) == 0
    seven["wetland"][2]["eggs"] = 1
    assert bonus("oologist", seven) == 3
    hand = ["osprey", "brant", "willet", "bushtit", "bobolink", "horned_lark", "blue_jay", "anhinga"]
    assert [bonus("visionary_leader", {}, hand=hand[:n]) for n in (4, 5, 7, 8)] == [0, 4, 4, 7]


# ---- the birdfeeder ----

def test_r07_r08_reroll_before_each_die():
    t = Table({"board": on(forest=["hooded_warbler", "blue_winged_warbler"])}, dice={"seed": 2, "fish": 1})
    t.do("gain_food")
    assert t.legal == ["die:seed", "die:fish"]
    t.do("die:fish")
    assert t.legal == ["die:seed", "reroll"]
    t.do("reroll")
    assert sum(t.dice().values()) == 5 and t.asked == (0, "take_die") and t.g.current()["n"] == 1
    # the two-food face is a face of its own
    assert "reroll" not in Table(dice={"seed": 1, EITHER: 1}).do("gain_food").legal
    assert Table(dice={EITHER: 2}).do("gain_food").legal == [f"die:{EITHER}:invertebrate", f"die:{EITHER}:seed", "reroll"]


def test_r08_a_reroll_can_be_repeated():
    for seed in range(20000):  # five equal dice: one roll in 1296
        t = Table(dice={"fish": 1}, seed=seed).do("gain_food", "reroll")
        if t.asked[1] == "take_die" and len(t.dice()) == 1:
            assert "reroll" in t.legal
            return
    raise AssertionError("no such roll")


# ---- the module ----

def test_bad_positions_and_answers():
    for bad in ({"players": [{"hand": ["mallard", "mallard"]}]}, {"players": [{"hand": ["dodo"]}]}, {"colour": 1},
                {"players": [{"board": {"forest": [{"bird": "blue_jay", "eggs": 3}]}}]}, {"dice": {"seed": 6}}):
        with pytest.raises(ValueError):
            wc.Game.from_state(json.dumps(bad))
    g = wc.Game(1)
    before = g.state()
    for a in ("habitat:forest", "nonsense", "bird:"):
        with pytest.raises(ValueError):
            g.apply(a)
    assert g.state() == before


def test_same_seed_and_answers_same_game():
    a, b = wc.Game(9), wc.Game(9)
    twin = a.copy()
    assert a.play_random(4) == b.play_random(4) == twin.play_random(4)
    assert a.done and a.state() == b.state() == twin.state()
    assert wc.Game(10).state() != wc.Game(9).state()


def test_vocabulary():
    assert len(wc.ANSWERS) == wc.N_ANSWERS == len(set(wc.ANSWERS)) == 249
    assert wc.ANSWERS[-180:] == [bird(b) for b in BIRDS]
