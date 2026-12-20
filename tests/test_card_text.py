"""Every card and wonder stage gets a readable caption and tooltip text, and
the browser renderer draws an icon group for every effect kind."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from tabletop_rl.games.seven_wonders.card_text import effect_label, effects_label
from tabletop_rl.games.seven_wonders.engine.cards import EFFECT_TYPES, Effect, load_cards, load_wonders
from tabletop_rl.games.seven_wonders.replay_plugin import PLUGIN, card_catalog, wonder_catalog
from tabletop_rl.ui.app import create_app

JS = Path(__file__).resolve().parents[1] / "tabletop_rl" / "ui" / "static" / "games" / "seven_wonders.js"


def _ok(label: str) -> bool:
    low = label.lower()
    return bool(label.strip()) and "none" not in low and "unknown" not in low and "_" not in label


def test_every_card_has_a_label_and_text():
    cat = card_catalog()
    assert len(cat) == len(load_cards())
    for cid, c in cat.items():
        assert _ok(c["label"]), (cid, c["label"])
        assert c["text"] and all(t.strip().endswith(".") for t in c["text"]), cid
        assert c["cost_text"].endswith("."), cid
        assert len(c["label"]) <= 60, (cid, c["label"])


def test_every_wonder_stage_has_a_label_and_text():
    for w in wonder_catalog():
        for side in w["sides"].values():
            assert side["stages"]
            for st in side["stages"]:
                assert _ok(st["label"]), (w["id"], st["label"])
                assert st["text"], w["id"]


def test_labels_cover_every_effect_type():
    used = {e.type for c in load_cards() for e in c.effects}
    used |= {e.type for w in load_wonders() for s in (w.day, w.night) for st in s.stages for e in st.effects}
    assert used <= EFFECT_TYPES
    # and the JS renderer has an icon case for every type in the vocabulary
    js = JS.read_text(encoding="utf-8")
    for t in EFFECT_TYPES:
        assert f'case "{t}"' in js, t


def test_sample_labels():
    by_name = {c["name"]: c for c in card_catalog().values()}
    assert by_name["Lumber Yard"]["label"] == "+1 Wood"
    assert by_name["Tree Farm"]["label"] == "Wood / Clay"
    assert by_name["Altar"]["label"] == "3 VP"
    assert by_name["Stockade"]["label"] == "+1 Shield"
    assert by_name["Apothecary"]["label"] == "Compass"
    assert by_name["Marketplace"]["label"] == "Trade: manufactured goods 1 coin (left & right)"
    assert by_name["West Trading Post"]["label"] == "Trade: raw materials 1 coin (left)"
    assert by_name["Lighthouse"]["label"] == "1 coin now + 1 VP per yellow card (yours)"
    assert by_name["Shipowners Guild"]["label"] == "1 VP per brown, grey, purple card (yours)"
    assert by_name["Statue"]["chain_from"] == {"hammer": ["Well"]}
    assert by_name["Well"]["chain_to"] == {"hammer": ["Statue"]}


def test_unknown_effect_type_is_loud():
    try:
        effect_label(Effect(type="mystery"))
    except KeyError:
        return
    raise AssertionError("expected KeyError")


def test_rules_page_is_served(tmp_path):
    c = TestClient(create_app(tmp_path))
    games = c.get("/api/games").json()
    me = next(g for g in games if g["name"] == PLUGIN.name)
    assert me["rules"] == f"/rules/{PLUGIN.name}"
    page = c.get(me["rules"])
    assert page.status_code == 200 and "<html" in page.text
    assert "rprod" in page.text   # the official rulebook link
    ref = c.get(f"/api/games/{PLUGIN.name}/reference").json()
    assert len(ref["cards"]) == len(load_cards()) and ref["wonders"]
    assert c.get("/rules/nope").status_code == 404
    assert effects_label([]) == "No effect"
