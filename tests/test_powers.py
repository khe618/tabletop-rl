"""Wonder powers: Babylon night (7th card), Halikarnassos (build from discard), Olympia."""

import pytest

from tabletop_rl.games.seven_wonders.engine.game import Action, legal_actions, step

from helpers import scenario

D = Action  # shorthand


# ------------------------------------------------------------------ Babylon
def test_babylon_seventh_card_power_owned_before_turn_6():
    s = scenario(("babylon", "gizah", "rhodes"), sides=("night", "day", "day"), stages=[1, 0, 0],
                 hands=[["altar", "barracks"], ["baths", "well"], ["stockade", "theater"]],
                 turn=6, coins=[3, 0, 0])
    s = step(s, {0: D("discard", "altar"), 1: D("discard", "baths"), 2: D("discard", "stockade")})
    assert s.pending.kind == "seventh" and s.pending.players == [0]
    assert s.hands == [["barracks"], [], []]
    assert "barracks" not in s.discard and {"well", "theater"} <= set(s.discard)
    assert s.turn == 6 and s.age == 1
    # coins: start-of-extra-turn coins (3 + 3 = 6); buys ore from rhodes (right)
    assert D("build", "barracks") in legal_actions(s, 0)
    assert legal_actions(s, 1) == []
    s = step(s, {0: D("build", "barracks")})
    assert s.coins == [6 - 2, 3, 3 + 2]
    assert "barracks" in s.cities[0]
    # military for the age used the 7th card's shield; then Age II starts
    assert s.age == 2 and s.turn == 1 and s.pending.kind == "pick"
    assert s.military[0] == [1, 1]


def test_babylon_seventh_card_when_stage_built_on_turn_6():
    s = scenario(("babylon", "gizah", "rhodes"), sides=("night", "day", "day"), stages=[0, 0, 0],
                 cities=[["stone_pit"], [], []],
                 hands=[["altar", "theater"], ["baths", "well"], ["stockade", "barracks"]],
                 turn=6, coins=[3, 0, 0])
    assert D("wonder", "altar") in legal_actions(s, 0)  # 2 stone: stone_pit + gizah
    s = step(s, {0: D("wonder", "altar"), 1: D("discard", "baths"), 2: D("discard", "stockade")})
    assert s.pending.kind == "seventh" and s.hands[0] == ["theater"]
    s = step(s, {0: D("discard", "theater")})
    assert s.coins[0] == 3 - 2 + 3
    assert s.age == 2


def test_no_seventh_card_without_the_power():
    s = scenario(("babylon", "gizah", "rhodes"), sides=("day", "day", "day"), stages=[1, 0, 0],
                 hands=[["altar", "barracks"], ["baths", "well"], ["stockade", "theater"]], turn=6)
    s = step(s, {0: D("discard", "altar"), 1: D("discard", "baths"), 2: D("discard", "stockade")})
    assert s.age == 2 and s.pending.kind == "pick"
    assert "barracks" in s.discard


# ------------------------------------------------------------- Halikarnassos
def test_halikarnassos_builds_from_discard_including_this_turns_discards():
    s = scenario(("halikarnassos", "gizah", "rhodes"), stages=[1, 0, 0],
                 cities=[["glassworks_i", "press_i", "altar"], [], []],
                 discard=["altar", "theater"],
                 hands=[["baths", "well", "lumber_yard"], ["stockade", "stone_pit", "clay_pool"],
                        ["ore_vein", "tavern", "barracks"]],
                 turn=3, coins=[0, 3, 3])
    assert D("wonder", "baths") in legal_actions(s, 0)  # glass + papyrus, own
    s = step(s, {0: D("wonder", "baths"), 1: D("discard", "stockade"), 2: D("build", "ore_vein")})
    assert s.pending.kind == "discard_build" and s.pending.players == [0]
    opts = legal_actions(s, 0)
    assert {a.card_id for a in opts} == {"theater", "stockade"}  # altar is a duplicate
    assert all(a.kind == "build" for a in opts)
    assert s.turn == 3  # hands not passed yet
    coins_before = list(s.coins)
    s = step(s, {0: D("build", "stockade")})
    assert "stockade" in s.cities[0] and "stockade" not in s.discard
    assert s.coins == coins_before  # free
    assert s.turn == 4 and s.pending.kind == "pick" and s.pending.players == [0, 1, 2]
    assert len(s.hands[0]) == 2


def test_halikarnassos_skips_when_no_legal_card():
    s = scenario(("halikarnassos", "gizah", "rhodes"), stages=[1, 0, 0],
                 cities=[["glassworks_i", "press_i", "altar"], [], []],
                 discard=["altar"],
                 hands=[["baths", "well"], ["lumber_yard", "stone_pit"], ["ore_vein", "clay_pool"]],
                 turn=4)
    s = step(s, {0: D("wonder", "baths"), 1: D("build", "lumber_yard"), 2: D("build", "ore_vein")})
    assert s.pending.kind == "pick" and s.turn == 5


def test_halikarnassos_on_turn_6_with_babylon_seventh_card():
    # p0 Halikarnassos builds its discard stage on turn 6; p1 is Babylon night
    # with the seventh-card power. Turn-6 leftovers of p0 and p2 are in the
    # pile; Babylon's held card is not. Halikarnassos decides first.
    s = scenario(("halikarnassos", "babylon", "rhodes"), sides=("day", "night", "day"),
                 stages=[1, 1, 0], cities=[["glassworks_i", "press_i"], [], []],
                 hands=[["baths", "well"], ["altar", "theater"], ["stockade", "barracks"]],
                 turn=6, coins=[0, 0, 0])
    s = step(s, {0: D("wonder", "baths"), 1: D("discard", "altar"), 2: D("discard", "stockade")})
    assert s.pending.kind == "discard_build" and s.pending.players == [0]
    assert {a.card_id for a in legal_actions(s, 0)} == {"well", "altar", "stockade", "barracks"}
    s = step(s, {0: D("build", "barracks")})
    assert s.pending.kind == "seventh" and s.pending.players == [1]
    assert s.hands[1] == ["theater"]
    s = step(s, {1: D("build", "theater")})
    assert s.age == 2 and s.turn == 1
    # p0 has barracks (1 shield) vs 0 and 0
    assert s.military[0] == [1, 1]


def test_halikarnassos_night_every_stage_triggers():
    s = scenario(("halikarnassos", "gizah", "rhodes"), sides=("night", "day", "day"),
                 stages=[0, 0, 0], cities=[["clay_pool", "clay_pit"], [], []], discard=["altar"],
                 hands=[["baths", "well"], ["lumber_yard", "stone_pit"], ["ore_vein", "clay_pool"]],
                 turn=2)
    s = step(s, {0: D("wonder", "baths"), 1: D("build", "lumber_yard"), 2: D("build", "ore_vein")})
    assert s.pending.kind == "discard_build"
    s = step(s, {0: D("build", "altar")})
    assert s.cities[0][-1] == "altar" and s.turn == 3


# ------------------------------------------------------------------ Olympia
def test_olympia_free_first_of_each_color():
    s = scenario(("olympia", "gizah", "rhodes"), stages=[2, 0, 0], coins=[0, 0, 0],
                 cities=[["altar"], [], []],
                 hands=[["baths", "stockade", "theater"], ["well"], ["tavern"]], turn=2)
    acts = legal_actions(s, 0)
    assert D("build_free", "stockade") in acts       # no red card yet; normally unaffordable
    assert D("build_free", "baths") not in acts       # already has a blue card
    assert D("build_free", "theater") not in acts     # blue owned; and theater is free anyway
    assert D("build", "theater") in acts
    s2 = step(s, {0: D("build_free", "stockade"), 1: D("discard", "well"), 2: D("discard", "tavern")})
    assert s2.coins[0] == 0 and "stockade" in s2.cities[0]
    # build_free of an unowned colour that is already free to build isn't offered
    s = scenario(("olympia", "gizah", "rhodes"), stages=[2, 0, 0], hands=[["altar"], [], []])
    assert D("build_free", "altar") not in legal_actions(s, 0)
    assert D("build", "altar") in legal_actions(s, 0)


def test_olympia_free_first_and_last_of_age():
    base = dict(wonders=("olympia", "gizah", "rhodes"), sides=("night", "day", "day"), coins=[0, 0, 0],
                hands=[["barracks", "baths"], ["well"], ["tavern"]])
    s = scenario(**base, stages=[1, 0, 0], turn=1)
    assert D("build_free", "barracks") in legal_actions(s, 0)
    s = scenario(**base, stages=[1, 0, 0], turn=2)
    assert D("build_free", "barracks") not in legal_actions(s, 0)
    s = scenario(**base, stages=[1, 0, 0], turn=6)
    assert D("build_free", "barracks") not in legal_actions(s, 0)
    s = scenario(**base, stages=[2, 0, 0], turn=6)
    assert D("build_free", "barracks") in legal_actions(s, 0)
    s2 = step(s, {0: D("build_free", "barracks"), 1: D("discard", "well"), 2: D("discard", "tavern")})
    assert "barracks" in s2.cities[0] and s2.age == 2


def test_olympia_build_free_still_forbids_duplicates():
    s = scenario(("olympia", "gizah", "rhodes"), sides=("night", "day", "day"), stages=[1, 0, 0],
                 coins=[0, 0, 0], cities=[["barracks"], [], []],
                 hands=[["barracks"], ["well"], ["tavern"]], turn=1)
    assert legal_actions(s, 0) == [D("discard", "barracks")]
    with pytest.raises(ValueError):
        step(s, {0: D("build_free", "barracks"), 1: D("discard", "well"), 2: D("discard", "tavern")})


def test_power_gained_this_turn_does_not_apply_this_turn():
    # Olympia night stage 1 built on turn 1: free_first_of_age is for the next Age
    s = scenario(("olympia", "gizah", "rhodes"), sides=("night", "day", "day"), stages=[0, 0, 0],
                 coins=[10, 0, 0], cities=[["ore_vein"], [], []],
                 hands=[["barracks", "stockade"], ["well", "altar"], ["tavern", "theater"]], turn=1)
    s = step(s, {0: D("wonder", "barracks"), 1: D("discard", "well"), 2: D("discard", "tavern")})
    assert s.turn == 2
    assert all(a.kind != "build_free" for a in legal_actions(s, 0))
