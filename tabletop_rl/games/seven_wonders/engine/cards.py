"""Card and wonder data: loading, validation and Age-deck building.

The data lives in ``tabletop_rl/games/seven_wonders/engine/data/cards.json`` and ``wonders.json``
(7 Wonders 2nd edition, base game). Everything here is immutable; the engine
refers to cards by object or by ``Card.id``.

Effect vocabulary (closed set, see the phase-1 plan):

- ``produce``         resources: [..] (len > 1 means "one of"), tradable: bool
- ``vp`` / ``coins`` / ``shields``   n: int
- ``science``         symbol: compass | gear | tablet
- ``science_choice``  (any one symbol, chosen at end of game)
- ``trade_discount``  kinds: common | rare, directions: [left, right]
- ``coins_per`` / ``vp_per``  of: <colour> | wonder_stages,
                      scope: self | neighbors | self_and_neighbors, n: int
- ``decorators``      7 VP if the wonder is complete
- wonder-only flags:  ``play_seventh_card``, ``build_from_discard``,
                      ``free_first_of_each_color``, ``free_first_of_age``,
                      ``free_last_of_age``
"""

from __future__ import annotations

import json
import random
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

DATA_DIR = Path(__file__).parent / "data"

COMMON = ("wood", "stone", "clay", "ore")
RARE = ("glass", "loom", "papyrus")
RESOURCES = COMMON + RARE
COST_KEYS = ("coin",) + RESOURCES
COLORS = ("brown", "grey", "blue", "yellow", "red", "green", "purple")
SCIENCE_SYMBOLS = ("compass", "gear", "tablet")
SCOPES = ("self", "neighbors", "self_and_neighbors")
DIRECTIONS = ("left", "right")
SIDES = ("day", "night")
AGES = (1, 2, 3)
MIN_PLAYERS, MAX_PLAYERS = 3, 7

WONDER_ONLY_EFFECTS = frozenset({
    "play_seventh_card", "build_from_discard", "free_first_of_each_color",
    "free_first_of_age", "free_last_of_age",
})

# effect type -> required parameter names (no other keys allowed)
EFFECT_SCHEMA: dict[str, tuple[str, ...]] = {
    "produce": ("resources", "tradable"),
    "vp": ("n",),
    "coins": ("n",),
    "shields": ("n",),
    "science": ("symbol",),
    "science_choice": (),
    "trade_discount": ("kinds", "directions"),
    "coins_per": ("of", "scope", "n"),
    "vp_per": ("of", "scope", "n"),
    "decorators": (),
    **{t: () for t in WONDER_ONLY_EFFECTS},
}
EFFECT_TYPES = frozenset(EFFECT_SCHEMA)

CARD_KEYS = ("id", "name", "age", "color", "min_players", "cost", "chain_in",
             "chain_out", "effects", "verified", "source")
STAGE_KEYS = ("cost", "effects", "verified", "source")


class CardDataError(ValueError):
    """Raised when card or wonder data does not match the schema."""


# --------------------------------------------------------------------------- #
# Data classes
# --------------------------------------------------------------------------- #
@dataclass(frozen=True, slots=True)
class Cost:
    coin: int = 0
    wood: int = 0
    stone: int = 0
    clay: int = 0
    ore: int = 0
    glass: int = 0
    loom: int = 0
    papyrus: int = 0

    def resources(self) -> dict[str, int]:
        """Resource part of the cost (no coins), only non-zero entries."""
        return {r: getattr(self, r) for r in RESOURCES if getattr(self, r)}

    @property
    def is_free(self) -> bool:
        return self.coin == 0 and not self.resources()


@dataclass(frozen=True, slots=True)
class Effect:
    type: str
    resources: tuple[str, ...] = ()
    tradable: bool = False
    n: int = 0
    symbol: str | None = None
    kinds: str | None = None
    directions: tuple[str, ...] = ()
    of: str | None = None
    scope: str | None = None


@dataclass(frozen=True, slots=True)
class Card:
    id: str
    name: str
    age: int
    color: str
    min_players: tuple[int, ...]  # one entry per physical copy
    cost: Cost
    chain_in: tuple[str, ...]
    chain_out: tuple[str, ...]
    effects: tuple[Effect, ...]
    verified: bool
    source: str

    def copies(self, n_players: int) -> int:
        """Number of physical copies of this card used with ``n_players``."""
        return sum(1 for m in self.min_players if m <= n_players)


@dataclass(frozen=True, slots=True)
class WonderStage:
    cost: Cost
    effects: tuple[Effect, ...]
    verified: bool
    source: str


@dataclass(frozen=True, slots=True)
class WonderSide:
    wonder_id: str
    name: str
    side: str  # "day" | "night"
    resource: str  # starting resource (tradable)
    stages: tuple[WonderStage, ...]


@dataclass(frozen=True, slots=True)
class Wonder:
    id: str
    name: str
    day: WonderSide
    night: WonderSide

    def side(self, side: str) -> WonderSide:
        if side not in SIDES:
            raise ValueError(f"side must be one of {SIDES}, got {side!r}")
        return self.day if side == "day" else self.night


# --------------------------------------------------------------------------- #
# Validation / parsing
# --------------------------------------------------------------------------- #
def _fail(where: str, msg: str) -> None:
    raise CardDataError(f"{where}: {msg}")


def _check_keys(where: str, d: Any, required: Sequence[str]) -> None:
    if not isinstance(d, dict):
        _fail(where, f"expected an object, got {type(d).__name__}")
    missing = [k for k in required if k not in d]
    extra = [k for k in d if k not in required]
    if missing:
        _fail(where, f"missing key(s) {missing}")
    if extra:
        _fail(where, f"unknown key(s) {extra}")


def _pos_int(where: str, v: Any, *, allow_zero: bool = False) -> int:
    if not isinstance(v, int) or isinstance(v, bool) or v < (0 if allow_zero else 1):
        _fail(where, f"expected a {'non-negative' if allow_zero else 'positive'} integer, got {v!r}")
    return v


def _str_list(where: str, v: Any) -> tuple[str, ...]:
    if not isinstance(v, list) or not all(isinstance(s, str) and s for s in v):
        _fail(where, f"expected a list of non-empty strings, got {v!r}")
    return tuple(v)


def parse_cost(where: str, d: Any) -> Cost:
    if not isinstance(d, dict):
        _fail(where, f"cost must be an object, got {d!r}")
    for k, v in d.items():
        if k not in COST_KEYS:
            _fail(where, f"unknown cost key {k!r} (allowed: {COST_KEYS})")
        _pos_int(f"{where}.{k}", v)
    return Cost(**d)


def parse_effect(where: str, d: Any, *, allow_wonder_only: bool) -> Effect:
    if not isinstance(d, dict) or "type" not in d:
        _fail(where, f"effect must be an object with a 'type', got {d!r}")
    t = d["type"]
    if t not in EFFECT_SCHEMA:
        _fail(where, f"unknown effect type {t!r} (vocabulary: {sorted(EFFECT_TYPES)})")
    if t in WONDER_ONLY_EFFECTS and not allow_wonder_only:
        _fail(where, f"effect {t!r} is only allowed on wonder stages")
    params = {k: v for k, v in d.items() if k != "type"}
    _check_keys(f"{where} ({t})", params, EFFECT_SCHEMA[t])
    w = f"{where} ({t})"
    kw: dict[str, Any] = {}
    if t == "produce":
        res = _str_list(f"{w}.resources", params["resources"])
        if not res or any(r not in RESOURCES for r in res):
            _fail(w, f"resources must be a non-empty list from {RESOURCES}, got {list(res)}")
        if not isinstance(params["tradable"], bool):
            _fail(w, "tradable must be a boolean")
        kw = {"resources": res, "tradable": params["tradable"]}
    elif t in ("vp", "coins", "shields"):
        kw = {"n": _pos_int(f"{w}.n", params["n"])}
    elif t == "science":
        if params["symbol"] not in SCIENCE_SYMBOLS:
            _fail(w, f"symbol must be one of {SCIENCE_SYMBOLS}, got {params['symbol']!r}")
        kw = {"symbol": params["symbol"]}
    elif t == "trade_discount":
        if params["kinds"] not in ("common", "rare"):
            _fail(w, f"kinds must be 'common' or 'rare', got {params['kinds']!r}")
        dirs = _str_list(f"{w}.directions", params["directions"])
        if not dirs or any(x not in DIRECTIONS for x in dirs) or len(set(dirs)) != len(dirs):
            _fail(w, f"directions must be a non-empty subset of {DIRECTIONS}, got {list(dirs)}")
        kw = {"kinds": params["kinds"], "directions": dirs}
    elif t in ("coins_per", "vp_per"):
        if params["of"] not in COLORS + ("wonder_stages",):
            _fail(w, f"'of' must be a colour or 'wonder_stages', got {params['of']!r}")
        if params["scope"] not in SCOPES:
            _fail(w, f"scope must be one of {SCOPES}, got {params['scope']!r}")
        kw = {"of": params["of"], "scope": params["scope"], "n": _pos_int(f"{w}.n", params["n"])}
    return Effect(type=t, **kw)


def parse_card(d: Any) -> Card:
    where = f"card {d.get('id', '?')!r}" if isinstance(d, dict) else "card"
    _check_keys(where, d, CARD_KEYS)
    if not isinstance(d["id"], str) or not d["id"]:
        _fail(where, "id must be a non-empty string")
    if not isinstance(d["name"], str) or not d["name"]:
        _fail(where, "name must be a non-empty string")
    if d["age"] not in AGES:
        _fail(where, f"age must be one of {AGES}, got {d['age']!r}")
    if d["color"] not in COLORS:
        _fail(where, f"color must be one of {COLORS}, got {d['color']!r}")
    mp = d["min_players"]
    if (not isinstance(mp, list) or not mp
            or any(not isinstance(m, int) or isinstance(m, bool) or not MIN_PLAYERS <= m <= MAX_PLAYERS for m in mp)
            or mp != sorted(mp)):
        _fail(where, f"min_players must be a sorted non-empty list of ints in 3..7, got {mp!r}")
    if not isinstance(d["verified"], bool):
        _fail(where, "verified must be a boolean")
    if not isinstance(d["source"], str) or not d["source"]:
        _fail(where, "source must be a non-empty string")
    effects = d["effects"]
    if not isinstance(effects, list) or not effects:
        _fail(where, "effects must be a non-empty list")
    return Card(
        id=d["id"],
        name=d["name"],
        age=d["age"],
        color=d["color"],
        min_players=tuple(mp),
        cost=parse_cost(f"{where}.cost", d["cost"]),
        chain_in=_str_list(f"{where}.chain_in", d["chain_in"]),
        chain_out=_str_list(f"{where}.chain_out", d["chain_out"]),
        effects=tuple(parse_effect(f"{where}.effects[{i}]", e, allow_wonder_only=False)
                      for i, e in enumerate(effects)),
        verified=d["verified"],
        source=d["source"],
    )


def parse_stage(where: str, d: Any) -> WonderStage:
    _check_keys(where, d, STAGE_KEYS)
    if not isinstance(d["verified"], bool):
        _fail(where, "verified must be a boolean")
    if not isinstance(d["source"], str) or not d["source"]:
        _fail(where, "source must be a non-empty string")
    if not isinstance(d["effects"], list) or not d["effects"]:
        _fail(where, "effects must be a non-empty list")
    return WonderStage(
        cost=parse_cost(f"{where}.cost", d["cost"]),
        effects=tuple(parse_effect(f"{where}.effects[{i}]", e, allow_wonder_only=True)
                      for i, e in enumerate(d["effects"])),
        verified=d["verified"],
        source=d["source"],
    )


def parse_wonder(d: Any) -> Wonder:
    where = f"wonder {d.get('id', '?')!r}" if isinstance(d, dict) else "wonder"
    _check_keys(where, d, ("id", "name", "sides"))
    _check_keys(f"{where}.sides", d["sides"], SIDES)
    sides = {}
    for s in SIDES:
        sw = f"{where}.{s}"
        sd = d["sides"][s]
        _check_keys(sw, sd, ("resource", "stages"))
        if sd["resource"] not in RESOURCES:
            _fail(sw, f"resource must be one of {RESOURCES}, got {sd['resource']!r}")
        if not isinstance(sd["stages"], list) or not 2 <= len(sd["stages"]) <= 4:
            _fail(sw, "stages must be a list of 2 to 4 stages")
        sides[s] = WonderSide(
            wonder_id=d["id"], name=d["name"], side=s, resource=sd["resource"],
            stages=tuple(parse_stage(f"{sw}.stages[{i}]", st) for i, st in enumerate(sd["stages"])),
        )
    return Wonder(id=d["id"], name=d["name"], day=sides["day"], night=sides["night"])


def parse_cards(raw: Mapping[str, Any]) -> tuple[Card, ...]:
    if not isinstance(raw, dict) or not isinstance(raw.get("cards"), list):
        raise CardDataError("cards file must be an object with a 'cards' list")
    cards = tuple(parse_card(c) for c in raw["cards"])
    ids = [c.id for c in cards]
    dup = {i for i in ids if ids.count(i) > 1}
    if dup:
        raise CardDataError(f"duplicate card id(s): {sorted(dup)}")
    return cards


def parse_wonders(raw: Mapping[str, Any]) -> tuple[Wonder, ...]:
    if not isinstance(raw, dict) or not isinstance(raw.get("wonders"), list):
        raise CardDataError("wonders file must be an object with a 'wonders' list")
    wonders = tuple(parse_wonder(w) for w in raw["wonders"])
    ids = [w.id for w in wonders]
    if len(set(ids)) != len(ids):
        raise CardDataError(f"duplicate wonder ids in {ids}")
    return wonders


# --------------------------------------------------------------------------- #
# Loading (cached)
# --------------------------------------------------------------------------- #
def _read(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        raise CardDataError(f"{path.name}: invalid JSON: {e}") from e


@lru_cache(maxsize=None)
def load_cards(path: str | None = None) -> tuple[Card, ...]:
    """All card entries (one per physical copy group), validated."""
    return parse_cards(_read(Path(path) if path else DATA_DIR / "cards.json"))


@lru_cache(maxsize=None)
def load_wonders(path: str | None = None) -> tuple[Wonder, ...]:
    """All 7 wonders (both sides), validated."""
    return parse_wonders(_read(Path(path) if path else DATA_DIR / "wonders.json"))


def cards_by_id() -> dict[str, Card]:
    return {c.id: c for c in load_cards()}


def wonders_by_id() -> dict[str, Wonder]:
    return {w.id: w for w in load_wonders()}


# --------------------------------------------------------------------------- #
# Deck building
# --------------------------------------------------------------------------- #
def _sample(rng: Any, items: Sequence[Card], k: int) -> list[Card]:
    if hasattr(rng, "sample"):  # random.Random
        return list(rng.sample(list(items), k))
    idx = rng.choice(len(items), size=k, replace=False)  # numpy Generator
    return [items[int(i)] for i in idx]


def _shuffle(rng: Any, items: list[Card]) -> list[Card]:
    if hasattr(rng, "sample"):
        rng.shuffle(items)
        return items
    return [items[int(i)] for i in rng.permutation(len(items))]


def age_deck(age: int, n_players: int, rng: Any, cards: Iterable[Card] | None = None) -> list[Card]:
    """Shuffled deck for one Age: every copy whose player tag is <= n_players.

    Age III: all non-guild copies plus ``n_players + 2`` guilds drawn at random
    (rulebook setup). ``rng`` is a ``random.Random`` or ``numpy.random.Generator``.
    The deck always has ``7 * n_players`` cards.
    """
    if age not in AGES:
        raise ValueError(f"age must be one of {AGES}")
    if not MIN_PLAYERS <= n_players <= MAX_PLAYERS:
        raise ValueError(f"n_players must be in {MIN_PLAYERS}..{MAX_PLAYERS}")
    pool = [c for c in (cards if cards is not None else load_cards()) if c.age == age]
    deck: list[Card] = []
    for c in pool:
        if c.color != "purple":
            deck.extend([c] * c.copies(n_players))
    if age == 3:
        guilds = [c for c in pool if c.color == "purple"]
        deck.extend(_sample(rng, guilds, n_players + 2))
    if len(deck) != 7 * n_players:
        raise CardDataError(f"Age {age} deck for {n_players} players has {len(deck)} cards, expected {7 * n_players}")
    return _shuffle(rng, deck)


def build_decks(n_players: int = 3, rng: Any = None) -> dict[int, list[Card]]:
    """The three shuffled Age decks for a game: ``{1: [...], 2: [...], 3: [...]}``."""
    if rng is None:
        rng = random.Random()
    return {age: age_deck(age, n_players, rng) for age in AGES}
