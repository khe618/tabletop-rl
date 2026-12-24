"""Rules of Lantern Lines, an original three-player railway game.

Everyone builds lines across the same island. The map (towns, tracks, contracts) is
``data/map.json``.

- Cards: six cargoes, 12 of each, and 10 lanterns (wild). Five lie face up.
- Start: 4 cards each, and 3 secret contracts of which at least 2 are kept (all
  choose at once).
- A turn is one of: take 2 cards (from the deck or face up; a face-up lantern is the
  whole turn, and can't be the second card), build a track, or look at 3 contracts
  and keep at least 1.
- Building a track of length n takes n track pieces and n cards of its cargo (any one
  cargo on an open track). Cargo cards are spent first and lanterns fill the gap; at
  least one card must be real cargo.
- Someone who can do none of these passes. When everybody passes in a row the game ends.
- When a turn ends with 2 pieces or fewer left, everyone has one more turn, that
  player last.
- Score: tracks (``TRACK_POINTS``), contracts (their points, or minus them if the two
  towns aren't joined by your own tracks), and ``NETWORK_BONUS`` for whoever's largest
  connected network has the most towns (all who tie). Ties go to more finished
  contracts, then to fewer cards left in hand.

``State`` is mutable; ``copy()`` is cheap. A game is fully determined by its seed and
actions (reshuffles included).
"""

from __future__ import annotations

import json
import random
from pathlib import Path
from typing import Any, Mapping

import numpy as np

MAP: dict[str, Any] = json.loads((Path(__file__).parent / "data" / "map.json").read_text(encoding="utf-8"))
CARGO = ("coal", "timber", "grain", "ore", "salt", "wool")
LANTERN = 6                                  # card index of the wild card
CARDS = (*CARGO, "lantern")
N_CARDS = len(CARDS)
TOWNS = tuple(t["name"] for t in MAP["towns"])
_ID = {n: i for i, n in enumerate(TOWNS)}
TRACKS = tuple((_ID[t["a"]], _ID[t["b"]], int(t["length"]), CARGO.index(t["cargo"]) if t["cargo"] else None)
               for t in MAP["tracks"])       # (town, town, length, cargo or None: open)
CONTRACTS = tuple((_ID[c["a"]], _ID[c["b"]], int(c["points"])) for c in MAP["contracts"])
N_PLAYERS, N_TOWNS, N_TRACKS, N_CONTRACTS = 3, len(TOWNS), len(TRACKS), len(CONTRACTS)

COPIES = (12,) * 6 + (10,)
TRACK_POINTS = {1: 1, 2: 3, 3: 5, 4: 8, 5: 12}
NETWORK_BONUS = 8
PIECES = 30
LAST_CALL = 2
START_CARDS, MARKET, OFFER = 4, 5, 3

# ---------------------------------------------------------------- actions
DRAW_DECK = 0
DRAW_OPEN = 1                                # + card index
DRAW_CONTRACTS = DRAW_OPEN + N_CARDS
PASS = DRAW_CONTRACTS + 1
KEEP = PASS + 1                              # + bit mask of the offer - 1
BUILD = KEEP + 2 ** OFFER - 1                # + index into BUILDS
BUILDS = tuple((t, c) for t, (_, _, _, cargo) in enumerate(TRACKS)
               for c in (range(6) if cargo is None else (cargo,)))
N_ACTIONS = BUILD + len(BUILDS)
BUILD_INDEX = {b: BUILD + i for i, b in enumerate(BUILDS)}

T_A = np.array([t[0] for t in TRACKS])
T_B = np.array([t[1] for t in TRACKS])
T_LEN = np.array([t[2] for t in TRACKS])
C_A = np.array([c[0] for c in CONTRACTS])
C_B = np.array([c[1] for c in CONTRACTS])
C_PTS = np.array([c[2] for c in CONTRACTS])
B_TRACK = np.array([b[0] for b in BUILDS])
B_CARGO = np.array([b[1] for b in BUILDS])
B_LEN = T_LEN[B_TRACK]
FAR = 99.0                                   # distance between towns that can't be joined any more

SETUP, TURN, SECOND, CHOOSE, OVER = "setup", "turn", "second", "choose", "over"


def distances(owner: np.ndarray, p: int) -> np.ndarray:
    """Track pieces seat ``p`` still needs between any two towns (its own tracks are
    free, other players' are closed)."""
    d = np.full((N_TOWNS, N_TOWNS), FAR, dtype=np.float32)
    cost = np.where(owner == p, 0, np.where(owner < 0, T_LEN, FAR)).astype(np.float32)
    d[T_A, T_B] = cost
    d[T_B, T_A] = cost
    np.fill_diagonal(d, 0)
    for k in range(N_TOWNS):
        np.minimum(d, d[:, k, None] + d[None, k], out=d)
    return np.minimum(d, FAR, out=d)


def largest_network(owner, p: int) -> int:
    """Towns in seat ``p``'s largest connected network (0 without a track)."""
    root = list(range(N_TOWNS))

    def find(x: int) -> int:
        while root[x] != x:
            root[x] = root[root[x]]
            x = root[x]
        return x
    size = [1] * N_TOWNS
    best = 0
    for t in np.flatnonzero(np.asarray(owner) == p):
        a, b = find(TRACKS[t][0]), find(TRACKS[t][1])
        if a != b:
            root[a] = b
            size[b] += size[a]
        best = max(best, size[find(b)])
    return best


class State:
    __slots__ = ("seed", "rng", "deck", "discard", "market", "hands", "seen", "pieces", "owner", "contracts",
                 "offers", "contract_deck", "phase", "turn", "final_turns", "passes", "last", "board", "_dist")

    def __init__(self, seed: int):
        self.seed = seed
        self.rng = random.Random(f"lantern_lines:{seed}")
        self.deck = [c for c, n in enumerate(COPIES) for _ in range(n)]
        self.rng.shuffle(self.deck)
        self.discard = [0] * N_CARDS
        self.market: list[int] = []
        self.hands = [[0] * N_CARDS for _ in range(N_PLAYERS)]
        # cards everyone knows a seat holds: taken face up and not spent since
        self.seen = [[0] * N_CARDS for _ in range(N_PLAYERS)]
        self.pieces = [PIECES] * N_PLAYERS
        self.owner = np.full(N_TRACKS, -1, dtype=np.int8)
        self.contracts: list[list[int]] = [[] for _ in range(N_PLAYERS)]
        self.contract_deck = list(range(N_CONTRACTS))
        self.rng.shuffle(self.contract_deck)
        for _ in range(START_CARDS):
            for p in range(N_PLAYERS):
                self.hands[p][self.deck.pop()] += 1
        self._refill()
        self.offers: list[list[int]] = [[self.contract_deck.pop() for _ in range(OFFER)] for _ in range(N_PLAYERS)]
        self.phase = SETUP
        self.turn = 0
        self.final_turns: int | None = None      # turns left once the last call has gone out
        self.passes = 0
        self.last: list[dict[str, Any]] = []     # what the last step did
        self.board = 0                           # goes up with every track built
        self._dist: list[tuple[int, np.ndarray] | None] = [None] * N_PLAYERS

    def copy(self) -> "State":
        s = State.__new__(State)
        s.seed = self.seed
        s.rng = random.Random()
        s.rng.setstate(self.rng.getstate())
        for k in ("deck", "discard", "market", "pieces", "contract_deck", "_dist"):
            setattr(s, k, list(getattr(self, k)))
        for k in ("hands", "seen", "contracts", "offers"):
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
        return list(range(N_PLAYERS)) if self.phase == SETUP else [self.turn]

    def dist(self, p: int) -> np.ndarray:
        hit = self._dist[p]
        if hit is None or hit[0] != self.board:
            hit = self._dist[p] = (self.board, distances(self.owner, p))
        return hit[1]

    def finished(self, p: int) -> list[bool]:
        d = self.dist(p)
        return [d[CONTRACTS[c][0], CONTRACTS[c][1]] == 0 for c in self.contracts[p]]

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
            m[DRAW_OPEN + c] = c != LANTERN or self.phase == TURN
        if self.phase == TURN:
            m[DRAW_CONTRACTS] = bool(self.contract_deck)
            hand = np.array(self.hands[p])
            have = hand[B_CARGO]
            m[BUILD:] = ((self.owner[B_TRACK] < 0) & (B_LEN <= self.pieces[p]) & (have > 0)
                         & (have + hand[LANTERN] >= B_LEN))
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
        elif a == DRAW_CONTRACTS:
            n = min(OFFER, len(self.contract_deck))
            self.offers[p] = [self.contract_deck.pop() for _ in range(n)]
            self.last.append({"p": p, "kind": "contracts", "n": n})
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
        self.contracts[p] += kept
        self.contract_deck[:0] = [c for c in offer if c not in kept]     # to the bottom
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
            self._refill()
        self.hands[p][c] += 1
        self.last.append({"p": p, "kind": "draw", "card": c, "open": a != DRAW_DECK})
        if first and not (a != DRAW_DECK and c == LANTERN):
            if self.cards_to_draw() or any(x != LANTERN for x in self.market):
                self.phase = SECOND
                return
        self._end_turn()

    def _build(self, p: int, t: int, cargo: int) -> None:
        n = TRACKS[t][2]
        real = min(n, self.hands[p][cargo])
        for c, k in ((cargo, real), (LANTERN, n - real)):
            self.hands[p][c] -= k
            self.seen[p][c] = max(0, self.seen[p][c] - k)
            self.discard[c] += k
        before = self.finished(p)
        self.owner[t] = p
        self.pieces[p] -= n
        self.board += 1
        done = [c for c, was, now in zip(self.contracts[p], before, self.finished(p)) if now and not was]
        self.last.append({"p": p, "kind": "build", "track": t, "cargo": cargo, "real": real, "lanterns": n - real,
                          "done": done})
        self._refill()

    def _end_turn(self) -> None:
        p = self.turn
        if self.final_turns is not None:
            self.final_turns -= 1
        elif self.pieces[p] <= LAST_CALL:
            self.final_turns = N_PLAYERS
            self.last.append({"p": p, "kind": "last_call"})
        if self.final_turns == 0 or self.passes >= N_PLAYERS:
            self.phase = OVER
            return
        self.phase = TURN
        self.turn = (p + 1) % N_PLAYERS

    def _pop(self) -> int:
        if not self.deck:
            self.deck = [c for c, n in enumerate(self.discard) for _ in range(n)]
            self.discard = [0] * N_CARDS
            self.rng.shuffle(self.deck)
        return self.deck.pop()

    def _refill(self) -> None:
        while len(self.market) < MARKET and self.cards_to_draw():
            self.market.append(self._pop())

    # ------------------------------------------------------------ scoring
    def track_points(self, p: int) -> int:
        return sum(TRACK_POINTS[TRACKS[t][2]] for t in np.flatnonzero(self.owner == p))

    def scores(self) -> list[dict[str, int]]:
        """Per seat, as if the game ended now."""
        nets = [largest_network(self.owner, p) for p in range(N_PLAYERS)]
        out = []
        for p in range(N_PLAYERS):
            fin = self.finished(p)
            pts = [CONTRACTS[c][2] for c in self.contracts[p]]
            d = {"tracks": self.track_points(p), "contracts": sum(x for x, f in zip(pts, fin) if f),
                 "missed": -sum(x for x, f in zip(pts, fin) if not f),
                 "network": NETWORK_BONUS if nets[p] and nets[p] == max(nets) else 0}
            d["total"] = sum(d.values())
            out.append(d)
        return out

    def rank_keys(self) -> list[tuple[int, int, int]]:
        return [(s["total"], sum(self.finished(p)), -sum(self.hands[p])) for p, s in enumerate(self.scores())]
