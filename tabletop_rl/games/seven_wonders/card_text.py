"""Plain-English card and wonder-stage text for the 7 Wonders UI.

Two registers, both generated from the engine's effect vocabulary
(``engine/cards.py`` ``EFFECT_SCHEMA``) so every card in ``cards.json`` and
every stage in ``wonders.json`` reads the way the engine plays it:

- ``effects_label(effects)``: a short caption printed on the card face under
  the effect icons ("+1 Wood", "Wood / Clay", "3 VP", "Trade: raw materials
  1 coin (left & right)");
- ``effect_sentences(effects)``: full sentences for the hover / tap tooltip
  and the rules page.

``label`` raises ``KeyError`` for an effect type it does not know, so a new
effect kind cannot silently render as an empty caption (tests/test_card_text.py
renders every card and stage).
"""

from __future__ import annotations

from collections import Counter
from typing import Iterable, Sequence

from tabletop_rl.games.seven_wonders.engine.cards import Cost, Effect

COLOR_LABEL = {
    "brown": "raw material", "grey": "manufactured good", "blue": "civilian",
    "yellow": "commercial", "red": "military", "green": "science", "purple": "guild",
}
COLOR_SHORT = {  # the colour word players use for each card type
    "brown": "brown", "grey": "grey", "blue": "blue", "yellow": "yellow",
    "red": "red", "green": "green", "purple": "purple",
}
RAW = ("wood", "stone", "clay", "ore")
RARE = ("glass", "papyrus", "loom")
RAW_NAMES = "wood, stone, clay and ore"
RARE_NAMES = "glass, papyrus and loom"

_SCOPE_SHORT = {"self": "yours", "neighbors": "neighbours",
                "self_and_neighbors": "you & neighbours"}
_SCOPE_LONG = {
    "self": "in your city",
    "neighbors": "in your two neighbours' cities",
    "self_and_neighbors": "in your city and in both neighbours' cities",
}


def _cap(s: str) -> str:
    return s[:1].upper() + s[1:]


def _plural(n: int, word: str, many: str | None = None) -> str:
    return f"{n} {word}" if n == 1 else f"{n} {many or word + 's'}"


def _of_short(of: str | Sequence[str]) -> str:
    if isinstance(of, str):
        of = [of]
    if list(of) == ["wonder_stages"]:
        return "wonder stage"
    return ", ".join(COLOR_SHORT.get(o, o) for o in of) + " card"


def _of_long(of: str) -> str:
    if of == "wonder_stages":
        return "wonder stage built"
    return f"{COLOR_SHORT.get(of, of)} ({COLOR_LABEL.get(of, of)}) card"


def _dirs(directions: Sequence[str]) -> str:
    d = set(directions)
    return "left & right" if d == {"left", "right"} else next(iter(d))


# --------------------------------------------------------------------------- #
# Short labels (card face)
# --------------------------------------------------------------------------- #
def effect_label(e: Effect) -> str:
    t = e.type
    if t == "produce":
        if set(e.resources) == set(RAW) and len(e.resources) == 4:
            s = "Any raw material"
        elif set(e.resources) == set(RARE) and len(e.resources) == 3:
            s = "Any manufactured good"
        else:
            s = " / ".join(_cap(r) for r in e.resources)
        if len(e.resources) == 1:
            s = f"+1 {s}"
        return s if e.tradable else f"{s} (yours only)"
    if t == "vp":
        return f"{e.n} VP"
    if t == "coins":
        return f"+{_plural(e.n, 'coin')}"
    if t == "shields":
        return f"+{_plural(e.n, 'Shield')}"
    if t == "science":
        return _cap(e.symbol)
    if t == "science_choice":
        return "Any science symbol"
    if t == "trade_discount":
        kinds = "raw materials" if e.kinds == "common" else "manufactured goods"
        return f"Trade: {kinds} 1 coin ({_dirs(e.directions)})"
    if t == "coins_per":
        return f"{_plural(e.n, 'coin')} per {_of_short(e.of)} ({_SCOPE_SHORT[e.scope]})"
    if t == "vp_per":
        return f"{e.n} VP per {_of_short(e.of)} ({_SCOPE_SHORT[e.scope]})"
    if t == "decorators":
        return "7 VP if your wonder is complete"
    if t == "play_seventh_card":
        return "Play your 7th card"
    if t == "build_from_discard":
        return "Build from the discard, free"
    if t == "free_first_of_each_color":
        return "First card of each colour free"
    if t == "free_first_of_age":
        return "First card of each Age free"
    if t == "free_last_of_age":
        return "Last card of each Age free"
    raise KeyError(f"no label for effect type {t!r}")


def effects_label(effects: Iterable[Effect]) -> str:
    """One caption for a card's or stage's effects, merging the groups that
    read as one thing (two identical productions, coins + VP per the same
    cards, one VP rate over several colours)."""
    effects = list(effects)
    if not effects:
        return "No effect"
    # Sawmill & co: the same single resource twice
    singles = [e for e in effects if e.type == "produce" and len(e.resources) == 1]
    if len(singles) == len(effects) > 1:
        c = Counter(e.resources[0] for e in singles)
        return " + ".join(f"+{k} {_cap(r)}" for r, k in c.items())
    cp = [e for e in effects if e.type == "coins_per"]
    vp = [e for e in effects if e.type == "vp_per"]
    if len(cp) == 1 and len(vp) == 1 and len(effects) == 2 \
            and cp[0].of == vp[0].of and cp[0].scope == vp[0].scope:
        return (f"{_plural(cp[0].n, 'coin')} now + {vp[0].n} VP per "
                f"{_of_short(cp[0].of)} ({_SCOPE_SHORT[cp[0].scope]})")
    if len(vp) == len(effects) > 1 and len({(e.n, e.scope) for e in vp}) == 1:
        return f"{vp[0].n} VP per {_of_short([e.of for e in vp])} ({_SCOPE_SHORT[vp[0].scope]})"
    return " + ".join(effect_label(e) for e in effects)


# --------------------------------------------------------------------------- #
# Sentences (tooltip, rules page)
# --------------------------------------------------------------------------- #
def effect_sentence(e: Effect) -> str:
    t = e.type
    if t == "produce":
        res = e.resources
        if len(res) == 1:
            s = f"Produces 1 {res[0]} every turn."
        else:
            s = f"Produces 1 of {', '.join(res[:-1])} or {res[-1]} every turn (you pick each time)."
        return s + (" Neighbours may buy it from you." if e.tradable
                    else " For you only: neighbours can't buy it.")
    if t == "vp":
        return f"Worth {e.n} victory points at the end of the game."
    if t == "coins":
        return f"Take {_plural(e.n, 'coin')} from the bank when you build it."
    if t == "shields":
        return (f"Adds {_plural(e.n, 'shield')} to your military strength, compared with each "
                "neighbour at the end of every Age.")
    if t == "science":
        return (f"One {e.symbol} science symbol. Science scores each set of 3 different symbols "
                "(7 VP) plus, for each symbol, its count squared.")
    if t == "science_choice":
        return ("Counts as any one science symbol (compass, gear or tablet), chosen at the end "
                "to score the most.")
    if t == "trade_discount":
        kinds = f"raw materials ({RAW_NAMES})" if e.kinds == "common" else f"manufactured goods ({RARE_NAMES})"
        who = ("either neighbour" if set(e.directions) == {"left", "right"}
               else f"your {e.directions[0]} neighbour")
        return f"From now on you buy {kinds} from {who} for 1 coin instead of 2."
    if t == "coins_per":
        return (f"When built, take {_plural(e.n, 'coin')} for each {_of_long(e.of)} "
                f"{_SCOPE_LONG[e.scope]}.")
    if t == "vp_per":
        return f"At the end, {e.n} VP for each {_of_long(e.of)} {_SCOPE_LONG[e.scope]}."
    if t == "decorators":
        return "At the end, 7 VP if every stage of your wonder is built."
    if t == "play_seventh_card":
        return ("At the end of each Age you may play your seventh (last) card instead of "
                "discarding it: build it, use it for a stage, or discard it for 3 coins.")
    if t == "build_from_discard":
        return ("At the end of the turn this stage is built, build one card of your choice from "
                "the discard pile for free (including cards discarded that turn).")
    if t == "free_first_of_each_color":
        return ("Build the first card of each colour you don't have yet for free "
                "(once per colour).")
    if t == "free_first_of_age":
        return "Build the first card of each Age (turn 1) for free."
    if t == "free_last_of_age":
        return "Build the last card of each Age (turn 6) for free."
    raise KeyError(f"no sentence for effect type {t!r}")


def effect_sentences(effects: Iterable[Effect]) -> list[str]:
    effects = list(effects)
    singles = [e for e in effects if e.type == "produce" and len(e.resources) == 1]
    if len(singles) == len(effects) > 1 and len({e.resources[0] for e in singles}) == 1:
        r = singles[0].resources[0]
        return [f"Produces {len(singles)} {r} every turn. Neighbours may buy them from you."]
    return [effect_sentence(e) for e in effects] or ["No effect."]


def cost_sentence(cost: Cost) -> str:
    parts = []
    if cost.coin:
        parts.append(_plural(cost.coin, "coin"))
    for r, n in cost.resources().items():
        parts.append(f"{n} {r}")
    if not parts:
        return "Free to build."
    s = parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + " and " + parts[-1]
    return f"Costs {s}."
