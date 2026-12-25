"""Rules of Splendor (the base game) for 2 to 4 players.

``data/cards.json`` has the 90 development cards and 10 nobles.

- Setup: 4, 5 or 7 gems of each color for 2, 3 or 4 players, and always 5 gold; four cards
  of each level face up; one noble more than there are players.
- A turn is one of:
  - take 3 gems of different colors (2 or 1 if there are no more colors left to take);
  - take 2 gems of one color, if at least 4 of it are left;
  - reserve a card, face up or the top one of a deck (which only you see), and take a
    gold if there is one. At most 3 cards in hand;
  - buy a card, face up or from your hand. Your cards make it cheaper by one gem of their
    color each, and gold stands in for any gem.
- At the end of a turn you give back gems, any you like, until you have 10.
- Then one noble comes to you if you have the cards it asks for (your choice if several do).
- When someone ends a turn with 15 points, the round is played to its end. Most points
  wins, then fewest cards bought; players still tied share the win.

Decisions that follow from an action are steps of their own, by the same seat: which gem to
give back (``RETURN``, one at a time), which noble to take (``NOBLE``), and how to pay
(``PAY``). ``BUY`` spends gold only where gems are short. Spending more gold than that, to
keep a gem, is allowed too: that is ``BUY_CHOOSE``, which opens ``PAY``.

The rulebook leaves two cases open. A player who can do none of the four passes, and the game
ends if all pass in a row. And a game is over after ``MAX_ROUNDS``, several times as long as
real ones, so that bots which only shuffle gems can't play for ever.

``State`` is mutable; ``copy()`` is cheap. A game is fully determined by its seed and actions.
"""

from __future__ import annotations

import itertools
import json
import random
from pathlib import Path
from typing import Any, Mapping, NamedTuple

import numpy as np

DATA: dict[str, Any] = json.loads((Path(__file__).parent / "data" / "cards.json").read_text(encoding="utf-8"))
COLORS = tuple(DATA["colors"])
N_COLORS = len(COLORS)
GOLD = N_COLORS                              # token index of gold
TOKENS = (*COLORS, "gold")


class Card(NamedTuple):
    level: int                               # 0, 1, 2
    color: int
    points: int
    cost: tuple[int, ...]


CARDS = tuple(Card(c["level"] - 1, COLORS.index(c["color"]), c["points"], tuple(c["cost"])) for c in DATA["cards"])
NOBLES = tuple(tuple(n["cards"]) for n in DATA["nobles"])
NOBLE_POINTS = 3
N_CARDS, N_LEVELS, N_FACE_UP = len(CARDS), 3, 4
N_BOARD = N_LEVELS * N_FACE_UP

N_PLAYERS = 3                                # on the site and in training
MAX_PLAYERS = 4
GEMS = {2: 4, 3: 5, 4: 7}
N_GOLD = 5
HAND, TOKEN_LIMIT, PAIR_NEEDS, GOAL = 3, 10, 4, 15
MAX_ROUNDS = 150

# ---------------------------------------------------------------- actions
TAKES = tuple(c for n in (3, 2, 1) for c in itertools.combinations(range(N_COLORS), n))   # different colors
TAKE = 0                                     # + index into TAKES
PAIR = TAKE + len(TAKES)                     # + color
RESERVE = PAIR + N_COLORS                    # + place on the board
RESERVE_DECK = RESERVE + N_BOARD             # + level
BUY = RESERVE_DECK + N_LEVELS                # + place on the board, then in the hand
N_PLACES = N_BOARD + HAND
BUY_CHOOSE = BUY + N_PLACES                  # the same, choosing how to pay
GIVE = BUY_CHOOSE + N_PLACES                 # + token
VISIT = GIVE + N_COLORS + 1                  # + place of the noble
SWAP = VISIT + MAX_PLAYERS + 1               # + color: a gold instead of one of these
PAID = SWAP + N_COLORS
PASS = PAID + 1
N_ACTIONS = PASS + 1

TURN, RETURN, NOBLE, PAY, OVER = "turn", "return", "noble", "pay", "over"


class State:
    def __init__(self, seed: int, n: int = N_PLAYERS):
        if n not in GEMS:
            raise ValueError("Splendor is for 2 to 4 players")
        rng = random.Random(seed)
        self.n = n
        self.decks = [[i for i, c in enumerate(CARDS) if c.level == lv] for lv in range(N_LEVELS)]
        for d in self.decks:
            rng.shuffle(d)
        self.board: list[int | None] = [self.decks[i // N_FACE_UP].pop() for i in range(N_BOARD)]
        self.nobles: list[int | None] = list(rng.sample(range(len(NOBLES)), n + 1))
        self.bank = [GEMS[n]] * N_COLORS + [N_GOLD]
        self.tokens = [[0] * (N_COLORS + 1) for _ in range(n)]
        self.bonus = [[0] * N_COLORS for _ in range(n)]
        self.points = [0] * n
        self.bought: list[list[int]] = [[] for _ in range(n)]
        self.hand: list[list[tuple[int, bool]]] = [[] for _ in range(n)]     # (card, everybody saw it)
        self.visits: list[list[int]] = [[] for _ in range(n)]                # nobles
        self.turn = 0
        self.phase = TURN
        self.rounds = 0                      # full rounds played
        self.last_round = False
        self.passes = 0                      # in a row
        self.paying: tuple[int, list[int]] | None = None                     # (place, tokens) in PAY
        self.last: list[dict[str, Any]] = [] # what the latest step did

    def copy(self) -> "State":
        s = object.__new__(State)
        s.__dict__.update(self.__dict__)
        for k in ("decks", "tokens", "bonus", "bought", "hand", "visits"):
            setattr(s, k, [list(x) for x in getattr(self, k)])
        s.board, s.nobles, s.bank, s.points = list(self.board), list(self.nobles), list(self.bank), list(self.points)
        s.paying = self.paying and (self.paying[0], list(self.paying[1]))
        s.last = list(self.last)
        return s

    # ------------------------------------------------------------ reading
    @property
    def done(self) -> bool:
        return self.phase == OVER

    def to_act(self) -> list[int]:
        return [] if self.done else [self.turn]

    def card_at(self, p: int, place: int) -> int | None:
        """The card on the board, or in ``p``'s hand from ``N_BOARD`` on."""
        if place < N_BOARD:
            return self.board[place]
        i = place - N_BOARD
        return self.hand[p][i][0] if i < len(self.hand[p]) else None

    def payment(self, p: int, card: int) -> list[int] | None:
        """The tokens ``p`` pays with as little gold as possible; None: too expensive."""
        have, bonus = self.tokens[p], self.bonus[p]
        pay, gold = [0] * (N_COLORS + 1), 0
        for c, n in enumerate(CARDS[card].cost):
            n -= bonus[c]
            if n > 0:
                pay[c] = min(n, have[c])
                gold += n - pay[c]
        if gold > have[GOLD]:
            return None
        pay[GOLD] = gold
        return pay

    def visitors(self, p: int) -> list[int]:
        """Places of the nobles that would come to ``p`` now."""
        b = self.bonus[p]
        return [i for i, k in enumerate(self.nobles) if k is not None and all(x >= y for x, y in zip(b, NOBLES[k]))]

    def legal(self) -> list[int]:
        """The legal actions of the seat to act, in order."""
        p = self.turn
        if self.phase == TURN:
            return self._turn_actions(p)
        if self.phase == RETURN:
            return [GIVE + c for c, n in enumerate(self.tokens[p]) if n]
        if self.phase == NOBLE:
            return [VISIT + i for i in self.visitors(p)]
        if self.phase == PAY:
            pay = self.paying[1]
            spare = self.tokens[p][GOLD] > pay[GOLD]
            return [SWAP + c for c in range(N_COLORS) if spare and pay[c]] + [PAID]
        return []

    def _turn_actions(self, p: int) -> list[int]:
        bank = self.bank
        size = min(3, sum(n > 0 for n in bank[:N_COLORS]))
        out = [TAKE + i for i, t in enumerate(TAKES) if len(t) == size and all(bank[c] for c in t)]
        out += [PAIR + c for c in range(N_COLORS) if bank[c] >= PAIR_NEEDS]
        if len(self.hand[p]) < HAND:
            out += [RESERVE + i for i, c in enumerate(self.board) if c is not None]
            out += [RESERVE_DECK + i for i, d in enumerate(self.decks) if d]
        choose = []
        for place in range(N_PLACES):
            card = self.card_at(p, place)
            pay = None if card is None else self.payment(p, card)
            if pay is not None:
                out.append(BUY + place)
                if self.tokens[p][GOLD] > pay[GOLD] and any(pay[:N_COLORS]):
                    choose.append(BUY_CHOOSE + place)
        return out + choose or [PASS]

    def legal_mask(self, p: int) -> np.ndarray:
        m = np.zeros(N_ACTIONS, dtype=bool)
        if not self.done and p == self.turn:
            m[self.legal()] = True
        return m

    def scores(self) -> list[dict[str, int]]:
        return [{"cards": self.points[p] - NOBLE_POINTS * len(self.visits[p]), "nobles": NOBLE_POINTS * len(self.visits[p]),
                 "total": self.points[p], "bought": len(self.bought[p])} for p in range(self.n)]

    def rank_keys(self) -> list[tuple[int, int]]:
        """Higher is better; equal keys share the place."""
        return [(self.points[p], -len(self.bought[p])) for p in range(self.n)]

    # ------------------------------------------------------------ playing
    def step(self, actions: Mapping[int, int]) -> None:
        if self.done or list(actions) != [self.turn]:
            raise ValueError(f"expected one action for {self.to_act()}, got {dict(actions)}")
        p, a = self.turn, int(actions[self.turn])
        if a not in self.legal():
            raise ValueError(f"action {a} is not legal in phase {self.phase!r}")
        self.last = []
        if self.phase == TURN:
            self._act(p, a)
        elif self.phase == RETURN:
            c = a - GIVE
            self.tokens[p][c] -= 1
            self.bank[c] += 1
            self._note(p, "give", token=c)
        elif self.phase == NOBLE:
            self._visit(p, a - VISIT)
            self._next()
            return
        elif a == PAID:
            place, pay = self.paying
            self.paying = None
            self._buy(p, place, pay)
        else:
            pay = self.paying[1]
            pay[a - SWAP] -= 1
            pay[GOLD] += 1
            return
        if self.phase != PAY or self.paying is None:
            self._end_turn(p)

    def _note(self, p: int, kind: str, **kw: Any) -> None:
        self.last.append({"p": p, "kind": kind, **kw})

    def _act(self, p: int, a: int) -> None:
        self.passes = self.passes + 1 if a == PASS else 0
        if a == PASS:
            self._note(p, "pass")
        elif a < RESERVE:
            gems = TAKES[a - TAKE] if a < PAIR else (a - PAIR,) * 2
            for c in gems:
                self.bank[c] -= 1
                self.tokens[p][c] += 1
            self._note(p, "take", gems=list(gems))
        elif a < BUY:
            seen = a < RESERVE_DECK
            card = self._draw_from(a - RESERVE) if seen else self.decks[a - RESERVE_DECK].pop()
            self.hand[p].append((card, seen))
            gold = self.bank[GOLD] > 0
            self.bank[GOLD] -= gold
            self.tokens[p][GOLD] += gold
            self._note(p, "reserve", card=card, seen=seen, gold=gold)
        elif a < BUY_CHOOSE:
            self._buy(p, a - BUY, self.payment(p, self.card_at(p, a - BUY)))
        else:
            place = a - BUY_CHOOSE
            self.paying = (place, self.payment(p, self.card_at(p, place)))
            self.phase = PAY

    def _draw_from(self, place: int) -> int:
        """Take a face-up card; its deck fills the gap."""
        card, deck = self.board[place], self.decks[place // N_FACE_UP]
        self.board[place] = deck.pop() if deck else None
        return card

    def _buy(self, p: int, place: int, pay: list[int]) -> None:
        card = self._draw_from(place) if place < N_BOARD else self.hand[p].pop(place - N_BOARD)[0]
        for c, n in enumerate(pay):
            self.tokens[p][c] -= n
            self.bank[c] += n
        self.bought[p].append(card)
        self.bonus[p][CARDS[card].color] += 1
        self.points[p] += CARDS[card].points
        self._note(p, "buy", card=card, pay=list(pay), reserved=place >= N_BOARD)

    def _visit(self, p: int, place: int) -> None:
        self.visits[p].append(self.nobles[place])
        self._note(p, "noble", noble=self.nobles[place])
        self.nobles[place] = None
        self.points[p] += NOBLE_POINTS

    def _end_turn(self, p: int) -> None:
        if sum(self.tokens[p]) > TOKEN_LIMIT:
            self.phase = RETURN
            return
        nobles = self.visitors(p)
        if len(nobles) > 1:
            self.phase = NOBLE
            return
        if nobles:
            self._visit(p, nobles[0])
        self._next()

    def _next(self) -> None:
        p, self.phase = self.turn, TURN
        if self.points[p] >= GOAL and not self.last_round:
            self.last_round = True
            if p < self.n - 1:
                self._note(p, "last_round")
        self.turn = (p + 1) % self.n
        self.rounds += self.turn == 0
        if (self.turn == 0 and self.last_round) or self.passes >= self.n or self.rounds >= MAX_ROUNDS:
            self.phase = OVER
