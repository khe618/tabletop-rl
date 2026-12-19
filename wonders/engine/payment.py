"""Resource payment: every legal way to pay a cost (and the cheapest), plus build legality helpers.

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
- **The player chooses the purchase** (owner decision 2026-12-19).
  ``payment_options`` lists every distinct (coins to left, coins to right)
  split that legally pays a cost; when an action has more than one, the
  player gets a ``pay`` decision (see game.py). A split is legal when:

  * own production is used as fully as possible: the player buys only the
    units their own production cannot cover (rulebook: buy the *missing*
    resources). When own "one of" producers can be assigned in different
    ways that cover equally many units, each assignment leaves a different
    missing set and all of them count (e.g. own clay|ore for a clay + ore
    cost: buy the ore, *or* buy the clay);
  * the missing units are bought exactly (no surplus) from neighbours'
    tradable production, one unit per neighbour symbol, at that direction's
    price;
  * the total (including the bank's coin cost) is at most the coins held at
    the start of the turn.

  Splits that cost more than the minimum are legal and listed (e.g. buying
  from the dearer neighbour).
- ``cheapest_payment`` is the minimum-total option, ties broken by paying the
  left neighbour as much as possible (minimum paid to the right). Bots use it
  to value builds; legality of an action is "at least one option exists",
  which is the same as ``cheapest_payment`` not being None.

``cheapest_payment`` / ``payment_options`` only cover the *cost* of a card or
stage; chain freebies and Olympia free builds are handled by the callers
(``build_cost``, ``build_options``).
"""

from __future__ import annotations

from functools import lru_cache
from typing import NamedTuple

from .cards import Card, Cost, load_cards, load_wonders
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
    key = _solver_key(state, p, _cost_vec(cost))
    if key is not None:
        res = _solve_raw(*key)
        if res is None:
            return None
        pay = Payment(res[0], res[1], cost.coin)
    else:
        pay = Payment(0, 0, cost.coin)
    if pay.total > state.coins[p]:
        return None
    return pay


_ZERO = (0,) * N_RES


def _covered(need, fixed) -> bool:
    for a, b in zip(need, fixed):
        if a > b:
            return False
    return True


def _solver_key(state: State, p: int, need: tuple[int, ...]):
    """Raw memo key (production signatures) for ``_solve_raw`` /
    ``_options_raw``, or None when own fixed production already covers ``need``."""
    me = state.info(p)
    if _covered(need, me.own_fixed):
        return None
    L = state.info(state.left(p))
    R = state.info(state.right(p))
    return (need, me.own_fixed, me.own_flex, L.trade_fixed, L.trade_flex,
            R.trade_fixed, R.trade_flex, me.price_left, me.price_right)


def _canon(need, own_fixed, own_flex, lfix, lflex, rfix, rflex, lprice, rprice):
    """Canonical solver input: own fixed production is subtracted, producers'
    options are cut down to the resources still missing (an option for
    anything else is the same as not using the producer), useless producers
    are dropped and neighbours' fixed counts are capped at what is missing.
    Different cities that are equivalent for this cost share a cache entry."""
    rem = tuple([n - f if n > f else 0 for n, f in zip(need, own_fixed)])

    def cut(flex):
        out = []
        for o in flex:
            k = tuple([r for r in o if rem[r]])
            if k:
                out.append(k)
        out.sort()
        return tuple(out)

    return (rem, _ZERO, cut(own_flex), tuple([min(a, b) for a, b in zip(lfix, rem)]), cut(lflex),
            tuple([min(a, b) for a, b in zip(rfix, rem)]), cut(rflex), lprice, rprice)


# two cache levels: exact signatures (cheap to hash, hit most of the time),
# then canonical inputs (so equivalent positions share the solver's work)
@lru_cache(maxsize=1 << 18)
def _solve_raw(*key):
    return _solve(*_canon(*key))


@lru_cache(maxsize=1 << 16)
def _options_raw(*key):
    return _options(*_canon(*key))


# The most resource units any single cost asks for, and so the most coins one
# neighbour can ever receive for one payment (every unit bought at 2 coins).
MAX_COST_UNITS = max(
    [sum(c.cost.resources().values()) for c in load_cards()]
    + [sum(st.cost.resources().values()) for w in load_wonders()
       for side in (w.day, w.night) for st in side.stages])
MAX_SIDE_PAY = 2 * MAX_COST_UNITS


def payment_options(state: State, p: int, cost: Cost) -> list[Payment]:
    """Every legal way for seat ``p`` to pay ``cost`` now (see the module
    docstring), one per distinct (left, right) split, sorted cheapest first
    (ties: more to the left). Empty if the cost cannot be paid. The first
    option equals ``cheapest_payment``."""
    key = _solver_key(state, p, _cost_vec(cost))
    splits = ((0, 0),) if key is None else _options_raw(*key)
    budget = state.coins[p] - cost.coin
    return [Payment(l, r, cost.coin) for l, r in splits if l + r <= budget]


@lru_cache(maxsize=1 << 16)
def _options(need, own_fixed, own_flex, lfix, lflex, rfix, rflex, lprice, rprice):
    """All (pay_left, pay_right) splits, ignoring the coin budget, sorted by
    (total, right). Memoised on the production signatures like ``_solve``."""
    rem0 = tuple(max(0, need[i] - own_fixed[i]) for i in range(N_RES))
    if not any(rem0):
        return ((0, 0),)
    # 1) what own "one of" producers can cover: every assignment, keeping the
    #    ones that leave the fewest units missing (= own production used fully)
    missing: set[tuple[int, ...]] = set()
    seen: set = set()

    def own(k, rem):
        key = (k, tuple(rem))
        if key in seen:
            return
        seen.add(key)
        if k == len(own_flex):
            missing.add(key[1])
            return
        for r in own_flex[k]:
            if rem[r]:
                rem[r] -= 1
                own(k + 1, rem)
                rem[r] += 1
        own(k + 1, rem)

    own(0, list(rem0))
    fewest = min(sum(m) for m in missing)
    missing = {m for m in missing if sum(m) == fewest}
    if not fewest:
        return ((0, 0),)

    # 2) buy exactly the missing units from neighbours' tradable production
    lp = [lprice[0] if i < 4 else lprice[1] for i in range(N_RES)]
    rp = [rprice[0] if i < 4 else rprice[1] for i in range(N_RES)]
    flex = [(1, o) for o in lflex] + [(2, o) for o in rflex]
    splits: set[tuple[int, int]] = set()
    visited: set = set()

    def finish(rem, lpay, rpay):
        acc = {(lpay, rpay)}
        for i in range(N_RES):
            n = rem[i]
            if not n:
                continue
            lo, hi = max(0, n - rfix[i]), min(n, lfix[i])
            if lo > hi:
                return
            a, b = lp[i], rp[i]
            acc = {(x + t * a, y + (n - t) * b) for x, y in acc for t in range(lo, hi + 1)}
        splits.update(acc)

    def nb(k, rem, lpay, rpay):
        key = (k, tuple(rem), lpay, rpay)
        if key in visited:
            return
        visited.add(key)
        if k == len(flex) or not any(rem):
            finish(rem, lpay, rpay)
            return
        owner, opts = flex[k]
        for r in opts:
            if rem[r]:
                rem[r] -= 1
                if owner == 1:
                    nb(k + 1, rem, lpay + lp[r], rpay)
                else:
                    nb(k + 1, rem, lpay, rpay + rp[r])
                rem[r] += 1
        nb(k + 1, rem, lpay, rpay)

    for m in missing:
        nb(0, list(m), 0, 0)
    for l, r in splits:
        if l > MAX_SIDE_PAY or r > MAX_SIDE_PAY:  # cannot happen; guards the encoding
            raise AssertionError(f"split {(l, r)} exceeds MAX_SIDE_PAY={MAX_SIDE_PAY}")
    return tuple(sorted(splits, key=lambda x: (x[0] + x[1], x[1])))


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


def build_options(state: State, p: int, card: Card) -> list[Payment]:
    """All payments for a normal build of ``card`` (``[FREE]`` for a chain
    build); empty if the build is illegal."""
    if is_duplicate(state, p, card):
        return []
    if chain_free(state, p, card):
        return [FREE]
    return payment_options(state, p, card.cost)


def stage_options(state: State, p: int) -> list[Payment]:
    """All payments for seat ``p``'s next wonder stage; empty if none/illegal."""
    side = state.wonder_side(p)
    n = len(state.wonder_cards[p])
    if n >= len(side.stages):
        return []
    return payment_options(state, p, side.stages[n].cost)


def stage_cost(state: State, p: int) -> Payment | None:
    """Payment for seat ``p``'s next wonder stage, or None (all built / unaffordable)."""
    side = state.wonder_side(p)
    n = len(state.wonder_cards[p])
    if n >= len(side.stages):
        return None
    return cheapest_payment(state, p, side.stages[n].cost)
