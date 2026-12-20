"""Core state machine: random games, conservation, passing, military, turn resolution."""

import copy
import json
import random
from collections import Counter

import numpy as np
import pytest

from tabletop_rl.games.seven_wonders.engine.game import (
    ACTION_SIZE, CARD_NAMES, Action, action_index, all_game_cards, index_action,
    legal_actions, legal_mask, new_game, score, step,
)
from tabletop_rl.games.seven_wonders.engine.state import CARDS, State

from helpers import all_discard, random_play, scenario


# ------------------------------------------------------------ random games
def test_1000_random_games_conserve_cards_and_coins():
    expected = all_game_cards(3)
    kinds = Counter()
    for seed in range(1000):
        rng = random.Random(seed)
        s = new_game(seed)
        picks = Counter()  # (age, player) -> pick decisions
        extras = 0
        while not s.is_terminal:
            assert Counter(s.all_cards()) == expected
            assert min(s.coins) >= 0
            if s.pending.kind == "pick":
                for p in s.pending.players:
                    picks[(s.age, p)] += 1
            else:
                extras += 1
                kinds[s.pending.kind] += 1
            acts = {p: rng.choice(legal_actions(s, p)) for p in s.pending.players}
            s = step(s, acts)
        assert Counter(s.all_cards()) == expected
        assert min(s.coins) >= 0
        assert set(picks.values()) == {6} and len(picks) == 9
        assert all(not h for h in s.hands)
        assert all(not d for d in s.decks)
        assert s.decisions == 18 + extras
        assert len(score(s)) == 3
    assert kinds["pay"] > 100   # random play reaches the payment choice often


def test_build_heavy_random_games_conserve_cards():
    expected = all_game_cards(3)
    for seed in range(200):
        rec = []
        final = random_play(seed, rec, prefer_build=True)
        for st, _ in rec:
            assert Counter(st.all_cards()) == expected
            assert min(st.coins) >= 0
        assert Counter(final.all_cards()) == expected


def test_setup():
    s = new_game(42)
    assert s.coins == [3, 3, 3]
    assert [len(h) for h in s.hands] == [7, 7, 7]
    assert all(CARDS[c].age == 1 for h in s.hands for c in h)
    assert [len(d) for d in s.decks] == [0, 21, 21]
    assert len(s.removed) == 5 and all(CARDS[c].color == "purple" for c in s.removed)
    assert sum(CARDS[c].color == "purple" for c in s.decks[2]) == 5
    assert len(set(s.wonders)) == 3
    assert s.pending.kind == "pick" and s.pending.players == [0, 1, 2]
    s2 = new_game(1, wonders=["gizah", "rhodes", "olympia"], sides=["night", "day", "night"])
    assert s2.wonders == ["gizah", "rhodes", "olympia"] and s2.sides == ["night", "day", "night"]


def test_determinism_and_purity():
    rec1, rec2 = [], []
    a = random_play(7, rec1)
    b = random_play(7, rec2)
    assert a.to_dict() == b.to_dict()
    for (s1, _), (s2, _) in zip(rec1, rec2):
        assert s1.to_dict() == s2.to_dict()
    # replaying the same actions from the seed gives identical states
    s = new_game(7)
    for st, acts in rec1:
        assert s.to_dict() == st.to_dict()
        before = json.dumps(s.to_dict())
        s = step(s, acts)
        assert json.dumps(st.to_dict()) == before  # step did not mutate its input


def test_json_and_deepcopy_round_trip():
    rec = []
    random_play(3, rec)
    for st, _ in rec[::5]:
        d = json.loads(json.dumps(st.to_dict()))
        st2 = State.from_dict(d)
        assert st2 == st
        assert copy.deepcopy(st) == st
        assert legal_actions(st2, st2.pending.players[0]) == legal_actions(st, st.pending.players[0])


def test_illegal_actions_raise():
    s = new_game(0)
    other = next(c for c in s.hands[1] if c not in s.hands[0])
    with pytest.raises(ValueError):
        step(s, {0: Action("discard", other), 1: Action("discard", s.hands[1][0]),
                 2: Action("discard", s.hands[2][0])})
    with pytest.raises(ValueError):
        step(s, {0: Action("discard", s.hands[0][0])})  # missing players
    s = scenario(coins=[0, 0, 0], hands=[["clay_pit"], ["altar"], ["theater"]])
    with pytest.raises(ValueError):
        step(s, {0: Action("build", "clay_pit"), 1: Action("discard", "altar"),
                 2: Action("discard", "theater")})


# ------------------------------------------------------------ passing
def test_hands_pass_left_in_age_1_and_3_and_right_in_age_2():
    s = new_game(5)
    for age in (1, 2, 3):
        assert s.age == age and s.turn == 1
        acts = all_discard(s)
        rest = [[c for c in s.hands[p] if c != acts[p].card_id] for p in range(3)]
        s2 = step(s, acts)
        for p in range(3):
            if age == 2:   # right: seat p receives from its left neighbour p+1
                assert s2.hands[p] == rest[(p + 1) % 3]
            else:          # left: seat p receives from its right neighbour p-1
                assert s2.hands[p] == rest[(p - 1) % 3]
        # play out the age
        s = s2
        while s.turn != 1 or s.age == age:
            s = step(s, all_discard(s))
            if s.is_terminal:
                return


def test_turn_6_leftover_discarded_without_coins():
    s = scenario(hands=[["altar", "theater"], ["baths", "well"], ["stockade", "barracks"]],
                 turn=6, coins=[0, 0, 0])
    s2 = step(s, {0: Action("discard", "altar"), 1: Action("discard", "baths"),
                  2: Action("discard", "stockade")})
    assert s2.coins == [3, 3, 3]
    assert set(s2.discard) >= {"altar", "theater", "baths", "well", "stockade", "barracks"}
    assert s2.age == 2 and s2.turn == 1 and [len(h) for h in s2.hands] == [7, 7, 7]


def test_discard_gives_three_coins():
    s = new_game(0)
    s2 = step(s, all_discard(s))
    assert s2.coins == [6, 6, 6]


# ------------------------------------------------------------ military
@pytest.mark.parametrize("age,win", [(1, 1), (2, 3), (3, 5)])
def test_military_tokens(age, win):
    # p0: 3 shields, p1: 1 shield, p2: 1 shield (rhodes day stage 2 is 2 shields; not built)
    s = scenario(cities=[["stockade", "barracks", "guard_tower"], ["stockade"], ["barracks"]],
                 hands=[["altar", "theater"], ["baths", "well"], ["lumber_yard", "ore_vein"]],
                 age=age, turn=6)
    s2 = step(s, all_discard(s))
    assert sorted(s2.military[0]) == [win, win]
    assert s2.military[1] == [-1]   # tie with p2 -> nothing; loses to p0
    assert s2.military[2] == [-1]
    if age == 3:
        assert s2.is_terminal
        assert score(s2)[0].military == 2 * win


def test_military_left_right_asymmetric():
    # p0 1 shield, p1 (left) 2 shields, p2 (right) 0
    s = scenario(cities=[["stockade"], ["stockade", "barracks"], []],
                 hands=[["altar", "theater"], ["baths", "well"], ["lumber_yard", "ore_vein"]],
                 age=2, turn=6)
    s2 = step(s, all_discard(s))
    assert sorted(s2.military[0]) == [-1, 3]
    assert s2.military[1] == [3, 3]
    assert s2.military[2] == [-1, -1]


# ------------------------------------------------------------ turn resolution
def test_trade_income_arrives_after_the_turn_start_of_turn_coins():
    # p0 (halikarnassos, loom) has 2 coins and buys wood from p1 (babylon).
    # p1 has 0 coins: it cannot buy loom from p0 for its Apothecary even though
    # it receives 2 coins this very turn.
    s = scenario(("halikarnassos", "babylon", "rhodes"), coins=[2, 0, 0],
                 hands=[["stockade"], ["apothecary", "altar"], ["theater"]])
    assert Action("build", "stockade") in legal_actions(s, 0)
    assert Action("build", "apothecary") not in legal_actions(s, 1)
    s2 = step(s, {0: Action("build", "stockade"), 1: Action("discard", "altar"),
                  2: Action("discard", "theater")})
    assert s2.coins == [0, 2 + 3, 3]
    assert s2.cities[0] == ["stockade"]


def test_cannot_buy_from_a_building_built_this_turn():
    # p1 builds ore_vein this turn; p0 cannot use it to buy 2 ore this turn
    s = scenario(("halikarnassos", "babylon", "alexandria"), coins=[10, 0, 0],
                 hands=[["barracks"], ["ore_vein"], ["theater"]])
    assert Action("build", "barracks") not in legal_actions(s, 0)
    s2 = step(s, {0: Action("discard", "barracks"), 1: Action("build", "ore_vein"),
                  2: Action("discard", "theater")})
    assert s2.cities[1] == ["ore_vein"]


def test_coins_per_counts_neighbours_cards_built_same_turn():
    # p0 builds Vineyard (1 coin per brown in own + neighbours' cities) while p1
    # builds a brown card that same turn.
    s = scenario(cities=[["lumber_yard"], ["stone_pit"], []], coins=[0, 1, 0],
                 hands=[["vineyard"], ["foundry"], ["temple"]], age=2)
    s2 = step(s, {0: Action("build", "vineyard"), 1: Action("build", "foundry"),
                  2: Action("discard", "temple")})
    assert s2.coins[0] == 0 + 3      # lumber_yard, stone_pit, foundry
    assert s2.coins[1] == 0          # paid 1 coin for foundry


def test_immediate_coins_from_card_and_stage():
    # Lighthouse: 1 coin per yellow incl. itself; Ephesos day stage 2: 9 coins
    s = scenario(("gizah", "ephesos", "rhodes"),
                 cities=[["tavern", "marketplace", "glassworks_i"], ["sawmill"], []],
                 stages=[0, 1, 0], coins=[2, 0, 0],
                 hands=[["lighthouse"], ["altar"], ["theater"]], age=3)
    # lighthouse costs stone (gizah) + glass (glassworks); ephesos stage 2 costs 2 wood (sawmill)
    s2 = step(s, {0: Action("build", "lighthouse"), 1: Action("wonder", "altar"),
                  2: Action("discard", "theater")})
    assert s2.coins[0] == 2 + 3      # tavern, marketplace, lighthouse
    assert s2.coins[1] == 9
    assert len(s2.wonder_cards[1]) == 2


# ------------------------------------------------------------ action encoding
def test_action_encoding_round_trip_and_mask():
    assert len(CARD_NAMES) == 77 and ACTION_SIZE == 4 * 77 + 15 * 15
    for i in range(ACTION_SIZE):
        assert action_index(index_action(i)) == i
    rec = []
    random_play(11, rec)
    for st, _ in rec[::3]:
        for p in st.pending.players:
            m = legal_mask(st, p)
            acts = legal_actions(st, p)
            assert m.dtype == np.bool_ and m.shape == (ACTION_SIZE,)
            assert m.sum() == len(acts)
            for a in acts:
                assert m[action_index(a)]
                assert index_action(action_index(a), st, p) == a
    with pytest.raises(ValueError):
        index_action(ACTION_SIZE)
