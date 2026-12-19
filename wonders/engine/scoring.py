"""End-of-game scoring (score pad order) and placings.

Categories: military, treasury (coins // 3), wonder (VP printed on built
stages), civilian (blue), science, commercial (yellow end-game VP), guilds
(purple, incl. Decorators Guild). The Scientists Guild's wildcard symbol is
counted in *science*, not *guilds*.

Science = sum(count^2) + 7 * min(counts); each ``science_choice`` (Babylon
stage, Scientists Guild) is assigned to whichever symbol maximises the total.

Placing: higher total first, then more coins (rulebook p.8). Players still tied
on both share the rank (``ranks``); ``placing`` lists seats best-first and puts
fully tied seats in seat order.

The functions work on any state (not only terminal ones), which is handy for
bots and the UI; at a non-terminal state "military" only counts tokens taken so
far.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from itertools import combinations_with_replacement

from .state import CARDS, State

CATEGORIES = ("military", "treasury", "wonder", "civilian", "science",
              "commercial", "guilds")


@dataclass(frozen=True, slots=True)
class Breakdown:
    military: int
    treasury: int
    wonder: int
    civilian: int
    science: int
    commercial: int
    guilds: int

    @property
    def total(self) -> int:
        return (self.military + self.treasury + self.wonder + self.civilian
                + self.science + self.commercial + self.guilds)

    def to_dict(self) -> dict[str, int]:
        d = asdict(self)
        d["total"] = self.total
        return d


def science_points(counts: tuple[int, int, int] | list[int], wild: int = 0) -> int:
    """Best science score for symbol ``counts`` plus ``wild`` free choices."""
    def pts(c):
        return sum(x * x for x in c) + 7 * min(c)

    if wild <= 0:
        return pts(counts)
    best = 0
    for combo in combinations_with_replacement(range(3), wild):
        c = list(counts)
        for i in combo:
            c[i] += 1
        best = max(best, pts(c))
    return best


def _count(state: State, p: int, of: str) -> int:
    info = state.info(p)
    if of == "wonder_stages":
        return info.stages
    return info.color_count(of)


def _scope_count(state: State, p: int, of: str, scope: str) -> int:
    n = 0
    if scope in ("self", "self_and_neighbors"):
        n += _count(state, p, of)
    if scope in ("neighbors", "self_and_neighbors"):
        n += _count(state, state.left(p), of) + _count(state, state.right(p), of)
    return n


def player_score(state: State, p: int) -> Breakdown:
    info = state.info(p)
    side = state.wonder_side(p)
    wonder = 0
    for st in side.stages[:info.stages]:
        for e in st.effects:
            if e.type == "vp":
                wonder += e.n
            elif e.type == "vp_per":
                wonder += e.n * _scope_count(state, p, e.of, e.scope)
    civilian = commercial = guilds = 0
    for cid in state.cities[p]:
        c = CARDS[cid]
        pts = 0
        for e in c.effects:
            if e.type == "vp":
                pts += e.n
            elif e.type == "vp_per":
                pts += e.n * _scope_count(state, p, e.of, e.scope)
            elif e.type == "decorators" and info.stages == len(side.stages):
                pts += 7
        if c.color == "blue":
            civilian += pts
        elif c.color == "purple":
            guilds += pts
        elif c.color == "yellow":
            commercial += pts
        else:  # no other colour gives VP in the data, but don't drop any
            civilian += pts
    return Breakdown(
        military=sum(state.military[p]),
        treasury=state.coins[p] // 3,
        wonder=wonder,
        civilian=civilian,
        science=science_points(info.science, info.science_wild),
        commercial=commercial,
        guilds=guilds,
    )


def score(state: State) -> dict[int, Breakdown]:
    return {p: player_score(state, p) for p in range(state.n_players)}


def placing(state: State) -> list[int]:
    """Seats ordered best-first: total desc, coins desc, then seat asc."""
    sc = score(state)
    return sorted(range(state.n_players), key=lambda p: (-sc[p].total, -state.coins[p], p))


def ranks(state: State) -> list[int]:
    """1-based rank per seat; seats tied on total *and* coins share a rank."""
    sc = score(state)
    key = {p: (sc[p].total, state.coins[p]) for p in range(state.n_players)}
    return [1 + sum(1 for q in key if key[q] > key[p]) for p in range(state.n_players)]
