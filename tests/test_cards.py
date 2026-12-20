import copy
import json
import random
from collections import Counter

import numpy as np
import pytest

from tabletop_rl.games.seven_wonders.engine import cards as C
from tabletop_rl.games.seven_wonders.engine.cards import CardDataError


def raw_cards():
    return json.loads((C.DATA_DIR / "cards.json").read_text(encoding="utf-8"))


def raw_wonders():
    return json.loads((C.DATA_DIR / "wonders.json").read_text(encoding="utf-8"))


# --------------------------------------------------------------- totals
def test_total_copies_per_age_are_49_49_50():
    totals = Counter()
    for c in C.load_cards():
        totals[c.age] += len(c.min_players)
    assert totals == {1: 49, 2: 49, 3: 50}


def test_ten_guilds_each_one_copy_at_3_players():
    guilds = [c for c in C.load_cards() if c.color == "purple"]
    assert len(guilds) == 10
    assert all(c.age == 3 and c.min_players == (3,) for c in guilds)


@pytest.mark.parametrize("n", range(3, 8))
def test_total_deck_size_for_every_player_count(n):
    decks = C.build_decks(n, random.Random(n))
    assert [len(decks[a]) for a in (1, 2, 3)] == [7 * n] * 3


# --------------------------------------------------------------- 3-player decks
@pytest.mark.parametrize("seed", range(20))
def test_three_player_decks_are_21_cards(seed):
    decks = C.build_decks(3, random.Random(seed))
    assert {a: len(d) for a, d in decks.items()} == {1: 21, 2: 21, 3: 21}
    age3 = decks[3]
    guilds = [c for c in age3 if c.color == "purple"]
    non_guilds = [c for c in age3 if c.color != "purple"]
    assert len(guilds) == 5 and len({g.id for g in guilds}) == 5
    expected = sorted(c.id for c in C.load_cards()
                      if c.age == 3 and c.color != "purple" and 3 in c.min_players)
    assert len(expected) == 16
    assert sorted(c.id for c in non_guilds) == expected


def test_three_player_ages_1_and_2_have_one_copy_of_each_3plus_card():
    decks = C.build_decks(3, random.Random(0))
    for age in (1, 2):
        ids = [c.id for c in decks[age]]
        assert len(set(ids)) == 21
        assert all(3 in c.min_players for c in decks[age])


def test_deck_building_is_seeded_and_accepts_numpy_rng():
    a = C.build_decks(3, random.Random(7))
    b = C.build_decks(3, random.Random(7))
    assert {k: [c.id for c in v] for k, v in a.items()} == {k: [c.id for c in v] for k, v in b.items()}
    n = C.build_decks(3, np.random.default_rng(7))
    assert [len(n[a]) for a in (1, 2, 3)] == [21, 21, 21]
    assert sum(c.color == "purple" for c in n[3]) == 5


def test_guild_selection_varies_with_seed():
    picks = {frozenset(c.id for c in C.build_decks(3, random.Random(s))[3] if c.color == "purple")
             for s in range(30)}
    assert len(picks) > 1


# --------------------------------------------------------------- chains
def test_every_chain_in_has_a_chain_out_in_an_earlier_age():
    cards = C.load_cards()
    first_out_age = {}
    for c in cards:
        for s in c.chain_out:
            first_out_age[s] = min(first_out_age.get(s, 9), c.age)
    for c in cards:
        for s in c.chain_in:
            assert s in first_out_age, f"{c.name}: chain symbol {s!r} is never produced"
            assert first_out_age[s] < c.age, f"{c.name}: chain {s!r} not produced in an earlier age"


def test_every_chain_out_is_used():
    cards = C.load_cards()
    ins = {s for c in cards for s in c.chain_in}
    outs = {s for c in cards for s in c.chain_out}
    assert outs == ins


def test_known_chains_from_chart():
    by_name = {}
    for c in C.load_cards():
        by_name.setdefault(c.name, c)
    def links(a, b):
        return set(by_name[a].chain_out) & set(by_name[b].chain_in)
    assert links("Altar", "Pantheon")  # Age I -> Age III directly
    assert links("Theater", "Gardens")
    assert links("West Trading Post", "Forum") and links("East Trading Post", "Forum")
    assert links("Apothecary", "Stables") and links("Apothecary", "Dispensary")
    assert links("Dispensary", "Arena") and links("Dispensary", "Lodge")
    assert links("Training Ground", "Circus")
    assert not by_name["Temple"].chain_in


# --------------------------------------------------------------- vocabulary
def test_every_effect_type_is_in_vocabulary():
    assert C.EFFECT_TYPES == {
        "produce", "vp", "coins", "shields", "science", "science_choice", "trade_discount",
        "coins_per", "vp_per", "decorators", "play_seventh_card", "build_from_discard",
        "free_first_of_each_color", "free_first_of_age", "free_last_of_age",
    }
    for c in C.load_cards():
        for e in c.effects:
            assert e.type in C.EFFECT_TYPES
            assert e.type not in C.WONDER_ONLY_EFFECTS
    for w in C.load_wonders():
        for side in (w.day, w.night):
            for st in side.stages:
                for e in st.effects:
                    assert e.type in C.EFFECT_TYPES


def test_every_entry_is_unverified_with_a_source():
    for c in C.load_cards():
        assert c.verified is False and c.source
    for w in C.load_wonders():
        for side in (w.day, w.night):
            for st in side.stages:
                assert st.verified is False and st.source


# --------------------------------------------------------------- wonders
def test_seven_wonders_both_sides():
    ws = C.load_wonders()
    assert sorted(w.id for w in ws) == sorted(
        ["alexandria", "babylon", "olympia", "halikarnassos", "gizah", "ephesos", "rhodes"])
    for w in ws:
        assert w.day.side == "day" and w.night.side == "night"
        assert w.day.resource == w.night.resource
        assert len(w.day.stages) == 3


def test_wonder_powers_present():
    by = C.wonders_by_id()
    types = lambda side: [e.type for st in side.stages for e in st.effects]
    assert "play_seventh_card" in types(by["babylon"].night)
    assert len(by["babylon"].night.stages) == 2
    assert len(by["gizah"].night.stages) == 4
    assert "build_from_discard" in types(by["halikarnassos"].day)
    assert types(by["halikarnassos"].night).count("build_from_discard") == 3
    assert "free_first_of_each_color" in types(by["olympia"].day)
    assert {"free_first_of_age", "free_last_of_age"} <= set(types(by["olympia"].night))


# --------------------------------------------------------------- spot checks
def test_spot_check_effects():
    by = {(c.name, c.age): c for c in C.load_cards()}
    saw = by[("Sawmill", 2)]
    assert [e.resources for e in saw.effects] == [("wood",), ("wood",)]
    cara = by[("Caravansery", 2)].effects[0]
    assert cara.type == "produce" and not cara.tradable and len(cara.resources) == 4
    bazar = by[("Bazar", 2)].effects[0]
    assert (bazar.type, bazar.of, bazar.scope, bazar.n) == ("coins_per", "grey", "self_and_neighbors", 2)
    mk = by[("Marketplace", 1)].effects[0]
    assert (mk.kinds, mk.directions) == ("rare", ("left", "right"))
    assert by[("West Trading Post", 1)].effects[0].directions == ("left",)
    assert by[("East Trading Post", 1)].effects[0].directions == ("right",)
    assert by[("Builders Guild", 3)].effects[0].scope == "self_and_neighbors"
    assert by[("Tavern", 1)].min_players == (4, 5, 7)
    assert by[("Tree Farm", 1)].cost.coin == 1


# --------------------------------------------------------------- validation
def bad(mutator, kind="card"):
    raw = raw_cards() if kind == "card" else raw_wonders()
    raw = copy.deepcopy(raw)
    mutator(raw)
    with pytest.raises(CardDataError) as ei:
        (C.parse_cards if kind == "card" else C.parse_wonders)(raw)
    return str(ei.value)


def test_loader_rejects_unknown_effect_type():
    msg = bad(lambda r: r["cards"][0]["effects"].append({"type": "teleport"}))
    assert "unknown effect type 'teleport'" in msg and "lumber_yard" in msg


def test_loader_rejects_missing_key():
    msg = bad(lambda r: r["cards"][3].pop("cost"))
    assert "missing key" in msg and "cost" in msg


def test_loader_rejects_unknown_key_bad_colour_bad_cost_and_bad_params():
    assert "unknown key" in bad(lambda r: r["cards"][0].update(foo=1))
    assert "color must be one of" in bad(lambda r: r["cards"][0].update(color="pink"))
    assert "unknown cost key 'gold'" in bad(lambda r: r["cards"][0].update(cost={"gold": 1}))
    assert "positive integer" in bad(lambda r: r["cards"][0].update(cost={"wood": 0}))
    assert "min_players" in bad(lambda r: r["cards"][0].update(min_players=[2]))
    assert "resources must be" in bad(lambda r: r["cards"][0]["effects"][0].update(resources=["gold"]))
    assert "unknown key" in bad(lambda r: r["cards"][0]["effects"][0].update(amount=2))
    assert "missing key" in bad(lambda r: r["cards"][0]["effects"][0].pop("tradable"))


def test_loader_rejects_wonder_only_effect_on_card_and_duplicate_ids():
    assert "only allowed on wonder stages" in bad(
        lambda r: r["cards"][0]["effects"].append({"type": "play_seventh_card"}))
    assert "duplicate card id" in bad(lambda r: r["cards"].append(copy.deepcopy(r["cards"][0])))


def test_loader_rejects_malformed_wonder():
    assert "stages must be a list of 2 to 4" in bad(
        lambda r: r["wonders"][0]["sides"]["day"].update(stages=[]), kind="wonder")
    assert "resource must be one of" in bad(
        lambda r: r["wonders"][0]["sides"]["night"].update(resource="coin"), kind="wonder")


def test_load_cards_reports_invalid_json(tmp_path):
    p = tmp_path / "cards.json"
    p.write_text("{not json", encoding="utf-8")
    with pytest.raises(CardDataError, match="invalid JSON"):
        C.load_cards(str(p))
