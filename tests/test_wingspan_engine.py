"""Wingspan's rules, on positions worked out by hand.

There is no second engine to compare with, so the expected results here come from
the data README and the rulings, not from running the engine. A test that holds
ruling 12 has ``r12`` in its name; ``test_every_ruling_has_a_test`` keeps the
list complete. What must hold in any game (cards conserved, 26 turns, no dead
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
    a draw takes the top of the deck unasked; seat 1 has nothing unless given.
    ``more``: the seats after it, at a table for more than two."""

    def __init__(self, me=None, opp=None, more=(), **top):
        self.g = wc.Game.from_state(json.dumps({"players": [me or {}, opp or {}, *more], **top}))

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


def test_r65_no_payment_spends_more_than_another_would():
    # fish + any food: a seed for the "any", so two seeds for the fish would only add one
    t = Table({"hand": ["common_merganser"], "food": {"seed": 2, "fish": 2}}).do(bird("common_merganser"))
    seen = set()

    def pay(g):
        if g.current()["kind"] != "pay_food":
            seen.add(tuple(sorted((k, n) for k, n in json.loads(g.state())["players"][0]["food"].items() if n)))
            return
        for a in g.legal():
            h = g.copy()
            h.apply(a)
            pay(h)
    pay(t.g)
    assert seen == {(("seed", 2),), (("fish", 1), ("seed", 1))}
    # invertebrate + fruit: with rodent and fish for the invertebrate, that one can't then help pay for the fruit
    t = Table({"hand": ["great_crested_flycatcher"],
               "food": {"invertebrate": 2, "seed": 1, "fish": 1, "rodent": 1}}).do(bird("great_crested_flycatcher"))
    seen.clear()
    pay(t.g)
    assert seen and all(sum(n for _, n in left) == 2 for left in seen)      # 3 of the 5 foods, never 4


def test_r66_the_mats_own_gain_is_taken():
    t = Table({"board": on(forest=["barred_owl", "blue_jay"])}, dice={"seed": 2, "fish": 2}).do("gain_food")
    assert t.asked == (0, "take_die") and "done" not in t.legal
    t = Table({"board": on(forest=["blue_jay", "barred_owl"])}).do("lay_eggs")
    assert t.asked == (0, "lay_egg") and "done" not in t.legal
    t = Table(tray=["blue_jay", "bushtit"]).do("draw_cards")
    assert t.asked == (0, "draw") and "done" not in t.legal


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


@pytest.mark.parametrize("rnd, places", [(1, [4, 1, 0]), (2, [5, 2, 1]), (3, [6, 3, 2]), (4, [7, 4, 3])])
def test_r53_goal_places_and_ties_with_more_players(rnd, places):
    wet = ["trumpeter_swan", "mallard", "willet", "brant", "anhinga", "sandhill_crane", "canvasback", "king_rail"]

    def points(*counts):
        left = list(wet)
        seats = [{"board": on(wetland=[left.pop() for _ in range(n)]), "turns_left": int(p == 0)}
                 for p, n in enumerate(counts)]
        t = Table(*seats[:2], more=seats[2:], round=rnd, goals=["birds_in_wetland"] * 4, dice={"fish": 5})
        t.do("gain_food", "die:fish")
        return [p["goal_points"][rnd - 1] for p in t.s["players"]]

    first, second, third = places
    assert points(1, 3, 2) == [third, first, second]
    assert points(0, 3, 2, 1) == [0, first, second, third]
    assert points(1, 3, 0, 0) == [second, first, 0, 0]              # nobody third
    assert points(2, 2, 1) == [(first + second) // 2] * 2 + [third]  # two first: no second
    assert points(1, 3, 1) == [(second + third) // 2, first, (second + third) // 2]
    assert points(1, 1, 1) == [sum(places) // 3] * 3
    assert points(1, 1, 1, 1) == [sum(places) // 4] * 4
    assert points(1, 1, 1, 1, 1) == [sum(places) // 5] * 5
    assert points(1, 3, 2, 1) == [third // 2, first, second, third // 2]
    assert points(1, 2, 1, 1) == [(second + third) // 3, first] + [(second + third) // 3] * 2


@pytest.mark.parametrize("n", [3, 4, 5])
def test_r58_turns_go_clockwise_and_the_start_moves_left(n):
    g = wc.Game(17, n_players=n)
    assert g.to_act() == list(range(n))
    while g.current()["kind"].startswith("setup"):
        g.apply(g.legal()[-1])
    order = []
    while not g.done:
        d = g.current()
        if d["kind"] == "turn":
            order.append(d["seat"])
        g.apply("draw_cards" if d["kind"] == "turn" else g.legal()[-1])
    first = order[0]
    want = [(first + r + k) % n for r, turns in enumerate((8, 7, 6, 5)) for k in range(turns * n)]
    assert order == want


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


# ---- using powers ----

def test_r05_right_to_left():
    """The bird on the right hunts first."""
    t = Table({"board": on(forest=["barred_owl", "coopers_hawk"])}, deck=["blue_jay", "mallard"])
    t.do("gain_food", "die:fish", "die:seed")
    assert t.turn_over and t.row("forest", "tucked") == [0, 1]
    assert t.s["discard"] == ["mallard"]


def test_r05_r35_pink_reactions_before_the_next_bird():
    t = Table({"board": on(forest=["barred_owl", "coopers_hawk"])}, {"board": on(forest=["black_vulture"])},
              deck=["blue_jay", "bushtit"])
    t.do("gain_food", "die:fish", "die:seed", "yes")
    assert t.asked == (1, "take_die") and t.row("forest", "tucked") == [0, 1]
    t.do("die:fruit")
    # The vulture is used up, so the owl's hunt needs no question.
    assert t.turn_over and t.row("forest", "tucked") == [1, 1] and t.food(1) == {"fruit": 1}


def test_r01_r62_skipping_a_power():
    # asked, as it takes from the birdfeeder: skipped
    t = Table({"board": on(forest=["great_crested_flycatcher"])}).do("gain_food", "die:fish")
    assert t.legal == ["die:invertebrate", "done"]
    t.do("done")
    assert t.turn_over and t.food() == {"fish": 1}
    # Asked, as the opponent gains too: skipped. A fish for nobody.
    t = Table({"board": on(wetland=["osprey"])}).do("draw_cards")
    assert t.asked == (0, "use_power") and t.legal == ["yes", "no"]
    t.do("no")
    assert t.turn_over and t.food() == t.food(1) == {}
    # Not asked where using it can't be worse: a seed is cached.
    t = Table({"board": on(forest=["juniper_titmouse"])}).do("gain_food", "die:fish")
    assert t.turn_over and t.row("forest", "cached") == [1]
    # Asked only while the opponent has a scavenger that would profit.
    me = {"board": on(forest=["barred_owl"])}
    assert Table(me).do("gain_food", "die:fish").turn_over
    vulture = {"board": on(forest=["black_vulture"])}
    assert Table(me, vulture).do("gain_food", "die:fish").asked == (0, "use_power")
    # Fewest birds, and only the opponent has: not used.
    t = Table({"board": on(forest=["hermit_thrush"])}).do("gain_food", "die:fish")
    assert t.turn_over and t.food(1) == {}


def test_r02_a_cost_is_paid_once_the_power_is_used():
    t = Table({"board": on(grassland=["canada_goose"]), "food": {"seed": 1}}).do("lay_eggs", "done", "yes")
    assert t.turn_over and t.food() == {} and t.row("grassland", "tucked") == [2]


# ---- the 26 effects ----

def test_gain_food_from_birdfeeder():
    t = Table({"board": on(forest=["great_crested_flycatcher"])}).do("gain_food", "die:fish", "die:invertebrate")
    assert t.turn_over and t.food() == {"fish": 1, "invertebrate": 1}
    assert t.dice() == {"seed": 1, "fruit": 1, "rodent": 1}
    # nothing that fits: not asked
    t = Table({"board": on(forest=["great_crested_flycatcher"])}, dice={"fish": 2, "fruit": 1, "rodent": 1})
    t.do("gain_food", "die:rodent")
    assert t.turn_over and t.dice() == {"fish": 2, "fruit": 1}


def test_r13_the_two_food_die():
    t = Table({"board": on(forest=["western_tanager"])}, dice={EITHER: 1, "fish": 1, "fruit": 1})
    t.do("gain_food")
    assert t.legal == ["die:fish", "die:fruit", f"die:{EITHER}:invertebrate", f"die:{EITHER}:seed"]
    t.do("die:fish")
    # the tanager takes invertebrates or fruit
    assert t.legal == ["die:fruit", f"die:{EITHER}:invertebrate", "done"]
    t.do(f"die:{EITHER}:invertebrate")
    assert t.turn_over and t.food() == {"fish": 1, "invertebrate": 1} and t.dice() == {"fruit": 1}


def test_gain_food_and_cache_it():
    for answer, cached, food in (("yes", 1, {"fish": 1}), ("no", 0, {"fish": 1, "seed": 1})):
        t = Table({"board": on(forest=["acorn_woodpecker"])}, dice={"seed": 2, "fish": 1}).do("gain_food", "die:fish")
        assert t.legal == ["die:seed", "reroll", "done"]
        t.do("die:seed")
        assert t.asked == (0, "cache_it") and t.g.current()["bird"] == "acorn_woodpecker"
        t.do(answer)
        assert t.turn_over and t.row("forest", "cached") == [cached] and t.food() == food


def test_r11_gain_all():
    # The flicker takes invertebrates, the two-food die with them.
    t = Table({"hand": ["northern_flicker"], "food": {"fruit": 1}}, dice={"invertebrate": 2, EITHER: 1, "seed": 1})
    t.do(bird("northern_flicker"), "habitat:forest")
    assert t.asked == (0, "take_all") and t.legal == ["yes", "no"]
    t.do("yes")
    assert t.turn_over and t.food() == {"invertebrate": 3} and t.dice() == {"seed": 1}
    # The eagle empties the feeder: it refills, but the power is over.
    eagle = {"hand": ["bald_eagle"], "food": {"fish": 2, "rodent": 1}}
    t = Table(eagle, dice={"fish": 3}).do(bird("bald_eagle"))
    assert t.legal == ["reroll", "yes", "no"]
    t.do("yes")
    assert t.turn_over and t.food() == {"fish": 3} and sum(t.dice().values()) == 5
    # nothing fits and the dice differ: not asked
    t = Table(eagle, dice={"seed": 1, "fruit": 2}).do(bird("bald_eagle"))
    assert t.turn_over and t.food() == {}
    # nothing fits, but all the same: the reroll check comes first
    assert Table(eagle, dice={"seed": 2}).do(bird("bald_eagle")).legal == ["reroll", "no"]


def test_r32_gain_food_from_supply():
    t = Table({"board": on(forest=["blue_gray_gnatcatcher"])}).do("gain_food", "die:fish")
    assert t.turn_over and t.food() == {"fish": 1, "invertebrate": 1} and len(t.dice()) == 4
    t = Table({"hand": ["american_goldfinch"], "food": {"seed": 2}}).do(bird("american_goldfinch"))
    assert t.turn_over and t.food() == {"seed": 3}
    t = Table({"board": on(wetland=["osprey"])}).do("draw_cards", "yes")
    assert t.turn_over and t.food() == t.food(1) == {"fish": 1}


def test_r03_r29_each_player_gains_die():
    t = Table({"board": on(forest=["annas_hummingbird"])}).do("gain_food", "die:fish")
    assert t.asked == (0, "who_first") and t.legal == ["done", "me_first", "opponent_first"]
    t.do("opponent_first")
    assert t.g.current() == {"seat": 1, "kind": "take_die", "bird": "annas_hummingbird", "place": F + "0", "owner": 0, "n": 1}
    assert t.legal == ["die:invertebrate", "die:seed", "die:fruit", "die:rodent", "done"]
    t.do("die:rodent", "die:seed")
    assert t.turn_over and t.food() == {"fish": 1, "seed": 1} and t.food(1) == {"rodent": 1}
    # The opponent may decline, and is not asked again.
    t = Table({"board": on(forest=["annas_hummingbird"])}).do("gain_food", "die:fish", "me_first", "die:seed")
    assert t.asked == (1, "take_die")
    t.do("done")
    assert t.turn_over and t.food(1) == {}


def test_r29_who_takes_a_die_first_among_more():
    t = Table({"board": on(forest=["annas_hummingbird"])}, more=[{}, {}, {}]).do("gain_food", "die:fish")
    assert set(t.legal) == {"done", "me_first", "opponent_first", "opponent2_first", "opponent3_first", "opponent4_first"}
    # from there clockwise; the last die left may be rolled again, or left
    t.do("opponent3_first")
    order = []
    while t.asked[1] == "take_die":
        order.append(t.asked[0])
        t.do(t.legal[0])
    assert order == [3, 4, 0, 1, 2] and t.turn_over
    assert sum(sum(t.food(p).values()) for p in range(5)) == 6


def test_r30_fewest_birds_among_more():
    thrush, two = {"board": on(forest=["hermit_thrush"])}, {"board": on(forest=["blue_jay", "barred_owl"])}
    one = {"board": on(forest=["bushtit"])}
    # seat 2 ties with you, the others have more or fewer
    t = Table(thrush, two, more=[one, {}]).do("gain_food", "die:fish")
    assert t.turn_over          # seat 3 has none: nothing for you, so not used
    t = Table(thrush, two, more=[one]).do("gain_food", "die:fish")
    assert t.asked == (0, "who_first") and set(t.legal) == {"done", "me_first", "opponent2_first"}
    t.do("opponent2_first")
    assert t.asked == (2, "take_die")
    t.do("die:seed")
    assert t.asked == (0, "take_die")
    t.do("done")
    assert t.turn_over and t.food(2) == {"seed": 1} and t.food(1) == {}
    # cards: you first, then clockwise
    t = Table({"board": on(wetland=["common_loon"])}, {"board": on(wetland=["willet"])},
              more=[{"board": on(wetland=["brant"])}], deck=["mallard", "osprey", "bobolink", "killdeer"])
    t.do("draw_cards", "yes")
    assert (t.hand(0), t.hand(1), t.hand(2)) == ({"mallard", "osprey"}, {"bobolink"}, {"killdeer"})


def test_r30_fewest_birds_gain():
    thrush = {"board": on(forest=["hermit_thrush"])}
    # you alone have the fewest
    t = Table(thrush, {"board": on(forest=["blue_jay", "barred_owl"])}).do("gain_food", "die:fish")
    assert t.asked == (0, "take_die") and "done" in t.legal
    t.do("die:rodent")
    assert t.turn_over and t.food() == {"fish": 1, "rodent": 1}
    # a tie: both gain, you say who starts
    t = Table(thrush, {"board": on(forest=["blue_jay"])}).do("gain_food", "die:fish", "me_first", "die:rodent")
    assert t.asked == (1, "take_die") and "die:rodent" not in t.legal
    # cards: a tie, you draw first
    bittern = {"board": on(wetland=["american_bittern"])}
    deck = ["mallard", "osprey", "willet"]
    t = Table(bittern, {"board": on(wetland=["brant"])}, deck=deck).do("draw_cards", "yes")
    assert t.turn_over and t.hand() == {"mallard", "osprey"} and t.hand(1) == {"willet"}
    # Having none counts as fewest, so here only the opponent would gain.
    t = Table(bittern, deck=deck).do("draw_cards")
    assert t.turn_over and t.hand() == {"mallard"} and t.hand(1) == set()


def test_r52_trade_food():
    t = Table({"board": on(wetland=["green_heron"]), "food": {"seed": 1, "fish": 2}}).do("draw_cards")
    assert t.legal == ["food:seed", "food:fish", "done"]
    t.do("food:seed")
    assert t.asked == (0, "gain_food") and t.legal == ["food:invertebrate", "food:fish", "food:fruit", "food:rodent"]
    t.do("food:rodent")
    assert t.turn_over and t.food() == {"fish": 2, "rodent": 1}


def test_cache_from_supply():
    t = Table({"board": on(forest=["mountain_chickadee"])}).do("gain_food", "die:seed")
    assert t.turn_over and t.row("forest", "cached") == [1] and t.food() == {"seed": 1}


def test_r12_roll_dice_cache():
    # all five inside: nothing to roll
    owl = {"board": on(grassland=[eggs("burrowing_owl", 4)])}
    t = Table(owl).do("lay_eggs")
    assert t.turn_over and t.row("grassland", "cached") == [0] and sum(t.s["last_roll"].values()) == 0
    # four outside: at most one rodent, and they stay outside
    seen = set()
    for seed in range(60):
        t = Table(owl, seed=seed, dice={"fruit": 1}).do("lay_eggs")
        roll = t.s["last_roll"]
        assert t.turn_over and sum(roll.values()) == 4 and t.dice() == {"fruit": 1}
        assert t.row("grassland", "cached") == [int(roll["rodent"] > 0)] and t.food() == {}
        seen.add(min(roll["rodent"], 2))
    assert seen == {0, 1, 2}


def test_hunt_deck():
    # the owl needs less than 75 cm: a mallard has 89, the hooded merganser 61
    t = Table({"board": on(forest=["barred_owl"])}, deck=["mallard", "hooded_merganser", "osprey", "willet", "brant"])
    t.do("gain_food", "die:fish")
    assert t.row("forest", "tucked") == [0] and t.s["discard"] == ["mallard"] and t.s["last_hunt"] == "mallard"
    t = Table({"board": on(forest=["barred_owl"])}, deck=["hooded_merganser", "mallard"]).do("gain_food", "die:fish")
    assert t.row("forest", "tucked") == [1] and t.s["discard"] == []
    assert t.s["players"][0]["tucked_seen"] == ["hooded_merganser"]
    # the eagle's limit is 100: the mallard will do
    t = Table({"board": on(wetland=["golden_eagle"])}, deck=["osprey", "mallard"]).do("draw_cards")
    assert t.row("wetland", "tucked") == [1]


def test_r14_tuck_and_draw():
    t = Table({"board": on(wetland=["american_coot"]), "hand": ["osprey"]}, deck=["brant", "willet"], tray=["mallard"])
    t.do("draw_cards", "deck")
    assert t.asked == (0, "tuck") and t.legal == ["done", bird("brant"), bird("osprey")]
    t.do(bird("osprey"))
    assert t.asked == (0, "draw") and t.legal == ["tray:0", "deck"]
    t.do("tray:0")
    assert t.turn_over and t.hand() == {"brant", "mallard"} and t.row("wetland", "tucked") == [1]
    assert t.s["players"][0]["tucked_hand"] == ["osprey"]


def test_r04_tuck_and_lay_here():
    for before, after in ((3, 4), (5, 5)):  # a full nest only loses the egg
        t = Table({"board": on(wetland=[eggs("bushtit", before)]), "hand": ["osprey"]}, deck=["brant"])
        t.do("draw_cards", "done", bird("osprey"))
        assert t.turn_over and t.row("wetland", "eggs") == [after] and t.row("wetland", "tucked") == [1]


def test_tuck_and_lay_anywhere():
    t = Table({"board": on(grassland=[eggs("white_throated_swift", 2)], forest=["blue_jay"]), "hand": ["osprey"]})
    t.do("lay_eggs")  # both eggs fill the jay
    assert t.asked == (0, "tuck") and t.row("forest", "eggs") == [2]
    t = Table({"board": on(grassland=[eggs("white_throated_swift", 0)], forest=[eggs("house_wren", 1)]), "hand": ["osprey"]})
    t.do("lay_eggs", F + "0", F + "0", bird("osprey"))
    assert t.asked == (0, "lay_egg") and t.legal == [F + "0", G + "0"]
    t.do(G + "0")
    assert t.turn_over and t.row("grassland", "eggs") == [1]


def test_tuck_and_gain_food():
    t = Table({"board": on(forest=["pygmy_nuthatch"]), "hand": ["osprey"]}).do("gain_food", "die:fish", "done", bird("osprey"))
    assert t.legal == ["food:invertebrate", "food:seed"]
    t.do("food:seed")
    assert t.turn_over and t.food() == {"fish": 1, "seed": 1}


def test_r06_nothing_to_tuck():
    t = Table({"board": on(grassland=[eggs("bushtit", 5)])}).do("lay_eggs")
    assert t.turn_over and t.row("grassland", "tucked") == [0]
    t = Table({"board": on(forest=["pygmy_nuthatch"])}).do("gain_food", "die:fish")
    assert t.turn_over and t.food() == {"fish": 1}


def test_discard_food_tuck_from_deck():
    goose = {"board": on(wetland=["canada_goose"]), "food": {"seed": 2, "fish": 1}}
    t = Table(goose, deck=["osprey", "willet", "brant"]).do("draw_cards")
    assert t.asked == (0, "use_power")
    t.do("yes")
    assert t.turn_over and t.food() == {"seed": 1, "fish": 1} and t.row("wetland", "tucked") == [2]
    assert set(t.s["players"][0]["tucked_deck"]) == {"willet", "brant"}
    assert Table({**goose, "food": {"fish": 3}}).do("draw_cards").turn_over


def test_r20_tucking_with_one_card_left():
    goose = {"board": on(wetland=["canada_goose"]), "food": {"seed": 1}}
    t = Table(goose, deck=["osprey", "willet"], rest="out").do("draw_cards", "yes")
    assert t.turn_over and t.row("wetland", "tucked") == [1] and t.food() == {}
    # none left: not asked
    t = Table(goose, deck=["osprey"], rest="out").do("draw_cards")
    assert t.turn_over and t.food() == {"seed": 1}


def test_r28_discard_egg_for_food():
    t = Table({"board": on(forest=[eggs("american_crow", 1), eggs("blue_jay", 1)])}).do("gain_food", "die:fish", "die:seed")
    # the jay to the right found no seed left
    assert t.legal == [F + "1", "done"]  # not its own egg
    t.do(F + "1")
    assert t.asked == (0, "gain_food") and len(t.legal) == 5
    t.do("food:rodent")
    assert t.turn_over and t.food() == {"fish": 1, "seed": 1, "rodent": 1} and t.row("forest", "eggs") == [1, 0]
    # a raven gives two, chosen one by one
    t = Table({"board": on(forest=["common_raven"], wetland=[eggs("mallard", 1)])}).do("gain_food", "die:fish")
    t.do(W + "0", "food:rodent", "food:fruit")
    assert t.turn_over and t.food() == {"fish": 1, "rodent": 1, "fruit": 1}
    # only its own egg: no use
    assert Table({"board": on(forest=[eggs("american_crow", 2)])}).do("gain_food", "die:fish").turn_over


def test_r28_discard_egg_for_cards():
    deck = ["osprey", "willet", "brant"]
    t = Table({"board": on(wetland=[eggs("killdeer", 1)])}, deck=deck).do("draw_cards", "done")
    assert t.legal == [W + "0", "done"]  # its own egg will do
    t.do(W + "0")
    assert t.turn_over and t.hand() == set(deck) and t.row("wetland", "eggs") == [0]


def test_draw_cards():
    t = Table({"hand": ["carolina_wren"], "food": {"fruit": 1}}, deck=["osprey", "willet"]).do(bird("carolina_wren"))
    assert t.turn_over and t.hand() == {"osprey", "willet"}


def test_r15_one_card_at_a_time():
    t = Table({"hand": ["carolina_wren"], "food": {"fruit": 1}}, deck=["osprey", "willet"], tray=["brant"])
    t.do(bird("carolina_wren"), "deck")
    assert t.hand() == {"osprey"} and t.asked == (0, "draw") and t.legal == ["tray:0", "deck"]


def test_r21_r22_discard_at_the_end_of_the_turn():
    """Two such birds: 2 + 2 + 1 cards drawn, then 2 discarded from the whole hand, and
    only then is the tray refilled."""
    me = {"board": on(wetland=["black_tern", "common_yellowthroat"]), "hand": ["bushtit"]}
    t = Table(me, deck=["osprey", "willet", "brant", "anhinga", "blue_jay", "mallard"])
    t.do("draw_cards")
    # two birds give 2 cards, then 2 for the yellowthroat and 1 for the tern
    assert t.asked == (0, "discard_card") and t.g.current()["n"] == 2
    assert t.hand() == {"bushtit", "osprey", "willet", "brant", "anhinga", "blue_jay"}
    assert t.s["tray"] == [None] * 3
    t.do(bird("bushtit"), bird("anhinga"))
    assert t.turn_over and t.s["tray"][0] == "mallard" and set(t.s["discard"]) == {"bushtit", "anhinga"}


def test_r21_an_empty_hand_discards_nothing():
    # The tern draws one card, the swallows then tuck all three.
    row = ["barn_swallow", "tree_swallow", "purple_martin", "black_tern"]
    t = Table({"board": on(wetland=row)}, deck=["osprey", "willet", "brant"], rest="out")
    t.do("draw_cards", bird("osprey"), bird("willet"), bird("brant"))
    assert t.turn_over and t.row("wetland", "tucked") == [1, 1, 1, 0] and t.s["discard"] == []
    # With no card to draw, the tern asks for none back.
    t = Table({"board": on(wetland=["black_tern"]), "hand": ["osprey"]}, rest="out").do("draw_cards")
    assert t.turn_over and t.hand() == {"osprey"}


def test_r31_all_players_draw():
    t = Table({"board": on(wetland=["purple_gallinule"])}, deck=["osprey", "willet", "brant"], tray=["mallard"])
    t.do("draw_cards", "tray:0", "yes")
    # both from the deck, you first
    assert t.turn_over and t.hand() == {"mallard", "osprey"} and t.hand(1) == {"willet"}


def test_r23_draft_cards():
    t = Table({"hand": ["american_oystercatcher"], "food": {"invertebrate": 2}}, deck=["osprey", "willet"], tray=["brant"])
    t.do(bird("american_oystercatcher"), "yes", "deck")
    assert t.asked == (0, "draw") and t.s["draft"] == ["osprey"]
    t.do("tray:0")
    assert t.asked == (0, "draft_pick") and set(t.legal) == {bird(b) for b in ("osprey", "willet", "brant")}
    # until you pick, the opponent has only seen the card from the tray
    assert {"osprey", "willet"} <= set(t.g.unseen_by(1)) and "brant" not in t.g.unseen_by(1)
    t.do(bird("osprey"))
    assert t.asked == (1, "draft_pick") and set(t.legal) == {bird("willet"), bird("brant")}
    t.do(bird("willet"))
    assert t.turn_over and t.hand() == {"osprey", "brant"} and t.hand(1) == {"willet"}
    # each knows what the other can't have hidden
    assert "osprey" in t.g.unseen_by(1) and "brant" not in t.g.unseen_by(1) and "willet" not in t.g.unseen_by(0)


def test_r23_draft_among_more():
    t = Table({"hand": ["american_oystercatcher"], "food": {"invertebrate": 2}}, more=[{}, {}],
              deck=["osprey", "willet", "mallard", "bobolink"], tray=["brant"])
    t.do(bird("american_oystercatcher"), "yes", "tray:0")       # then only the deck is left
    assert t.asked == (0, "draft_pick") and len(t.legal) == 5         # one more than players
    hidden = {"osprey", "willet", "mallard", "bobolink"}
    t.do(bird("bobolink"))
    # whose turn it is sees what is left; those after still only know the tray's card
    left = hidden - {"bobolink"}
    assert t.asked == (1, "draft_pick") and set(t.legal) == {bird(b) for b in left | {"brant"}}
    assert not left & set(t.g.unseen_by(1)) and "bobolink" in t.g.unseen_by(1)
    for p in (2, 3):
        assert hidden <= set(t.g.unseen_by(p)) and "brant" not in t.g.unseen_by(p)
    t.do(bird("osprey"), bird("brant"))
    assert t.asked == (3, "draft_pick") and set(t.legal) == {bird("willet"), bird("mallard")}
    t.do(bird("mallard"))
    assert t.turn_over
    assert [t.hand(p) for p in range(4)] == [{"bobolink", "willet"}, {"osprey"}, {"brant"}, {"mallard"}]
    # everyone saw the last two cards go; seat 0 saw the osprey but seat 3 didn't, so it counts as unseen
    for p in range(4):
        unseen = set(t.g.unseen_by(p))
        assert not unseen & {"willet", "mallard", "brant"}
        assert ("osprey" in unseen) == (p != 1) and ("bobolink" in unseen) == (p != 0)


def test_r16_draw_tray():
    deck = ["osprey", "willet", "anhinga"]
    t = Table({"hand": ["brant"], "food": {"seed": 1, "fish": 1}}, tray=["mallard", None, "bushtit"], deck=deck)
    t.do(bird("brant"))
    assert t.turn_over and t.hand() == {"mallard", "bushtit"} and t.s["tray"] == deck


def test_r16_the_tray_refills_after_the_turn():
    t = Table({"board": on(wetland=["trumpeter_swan", "mallard"])}, tray=["osprey", "brant", "willet"], deck=["bushtit"])
    t.do("draw_cards", "tray:1")
    assert t.legal == ["tray:0", "tray:2", "deck"]
    t.do("tray:0")
    assert t.legal == ["tray:2", "deck"]  # the mallard's card
    t.do("deck")
    assert t.turn_over and t.s["tray"][2] == "willet" and None not in t.s["tray"]


def test_draw_bonus_cards():
    t = Table({"hand": ["atlantic_puffin"], "food": {"fish": 3}, "bonus": ["falconer"]}, bonus_deck=["ecologist", "historian"])
    t.do(bird("atlantic_puffin"))
    assert t.asked == (0, "keep_bonus") and t.legal == ["bonus:ecologist", "bonus:historian"]
    t.do("bonus:historian")
    me = t.s["players"][0]
    assert t.turn_over and me["bonus"] == ["falconer", "historian"] and t.s["bonus_discard"] == ["ecologist"]
    assert set(me["bonus_seen"]) == {"falconer", "historian", "ecologist"}


def test_lay_egg():
    t = Table({"board": on(grassland=[eggs("bairds_sparrow", 1)], forest=["house_wren"])}).do("lay_eggs", F + "0", F + "0")
    assert t.asked == (0, "lay_egg") and t.legal == [F + "0", G + "0"]
    t.do(G + "0")
    assert t.turn_over and t.row("grassland", "eggs") == [2] and t.row("forest", "eggs") == [2]
    # on itself, with no question
    t = Table({"board": on(forest=["mourning_dove"])}).do("gain_food", "die:fish")
    assert t.turn_over and t.row("forest", "eggs") == [1]


def test_r24_eggs_without_room_are_lost():
    t = Table({"board": on(grassland=["american_goldfinch"], wetland=[eggs("osprey", 2)])}).do("lay_eggs")
    assert t.turn_over and t.row("grassland", "eggs") == [2]
    t = Table({"board": on(grassland=[eggs("american_goldfinch", 2)])}).do("lay_eggs")
    assert t.turn_over and t.row("grassland", "eggs") == [3]
    t = Table({"board": on(forest=[eggs("mourning_dove", 5)])}).do("gain_food", "die:fish")
    assert t.turn_over and t.row("forest", "eggs") == [5]


def test_r25_r27_lay_egg_on_each():
    board = on(forest=["house_wren", eggs("carolina_chickadee", 3), "bushtit", "blue_jay"])  # cavity, full, star, bowl
    t = Table({"board": board, "hand": ["ash_throated_flycatcher"], "food": {"invertebrate": 2, "fruit": 1}})
    t.do(bird("ash_throated_flycatcher"))
    assert t.turn_over and t.row("forest", "eggs") == [1, 3, 1, 0] and t.row("grassland", "eggs") == [1]


def test_r26_all_players_lay_egg():
    me = {"board": on(grassland=[eggs("lazuli_bunting", 1)], forest=["blue_jay", "bushtit", "house_wren"])}
    opp = {"board": on(forest=["hooded_warbler", "carolina_wren"], wetland=["black_tern"])}
    t = Table(me, opp).do("lay_eggs", F + "2", F + "2", "yes")
    assert t.asked == (0, "lay_egg") and t.legal == [F + "0", F + "1", G + "0"]  # bowl or star
    t.do(F + "0")
    assert t.legal == [F + "1", G + "0"]  # another bird
    t.do(G + "0")
    assert t.asked == (1, "lay_egg") and t.legal == [F + "0", W + "0"]
    assert t.g.current()["bird"] == "lazuli_bunting" and t.g.current()["owner"] == 0
    t.do(W + "0")
    assert t.turn_over and t.row("wetland", "eggs", 1) == [1] and t.row("forest", "eggs", 1) == [0, 0]
    # the opponent has no such nest: no question
    t = Table({"board": on(grassland=[eggs("lazuli_bunting", 0)])}, {"board": on(forest=["carolina_wren"])}).do("lay_eggs")
    assert t.turn_over and t.row("grassland", "eggs") == [3]


def test_r48_play_another_bird():
    """A chain of three in one turn, each paying its food and the egg cost of its column."""
    me = {"hand": ["downy_woodpecker", "red_eyed_vireo", "blue_jay", "mallard"],
          "food": {"seed": 3, "fruit": 2}, "board": on(wetland=[eggs("osprey", 2)])}
    t = Table(me).do(bird("downy_woodpecker"), "food:seed")
    # only birds for the forest
    assert t.asked == (0, "play_another") and t.legal == ["done", bird("blue_jay"), bird("red_eyed_vireo")]
    t.do(bird("red_eyed_vireo"), "food:fruit")
    assert t.legal == ["done", bird("blue_jay")]
    t.do(bird("blue_jay"))
    while t.asked == (0, "pay_food"):
        t.do(t.legal[0])
    assert t.turn_over and t.row("forest") == ["downy_woodpecker", "red_eyed_vireo", "blue_jay"]
    assert t.row("wetland", "eggs") == [0] and t.s["players"][0]["turns_left"] == 7
    # it can be declined, and isn't offered without the egg
    me["board"] = on(wetland=["osprey"])
    assert Table(me).do(bird("downy_woodpecker"), "food:seed").turn_over


def test_r49_house_wren_plays_in_its_own_habitat():
    t = Table({"hand": ["house_wren", "bobolink", "blue_jay"], "food": {"invertebrate": 2, "seed": 2},
               "board": on(wetland=[eggs("osprey", 2)])})
    t.do(bird("house_wren"), "habitat:grassland")
    while t.asked == (0, "pay_food"):
        t.do("food:invertebrate")
    assert t.asked == (0, "play_another") and t.legal == ["done", bird("bobolink")]


def test_r44_r46_move():
    chat = ("yellow_breasted_chat", {"eggs": 2})
    row = [eggs("blue_grosbeak", 1), chat]
    t = Table({"board": on(forest=row, wetland=["mallard"])}).do("gain_food", "die:fish", "die:seed")
    assert t.asked == (0, "move") and t.legal == ["habitat:grassland", "habitat:wetland", "done"]
    t.do("habitat:wetland")
    assert t.row("wetland") == ["mallard", "yellow_breasted_chat"] and t.row("wetland", "eggs") == [0, 2]
    # the forest goes on; the grosbeak is now the last bird there, and alone
    assert t.asked == (0, "move") and t.g.current()["bird"] == "blue_grosbeak"
    t.do("habitat:grassland")
    assert t.turn_over and t.row("forest") == [] and t.row("grassland", "eggs") == [1]


def test_r44_when_a_bird_cannot_move():
    # something to its right
    t = Table({"board": on(forest=["song_sparrow", "hooded_warbler"])}).do("gain_food", "die:fish", "die:seed")
    assert t.turn_over
    full = ["american_woodcock", "blue_winged_warbler", "american_robin", "bushtit", "wild_turkey"]
    t = Table({"board": on(forest=["song_sparrow"], grassland=full)}).do("gain_food", "die:fish")
    assert t.legal == ["habitat:wetland", "done"]


def test_r41_repeat_power():
    # catbird on the right of the owl: the owl hunts twice, and the cards go under the owl
    t = Table({"board": on(forest=["barred_owl", "gray_catbird"])}, deck=["blue_jay", "bushtit"])
    t.do("gain_food", "die:fish", "die:seed")
    assert t.asked == (0, "repeat") and t.legal == [F + "0", "done"]
    t.do(F + "0")
    assert t.turn_over and t.row("forest", "tucked") == [2, 0]
    # on its left, after the chickadee has cached once
    t = Table({"board": on(forest=["gray_catbird", "mountain_chickadee"])}).do("gain_food", "die:fish", "die:seed", F + "1")
    assert t.turn_over and t.row("forest", "cached") == [0, 2]
    # A power chosen to be repeated isn't asked about again: a fish for each player.
    t = Table({"board": on(wetland=["osprey", "gray_catbird"])}).do("draw_cards", W + "0", "no")
    assert t.turn_over and t.food() == t.food(1) == {"fish": 1}


def test_r42_a_repeating_bird_is_not_repeated():
    t = Table({"board": on(forest=["gray_catbird", "northern_mockingbird"])}).do("gain_food", "die:fish", "die:seed")
    assert t.turn_over
    t = Table({"board": on(forest=["gray_catbird", "northern_mockingbird", "juniper_titmouse"])})
    t.do("gain_food", "die:fish", "die:seed")
    assert t.legal == [F + "2", "done"]


def test_r43_repeating_a_predator():
    """The merganser repeats predators only, and the success counts for the opponent's magpie."""
    me = {"board": on(wetland=["hooded_merganser", "mallard", "golden_eagle"])}
    opp = {"board": on(grassland=["black_billed_magpie"])}
    t = Table(me, opp, deck=["osprey", "willet", "brant", "anhinga", "blue_jay"])
    # Drawn: osprey, willet. The eagle's hunt finds the brant (114 cm): no success.
    t.do("draw_cards", "yes")
    # the mallard has drawn the anhinga
    assert t.asked == (0, "repeat") and t.legal == [W + "2", "done"]
    t.do(W + "2")
    assert t.asked == (1, "take_die") and t.row("wetland", "tucked") == [0, 0, 1]
    t.do("die:rodent")
    assert t.turn_over and t.food(1) == {"rodent": 1}


def test_r47_moving_and_repeating():
    # The sparrow moves away, so the catbird has nothing to repeat.
    t = Table({"board": on(forest=["gray_catbird", "song_sparrow"])}).do("gain_food", "die:fish", "die:seed", "habitat:wetland")
    assert t.turn_over
    # It stayed: it can be repeated, moves itself, and the catbird stays.
    t = Table({"board": on(forest=["gray_catbird", "song_sparrow"])}).do("gain_food", "die:fish", "die:seed", "done", F + "1")
    assert t.asked == (0, "move") and t.legal == ["habitat:grassland", "habitat:wetland"]
    t.do("habitat:wetland")
    assert t.turn_over and t.row("forest") == ["gray_catbird"] and t.row("wetland") == ["song_sparrow"]
    # With the catbird to its right it isn't rightmost.
    t = Table({"board": on(forest=["song_sparrow", "gray_catbird"])}).do("gain_food", "die:fish", "die:seed")
    assert t.turn_over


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


def test_r09_reroll_during_powers():
    # "if available" with nothing that fits
    t = Table({"board": on(forest=["great_crested_flycatcher"])}, dice={"fish": 2, "rodent": 1}).do("gain_food", "die:rodent")
    assert t.legal == ["reroll", "done"]
    # and for the opponent's gain in your turn
    t = Table({"board": on(forest=["annas_hummingbird"])}, dice={"fish": 2, "rodent": 1})
    t.do("gain_food", "die:rodent", "opponent_first")
    assert t.asked == (1, "take_die") and t.legal == ["die:fish", "reroll", "done"]


def test_r10_the_last_die_refills_the_feeder_at_once():
    # so the owl has no dice outside to roll
    t = Table({"board": on(forest=["eastern_screech_owl"])}, dice={"seed": 1}).do("gain_food", "die:seed")
    assert t.turn_over and sum(t.dice().values()) == 5
    assert sum(t.s["last_roll"].values()) == 0 and t.row("forest", "cached") == [0]


# ---- the deck ----

def test_r17_an_empty_deck_is_reshuffled():
    old = ["osprey", "willet", "brant"]
    t = Table({"board": on(wetland=["trumpeter_swan", "roseate_spoonbill"])}, deck=["mallard"], discard=old, rest="out")
    t.do("draw_cards")
    s = t.s
    # The mallard, then one of the old discards; the other two go to the tray.
    assert t.turn_over and "mallard" in t.hand() and len(t.hand() & set(old)) == 1
    assert s["discard"] == s["deck"] == [] and len([c for c in s["tray"] if c]) == 2


def test_r17_the_bonus_deck_is_reshuffled():
    rest = ["anatomist", "backyard_birder", "bird_counter", "bird_feeder", "breeding_manager", "cartographer",
            "enclosure_builder", "falconer", "fishery_manager", "food_web_expert", "forester", "historian",
            "large_bird_specialist", "nest_box_builder", "omnivore_expert", "oologist", "passerine_specialist",
            "photographer", "platform_builder", "prairie_manager", "rodentologist", "visionary_leader",
            "viticulturalist", "wetland_scientist", "wildlife_gardener"]
    t = Table({"hand": ["atlantic_puffin"], "food": {"fish": 3}}, bonus_discard=rest).do(bird("atlantic_puffin"))
    assert "bonus:ecologist" in t.legal and len(t.legal) == 2
    t.do("bonus:ecologist")
    assert len(t.s["bonus_deck"]) == 24 and len(t.s["bonus_discard"]) == 1


def test_r18_r19_no_cards_at_all():
    t = Table({"board": on(wetland=[eggs("purple_gallinule", 1)])}, rest="out").do("draw_cards")
    assert t.turn_over and t.hand() == set()
    # the hunt fails, and the vulture gets nothing
    t = Table({"board": on(forest=["barred_owl"])}, {"board": on(forest=["black_vulture"])}, rest="out")
    t.do("gain_food", "die:fish")
    assert t.turn_over and t.row("forest", "tucked") == [0]
    t = Table({"board": on(wetland=["american_coot"]), "hand": ["osprey"]}, rest="out").do("draw_cards", bird("osprey"))
    assert t.turn_over and t.hand() == set() and t.row("wetland", "tucked") == [1]


# ---- pink powers ----

def test_r34_r38_pink_lay_eggs():
    cowbird = {"board": on(grassland=["bronzed_cowbird"], forest=["blue_jay", "bushtit", "house_wren"])}
    t = Table({"board": on(grassland=[eggs("bairds_sparrow", 0)], wetland=["house_finch"])}, cowbird)
    t.do("lay_eggs", W + "0", W + "0")
    # after the mat's eggs, before the sparrow's; a bowl or star nest
    assert t.asked == (1, "lay_egg") and t.legal == [F + "0", F + "1"]
    assert t.g.current()["bird"] == "bronzed_cowbird" and t.g.current()["owner"] == 1
    t.do(F + "1")
    assert t.asked == (0, "lay_egg") and t.row("forest", "eggs", 1) == [0, 1, 0]
    # A power that lays is not the action.
    t = Table({"board": on(forest=["mourning_dove"])}, cowbird).do("gain_food", "die:fish")
    assert t.turn_over and t.row("forest", "eggs", 1) == [0, 0, 0]
    # not on itself: the avocet has a ground nest, and is the only one
    t = Table({"board": on(wetland=["house_finch"])}, {"board": on(wetland=["american_avocet"])}).do("lay_eggs")
    assert t.turn_over and t.row("wetland", "eggs", 1) == [0]
    # nor with a cavity nest
    t = Table({}, {"board": on(wetland=["barrows_goldeneye"], forest=["house_wren", "blue_jay"])}).do("lay_eggs")
    assert t.turn_over and t.row("forest", "eggs", 1) == [1, 0] and t.row("wetland", "eggs", 1) == [0]


def test_r38_pink_gain_food():
    shrike = {"board": on(grassland=["loggerhead_shrike"])}
    t = Table({}, shrike).do("gain_food", "die:rodent")
    assert t.turn_over and t.row("grassland", "cached", 1) == [1] and t.food(1) == {}
    t = Table({}, shrike).do("gain_food", "die:fish")
    assert t.row("grassland", "cached", 1) == [0]
    # the food bought with a card is part of the action
    me = {"board": on(forest=["american_redstart"]), "hand": ["osprey"]}
    t = Table(me, shrike).do("gain_food", "die:fish", bird("osprey"), "die:rodent")
    assert t.row("grassland", "cached", 1) == [1]
    # the redstart's rodent is not
    t = Table(me, shrike).do("gain_food", "die:fish", "done", "die:rodent")
    assert t.turn_over and t.row("grassland", "cached", 1) == [0]


def test_r39_r63_pink_bird_played():
    kingbird = {"board": on(forest=["eastern_kingbird"])}
    t = Table({"hand": ["red_crossbill"], "food": {"seed": 2}}, kingbird).do(bird("red_crossbill"))
    assert t.turn_over and t.food(1) == {"invertebrate": 1}
    # another habitat
    t = Table({"hand": ["mallard"], "food": {"seed": 1}}, kingbird).do(bird("mallard"))
    assert t.turn_over and t.food(1) == {}
    # moving in is not playing
    t = Table({"board": on(wetland=["song_sparrow"])}, kingbird).do("draw_cards", "habitat:forest")
    assert t.turn_over and t.food(1) == {}
    # Through a power it is, and the reaction comes before the new bird's own power.
    lark = {"board": on(grassland=["horned_lark"]), "hand": ["osprey", "willet"]}
    t = Table({"hand": ["american_goldfinch"], "food": {"seed": 2}}, lark).do(bird("american_goldfinch"))
    assert t.asked == (1, "tuck") and t.food() == {}
    t.do(bird("willet"))
    assert t.turn_over and t.food() == {"seed": 3} and t.row("grassland", "tucked", 1) == [1] and t.hand(1) == {"osprey"}
    # a kingfisher on the second bird of a chain
    me = {"hand": ["great_egret", "mallard"], "food": {"fish": 2, "rodent": 1, "seed": 1}, "board": on(forest=[eggs("house_wren", 1)])}
    t = Table(me, {"board": on(wetland=["belted_kingfisher"])}).do(bird("great_egret"))
    while t.asked == (0, "pay_food"):
        t.do("yes" if "yes" in t.legal else t.legal[0])
    assert t.food(1) == {"fish": 1}
    t.do(bird("mallard"))
    assert t.turn_over and t.food(1) == {"fish": 1}  # once a turn


def test_r36_r40_scavengers():
    """All three react to one success, left to right, forest first."""
    opp = {"board": on(forest=["black_vulture"], grassland=["black_billed_magpie"], wetland=["turkey_vulture"])}
    t = Table({"board": on(forest=["barred_owl"])}, opp, deck=["blue_jay"]).do("gain_food", "die:fish", "yes")
    birds = []
    for d in ("die:rodent", "die:fruit", "done"):
        assert t.asked == (1, "take_die")
        birds.append(t.g.current()["bird"])
        t.do(d)
    assert birds == ["black_vulture", "black_billed_magpie", "turkey_vulture"]
    assert t.turn_over and t.food(1) == {"rodent": 1, "fruit": 1}
    # a failed hunt sets off nothing
    t = Table({"board": on(forest=["barred_owl"])}, opp, deck=["mallard"]).do("gain_food", "die:fish", "yes")
    assert t.turn_over
    # caching is a success too
    seen = set()
    for seed in range(20):
        t = Table({"board": on(forest=["american_kestrel"])}, opp, dice={"fish": 1, "seed": 1}, seed=seed)
        t.do("gain_food", "die:fish", "yes")
        cached = t.row("forest", "cached") == [1]
        assert t.asked == ((1, "take_die") if cached else (1, "turn"))
        seen.add(cached)
    assert seen == {True, False}


def test_r37_pink_powers_of_several_players():
    """One player after another from the active player's left, each once between their turns."""
    black, turkey = ({"board": on(forest=[b])} for b in ("black_vulture", "turkey_vulture"))
    t = Table({"board": on(forest=["barred_owl"])}, black, more=[{}, turkey], deck=["blue_jay"])
    t.do("gain_food", "die:fish", "yes")
    assert t.asked == (1, "take_die") and t.g.current()["owner"] == 1
    t.do("die:seed")
    assert t.asked == (3, "take_die") and t.g.current()["bird"] == "turkey_vulture"
    t.do("die:rodent")
    assert t.turn_over and (t.food(1), t.food(2), t.food(3)) == ({"seed": 1}, {}, {"rodent": 1})
    # used up until its owner's next turn, whoever sets it off
    bowls = {"board": on(forest=["hooded_warbler", "house_finch"], grassland=["brown_headed_cowbird"])}
    t = Table({"board": on(forest=["mallard"])}, {"board": on(forest=["willet"])}, more=[bowls])
    t.do("lay_eggs")
    assert t.asked == (2, "lay_egg")
    t.do(F + "1")
    assert t.asked == (1, "turn") and t.row("forest", "eggs", 2) == [0, 1]
    t.do("lay_eggs")
    assert t.asked == (2, "turn") and t.row("forest", "eggs", 2) == [0, 1]


def test_r26_r31_r32_everyone_gains_among_more():
    t = Table({"board": on(wetland=["osprey"])}, more=[{}, {}, {}]).do("draw_cards", "yes")
    assert t.turn_over and all(t.food(p) == {"fish": 1} for p in range(5))
    t = Table({"board": on(wetland=["purple_gallinule"])}, more=[{}],
              deck=["mallard", "osprey", "willet", "brant", "bobolink"]).do("draw_cards", "yes")
    assert t.turn_over and [t.hand(p) for p in range(3)] == [{"mallard", "osprey"}, {"willet"}, {"brant"}]
    bowls = {"board": on(forest=["hooded_warbler", "house_finch"])}
    t = Table({"board": on(grassland=["lazuli_bunting"])}, {}, more=[bowls, {"board": on(forest=["black_tern"])}]).do("lay_eggs", "yes")
    assert t.asked == (2, "lay_egg") and t.legal == [F + "0", F + "1"]
    t.do(F + "1")
    assert t.turn_over and t.row("forest", "eggs", 2) == [0, 1] and t.row("forest", "eggs", 3) == [1]


def test_r33_r64_once_between_turns():
    opp = {"board": on(forest=["black_vulture"])}
    me = {"board": on(forest=["barred_owl", "coopers_hawk", "red_shouldered_hawk"])}
    t = Table(me, opp, deck=["blue_jay", "bushtit", "bobolink"], dice={"seed": 2, "fish": 3})
    t.do("gain_food", "die:seed", "die:fish", "yes")
    # declining the first success doesn't use the power up
    t.do("done", "yes", "die:fish")
    assert t.turn_over and t.food(1) == {"fish": 1} and t.row("forest", "tucked") == [1, 1, 1]
    # rerolling for it does, even if no die is taken then
    t = Table(me, opp, deck=["blue_jay", "bushtit", "bobolink"], dice={"seed": 1, "fish": 3})
    t.do("gain_food", "die:seed", "die:fish", "yes", "reroll", "done")
    assert t.turn_over and t.food(1) == {} and t.row("forest", "tucked") == [1, 1, 1]
    # ready again once the owner's turn begins
    assert t.row("forest", "used", 1) == [False]
    # never on its owner's own turn
    t = Table({"board": on(forest=["black_vulture", "barred_owl"])}, deck=["blue_jay"]).do("gain_food", "die:seed", "die:fish")
    assert t.turn_over and t.row("forest", "tucked") == [0, 1]
    # still after its owner's last turn
    t = Table({"turns_left": 1, "board": on(forest=["barred_owl"])}, {**opp, "turns_left": 0}, deck=["blue_jay"], round=4)
    t.do("gain_food", "die:fish", "yes")
    assert t.asked == (1, "take_die")


# ---- what players can see ----

def test_r60_r61_what_a_seat_cannot_see():
    opp = {"hand": ["osprey", "willet", "brant"], "shown": ["brant"], "board": on(wetland=[("mallard", {"tucked": 2})]),
           "tucked_seen": ["bushtit"], "tucked_hand": ["bobolink"]}
    t = Table({"hand": ["blue_jay"]}, opp, tray=["anhinga"], discard=["horned_lark"], deck=["killdeer"])
    hidden = set(t.g.unseen_by(0))
    assert {"osprey", "willet", "bobolink", "killdeer"} <= hidden
    assert not hidden & {"brant", "mallard", "bushtit", "blue_jay", "anhinga", "horned_lark"}
    assert "blue_jay" in t.g.unseen_by(1) and "osprey" not in t.g.unseen_by(1)


def test_r61_cards_from_the_tray_stay_known():
    t = Table({}, {"hand": ["bushtit"]}, tray=["osprey", "brant", "willet"], deck=["mallard"]).do("draw_cards", "tray:0")
    assert "osprey" not in t.g.unseen_by(1) and t.s["players"][0]["shown"] == ["osprey"]
    t = Table({}, tray=["osprey", "brant", "willet"], deck=["mallard"]).do("draw_cards", "deck")
    assert "mallard" in t.g.unseen_by(1) and t.s["players"][0]["shown"] == []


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
    assert len(wc.ANSWERS) == wc.N_ANSWERS == len(set(wc.ANSWERS)) == 252
    assert [wc.action_dim(n) for n in wc.PLAYER_COUNTS] == [249, 250, 251, 252]
    assert wc.ANSWERS[249:] == ["opponent2_first", "opponent3_first", "opponent4_first"]
    assert wc.ANSWERS[69:249] == [bird(b) for b in BIRDS]


# Rulings with nothing for the engine to do.
NO_TEST = {
    45: "every bird that can move has all three habitats on its card",
    59: "food is public: for the view and the table",
}


def test_every_ruling_has_a_test():
    text = (ROOT / "docs" / "wingspan-rulings.md").read_text(encoding="utf-8")
    rulings = {int(n) for n in re.findall(r"^\| (\d+) \|", text, re.M)}
    tested = {int(n) for name in globals() if name.startswith("test_") for n in re.findall(r"_r(\d+)", name)}
    assert rulings == set(range(1, max(rulings) + 1))
    assert tested | set(NO_TEST) == rulings and not tested & set(NO_TEST)
    movers = [b for b in BIRDS.values() if (b["power"] or {}).get("effect") == "move_if_rightmost"]
    assert all(b["habitats"] == list(HABITATS) for b in movers)
