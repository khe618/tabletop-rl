"""The Wingspan card data: shape, ranges, and counts that don't come from the
data itself (the printed percentages, the published deck sizes)."""

from __future__ import annotations

import json
import re
import runpy
from collections import Counter
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "tabletop_rl" / "games" / "wingspan" / "data"

BIRDS = json.loads((DATA / "birds.json").read_text(encoding="utf-8"))
BONUS = json.loads((DATA / "bonus_cards.json").read_text(encoding="utf-8"))
GOALS = json.loads((DATA / "goals.json").read_text(encoding="utf-8"))
README = (DATA / "README.md").read_text(encoding="utf-8")

HABITATS = ("forest", "grassland", "wetland")
FOODS = ("invertebrate", "seed", "fish", "fruit", "rodent")
NESTS = ("platform", "bowl", "cavity", "ground")
TAGS = {"predator", "flocking", "body_part", "color", "geography", "optional", "new"}
OPTIONAL = {"Common Raven", "Chihuahuan Raven", "Franklin's Gull", "Killdeer"}
NEW = {
    "American Redstart", "Black-Chinned Hummingbird", "Brant", "Broad-Winged Hawk", "Canvasback",
    "Painted Whitestart", "Red-Breasted Merganser", "Scaled Quail", "Vaux's Swift", "White-Throated Swift",
}

# effect -> its parameters, each with a check
_food = FOODS.__contains__
_foods = lambda v: bool(v) and len(set(v)) == len(v) and set(v) <= set(FOODS)
_nest = NESTS.__contains__
_habitat = HABITATS.__contains__
_small = lambda v: v in (1, 2, 3)
EFFECTS = {
    "gain_food_from_birdfeeder": {"food": _foods, "count": lambda v: v in (1, "all"), "may_cache": lambda v: isinstance(v, bool)},
    "gain_food_from_supply": {"food": _foods, "count": _small, "who": ("you", "all").__contains__},
    "each_player_gains_die": {},
    "fewest_birds_gain": {"habitat": _habitat, "gain": ("die", "card").__contains__},
    "trade_food": {"count": _small},
    "cache_from_supply": {"food": _food, "count": _small},
    "roll_dice_cache": {"food": _food},
    "hunt_deck": {"wingspan_below": (50, 75, 100).__contains__},
    "tuck_from_hand": {"then": ("draw_card", "lay_egg_on_this", "lay_egg_on_any", "gain_food").__contains__},
    "discard_food_tuck_from_deck": {"food": _food, "count": _small},
    "discard_egg": {"source": ("other_birds", "any_bird").__contains__, "gain": ("food", "cards").__contains__, "count": _small},
    "draw_cards": {"count": _small, "discard_at_end_of_turn": (0, 1).__contains__},
    "all_players_draw": {"count": _small},
    "draft_cards": {"extra": _small},
    "draw_tray": {},
    "draw_bonus_cards": {"draw": _small, "keep": _small},
    "lay_egg": {"on": ("any", "this").__contains__, "count": _small},
    "lay_egg_on_each": {"nest": _nest, "count": _small},
    "all_players_lay_egg": {"nest": _nest, "extra_for_you": _small},
    "play_another_bird": {"habitat": (*HABITATS, "same").__contains__},
    "move_if_rightmost": {},
    "repeat_power": {"kind": ("brown", "predator").__contains__},
    "pink_predator_success": {"gain": ("die",).__contains__, "count": _small},
    "pink_lay_eggs": {"nest": _nest, "count": _small},
    "pink_gain_food": {"food": _food, "count": _small},
    "pink_bird_played": {"habitat": _habitat, "then": ("gain_food", "tuck_from_hand").__contains__},
}
WHITE = {"draw_bonus_cards", "play_another_bird", "lay_egg_on_each", "draft_cards", "draw_tray"}
WHITE_OR_BROWN = {"draw_cards", "gain_food_from_supply", "gain_food_from_birdfeeder"}
STATE_ONLY = {"ecologist", "oologist", "visionary_leader"}


def by_name(name: str) -> dict:
    return next(b for b in BIRDS if b["name"] == name)


def foods_in_cost(bird: dict) -> set[str]:
    return set(bird["food"].get("any") or bird["food"]["all"])


def qualifies(bird: dict, c: dict) -> bool:
    """Whether a bird can count for a bonus-card condition (for eggs: has room)."""
    return {
        "tag": lambda: c["tag"] in bird["tags"],
        "name_contains": lambda: c["text"] in bird["name"],
        "food_includes": lambda: c["food"] in foods_in_cost(bird),
        "food_only": lambda: foods_in_cost(bird) == {c["food"]},
        "habitat_only": lambda: bird["habitats"] == [c["habitat"]],
        "nest": lambda: bird["nest"] in (c["nest"], "star"),
        "points_below": lambda: bird["points"] < c["points"],
        "wingspan_above": lambda: bird["wingspan"] > c["wingspan"],
        "wingspan_at_most": lambda: bird["wingspan"] <= c["wingspan"],
        "eggs_at_least": lambda: bird["eggs"] >= c["eggs"],
    }[c["type"]]()


def test_counts_and_unique_ids():
    assert (len(BIRDS), len(BONUS), len(GOALS["goals"])) == (180, 26, 16)
    for rows in (BIRDS, BONUS, GOALS["goals"]):
        ids = [r["id"] for r in rows]
        assert len(set(ids)) == len(ids)
        assert all(re.fullmatch(r"[a-z][a-z0-9_]*", i) for i in ids)
    for rows in (BIRDS, BONUS):
        assert len({r["name"] for r in rows}) == len(rows)
        for r in rows:
            assert r["id"] == re.sub(r"[^a-z0-9]+", "_", r["name"].lower().replace("'", ""))


@pytest.mark.parametrize("bird", BIRDS, ids=lambda b: b["id"])
def test_bird_shape(bird):
    assert list(bird) == ["id", "name", "habitats", "food", "points", "nest", "eggs", "wingspan", "tags", "power"]
    assert bird["habitats"] and bird["habitats"] == [h for h in HABITATS if h in bird["habitats"]]
    assert bird["nest"] in (*NESTS, "star", "none")
    assert 0 <= bird["points"] <= 9 and 0 <= bird["eggs"] <= 6
    assert (bird["eggs"] == 0) == (bird["nest"] == "none")
    assert 8 <= bird["wingspan"] <= 300
    assert set(bird["tags"]) <= TAGS and len(set(bird["tags"])) == len(bird["tags"])

    food = bird["food"]
    assert len(food) == 1
    if "any" in food:
        assert 2 <= len(food["any"]) <= 3 and set(food["any"]) <= set(FOODS)
    else:
        assert set(food["all"]) <= {*FOODS, "wild"}
        assert all(n in (1, 2, 3) for n in food["all"].values()) and sum(food["all"].values()) <= 3


@pytest.mark.parametrize("bird", [b for b in BIRDS if b["power"]], ids=lambda b: b["id"])
def test_power_shape(bird):
    params = dict(bird["power"])
    color, effect = params.pop("color"), params.pop("effect")
    spec = dict(EFFECTS[effect])
    if params.get("then") == "gain_food":
        spec["food"] = _foods
    assert set(params) == set(spec)
    for key, ok in spec.items():
        assert ok(params[key]), (key, params[key])

    if effect.startswith("pink_"):
        assert color == "pink"
    elif effect in WHITE:
        assert color == "white"
    else:
        assert color in (("white", "brown") if effect in WHITE_OR_BROWN else ("brown",))

    # The printed symbols go with the kind of power.
    assert ("predator" in bird["tags"]) == (effect in ("hunt_deck", "roll_dice_cache"))
    tucks = effect in ("tuck_from_hand", "discard_food_tuck_from_deck") or params.get("then") == "tuck_from_hand"
    assert ("flocking" in bird["tags"]) == tucks


def test_a_power_that_names_a_habitat_fits_the_bird():
    for b in BIRDS:
        if b["power"] and b["power"]["effect"] == "play_another_bird" and b["power"]["habitat"] != "same":
            assert b["habitats"] == [b["power"]["habitat"]], b["name"]


def test_deck_make_up():
    colors = Counter(b["power"]["color"] if b["power"] else None for b in BIRDS)
    assert colors == {"brown": 125, "white": 37, "pink": 12, None: 6}
    # The first 170 birds hold equal numbers of the four nests.
    nests = Counter(b["nest"] for b in BIRDS if "new" not in b["tags"])
    assert nests == {"platform": 38, "bowl": 38, "cavity": 38, "ground": 38, "star": 16, "none": 2}


def test_optional_and_new_tags():
    assert {b["name"] for b in BIRDS if "optional" in b["tags"]} == OPTIONAL
    assert {b["name"] for b in BIRDS if "new" in b["tags"]} == NEW


def test_readme_documents_every_effect_with_its_count():
    counts = Counter(b["power"]["effect"] for b in BIRDS if b["power"])
    assert set(counts) == set(EFFECTS)
    documented = {m[1]: int(m[2]) for m in re.finditer(r"^\| `(\w+)` \| (\d+) \|", README, re.M)}
    assert documented == dict(counts)


def test_readme_documents_fields_tags_and_conditions():
    for word in [*BIRDS[0], *BONUS[0], *TAGS, *(c["condition"]["type"] for c in BONUS), *(g["count"]["type"] for g in GOALS["goals"])]:
        assert f"`{word}`" in README, word


@pytest.mark.parametrize("card", BONUS, ids=lambda c: c["id"])
def test_bonus_card(card):
    scoring = card["scoring"]
    if scoring["type"] == "per_bird":
        assert scoring["points"] in (1, 2)
    else:
        low, high = scoring["tiers"]
        assert low["min"] < high["min"] and low["points"] < high["points"]

    if card["id"] in STATE_ONLY:
        assert card["qualifying_birds"] is None and card["printed_percent"] is None
        return
    birds = [b for b in BIRDS if qualifies(b, card["condition"])]
    assert card["qualifying_birds"] == len(birds)
    assert card["qualifying_birds_original"] == sum("new" not in b["tags"] for b in birds)


# The cards print what share of the deck qualifies, out of the original 170
# birds (Stonemaier Games, rules page, comment 49779). These don't round to the
# printed number; docs/wingspan-card-discrepancies.md goes through each.
OFF_FROM_PRINT = {
    "anatomist": 39, "cartographer": 37, "large_bird_specialist": 57, "prairie_manager": 31,
    "enclosure_builder": 54, "nest_box_builder": 54, "platform_builder": 54, "wildlife_gardener": 54,
}


def test_bonus_counts_match_the_printed_percentages():
    off = {}
    for c in BONUS:
        if c["printed_percent"] is None:
            continue
        percent = 100 * c["qualifying_birds_original"] / 170
        assert abs(percent - c["printed_percent"]) < 1.5, c["name"]
        if round(percent) != c["printed_percent"]:
            off[c["id"]] = c["qualifying_birds_original"]
    assert off == OFF_FROM_PRINT


def test_name_tags_are_not_plain_substrings():
    # Official rulings: "Burrowing" hides a wing, "Barred" a red; the others do count.
    assert "body_part" not in by_name("Burrowing Owl")["tags"]
    assert "body_part" not in by_name("Horned Lark")["tags"]
    assert "body_part" not in by_name("American Redstart")["tags"]
    assert "color" not in by_name("Barred Owl")["tags"]
    assert "body_part" in by_name("Canvasback")["tags"]
    assert "body_part" in by_name("Blue Grosbeak")["tags"]
    assert "body_part" in by_name("Loggerhead Shrike")["tags"]
    assert "color" in by_name("American Redstart")["tags"]
    assert "geography" in by_name("Greater Prairie-Chicken")["tags"]
    assert "geography" not in by_name("Wood Stork")["tags"]
    assert "geography" not in by_name("Wild Turkey")["tags"]


def test_goal_tiles():
    goals = {g["id"]: g for g in GOALS["goals"]}
    for g in goals.values():
        other = goals[g["tile_with"]]
        assert other is not g and other["tile_with"] == g["id"]
    counts = [g["count"] for g in goals.values()]
    for h in HABITATS:
        assert {"type": "birds", "habitat": h} in counts and {"type": "eggs", "habitat": h} in counts
    for n in NESTS:
        assert {"type": "birds_with_eggs", "nest": n} in counts and {"type": "eggs", "nest": n} in counts
    assert {"type": "birds"} in counts and {"type": "egg_sets"} in counts


def test_goal_scores():
    rows = GOALS["two_player_scores"]
    assert [(r["round"], r["first"], r["second"]) for r in rows] == [(1, 4, 1), (2, 5, 2), (3, 6, 3), (4, 7, 4)]
    assert all(r["tied_first"] == (r["first"] + r["second"]) // 2 for r in rows)


def test_checklist_is_up_to_date():
    build = runpy.run_path(str(ROOT / "scripts" / "wingspan_checklist.py"))["build"]
    text = (ROOT / "docs" / "wingspan-card-checklist.md").read_text(encoding="utf-8")
    assert text == build(), "run scripts/wingspan_checklist.py"
    assert all(f"**{b['name']}**" in text for b in BIRDS)
