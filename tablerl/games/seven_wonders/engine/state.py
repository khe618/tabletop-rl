"""Game state (plain data) and per-player derived information.

Seat convention
---------------
Seats are ``0..n-1`` going clockwise. The neighbour on seat ``p``'s **left** is
``(p + 1) % n`` and the neighbour on its **right** is ``(p - 1) % n``. "Passing
left" (Ages I and III) therefore gives seat ``p``'s hand to seat ``p + 1``;
"passing right" (Age II) gives it to seat ``p - 1``. ``trade_discount``
directions use the same meaning of left/right.

The state is a dataclass of plain lists/ints/strings, so it is JSON-serialisable
(``to_dict`` / ``from_dict``) and cheap to copy (``copy``). Card copies are
referred to by card id; with 3 players every id appears at most once in a game
(no card has two 3+ copies), but the engine never relies on that.

A small per-state cache of derived per-player information (production, shields,
...) is kept in ``State._cache``; it is not serialised and starts empty on
``copy()``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, NamedTuple

from .cards import (
    COLORS, RESOURCES, SCIENCE_SYMBOLS, Card, WonderSide, cards_by_id, wonders_by_id,
)

CARDS: dict[str, Card] = cards_by_id()
WONDERS = wonders_by_id()
RES_INDEX = {r: i for i, r in enumerate(RESOURCES)}
N_RES = len(RESOURCES)
COMMON_IDX = frozenset(range(4))  # wood, stone, clay, ore

KINDS = ("build", "build_free", "wonder", "discard")   # card actions
PAY = "pay"   # payment choice; Action("pay", (coins_to_left, coins_to_right))
DECISION_KINDS = ("pick", "discard_build", "seventh", "pay", "done")
MILITARY_WIN = {1: 1, 2: 3, 3: 5}
MILITARY_LOSS = -1


class Action(NamedTuple):
    """A single player's action. ``card_id`` is the card used (the card built,
    tucked under the wonder, or discarded).

    For a ``pay`` decision the second field is instead the chosen split
    ``(coins_to_left, coins_to_right)`` (a tuple of two ints); see ``split``.
    """
    kind: str
    card_id: Any

    @property
    def split(self) -> tuple[int, int]:
        """The (left, right) coins of a ``pay`` action."""
        return self.card_id


def norm_action(a: Any) -> Action:
    """Coerce ``a`` (an Action, or a (kind, x) pair from JSON) to an Action;
    a pay split given as a list becomes a tuple of ints."""
    if not isinstance(a, Action):
        a = Action(*a)
    if a.kind == PAY and not isinstance(a.card_id, tuple):
        a = Action(PAY, (int(a.card_id[0]), int(a.card_id[1])))
    return a


@dataclass(slots=True)
class Pending:
    """Who must act next and what kind of decision it is.

    ``pick``: every player chooses simultaneously from their hand.
    ``discard_build``: Halikarnassos builds a card from the discard pile (free).
    ``seventh``: Babylon (night) plays the card that would be discarded at the
    end of the Age. ``pay``: players whose build / wonder-stage choice (in the
    preceding ``pick`` or ``seventh``) can be paid for in more than one way
    choose how many coins go to each neighbour; their picks are held in
    ``State.held`` until then and the turn resolves after this decision.
    ``done``: the game is over (``players`` is empty).
    """
    kind: str
    players: list[int]


def left_of(p: int, n: int) -> int:
    return (p + 1) % n


def right_of(p: int, n: int) -> int:
    return (p - 1) % n


@dataclass(slots=True)
class State:
    n_players: int
    seed: int | None
    wonders: list[str]           # wonder id per seat
    sides: list[str]             # "day" | "night" per seat
    age: int
    turn: int                    # 1..6 within the age
    coins: list[int]
    hands: list[list[str]]
    cities: list[list[str]]      # built card ids, in build order
    wonder_cards: list[list[str]]  # cards tucked under built stages (len == stages built)
    military: list[list[int]]    # military tokens per seat
    discard: list[str]
    decks: list[list[str]]       # undealt deck per age, index 0 = Age I
    removed: list[str]           # cards out of the game (unused guilds)
    pending: Pending
    hal_queue: list[int] = field(default_factory=list)      # players owed a discard_build
    seventh_queue: list[int] = field(default_factory=list)  # players owed a seventh-card turn
    # picks waiting for a ``pay`` decision: [kind, card_id] per seat (None if the
    # seat did not act) and the decision kind they were made in. HIDDEN: a
    # player may only look at their own entry.
    held: list = field(default_factory=list)
    held_kind: str = ""
    decisions: int = 0           # number of step() calls so far
    last: list[dict] = field(default_factory=list)  # what happened in the last step (for UI/logs)
    _cache: dict = field(default_factory=dict, repr=False, compare=False)

    # ----------------------------------------------------------------- basics
    @property
    def is_terminal(self) -> bool:
        return self.pending.kind == "done"

    def left(self, p: int) -> int:
        return (p + 1) % self.n_players

    def right(self, p: int) -> int:
        return (p - 1) % self.n_players

    def wonder_side(self, p: int) -> WonderSide:
        return WONDERS[self.wonders[p]].side(self.sides[p])

    def copy(self) -> "State":
        return State(
            n_players=self.n_players, seed=self.seed,
            wonders=list(self.wonders), sides=list(self.sides),
            age=self.age, turn=self.turn, coins=list(self.coins),
            hands=[list(h) for h in self.hands],
            cities=[list(c) for c in self.cities],
            wonder_cards=[list(w) for w in self.wonder_cards],
            military=[list(m) for m in self.military],
            discard=list(self.discard),
            decks=[list(d) for d in self.decks],
            removed=list(self.removed),
            pending=Pending(self.pending.kind, list(self.pending.players)),
            hal_queue=list(self.hal_queue), seventh_queue=list(self.seventh_queue),
            held=[None if h is None else list(h) for h in self.held],
            held_kind=self.held_kind,
            decisions=self.decisions,
            last=[dict(e) for e in self.last],
        )

    __deepcopy__ = lambda self, memo: self.copy()  # noqa: E731

    # ------------------------------------------------------------ serialise
    def to_dict(self) -> dict[str, Any]:
        return {
            "n_players": self.n_players, "seed": self.seed,
            "wonders": list(self.wonders), "sides": list(self.sides),
            "age": self.age, "turn": self.turn, "coins": list(self.coins),
            "hands": [list(h) for h in self.hands],
            "cities": [list(c) for c in self.cities],
            "wonder_cards": [list(w) for w in self.wonder_cards],
            "military": [list(m) for m in self.military],
            "discard": list(self.discard),
            "decks": [list(d) for d in self.decks],
            "removed": list(self.removed),
            "pending": {"kind": self.pending.kind, "players": list(self.pending.players)},
            "hal_queue": list(self.hal_queue), "seventh_queue": list(self.seventh_queue),
            "held": [None if h is None else list(h) for h in self.held],
            "held_kind": self.held_kind,
            "decisions": self.decisions,
            "last": [dict(e) for e in self.last],
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "State":
        d = dict(d)
        pend = d.pop("pending")
        s = cls(pending=Pending(pend["kind"], list(pend["players"])), **d)
        return s.copy()  # normalise nested lists

    def __eq__(self, other: object) -> bool:
        return isinstance(other, State) and self.to_dict() == other.to_dict()

    # ----------------------------------------------------------- derived
    def info(self, p: int) -> "PlayerInfo":
        """Cached derived information about seat ``p``'s city."""
        pi = self._cache.get(p)
        if pi is None:
            pi = PlayerInfo.compute(self, p)
            self._cache[p] = pi
        return pi

    def all_cards(self) -> list[str]:
        """Every card copy in the game, wherever it is (for conservation checks)."""
        out: list[str] = []
        for h in self.hands:
            out.extend(h)
        for c in self.cities:
            out.extend(c)
        for w in self.wonder_cards:
            out.extend(w)
        out.extend(self.discard)
        for d in self.decks:
            out.extend(d)
        out.extend(self.removed)
        return out


@dataclass(slots=True, frozen=True)
class PlayerInfo:
    """Everything about a city that the rules ask about, computed once per state.

    Production is split into *fixed* single-resource counts and *flex* "one of"
    producers (tuples of resource indices). ``own_*`` is everything the player
    can use; ``trade_*`` is the part neighbours may buy (starting resource,
    brown and grey cards).
    """
    names: frozenset[str]
    colors: tuple[int, ...]          # count per colour (COLORS order)
    chain_symbols: frozenset[str]
    stages: int
    shields: int
    science: tuple[int, int, int]    # compass, gear, tablet
    science_wild: int
    own_fixed: tuple[int, ...]
    own_flex: tuple[tuple[int, ...], ...]
    trade_fixed: tuple[int, ...]
    trade_flex: tuple[tuple[int, ...], ...]
    price_left: tuple[int, int]      # (common, rare) price when buying from the left neighbour
    price_right: tuple[int, int]
    powers: frozenset[str]           # wonder-only effect types of built stages

    @staticmethod
    def compute(state: State, p: int) -> "PlayerInfo":
        side = state.wonder_side(p)
        own_fixed = [0] * N_RES
        trade_fixed = [0] * N_RES
        own_flex: list[tuple[int, ...]] = []
        trade_flex: list[tuple[int, ...]] = []
        r0 = RES_INDEX[side.resource]
        own_fixed[r0] += 1
        trade_fixed[r0] += 1
        colors = [0] * len(COLORS)
        names = set()
        chains: set[str] = set()
        shields = 0
        science = [0, 0, 0]
        wild = 0
        disc = {"left": [2, 2], "right": [2, 2]}
        powers: set[str] = set()

        def apply(effects, tradable_ok: bool) -> None:
            nonlocal shields, wild
            for e in effects:
                t = e.type
                if t == "produce":
                    idx = tuple(RES_INDEX[r] for r in e.resources)
                    trade = tradable_ok and e.tradable
                    if len(idx) == 1:
                        own_fixed[idx[0]] += 1
                        if trade:
                            trade_fixed[idx[0]] += 1
                    else:
                        own_flex.append(idx)
                        if trade:
                            trade_flex.append(idx)
                elif t == "shields":
                    shields += e.n
                elif t == "science":
                    science[SCIENCE_SYMBOLS.index(e.symbol)] += 1
                elif t == "science_choice":
                    wild += 1
                elif t == "trade_discount":
                    k = 0 if e.kinds == "common" else 1
                    for d in e.directions:
                        disc[d][k] = 1

        for cid in state.cities[p]:
            c = CARDS[cid]
            names.add(c.name)
            colors[_COLOR_INDEX[c.color]] += 1
            chains.update(c.chain_out)
            # only brown and grey production is tradable (rulebook p.7)
            apply(c.effects, c.color in ("brown", "grey"))
        n_stages = len(state.wonder_cards[p])
        for st in side.stages[:n_stages]:
            apply(st.effects, False)  # wonder-stage production is never tradable
            for e in st.effects:
                if e.type in _WONDER_ONLY:
                    powers.add(e.type)
        own_flex.sort()
        trade_flex.sort()
        return PlayerInfo(
            names=frozenset(names), colors=tuple(colors), chain_symbols=frozenset(chains),
            stages=n_stages, shields=shields, science=(science[0], science[1], science[2]),
            science_wild=wild, own_fixed=tuple(own_fixed), own_flex=tuple(own_flex),
            trade_fixed=tuple(trade_fixed), trade_flex=tuple(trade_flex),
            price_left=(disc["left"][0], disc["left"][1]),
            price_right=(disc["right"][0], disc["right"][1]),
            powers=frozenset(powers),
        )

    def color_count(self, color: str) -> int:
        return self.colors[_COLOR_INDEX[color]]


_COLOR_INDEX = {c: i for i, c in enumerate(COLORS)}
_WONDER_ONLY = frozenset({
    "play_seventh_card", "build_from_discard", "free_first_of_each_color",
    "free_first_of_age", "free_last_of_age",
})
