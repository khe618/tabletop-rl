"""Payment / legality scenarios. Seat 0's left neighbour is seat 1, right is seat 2."""

from tabletop_rl.games.seven_wonders.engine.cards import Cost
from tabletop_rl.games.seven_wonders.engine.game import Action, legal_actions, step
from tabletop_rl.games.seven_wonders.engine.payment import Payment, build_cost, cheapest_payment, stage_cost
from tabletop_rl.games.seven_wonders.engine.state import CARDS

from helpers import scenario

# starting resources: gizah=stone, babylon=wood, rhodes=ore, olympia=clay,
# halikarnassos=loom, ephesos=papyrus, alexandria=glass
W = ("halikarnassos", "babylon", "rhodes")  # p0 loom, p1(left) wood, p2(right) ore


def pay(s, cost, p=0):
    return cheapest_payment(s, p, cost)


def test_own_production_is_free():
    s = scenario(W, cities=[["lumber_yard", "ore_vein"], [], []])
    assert pay(s, Cost(wood=1, ore=1, loom=1)) == Payment(0, 0, 0)


def test_own_one_of_producers_cover_any_combination():
    s = scenario(W, cities=[["clay_pit", "timber_yard"], [], []])  # clay|ore, wood|stone
    assert pay(s, Cost(clay=1, wood=1)) == Payment(0, 0, 0)
    assert pay(s, Cost(ore=1, stone=1)) == Payment(0, 0, 0)
    # clay+ore needs both from clay_pit -> one must be bought (ore from right @2)
    assert pay(s, Cost(clay=1, ore=1)) == Payment(0, 2, 0)


def test_buy_from_both_neighbours():
    s = scenario(W, coins=[10, 0, 0])
    # wood only from left (babylon), ore only from right (rhodes)
    assert pay(s, Cost(wood=1, ore=1)) == Payment(2, 2, 0)


def test_each_neighbour_symbol_bought_once_per_turn():
    s = scenario(W, coins=[10, 0, 0])
    assert pay(s, Cost(wood=2)) is None  # babylon has a single wood symbol
    s = scenario(W, cities=[[], ["sawmill"], []], coins=[10, 0, 0])  # Age II double wood
    assert pay(s, Cost(wood=3)) == Payment(6, 0, 0)
    assert pay(s, Cost(wood=4)) is None


def test_neighbour_one_of_producer_either_resource_but_only_one():
    s = scenario(W, cities=[[], ["clay_pit"], []], coins=[10, 0, 0])
    assert pay(s, Cost(clay=1)) == Payment(2, 0, 0)
    assert pay(s, Cost(ore=2)) == Payment(2, 2, 0)   # one from clay_pit, one from rhodes
    # clay_pit yields only one of clay/ore -> clay + 2 ore needs 3 symbols, only 2 for sale
    assert pay(s, Cost(clay=1, ore=2)) is None


def test_non_tradable_production_is_not_for_sale():
    # left neighbour owns a Caravansery (yellow, any common) - not buyable
    s = scenario(W, cities=[[], ["caravansery"], []], coins=[10, 0, 0])
    assert pay(s, Cost(clay=1)) is None
    # ... but its owner uses it
    assert pay(s, Cost(clay=1), p=1) == Payment(0, 0, 0)
    # wonder-stage production (Alexandria day stage 2) is not buyable either
    s = scenario(("halikarnassos", "alexandria", "rhodes"), stages=[0, 2, 0], coins=[10, 0, 0])
    assert pay(s, Cost(clay=1)) is None
    assert pay(s, Cost(clay=1), p=1) == Payment(0, 0, 0)


def test_starting_resource_is_tradable():
    s = scenario(W, coins=[10, 0, 0])
    assert pay(s, Cost(ore=1)) == Payment(0, 2, 0)


def test_discounts_per_direction():
    # ore on both sides: p1 = ore_vein, p2 = rhodes (ore)
    base = dict(wonders=W, coins=[10, 0, 0])
    s = scenario(**base, cities=[["west_trading_post"], ["ore_vein"], []])  # left common @1
    assert pay(s, Cost(ore=1)) == Payment(1, 0, 0)
    assert pay(s, Cost(ore=2)) == Payment(1, 2, 0)
    s = scenario(**base, cities=[["east_trading_post"], ["ore_vein"], []])  # right common @1
    assert pay(s, Cost(ore=1)) == Payment(0, 1, 0)
    # a common discount does not apply to rare resources
    s = scenario(("olympia", "alexandria", "ephesos"), coins=[10, 0, 0],
                 cities=[["west_trading_post", "east_trading_post"], [], []])
    assert pay(s, Cost(glass=1, papyrus=1)) == Payment(2, 2, 0)
    s = scenario(("olympia", "alexandria", "ephesos"), coins=[10, 0, 0],
                 cities=[["marketplace"], [], []])
    assert pay(s, Cost(glass=1, papyrus=1)) == Payment(1, 1, 0)


def test_tie_break_prefers_left():
    s = scenario(W, cities=[[], ["ore_vein"], []], coins=[10, 0, 0])
    assert pay(s, Cost(ore=1)) == Payment(2, 0, 0)


def test_insufficient_coins():
    s = scenario(W, coins=[3, 0, 0])
    assert pay(s, Cost(wood=1)) == Payment(2, 0, 0)
    assert pay(s, Cost(wood=1, ore=1)) is None          # needs 4 coins
    s = scenario(W, coins=[0, 0, 0])
    assert pay(s, Cost(coin=1)) is None
    assert pay(s, Cost(loom=1)) == Payment(0, 0, 0)     # own resource needs no coins


def test_coin_costs_go_to_the_bank():
    s = scenario(W, coins=[3, 3, 3], hands=[["clay_pit"], ["altar"], ["theater"]], turn=1)
    assert build_cost(s, 0, CARDS["clay_pit"]) == Payment(0, 0, 1)
    s2 = step(s, {0: Action("build", "clay_pit"), 1: Action("discard", "altar"),
                  2: Action("discard", "theater")})
    assert s2.coins == [2, 6, 6]


def test_chain_is_free_even_without_resources_or_coins():
    s = scenario(W, coins=[0, 0, 0], cities=[["theater"], [], []], hands=[["gardens"], [], []])
    assert build_cost(s, 0, CARDS["gardens"]) == Payment(0, 0, 0)
    assert Action("build", "gardens") in legal_actions(s, 0)


def test_duplicate_names_cannot_be_built():
    s = scenario(W, cities=[["glassworks_i"], [], []], hands=[["glassworks_ii"], [], []])
    assert build_cost(s, 0, CARDS["glassworks_ii"]) is None
    assert Action("build", "glassworks_ii") not in legal_actions(s, 0)


def test_wonder_stage_cost_and_all_built():
    s = scenario(W, coins=[10, 0, 0])  # halikarnassos day stage 1: 2 ore
    assert stage_cost(s, 0) is None  # only one ore for sale (rhodes)
    s = scenario(W, coins=[10, 0, 0], cities=[[], ["ore_vein"], []])
    assert stage_cost(s, 0) == Payment(2, 2, 0)
    s = scenario(W, stages=[3, 0, 0])
    assert stage_cost(s, 0) is None


def test_solver_prefers_own_flex_and_finds_global_optimum():
    # own: forum (glass|papyrus|loom, non-tradable) ; need glass + papyrus.
    # left alexandria sells glass, right ephesos sells papyrus; marketplace @1.
    s = scenario(("olympia", "alexandria", "ephesos"), coins=[10, 0, 0],
                 cities=[["forum", "marketplace"], [], []])
    assert pay(s, Cost(glass=1, papyrus=1)).total == 1
    # tie on total -> pay left
    assert pay(s, Cost(glass=1, papyrus=1)) == Payment(1, 0, 0)


# ------------------------------------------------------- brute-force cross-check
def _brute(s, p, cost):
    """Exhaustive reference: assign every needed unit to a distinct symbol."""
    from tabletop_rl.games.seven_wonders.engine.cards import RESOURCES
    me, L, R = s.info(p), s.info(s.left(p)), s.info(s.right(p))
    src = []  # (owner, options, price per resource index)
    def price(pr, i):
        return pr[0] if i < 4 else pr[1]
    for i, n in enumerate(me.own_fixed):
        src += [(0, (i,))] * n
    src += [(0, o) for o in me.own_flex]
    for owner, info in ((1, L), (2, R)):
        for i, n in enumerate(info.trade_fixed):
            src += [(owner, (i,))] * n
        src += [(owner, o) for o in info.trade_flex]
    units = [RESOURCES.index(r) for r, n in cost.resources().items() for _ in range(n)]
    best = [None]

    def rec(k, used, lp, rp, last):
        if best[0] is not None and lp + rp > best[0][0]:
            return
        if k == len(units):
            key = (lp + rp, rp)
            if best[0] is None or key < best[0]:
                best[0] = key
            return
        start = last + 1 if k and units[k] == units[k - 1] else 0
        for j in range(start, len(src)):
            if j in used or units[k] not in src[j][1]:
                continue
            owner = src[j][0]
            c = 0 if owner == 0 else price(me.price_left if owner == 1 else me.price_right, units[k])
            used.add(j)
            rec(k + 1, used, lp + (c if owner == 1 else 0), rp + (c if owner == 2 else 0), j)
            used.discard(j)

    rec(0, set(), 0, 0, -1)
    if best[0] is None:
        return None
    total, right = best[0]
    pay = Payment(total - right, right, cost.coin)
    return pay if pay.total <= s.coins[p] else None


def test_solver_matches_brute_force_on_random_game_states():
    import random as _r
    from tabletop_rl.games.seven_wonders.engine.cards import load_cards, load_wonders
    from helpers import random_play
    costs = [c.cost for c in load_cards()] + [st.cost for w in load_wonders()
                                              for side in (w.day, w.night) for st in side.stages]
    rng = _r.Random(0)
    checked = 0
    for seed in range(40):
        rec = []
        random_play(seed, rec, prefer_build=True)
        for st, _ in rec[::2]:
            for p in range(3):
                for cost in rng.sample(costs, 8):
                    assert cheapest_payment(st, p, cost) == _brute(st, p, cost), (seed, p, cost)
                    checked += 1
    assert checked > 1000
