"""Write docs/wingspan-card-checklist.md: every Wingspan card in readable form.

    python scripts/wingspan_checklist.py

The powers are described from the structured data in our own words, so a
wrong effect or parameter shows up as a wrong sentence. The file is for a
person to compare with the real cards.
"""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "tabletop_rl" / "games" / "wingspan" / "data"
OUT = ROOT / "docs" / "wingspan-card-checklist.md"

WHEN = {"brown": "Row use", "white": "On play", "pink": "Opponent's turn"}
FOODS = 5


def load(name: str):
    return json.loads((DATA / name).read_text(encoding="utf-8"))


def plural(n: int, word: str) -> str:
    return f"{n} {word}" + ("" if n == 1 else "s")


def either(foods: list[str]) -> str:
    return "food of any type" if len(foods) == FOODS else " or ".join(foods)


def cost(food: dict) -> str:
    if "any" in food:
        return "one of: " + ", ".join(food["any"])
    parts = [f"{n} {'any food' if f == 'wild' else f}" for f, n in food["all"].items()]
    return " + ".join(parts) or "free"


def power_text(p: dict | None) -> str:
    """One bird's power as a sentence."""
    if p is None:
        return "No power"
    e = p["effect"]
    if e == "gain_food_from_birdfeeder":
        if p["count"] == "all":
            s = f"take every {either(p['food'])} die in the birdfeeder"
        else:
            s = f"if the birdfeeder has {either(p['food'])}, take {p['count']} such die"
        s += "; it may be cached here" if p["may_cache"] else ""
    elif e == "gain_food_from_supply":
        who = "each player takes" if p["who"] == "all" else "take"
        s = f"{who} from the supply: {p['count']} {either(p['food'])}"
    elif e == "each_player_gains_die":
        s = "each player takes one die from the birdfeeder; you pick who starts"
    elif e == "fewest_birds_gain":
        what = "one die from the birdfeeder" if p["gain"] == "die" else "one card"
        s = f"whoever has the fewest {p['habitat']} birds (all who tie) gets {what}"
    elif e == "trade_food":
        s = f"swap {p['count']} of your food for a different type"
    elif e == "cache_from_supply":
        s = f"cache {p['count']} {p['food']} here from the supply"
    elif e == "roll_dice_cache":
        s = f"roll the dice that are outside the birdfeeder; with at least one {p['food']}, cache 1 {p['food']} here"
    elif e == "hunt_deck":
        s = f"turn over the top card of the deck; a wingspan under {p['wingspan_below']} cm is tucked here, otherwise it is discarded"
    elif e == "tuck_from_hand":
        then = {
            "draw_card": "draw 1 card",
            "lay_egg_on_this": "you may lay 1 egg here",
            "lay_egg_on_any": "lay 1 egg on any of your birds",
            "gain_food": f"take 1 {either(p.get('food', []))} from the supply",
        }[p["then"]]
        s = f"tuck a card from your hand here; if you did, {then}"
    elif e == "discard_food_tuck_from_deck":
        s = f"pay 1 {p['food']} to tuck {p['count']} cards from the deck here"
    elif e == "discard_egg":
        src = "another bird of yours" if p["source"] == "other_birds" else "any of your birds"
        what = plural(p["count"], "card") if p["gain"] == "cards" else f"{p['count']} food of your choice from the supply"
        s = f"remove 1 egg from {src} to get {what}"
    elif e == "draw_cards":
        s = f"draw {plural(p['count'], 'card')}"
        if p["discard_at_end_of_turn"]:
            s += f", and discard {p['discard_at_end_of_turn']} from your hand when your turn ends"
    elif e == "all_players_draw":
        s = f"each player draws {plural(p['count'], 'card')} from the deck"
    elif e == "draft_cards":
        s = f"draw one card per player and {p['extra']} more; each player in turn takes one, you first, and you also get what is left"
    elif e == "draw_tray":
        s = "take all the cards in the face-up tray"
    elif e == "draw_bonus_cards":
        s = f"look at {p['draw']} new bonus cards; {p['keep']} of them is yours"
    elif e == "lay_egg":
        where = "any of your birds" if p["on"] == "any" else "this bird"
        s = f"lay {plural(p['count'], 'egg')} on {where}"
    elif e == "lay_egg_on_each":
        s = f"lay {plural(p['count'], 'egg')} on every {p['nest']}-nest bird you have"
    elif e == "all_players_lay_egg":
        s = f"each player lays 1 egg on a {p['nest']}-nest bird; you may lay {p['extra_for_you']} more on a different one"
    elif e == "play_another_bird":
        where = "same habitat as this one" if p["habitat"] == "same" else p["habitat"]
        s = f"play one more bird, in the {where}, at its usual cost"
    elif e == "move_if_rightmost":
        s = "if nothing is to its right in the row, this bird may move to another habitat"
    elif e == "repeat_power":
        kind = "brown" if p["kind"] == "brown" else "predator"
        s = f"another bird in this row uses its {kind} power again"
    elif e == "pink_predator_success":
        s = "a predator power works for them: take 1 die from the birdfeeder"
    elif e == "pink_lay_eggs":
        s = f"they choose the egg action: lay {plural(p['count'], 'egg')} on a {p['nest']}-nest bird of yours other than this one"
    elif e == "pink_gain_food":
        s = f"they choose the food action and it gives them {p['food']}: cache {p['count']} {p['food']} here from the supply"
    elif e == "pink_bird_played":
        then = "tuck a card from your hand here" if p["then"] == "tuck_from_hand" else f"take 1 {either(p['food'])} from the supply"
        s = f"they play a bird in the {p['habitat']}: {then}"
    else:
        raise ValueError(f"no wording for effect {e!r}")
    return f"{WHEN[p['color']]} ({p['color']}): {s}."


def condition_text(c: dict) -> str:
    return {
        "tag": lambda: {
            "body_part": "a body part in its name",
            "color": "a colour in its name",
            "geography": "a place word in its name",
            "predator": "the predator symbol",
            "flocking": "the flocking symbol",
        }[c["tag"]],
        "name_contains": lambda: f"\"{c['text']}\" in its name",
        "food_includes": lambda: f"{'the any-food symbol' if c['food'] == 'wild' else c['food']} in its cost",
        "food_only": lambda: f"only {c['food']} in its cost",
        "habitat_only": lambda: f"the {c['habitat']} as its only habitat",
        "nest": lambda: f"a {c['nest']} nest (or star)",
        "points_below": lambda: f"fewer than {c['points']} points",
        "wingspan_above": lambda: f"wingspan over {c['wingspan']} cm",
        "wingspan_at_most": lambda: f"wingspan of {c['wingspan']} cm or less",
        "eggs_at_least": lambda: f"{c['eggs']} or more eggs on it at the end",
        "fewest_birds_habitat": lambda: "a place in your emptiest habitat",
        "cards_in_hand": lambda: "(counts the cards left in your hand)",
    }[c["type"]]()


def scoring_text(s: dict) -> str:
    if s["type"] == "per_bird":
        return f"{s['points']} per bird"
    return "; ".join(f"{t['min']}+: {t['points']}" for t in s["tiers"])


def goal_text(c: dict) -> str:
    if c["type"] == "egg_sets":
        return "sets of eggs, one egg from each habitat to a set"
    if c["type"] == "birds_with_eggs":
        return f"{c['nest']}-nest (or star) birds with an egg on them"
    if c["type"] == "birds":
        return f"birds in the {c['habitat']}" if "habitat" in c else "all birds on the mat"
    return f"eggs in the {c['habitat']}" if "habitat" in c else f"eggs on {c['nest']}-nest (or star) birds"


def build() -> str:
    birds, bonus, goals = load("birds.json"), load("bonus_cards.json"), load("goals.json")
    out = [
        "# Wingspan card checklist",
        "",
        "Written by `scripts/wingspan_checklist.py` from `tabletop_rl/games/wingspan/data`; don't edit it by hand.",
        "The powers are in our own words. Compare each line with the real card, and see",
        "`wingspan-card-discrepancies.md` for the cards worth checking first.",
        "",
        f"## Birds ({len(birds)})",
        "",
    ]
    for b in birds:
        size = f"{b['wingspan']} cm" if b["wingspan"] is not None else "flightless"
        nest = f"{b['nest']} nest" if b["nest"] != "none" else "no nest"
        out.append(f"- [ ] **{b['name']}**: {', '.join(b['habitats'])}; food {cost(b['food'])}; "
                   f"{plural(b['points'], 'point')}; {nest}; {plural(b['eggs'], 'egg')}; {size}"
                   + (f"; tags {', '.join(b['tags'])}" if b["tags"] else "") + "  ")
        out.append(f"  {power_text(b['power'])}")
    out += ["", f"## Bonus cards ({len(bonus)})", "",
            "| Done | Card | A bird counts if it has | Points | Birds of 180 (of 170) | Printed % |", "|---|---|---|---|---|---|"]
    for c in bonus:
        n = "-" if c["qualifying_birds"] is None else f"{c['qualifying_birds']} ({c['qualifying_birds_original']})"
        pct = c["printed_percent"] or "-"
        out.append(f"| [ ] | {c['name']} | {condition_text(c['condition'])} | {scoring_text(c['scoring'])} | {n} | {pct} |")
    by_id = {g["id"]: g for g in goals["goals"]}
    out += ["", f"## End-of-round goals ({len(by_id)}, on {len(by_id) // 2} tiles)", "",
            "| Done | One side counts | Other side counts |", "|---|---|---|"]
    seen: set[str] = set()
    for g in goals["goals"]:
        if g["id"] not in seen:
            other = by_id[g["tile_with"]]
            seen |= {g["id"], other["id"]}
            out.append(f"| [ ] | {goal_text(g['count'])} | {goal_text(other['count'])} |")
    out += ["", "## Goal points, two players", "",
            "| Round | First | Second | Each, if tied for first |", "|---|---|---|---|"]
    out += [f"| {r['round']} | {r['first']} | {r['second']} | {r['tied_first']} |" for r in goals["two_player_scores"]]
    return "\n".join(out) + "\n"


if __name__ == "__main__":
    OUT.write_text(build(), encoding="utf-8", newline="\n")
    print(f"wrote {OUT}")
