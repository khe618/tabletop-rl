"""Resource payment: the cheapest way to pay a cost, plus build legality helpers.

Rules implemented (rulebook pp. 6-7):

- Own production is free: starting resource, brown/grey/yellow cards and wonder
  stages. Each resource symbol is used once per turn; a "one of" producer gives
  one of its resources.
- Missing resources may be bought from neighbours, but only their *tradable*
  production: starting resource, brown and grey cards. 2 coins each, or 1 coin
  with a matching ``trade_discount`` (common = wood/stone/clay/ore, rare =
  glass/loom/papyrus) for that direction. Each neighbour symbol can be bought
  once per turn by a given buyer, so a neighbour's "one of" producer yields one
  resource (buyer's choice), and an Age II brown that shows two symbols yields
  two.
- Production is read from the cities as they are at the *start* of the turn,
  so a building a neighbour constructs this turn cannot be bought from, and
  coins received this turn cannot be spent this turn (the engine checks the
  payment against start-of-turn coins).
- The engine chooses the purchase: minimum total coins, ties broken by paying
  the left neighbour as much as possible (i.e. minimum paid to the right).

``cheapest_payment`` only covers the *cost* of a card or stage; chain freebies
and Olympia free builds are handled by the callers (``build_cost``).
"""

from __future__ import annotations

from functools import lru_cache
from typing import NamedTuple

from .cards import Card, Cost
from .state import N_RES, RES_INDEX, State


class Payment(NamedTuple):
    left: int = 0    # coins paid to the left neighbour
    right: int = 0   # coins paid to the right neighbour
    bank: int = 0    # coins paid to the bank (coin costs)

    @property
    def total(self) -> int:
        return self.left + self.right + self.bank


FREE = Payment(0, 0, 0)


def cost_vector(cost: Cost) -> tuple[int, ...]:
    return _cost_vec(cost)


@lru_cache(maxsize=None)
def _cost_vec(cost: Cost) -> tuple[int, ...]:
    v = [0] * N_RES
    for r, n in cost.resources().items():
        v[RES_INDEX[r]] = n
    return tuple(v)


def cheapest_payment(state: State, p: int, cost: Cost) -> Payment | None:
    """Cheapest way for seat ``p`` to pay ``cost`` right now, or None if it
    cannot (missing resources, or not enough coins at the start of the turn)."""
    need = _cost_vec(cost)
    me = state.info(p)
    if any(need):
        L = state.info(state.left(p))
        R = state.info(state.right(p))
        res = _solve(need, me.own_fixed, me.own_flex,
                     L.trade_fixed, L.trade_flex, R.trade_fixed, R.trade_flex,
                     me.price_left, me.price_right)
        if res is None:
            return None
        pay = Payment(res[0], res[1], cost.coin)
    else:
        pay = Payment(0, 0, cost.coin)
    if pay.total > state.coins[p]:
        return None
    return pay


@lru_cache(maxsize=1 << 18)
def _solve(need, own_fixed, own_flex, lfix, lflex, rfix, rflex, lprice, rprice):
    """Min-cost purchase. Returns (pay_left, pay_right) or None if impossible.

    All arguments are hashable tuples so results are memoised: the same city
    signatures and cost recur constantly during self-play.
    """
    rem = [max(0, need[i] - own_fixed[i]) for i in range(N_RES)]
    if not any(rem):
        return (0, 0)
    # flexible producers: own (free), then left, then right neighbours'
    flex: list[tuple[int, tuple[int, ...]]] = [(0, o) for o in own_flex]
    flex += [(1, o) for o in lflex]
    flex += [(2, o) for o in rflex]
    lp = [lprice[0] if i < 4 else lprice[1] for i in range(N_RES)]
    rp = [rprice[0] if i < 4 else rprice[1] for i in range(N_RES)]
    best: list = [None]  # (total, right) best so far

    def finish(rem, lpay, rpay):
        # buy the rest from neighbours' fixed production, cheapest side first
        for i in range(N_RES):
            n = rem[i]
            if not n:
                continue
            if lp[i] <= rp[i]:  # left first on ties
                take = min(n, lfix[i]); lpay += take * lp[i]; n -= take
                take = min(n, rfix[i]); rpay += take * rp[i]; n -= take
            else:
                take = min(n, rfix[i]); rpay += take * rp[i]; n -= take
                take = min(n, lfix[i]); lpay += take * lp[i]; n -= take
            if n:
                return
        key = (lpay + rpay, rpay)
        if best[0] is None or key < best[0][:2]:
            best[0] = (lpay + rpay, rpay, lpay)

    def dfs(k, rem, lpay, rpay):
        if best[0] is not None and lpay + rpay > best[0][0]:
            return
        if k == len(flex) or not any(rem):
            finish(rem, lpay, rpay)
            return
        owner, opts = flex[k]
        useful = [r for r in opts if rem[r]]
        for r in useful:
            rem[r] -= 1
            if owner == 0:
                dfs(k + 1, rem, lpay, rpay)
            elif owner == 1:
                dfs(k + 1, rem, lpay + lp[r], rpay)
            else:
                dfs(k + 1, rem, lpay, rpay + rp[r])
            rem[r] += 1
        # skipping an own free producer is never better than using it
        if owner != 0 or not useful:
            dfs(k + 1, rem, lpay, rpay)

    dfs(0, rem, 0, 0)
    if best[0] is None:
        return None
    return (best[0][2], best[0][1])


# --------------------------------------------------------------------------- #
# Legality helpers
# --------------------------------------------------------------------------- #
def is_duplicate(state: State, p: int, card: Card) -> bool:
    """You can never build two cards with the same name."""
    return card.name in state.info(p).names


def chain_free(state: State, p: int, card: Card) -> bool:
    if not card.chain_in:
        return False
    syms = state.info(p).chain_symbols
    return any(s in syms for s in card.chain_in)


def build_cost(state: State, p: int, card: Card) -> Payment | None:
    """Payment to construct ``card`` normally (chain = free), or None if the
    build is illegal (duplicate name or unaffordable)."""
    if is_duplicate(state, p, card):
        return None
    if chain_free(state, p, card):
        return FREE
    return cheapest_payment(state, p, card.cost)


def stage_cost(state: State, p: int) -> Payment | None:
    """Payment for seat ``p``'s next wonder stage, or None (all built / unaffordable)."""
    side = state.wonder_side(p)
    n = len(state.wonder_cards[p])
    if n >= len(side.stages):
        return None
    return cheapest_payment(state, p, side.stages[n].cost)
