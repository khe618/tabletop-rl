"""Payment choice: payment_options, the ``pay`` decision, encoding, bots.

Seat 0's left neighbour is seat 1, right is seat 2. Starting resources:
halikarnassos=loom, babylon=wood, rhodes=ore, gizah=stone, olympia=clay,
alexandria=glass, ephesos=papyrus.
"""

import random
from collections import Counter

import pytest

from tabletop_rl.games.seven_wonders.bots import GreedyBot, RandomBot, make_bot
from tabletop_rl.games.seven_wonders.engine.cards import Cost, load_cards, load_wonders
from tabletop_rl.games.seven_wonders.engine.game import (
    ACTION_SIZE, PAY, PAY_BASE, PAY_K, Action, action_index, index_action,
    legal_actions, legal_mask, payment_choices, priced_actions, step,
)
from tabletop_rl.games.seven_wonders.engine.log import load, replay, save
from tabletop_rl.games.seven_wonders.engine.payment import (
    MAX_COST_UNITS, MAX_SIDE_PAY, Payment, _options, cheapest_payment, payment_options,
)
from tabletop_rl.games.seven_wonders.engine.state import N_RES
from tabletop_rl.games.seven_wonders.sim import run_game

from helpers import random_play, scenario

W = ("halikarnassos", "babylon", "rhodes")  # p0 loom, p1 (left) wood, p2 (right) ore
D = Action


def splits(opts):
    return [(o.left, o.right) for o in opts]


# --------------------------------------------------------- brute-force reference
def brute_splits(need, own_fixed, own_flex, lfix, lflex, rfix, rflex, lprice, rprice):
    """Reference for ``_options``: assign every needed unit to a distinct
    producer symbol (own, left or right); keep assignments that use as many
    own symbols as possible; collect the distinct (left, right) coin splits."""
    lp = [lprice[0] if i < 4 else lprice[1] for i in range(N_RES)]
    rp = [rprice[0] if i < 4 else rprice[1] for i in range(N_RES)]
    src = []  # (owner, resource options)
    for owner, fixed, flex in ((0, own_fixed, own_flex), (1, lfix, lflex), (2, rfix, rflex)):
        for i, n in enumerate(fixed):
            src += [(owner, (i,))] * min(n, need[i])  # more copies than needed never matter
        src += [(owner, o) for o in flex if any(need[r] for r in o)]
    units = [i for i in range(N_RES) for _ in range(need[i])]
    found: dict[int, set] = {}

    def rec(k, used, own, L, R, last):
        if k == len(units):
            found.setdefault(own, set()).add((L, R))
            return
        start = last + 1 if k and units[k] == units[k - 1] else 0
        r = units[k]
        for j in range(start, len(src)):
            if j in used or r not in src[j][1]:
                continue
            owner = src[j][0]
            used.add(j)
            rec(k + 1, used, own + (owner == 0), L + (lp[r] if owner == 1 else 0),
                R + (rp[r] if owner == 2 else 0), j)
            used.discard(j)

    rec(0, set(), 0, 0, 0, -1)
    if not found:
        return []
    return sorted(found[max(found)], key=lambda x: (x[0] + x[1], x[1]))


def brute_state(s, p, cost):
    from tabletop_rl.games.seven_wonders.engine.payment import _cost_vec
    me, L, R = s.info(p), s.info(s.left(p)), s.info(s.right(p))
    sp = brute_splits(_cost_vec(cost), me.own_fixed, me.own_flex, L.trade_fixed, L.trade_flex,
                      R.trade_fixed, R.trade_flex, me.price_left, me.price_right)
    return [x for x in sp if x[0] + x[1] + cost.coin <= s.coins[p]]


def test_options_match_brute_force_on_random_production():
    rng = random.Random(1)

    def rfix(k):
        v = [0] * N_RES
        for _ in range(k):
            v[rng.randrange(N_RES)] += 1
        return tuple(v)

    def rflex(k):
        return tuple(sorted(tuple(sorted(rng.sample(range(N_RES), rng.choice([2, 2, 3, 4]))))
                            for _ in range(k)))

    multi = 0
    for _ in range(3000):
        args = (rfix(rng.randint(1, 5)), rfix(rng.randint(0, 2)), rflex(rng.randint(0, 3)),
                rfix(rng.randint(0, 3)), rflex(rng.randint(0, 3)),
                rfix(rng.randint(0, 3)), rflex(rng.randint(0, 3)),
                (rng.choice([1, 2]), rng.choice([1, 2])), (rng.choice([1, 2]), rng.choice([1, 2])))
        got = list(_options(*args)) if _options(*args) else []
        want = brute_splits(*args)
        # _options returns ((0, 0),) when covered and () when impossible
        assert sorted(got) == sorted(want), args
        assert got == sorted(got, key=lambda x: (x[0] + x[1], x[1]))
        multi += len(want) > 1
    assert multi > 300


def test_options_match_brute_force_on_game_states_and_cheapest_is_first():
    costs = [c.cost for c in load_cards()] + [st.cost for w in load_wonders()
                                              for side in (w.day, w.night) for st in side.stages]
    rng = random.Random(0)
    checked = multi = 0
    for seed in range(30):
        rec = []
        random_play(seed, rec, prefer_build=True)
        for st, _ in rec[::2]:
            for p in range(3):
                for cost in rng.sample(costs, 8):
                    opts = payment_options(st, p, cost)
                    assert splits(opts) == brute_state(st, p, cost), (seed, p, cost)
                    cheap = cheapest_payment(st, p, cost)
                    assert (opts[0] if opts else None) == cheap
                    assert all(o.bank == cost.coin for o in opts)
                    assert len(set(splits(opts))) == len(opts)
                    checked += 1
                    multi += len(opts) > 1
    assert checked > 1000 and multi > 50


# ----------------------------------------------------------------- scenarios
def test_non_minimal_splits_are_offered():
    # ore on both sides; west trading post makes the left one cost 1
    s = scenario(W, coins=[10, 0, 0], cities=[["west_trading_post"], ["ore_vein"], []])
    assert splits(payment_options(s, 0, Cost(ore=1))) == [(1, 0), (0, 2)]
    # ... and both units of a 2-ore cost can only be one from each side
    assert splits(payment_options(s, 0, Cost(ore=2))) == [(1, 2)]
    # without a discount the two choices tie; left first, like cheapest_payment
    s = scenario(W, coins=[10, 0, 0], cities=[[], ["ore_vein"], []])
    assert splits(payment_options(s, 0, Cost(ore=1))) == [(2, 0), (0, 2)]
    assert cheapest_payment(s, 0, Cost(ore=1)) == Payment(2, 0, 0)


def test_coin_budget_filters_options():
    s = scenario(W, coins=[1, 0, 0], cities=[["west_trading_post"], ["ore_vein"], []])
    assert splits(payment_options(s, 0, Cost(ore=1))) == [(1, 0)]
    s = scenario(W, coins=[0, 0, 0], cities=[["west_trading_post"], ["ore_vein"], []])
    assert payment_options(s, 0, Cost(ore=1)) == []


def test_never_buy_what_own_production_covers():
    # own wood: never buy wood from babylon even though it is for sale
    s = scenario(W, coins=[10, 0, 0], cities=[["lumber_yard"], [], []])
    assert payment_options(s, 0, Cost(wood=1)) == [Payment(0, 0, 0)]
    # own wood|stone (timber_yard): wood is covered by it -> single free option
    s = scenario(W, coins=[10, 0, 0], cities=[["timber_yard"], [], []])
    assert payment_options(s, 0, Cost(wood=1)) == [Payment(0, 0, 0)]
    # own clay|ore must cover one of clay/ore; buy the *other* one only
    s = scenario(W, coins=[10, 0, 0], cities=[["clay_pit"], ["clay_pool"], []])
    assert splits(payment_options(s, 0, Cost(clay=1, ore=1))) == [(2, 0), (0, 2)]
    # (never (2, 2): that would buy both while clay_pit makes one of them)


def test_coin_only_and_chain_costs_have_one_option():
    s = scenario(W, coins=[3, 3, 3], hands=[["clay_pit"], ["altar"], ["theater"]])
    assert payment_choices(s, 0, D("build", "clay_pit")) == [Payment(0, 0, 1)]
    s = scenario(W, coins=[0, 0, 0], cities=[["theater"], [], []], hands=[["gardens"], [], []])
    assert payment_choices(s, 0, D("build", "gardens")) == [Payment(0, 0, 0)]


def test_encoding_bound_comes_from_the_data():
    assert MAX_COST_UNITS == 7 and MAX_SIDE_PAY == 14 and PAY_K == 15
    assert PAY_BASE == 4 * 77 and ACTION_SIZE == PAY_BASE + PAY_K * PAY_K


# ------------------------------------------------------------ decision flow
def _two_way_barracks(coins0=5):
    # p0 builds barracks (1 ore): ore_vein on the left, rhodes ore on the right
    return scenario(W, coins=[coins0, 0, 0], cities=[[], ["ore_vein"], []],
                    hands=[["barracks", "altar"], ["baths", "well"], ["theater", "tavern"]])


def test_ambiguous_build_gets_a_pay_decision_then_resolves():
    s = _two_way_barracks()
    s1 = step(s, {0: D("build", "barracks"), 1: D("discard", "baths"), 2: D("discard", "theater")})
    assert s1.pending.kind == PAY and s1.pending.players == [0]
    # nothing resolved yet: hands, cities, coins unchanged; picks held
    assert s1.hands == s.hands and s1.cities == s.cities and s1.coins == s.coins
    assert s1.held[0] == ["build", "barracks"] and s1.held_kind == "pick"
    assert s1.decisions == s.decisions + 1
    assert legal_actions(s1, 0) == [D(PAY, (2, 0)), D(PAY, (0, 2))]
    assert legal_actions(s1, 1) == [] and legal_actions(s1, 2) == []
    s2 = step(s1, {0: D(PAY, (0, 2))})
    assert s2.pending.kind == "pick" and s2.turn == 2 and not s2.held
    assert s2.coins == [5 - 2, 3, 2 + 3]
    assert s2.cities[0] == ["barracks"]
    e0 = next(e for e in s2.last if e["player"] == 0)
    assert e0["pay"] == [0, 2, 0] and e0["card"] == "barracks"
    assert {e["player"] for e in s2.last} == {0, 1, 2}
    # the other split pays the left neighbour instead
    s2b = step(s1, {0: [PAY, [2, 0]]})   # JSON-style action is accepted
    assert s2b.coins == [3, 2 + 3, 3]


def test_single_option_builds_skip_pay():
    # only rhodes sells ore -> one option, no pay decision
    s = scenario(W, coins=[5, 0, 0], hands=[["barracks", "altar"], ["baths", "well"], ["theater", "tavern"]])
    assert len(payment_choices(s, 0, D("build", "barracks"))) == 1
    s1 = step(s, {0: D("build", "barracks"), 1: D("discard", "baths"), 2: D("discard", "theater")})
    assert s1.pending.kind == "pick" and s1.turn == 2 and s1.coins == [3, 3, 5]


def test_several_payers_choose_simultaneously():
    # p0 barracks (ore both sides); p1 (babylon) stockade?  p1 owns wood.  Use
    # p2 (rhodes): guard_tower needs clay -> clay_pool on p0 (its left is 0) and
    # clay_pool on p1 (its right).
    s = scenario(W, coins=[5, 0, 5], cities=[["clay_pool"], ["ore_vein", "clay_pool"], []],
                 hands=[["barracks", "altar"], ["baths", "well"], ["guard_tower", "tavern"]])
    s1 = step(s, {0: D("build", "barracks"), 1: D("discard", "baths"), 2: D("build", "guard_tower")})
    assert s1.pending.kind == PAY and s1.pending.players == [0, 2]
    with pytest.raises(ValueError):
        step(s1, {0: D(PAY, (2, 0))})                     # p2 missing
    with pytest.raises(ValueError):
        step(s1, {0: D(PAY, (2, 0)), 1: D(PAY, (0, 0)), 2: D(PAY, (2, 0))})  # p1 not to act
    with pytest.raises(ValueError):
        step(s1, {0: D(PAY, (1, 0)), 2: D(PAY, (2, 0))})  # not an option
    with pytest.raises(ValueError):
        step(s1, {0: D("build", "barracks"), 2: D(PAY, (2, 0))})  # card action during pay
    s2 = step(s1, {0: D(PAY, (2, 0)), 2: D(PAY, (0, 2))})
    # p0 pays 2 to p1 (left); p2 pays 2 to its right neighbour p1; p1 discards +3
    assert s2.coins == [3, 2 + 2 + 3, 3]


def test_pay_actions_only_in_pay_decisions():
    s = _two_way_barracks()
    with pytest.raises(ValueError):
        step(s, {0: D(PAY, (2, 0)), 1: D("discard", "baths"), 2: D("discard", "theater")})


def test_free_builds_never_need_pay():
    # Olympia day stage 2 = free first card of each colour; barracks has 2 ways to pay
    s = scenario(("olympia", "gizah", "rhodes"), stages=[2, 0, 0], coins=[5, 0, 0],
                 cities=[[], ["ore_vein"], []],
                 hands=[["barracks", "altar"], ["well", "baths"], ["tavern", "theater"]], turn=2)
    assert len(payment_choices(s, 0, D("build", "barracks"))) == 2
    assert payment_choices(s, 0, D("build_free", "barracks")) == [Payment(0, 0, 0)]
    s1 = step(s, {0: D("build_free", "barracks"), 1: D("discard", "well"), 2: D("discard", "tavern")})
    assert s1.pending.kind == "pick" and "barracks" in s1.cities[0] and s1.coins[0] == 5


def test_seventh_card_build_can_need_pay():
    s = scenario(("babylon", "gizah", "rhodes"), sides=("night", "day", "day"), stages=[1, 0, 0],
                 cities=[[], ["ore_vein"], []],
                 hands=[["altar", "barracks"], ["baths", "well"], ["stockade", "theater"]],
                 turn=6, coins=[3, 0, 0])
    s = step(s, {0: D("discard", "altar"), 1: D("discard", "baths"), 2: D("discard", "stockade")})
    assert s.pending.kind == "seventh"
    s = step(s, {0: D("build", "barracks")})
    assert s.pending.kind == PAY and s.pending.players == [0] and s.held_kind == "seventh"
    s = step(s, {0: D(PAY, (2, 0))})
    assert s.coins == [6 - 2, 3 + 2, 3] and "barracks" in s.cities[0]
    assert s.age == 2 and s.pending.kind == "pick"


# ------------------------------------------------------------------ encoding
def test_pay_encoding_round_trip_and_mask():
    for left in range(PAY_K):
        for right in range(PAY_K):
            a = D(PAY, (left, right))
            i = action_index(a)
            assert PAY_BASE <= i < ACTION_SIZE and index_action(i) == a
    with pytest.raises(ValueError):
        action_index(D(PAY, (PAY_K, 0)))
    s1 = step(_two_way_barracks(), {0: D("build", "barracks"), 1: D("discard", "baths"),
                                     2: D("discard", "theater")})
    m = legal_mask(s1, 0)
    assert m.sum() == 2 and m[PAY_BASE + 2 * PAY_K] and m[PAY_BASE + 2]
    assert not legal_mask(s1, 1).any()
    assert index_action(PAY_BASE + 2, s1, 0) == D(PAY, (0, 2))
    with pytest.raises(ValueError):
        index_action(PAY_BASE + 1, s1, 0)
    # priced_actions agrees with legal_actions and carries the payment
    assert priced_actions(s1, 0) == [(D(PAY, (2, 0)), Payment(2, 0, 0)),
                                     (D(PAY, (0, 2)), Payment(0, 2, 0))]


def test_priced_actions_carry_the_cheapest_payment():
    rec = []
    random_play(5, rec, prefer_build=True)
    for st, _ in rec:
        for p in st.pending.players:
            pa = priced_actions(st, p)
            assert [a for a, _ in pa] == legal_actions(st, p)
            for a, pay in pa:
                if st.pending.kind == "pay":
                    assert (pay.left, pay.right) == a.split
                else:
                    assert pay == payment_choices(st, p, a)[0]


# ---------------------------------------------------------------------- bots
def test_greedy_pays_the_minimum_and_funds_the_trailing_neighbour():
    s = _two_way_barracks()
    # give the left neighbour (p1) a big lead -> pay the right one
    s.cities[1] += ["altar", "theater", "baths"]
    s._cache.clear()
    s1 = step(s, {0: D("build", "barracks"), 1: D("discard", "well"), 2: D("discard", "theater")})
    a = GreedyBot().act(s1, 0, legal_actions(s1, 0), random.Random(0))
    assert a == D(PAY, (0, 2))
    # right neighbour leads -> pay the left one
    s = _two_way_barracks()
    s.cities[2] += ["altar", "baths"]
    s._cache.clear()
    s1 = step(s, {0: D("build", "barracks"), 1: D("discard", "baths"), 2: D("discard", "tavern")})
    assert GreedyBot().act(s1, 0, legal_actions(s1, 0), random.Random(0)) == D(PAY, (2, 0))
    # never pays more than the minimum
    s = scenario(W, coins=[10, 0, 0], cities=[["west_trading_post"], ["ore_vein"], ["altar", "baths"]],
                 hands=[["barracks", "altar"], ["baths", "well"], ["theater", "tavern"]])
    s1 = step(s, {0: D("build", "barracks"), 1: D("discard", "baths"), 2: D("discard", "theater")})
    assert legal_actions(s1, 0) == [D(PAY, (1, 0)), D(PAY, (0, 2))]
    assert GreedyBot().act(s1, 0, legal_actions(s1, 0), random.Random(0)) == D(PAY, (1, 0))


def test_random_bot_picks_pay_options_uniformly():
    s1 = step(_two_way_barracks(), {0: D("build", "barracks"), 1: D("discard", "baths"),
                                     2: D("discard", "theater")})
    rng = random.Random(0)
    got = Counter(RandomBot().act(s1, 0, legal_actions(s1, 0), rng) for _ in range(400))
    assert set(got) == {D(PAY, (2, 0)), D(PAY, (0, 2))} and min(got.values()) > 150


# ---------------------------------------------------------------------- logs
def test_replay_round_trip_with_pay_decisions(tmp_path):
    n_pay = 0
    for seed in range(30):
        log, final = run_game(seed, [make_bot("random"), make_bot("greedy"), make_bot("random")])
        pays = [d for d in log.actions if any(a.kind == PAY for a in d.values())]
        n_pay += len(pays)
        save(log, tmp_path / f"g{seed}.json")
        loaded = load(tmp_path / f"g{seed}.json")
        assert loaded == log
        states = replay(loaded)
        assert states[-1] == final
        for d in pays:
            for a in d.values():
                assert isinstance(a.split, tuple)
    assert n_pay > 20


def test_pay_state_json_round_trip_and_hidden_picks():
    import json
    from tabletop_rl.games.seven_wonders.engine.state import State
    s1 = step(_two_way_barracks(), {0: D("build", "barracks"), 1: D("discard", "baths"),
                                     2: D("discard", "theater")})
    s2 = State.from_dict(json.loads(json.dumps(s1.to_dict())))
    assert s2 == s1 and s2.held == s1.held and legal_actions(s2, 0) == legal_actions(s1, 0)
    assert step(s2, {0: D(PAY, (0, 2))}) == step(s1, {0: D(PAY, (0, 2))})
    # bots' pay choice must not depend on other players' held picks
    t = s1.copy()
    t.held[1] = ["discard", "well"]
    t.held[2] = ["discard", "tavern"]
    for bot in (GreedyBot(), RandomBot()):
        assert (bot.act(s1, 0, legal_actions(s1, 0), random.Random(3))
                == bot.act(t, 0, legal_actions(t, 0), random.Random(3)))
