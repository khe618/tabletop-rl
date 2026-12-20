"""Scoring categories, science with wildcards, guilds, placings."""

import pytest

from tabletop_rl.games.seven_wonders.engine.scoring import placing, player_score, ranks, science_points, score

from helpers import scenario


@pytest.mark.parametrize("counts,wild,expected", [
    ((1, 0, 0), 0, 1),
    ((2, 0, 0), 0, 4),
    ((3, 0, 0), 0, 9),
    ((1, 1, 1), 0, 10),        # 1+1+1 + 7
    ((3, 2, 1), 0, 21),        # 9+4+1 + 7
    ((2, 2, 2), 0, 26),        # 12 + 14
    ((0, 0, 0), 1, 1),
    ((2, 2, 1), 1, 26),        # wildcard completes the third set -> (2,2,2)
    ((3, 1, 0), 1, 18),        # (3,1,1)=11+7=18 vs (4,1,0)=17
    ((0, 0, 0), 2, 4),         # (2,0,0) beats (1,1,0)
    ((3, 3, 2), 2, 55),        # (3,3,4)=34+21
    ((1, 1, 0), 2, 13),        # (1,1,2) or (2,1,1) = 6+7; beats (3,1,0)=10
])
def test_science(counts, wild, expected):
    assert science_points(counts, wild) == expected


def test_science_from_cards_and_wildcards():
    # Babylon day stage 2: science_choice; Scientists Guild: science_choice
    s = scenario(("babylon", "gizah", "rhodes"), stages=[2, 0, 0],
                 cities=[["apothecary", "workshop", "dispensary", "laboratory", "scientists_guild"], [], []])
    # compass 2, gear 2, tablet 0 + 2 wild -> (2,2,2) = 26
    b = player_score(s, 0)
    assert b.science == 26
    assert b.guilds == 0
    assert b.wonder == 3


def test_treasury_military_wonder_civilian():
    s = scenario(("gizah", "babylon", "rhodes"), stages=[3, 0, 0], coins=[11, 2, 0],
                 cities=[["altar", "theater", "palace"], [], []])
    s.military = [[1, 3, -1], [], [-1, -1]]
    b = player_score(s, 0)
    assert b.treasury == 3 and b.military == 3 and b.wonder == 3 + 5 + 7
    assert b.civilian == 3 + 3 + 8
    assert b.total == 3 + 3 + 15 + 14
    assert player_score(s, 2).military == -2


@pytest.mark.parametrize("guild,p0,p1,p2,expected", [
    ("workers_guild", [], ["lumber_yard", "sawmill"], ["ore_vein"], 3),
    ("craftsmens_guild", [], ["glassworks_i"], ["press_i", "loom_ii"], 6),
    ("magistrates_guild", ["altar"], ["altar", "theater"], ["temple"], 3),
    ("traders_guild", ["tavern"], ["marketplace"], ["vineyard", "forum"], 3),
    ("spies_guild", [], ["stockade", "walls"], ["barracks"], 3),
    ("philosophers_guild", ["school"], ["apothecary"], ["workshop", "library"], 3),
    ("shipowners_guild", ["lumber_yard", "glassworks_i", "press_i"], ["ore_vein"], [], 4),  # 1 brown + 2 grey + itself
])
def test_guilds(guild, p0, p1, p2, expected):
    s = scenario(cities=[p0 + [guild], p1, p2])
    assert player_score(s, 0).guilds == expected


def test_builders_and_decorators_guilds():
    # builders: 1 VP per stage in own + neighbours' cities
    s = scenario(("gizah", "babylon", "rhodes"), stages=[1, 2, 2],
                 cities=[["builders_guild"], [], []])
    assert player_score(s, 0).guilds == 5
    # decorators: 7 VP only if all stages built
    s = scenario(("gizah", "babylon", "rhodes"), stages=[2, 0, 0], cities=[["decorators_guild"], [], []])
    assert player_score(s, 0).guilds == 0
    s = scenario(("gizah", "babylon", "rhodes"), stages=[3, 0, 0], cities=[["decorators_guild"], [], []])
    assert player_score(s, 0).guilds == 7
    # rhodes night has only 2 stages
    s = scenario(("rhodes", "babylon", "gizah"), sides=("night", "day", "day"), stages=[2, 0, 0],
                 cities=[["decorators_guild"], [], []])
    assert player_score(s, 0).guilds == 7


def test_yellow_age_iii_end_game_points():
    s = scenario(("gizah", "babylon", "rhodes"), stages=[2, 0, 0], cities=[[
        "lighthouse", "haven", "chamber_of_commerce", "arena", "ludus", "tavern",   # 6 yellow
        "lumber_yard", "stone_pit",                                                # 2 brown
        "glassworks_i",                                                            # 1 grey
        "stockade", "barracks",                                                    # 2 red
    ], ["lumber_yard"], ["ore_vein"]])
    b = player_score(s, 0)
    # lighthouse 6 + haven 2 + chamber 2*1 + arena 2 + ludus 2
    assert b.commercial == 6 + 2 + 2 + 2 + 2
    assert b.civilian == 0


def test_placing_ties_broken_by_coins_and_shared_ranks():
    s = scenario(cities=[["altar"], ["theater"], ["baths"]], coins=[2, 5, 2])
    # all 3 VP civilian; treasury: 0, 1, 0 -> p1 leads
    assert [score(s)[p].total for p in range(3)] == [3, 4, 3]
    assert placing(s) == [1, 0, 2]
    assert ranks(s) == [2, 1, 2]
    s.coins = [5, 4, 3]  # treasury 1,1,1 -> totals tie at 4; coins break it
    assert placing(s) == [0, 1, 2]
    assert ranks(s) == [1, 2, 3]
