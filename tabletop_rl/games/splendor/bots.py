"""Scripted Splendor bots: ``bot(state, seat, rng) -> action``. They look only at what
their seat may know.

- ``random``: any legal move.
- ``shopper``: buys the card with the most points it can afford, and otherwise takes gems
  towards the card it could buy soonest.
- ``planner``: weighs every card it can reach by its points, by what its color saves on the
  other cards and brings from the nobles, and by how many turns away it is; collects for the
  best one, and reserves it when gold is what it lacks.
"""

from __future__ import annotations

import random

from . import engine as g

COLORS = range(g.N_COLORS)


def random_bot(s: g.State, p: int, rng: random.Random) -> int:
    return rng.choice(s.legal())


def _missing(s: g.State, p: int, card: int) -> list[int]:
    """Gems still missing per color, gold aside."""
    have, bonus = s.tokens[p], s.bonus[p]
    return [max(0, n - bonus[c] - have[c]) for c, n in enumerate(g.CARDS[card].cost)]


def _turns(s: g.State, p: int, miss: list[int]) -> float:
    """About how many turns of taking gems that is."""
    total = sum(miss) - s.tokens[p][g.GOLD]
    if total <= 0:
        return 0.0
    return max(total / 2.6, (max(miss) - s.tokens[p][g.GOLD]) / 1.4, 1.0)


def _places(s: g.State, p: int) -> list[tuple[int, int]]:
    """(place, card) of every card ``p`` could buy some day without drawing."""
    return [(i, c) for i in range(g.N_PLACES) if (c := s.card_at(p, i)) is not None]


def _color_worth(s: g.State, p: int, places: list[tuple[int, int]]) -> list[float]:
    """What one more card of each color is worth, in points."""
    out = [0.0] * g.N_COLORS
    early = max(0.0, 1 - max(s.points) / g.GOAL)
    for _, card in places:
        k = g.CARDS[card]
        for c in COLORS:
            if k.cost[c] > s.bonus[p][c]:
                out[c] += (.06 + .035 * k.points) * early
    for noble in s.nobles:
        if noble is not None:
            need = [max(0, n - b) for n, b in zip(g.NOBLES[noble], s.bonus[p])]
            for c in COLORS:
                if need[c]:
                    out[c] += g.NOBLE_POINTS / (sum(need) + .5)
    return [w + .25 * early for w in out]


def _pay_towards(s: g.State, p: int, wants: list[tuple[float, list[int]]], legal: list[int], rng: random.Random) -> int | None:
    """The gems worth most to the wanted cards (weight, missing)."""
    best, most = None, 0.0
    room = g.TOKEN_LIMIT - sum(s.tokens[p])
    for a in legal:
        if a >= g.RESERVE:
            break
        gems = g.TAKES[a] if a < g.PAIR else (a - g.PAIR,) * 2
        worth = 0.0
        for weight, miss in wants:
            useful = sum(min(gems.count(c), miss[c]) for c in set(gems))
            worth += weight * min(useful, room)
        worth += 1e-6 * rng.random()
        if worth > most + 1e-5 or (best is None and worth > 1e-5):
            best, most = a, worth
    return best


def _give(s: g.State, p: int, target: int | None) -> int:
    """Give back the gem least needed for ``target``, and gold last."""
    cost = g.CARDS[target].cost if target is not None else (0,) * g.N_COLORS
    over = lambda c: s.tokens[p][c] - max(0, cost[c] - s.bonus[p][c])      # noqa: E731
    return g.GIVE + max((c for c in COLORS if s.tokens[p][c]), key=lambda c: (over(c), s.tokens[p][c]), default=g.GOLD)


def planner(s: g.State, p: int, rng: random.Random) -> int:
    legal = s.legal()
    if len(legal) == 1:
        return legal[0]
    if s.phase == g.PAY:
        return g.PAID
    if s.phase == g.NOBLE:
        return legal[0]
    places = _places(s, p)
    worth = _color_worth(s, p, places)
    plans = []                                                   # (rate, value, turns, place, card, missing)
    for place, card in places:
        k, miss = g.CARDS[card], _missing(s, p, card)
        turns = _turns(s, p, miss)
        value = k.points + worth[k.color]
        if s.points[p] + k.points >= g.GOAL:
            value += 10
        plans.append((value / (turns + 1.2), value, turns, place, card, miss))
    plans.sort(key=lambda x: -x[0])
    if s.phase == g.RETURN:
        return _give(s, p, plans[0][4] if plans else None)
    can = [x for x in plans if x[2] == 0 and g.BUY + x[3] in legal]
    if can and (can[0] is plans[0] or can[0][0] >= .6 * plans[0][0]):
        return g.BUY + can[0][3]
    if plans:
        _, _, _, place, card, miss = plans[0]
        short = sum(miss) - s.tokens[p][g.GOLD]
        if short == 1 and g.CARDS[card].points >= 2 and place < g.N_BOARD and s.bank[g.GOLD] and g.RESERVE + place in legal:
            return g.RESERVE + place
        a = _pay_towards(s, p, [(x[0] ** 2, x[5]) for x in plans[:5]], legal, rng)
        if a is not None:
            return a
        for x in plans:
            if g.RESERVE + x[3] in legal and x[3] < g.N_BOARD:
                return g.RESERVE + x[3]
    return g.BUY + can[0][3] if can else legal[0]


def shopper(s: g.State, p: int, rng: random.Random) -> int:
    legal = s.legal()
    if s.phase == g.PAY:
        return g.PAID
    if s.phase == g.NOBLE:
        return legal[0]
    near = sorted(((sum(m := _missing(s, p, c)), -g.CARDS[c].points, i, c, m) for i, c in _places(s, p)), key=lambda x: x[:3])
    if s.phase == g.RETURN:
        return _give(s, p, near[0][3] if near else None)
    can = [i for i in range(g.N_PLACES) if g.BUY + i in legal]
    if can:
        return g.BUY + max(can, key=lambda i: g.CARDS[s.card_at(p, i)].points)
    a = _pay_towards(s, p, [(1.0, near[0][4])], legal, rng) if near else None
    return legal[0] if a is None else a


BOTS = {"planner": planner, "shopper": shopper, "random": random_bot}
