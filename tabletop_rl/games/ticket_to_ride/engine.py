"""Rules of Ticket to Ride (the base game, on the USA map) for 2 to 5 players.

``data/map.json`` has the board: cities, routes, destination tickets.

- Cards: 12 of each of eight colours and 14 locomotives (wild). Five lie face up; whenever
  three of them are locomotives all five are discarded and replaced.
- Start: 45 trains and 4 cards each, and 3 destination tickets of which at least 2 are
  kept (all choose at once). Tickets given back go under the pile.
- A turn is one of: take 2 cards (from the deck or face up; a face-up locomotive is the
  whole turn, and can't be the second card), claim a route, or draw 3 tickets and keep at
  least 1. The discards are shuffled into a new deck as soon as it runs out.
- Claiming a route of length n takes n trains and n cards of its colour (any one colour on
  a grey route). Locomotives may stand in for any number of them, or for all.
- Of a double route only one can be claimed with 2 or 3 players; with 4 or 5 nobody may
  claim both.
- When a turn ends with 2 trains or fewer left, everyone has one more turn, that player last.
- Score: routes (``ROUTE_POINTS``), tickets (their points, or minus them if the cities
  aren't joined by your own routes), and ``PATH_BONUS`` for the longest continuous path,
  which uses no route twice (all who tie get it). Ties go to more finished tickets, then
  to the longest path.

The rulebook leaves one case open: a player who can do none of the three (every card is in
someone's hand and there are no tickets) passes, and the game ends if all pass in a row.

``State`` is mutable; ``copy()`` is cheap. A game is fully determined by its seed and
actions (reshuffles included).
"""

from __future__ import annotations

import functools
import json
import random
from pathlib import Path
from typing import Any, Mapping

import numpy as np

MAP: dict[str, Any] = json.loads((Path(__file__).parent / "data" / "map.json").read_text(encoding="utf-8"))
COLORS = ("red", "orange", "yellow", "green", "blue", "pink", "white", "black")
N_COLORS = len(COLORS)
LOCO = N_COLORS                              # card index of the locomotive
CARDS = (*COLORS, "locomotive")
N_CARDS = len(CARDS)
CITIES = tuple(t["name"] for t in MAP["cities"])
_ID = {n: i for i, n in enumerate(CITIES)}
ROUTES = tuple((_ID[t["a"]], _ID[t["b"]], int(t["length"]), COLORS.index(t["color"]) if t["color"] else None)
               for t in MAP["routes"])       # (city, city, length, color or None: grey)
TICKETS = tuple((_ID[c["a"]], _ID[c["b"]], int(c["points"])) for c in MAP["tickets"])
N_PLAYERS = 3                                # the usual number, if none is given
N_CITIES, N_ROUTES, N_TICKETS = len(CITIES), len(ROUTES), len(TICKETS)

COPIES = (12,) * N_COLORS + (14,)
ROUTE_POINTS = {1: 1, 2: 2, 3: 4, 4: 7, 5: 10, 6: 15}
PATH_BONUS = 10
TRAINS = 45
LAST_CALL = 2
START_CARDS, MARKET, OFFER, MARKET_LOCOS = 4, 5, 3, 3

# ---------------------------------------------------------------- actions
DRAW_DECK = 0
DRAW_OPEN = 1                                # + card index
DRAW_TICKETS = DRAW_OPEN + N_CARDS
PASS = DRAW_TICKETS + 1
KEEP = PASS + 1                              # + bit mask of the offer - 1
BUILD = KEEP + 2 ** OFFER - 1                # + index into BUILDS


def _payments(length: int, color: int | None):
    for c in range(N_COLORS) if color is None else (color,):
        for locos in range(length):
            yield c, locos
    yield LOCO, length


BUILDS = tuple((t, c, k) for t, (_, _, n, color) in enumerate(ROUTES)
               for c, k in _payments(n, color))        # (route, color, locomotives); all locomotives: color LOCO
N_ACTIONS = BUILD + len(BUILDS)
BUILD_INDEX = {b: BUILD + i for i, b in enumerate(BUILDS)}

T_A = np.array([t[0] for t in ROUTES])
T_B = np.array([t[1] for t in ROUTES])
T_LEN = np.array([t[2] for t in ROUTES])
_PAIRS: dict[frozenset, list[int]] = {}
for _i, _t in enumerate(ROUTES):
    _PAIRS.setdefault(frozenset(_t[:2]), []).append(_i)
TWIN = np.full(N_ROUTES, -1)                 # the other track of a double route
for _v in _PAIRS.values():
    if len(_v) == 2:
        TWIN[_v[0]], TWIN[_v[1]] = _v[1], _v[0]
_P1 = np.array([v[0] for v in _PAIRS.values()])
_P2 = np.array([v[-1] for v in _PAIRS.values()])
C_A = np.array([c[0] for c in TICKETS])
C_B = np.array([c[1] for c in TICKETS])
C_PTS = np.array([c[2] for c in TICKETS])
B_ROUTE = np.array([b[0] for b in BUILDS])
B_COLORS = np.array([b[1] for b in BUILDS])
B_LOCOS = np.array([b[2] for b in BUILDS])
B_LEN = T_LEN[B_ROUTE]
B_REAL = B_LEN - B_LOCOS
FAR = 99.0                                   # distance between cities that can't be joined any more

SETUP, TURN, SECOND, CHOOSE, OVER = "setup", "turn", "second", "choose", "over"


def open_routes(owner: np.ndarray, p: int, n_players: int = N_PLAYERS) -> np.ndarray:
    """Per route: may seat ``p`` still claim it (cards and trains aside)?"""
    twin = np.where(TWIN >= 0, owner[TWIN], -1)
    return (owner < 0) & ((twin != p) if n_players >= 4 else (twin < 0))


def distances(owner: np.ndarray, p: int, n_players: int = N_PLAYERS) -> np.ndarray:
    """Trains seat ``p`` still needs between any two cities (its own routes are
    free, those it can't claim any more are closed)."""
    d = np.full((N_CITIES, N_CITIES), FAR, dtype=np.float32)
    cost = np.where(owner == p, 0, np.where(open_routes(owner, p, n_players), T_LEN, FAR)).astype(np.float32)
    cost = np.minimum(cost[_P1], cost[_P2])
    d[T_A[_P1], T_B[_P1]] = cost
    d[T_B[_P1], T_A[_P1]] = cost
    np.fill_diagonal(d, 0)
    for k in range(N_CITIES):
        np.minimum(d, d[:, k, None] + d[None, k], out=d)
    return np.minimum(d, FAR, out=d)


@functools.lru_cache(maxsize=65536)
def _longest(routes: tuple[int, ...]) -> int:
    ends: dict[int, list[tuple[int, int, int]]] = {}
    for i, t in enumerate(routes):
        a, b, n, _ = ROUTES[t]
        ends.setdefault(a, []).append((i, b, n))
        ends.setdefault(b, []).append((i, a, n))
    best, todo = 0, set(ends)
    while todo:
        part, stack = set(), [todo.pop()]    # one connected part
        while stack:
            x = stack.pop()
            part.add(x)
            stack += [y for _, y, _ in ends[x] if y not in part]
        todo -= part
        total = sum(n for x in part for _, _, n in ends[x]) // 2
        # A longest path that isn't a loop starts where an odd number of routes meet: otherwise
        # one of them would be left to put in front of it.
        odd = [x for x in part if len(ends[x]) % 2]
        if len(odd) <= 2:
            best = max(best, total)          # it can use every route
            continue
        seen: set[tuple[int, int]] = set()

        def walk(x: int, used: int, length: int) -> None:
            nonlocal best
            best = max(best, length)
            for i, y, n in ends[x]:
                if not used >> i & 1:
                    key = (y, used | 1 << i)
                    if key not in seen:
                        seen.add(key)
                        walk(y, key[1], length + n)
        for x in odd:
            if best < total:
                walk(x, 0, 0)
    return best


def longest_path(owner, p: int) -> int:
    """Trains in seat ``p``'s longest continuous path: it may pass a city again, but
    uses no route twice."""
    return _longest(tuple(np.flatnonzero(np.asarray(owner) == p).tolist()))


class State:
    __slots__ = ("n", "seed", "rng", "deck", "discard", "market", "hands", "seen", "trains", "owner", "tickets",
                 "offers", "ticket_deck", "phase", "turn", "final_turns", "passes", "last", "board", "_dist")

    def __init__(self, seed: int, n_players: int = N_PLAYERS):
        if not 2 <= n_players <= 5:
            raise ValueError("Ticket to Ride is for 2 to 5 players")
        self.n = n_players
        self.seed = seed
        self.rng = random.Random(f"ticket_to_ride:{seed}")
        self.deck = [c for c, n in enumerate(COPIES) for _ in range(n)]
        self.rng.shuffle(self.deck)
        self.discard = [0] * N_CARDS
        self.market: list[int] = []
        self.hands = [[0] * N_CARDS for _ in range(self.n)]
        # cards everyone knows a seat holds: taken face up and not spent since
        self.seen = [[0] * N_CARDS for _ in range(self.n)]
        self.trains = [TRAINS] * self.n
        self.owner = np.full(N_ROUTES, -1, dtype=np.int8)
        self.tickets: list[list[int]] = [[] for _ in range(self.n)]
        self.ticket_deck = list(range(N_TICKETS))
        self.rng.shuffle(self.ticket_deck)
        for _ in range(START_CARDS):
            for p in range(self.n):
                self.hands[p][self.deck.pop()] += 1
        self.last: list[dict[str, Any]] = []     # what the last step did
        self._refill()
        self.offers: list[list[int]] = [[self.ticket_deck.pop() for _ in range(OFFER)] for _ in range(self.n)]
        self.phase = SETUP
        self.turn = 0
        self.final_turns: int | None = None      # turns left once the last call has gone out
        self.passes = 0
        self.board = 0                           # goes up with every route built
        self._dist: list[tuple[int, np.ndarray] | None] = [None] * self.n

    def copy(self) -> "State":
        s = State.__new__(State)
        s.n = self.n
        s.seed = self.seed
        s.rng = random.Random()
        s.rng.setstate(self.rng.getstate())
        for k in ("deck", "discard", "market", "trains", "ticket_deck", "_dist"):
            setattr(s, k, list(getattr(self, k)))
        for k in ("hands", "seen", "tickets", "offers"):
            setattr(s, k, [list(x) for x in getattr(self, k)])
        s.owner = self.owner.copy()
        for k in ("phase", "turn", "final_turns", "passes", "last", "board"):
            setattr(s, k, getattr(self, k))
        return s

    # ------------------------------------------------------------ reading
    @property
    def done(self) -> bool:
        return self.phase == OVER

    def to_act(self) -> list[int]:
        if self.phase == OVER:
            return []
        return list(range(self.n)) if self.phase == SETUP else [self.turn]

    def dist(self, p: int) -> np.ndarray:
        hit = self._dist[p]
        if hit is None or hit[0] != self.board:
            hit = self._dist[p] = (self.board, distances(self.owner, p, self.n))
        return hit[1]

    def finished(self, p: int) -> list[bool]:
        d = self.dist(p)
        return [d[TICKETS[c][0], TICKETS[c][1]] == 0 for c in self.tickets[p]]

    def cards_to_draw(self) -> bool:
        return bool(self.deck) or any(self.discard)

    def legal_mask(self, p: int) -> np.ndarray:
        m = np.zeros(N_ACTIONS, dtype=bool)
        if p not in self.to_act():
            return m
        if self.phase in (SETUP, CHOOSE):
            least = 2 if self.phase == SETUP else 1
            for k in range(1, 2 ** len(self.offers[p])):
                m[KEEP + k - 1] = k.bit_count() >= least
            return m
        m[DRAW_DECK] = self.cards_to_draw()
        for c in self.market:
            m[DRAW_OPEN + c] = c != LOCO or self.phase == TURN
        if self.phase == TURN:
            m[DRAW_TICKETS] = bool(self.ticket_deck)
            hand = np.array(self.hands[p])
            m[BUILD:] = (open_routes(self.owner, p, self.n)[B_ROUTE] & (B_LEN <= self.trains[p])
                         & (hand[LOCO] >= B_LOCOS) & ((B_REAL == 0) | (hand[B_COLORS] >= B_REAL)))
            if not m.any():
                m[PASS] = True
        return m

    # ------------------------------------------------------------ playing
    def step(self, actions: Mapping[int, int]) -> None:
        if set(actions) != set(self.to_act()):
            raise ValueError(f"expected actions for {self.to_act()}, got {sorted(actions)}")
        for p, a in actions.items():
            if not 0 <= a < N_ACTIONS or not self.legal_mask(p)[a]:
                raise ValueError(f"illegal action {a} for seat {p}")
        self.last = []
        if self.phase == SETUP:
            for p in sorted(actions):
                self._keep(p, actions[p])
            self.phase = TURN
            return
        p, a = self.turn, int(actions[self.turn])
        if a != PASS:
            self.passes = 0
        if self.phase == CHOOSE:
            self._keep(p, a)
            self._end_turn()
        elif a == DRAW_TICKETS:
            n = min(OFFER, len(self.ticket_deck))
            self.offers[p] = [self.ticket_deck.pop() for _ in range(n)]
            self.last.append({"p": p, "kind": "tickets", "n": n})
            self.phase = CHOOSE
        elif a == PASS:
            self.passes += 1
            self.last.append({"p": p, "kind": "pass"})
            self._end_turn()
        elif a >= BUILD:
            self._build(p, *BUILDS[a - BUILD])
            self._end_turn()
        else:
            self._draw(p, a)

    def _keep(self, p: int, a: int) -> None:
        k = a - KEEP + 1
        offer = self.offers[p]
        kept = [c for i, c in enumerate(offer) if k >> i & 1]
        self.tickets[p] += kept
        self.ticket_deck[:0] = [c for c in offer if c not in kept]     # to the bottom
        self.offers[p] = []
        self.last.append({"p": p, "kind": "keep", "kept": kept, "n": len(kept)})

    def _draw(self, p: int, a: int) -> None:
        first = self.phase == TURN
        if a == DRAW_DECK:
            c = self._pop()
        else:
            c = a - DRAW_OPEN
            self.market.remove(c)
            self.seen[p][c] += 1
        self.hands[p][c] += 1
        self.last.append({"p": p, "kind": "draw", "card": c, "open": a != DRAW_DECK})
        self._refill()
        if first and not (a != DRAW_DECK and c == LOCO):
            if self.cards_to_draw() or any(x != LOCO for x in self.market):
                self.phase = SECOND
                return
        self._end_turn()

    def _build(self, p: int, t: int, color: int, locos: int) -> None:
        n = ROUTES[t][2]
        real = n - locos
        for c, k in ((color, real), (LOCO, locos)):
            self.hands[p][c] -= k
            self.seen[p][c] = max(0, self.seen[p][c] - k)
            self.discard[c] += k
        before = self.finished(p)
        self.owner[t] = p
        self.trains[p] -= n
        self.board += 1
        done = [c for c, was, now in zip(self.tickets[p], before, self.finished(p)) if now and not was]
        self.last.append({"p": p, "kind": "build", "route": t, "color": color, "real": real, "locos": locos,
                          "done": done})
        self._refill()

    def _end_turn(self) -> None:
        p = self.turn
        if self.final_turns is not None:
            self.final_turns -= 1
        elif self.trains[p] <= LAST_CALL:
            self.final_turns = self.n
            self.last.append({"p": p, "kind": "last_call"})
        if self.final_turns == 0 or self.passes >= self.n:
            self.phase = OVER
            return
        self.phase = TURN
        self.turn = (p + 1) % self.n

    def _pop(self) -> int:
        self._restock()
        return self.deck.pop()

    def _restock(self) -> None:
        """An empty deck: the discards are shuffled into a new one."""
        if not self.deck and any(self.discard):
            self.deck = [c for c, n in enumerate(self.discard) for _ in range(n)]
            self.discard = [0] * N_CARDS
            self.rng.shuffle(self.deck)

    def _refill(self) -> None:
        """Five cards face up, and a new deck at once if that (or a draw) took the last card."""
        self._fill_market()
        self._restock()

    def _fill_market(self) -> None:
        """Three locomotives among the five: all five go and five new ones come (unless
        the cards not in anyone's hand are too few to end that)."""
        while True:
            while len(self.market) < MARKET and self.cards_to_draw():
                self.market.append(self._pop())
            if self.market.count(LOCO) < MARKET_LOCOS:
                return
            rest = [*self.deck, *self.market]
            if len(rest) - rest.count(LOCO) + sum(self.discard[:LOCO]) < MARKET - MARKET_LOCOS + 1:
                return
            for c in self.market:
                self.discard[c] += 1
            self.market = []
            if self.last:
                self.last.append({"p": self.last[-1]["p"], "kind": "replaced"})

    # ------------------------------------------------------------ scoring
    def route_points(self, p: int) -> int:
        return sum(ROUTE_POINTS[ROUTES[t][2]] for t in np.flatnonzero(self.owner == p))

    def scores(self) -> list[dict[str, int]]:
        """Per seat, as if the game ended now."""
        paths = [longest_path(self.owner, p) for p in range(self.n)]
        out = []
        for p in range(self.n):
            fin = self.finished(p)
            pts = [TICKETS[c][2] for c in self.tickets[p]]
            d = {"routes": self.route_points(p), "tickets": sum(x for x, f in zip(pts, fin) if f),
                 "missed": -sum(x for x, f in zip(pts, fin) if not f),
                 "path": PATH_BONUS if paths[p] and paths[p] == max(paths) else 0}
            d["total"] = sum(d.values())
            out.append(d)
        return out

    def rank_keys(self) -> list[tuple[int, int, int]]:
        return [(s["total"], sum(self.finished(p)), s["path"]) for p, s in enumerate(self.scores())]
