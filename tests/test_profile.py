"""The profile's numbers (tabletop_rl/ui/profile.py) from finished games."""

import json
from pathlib import Path

import pytest

from tabletop_rl.games.seven_wonders.replay_plugin import PLUGIN
from tabletop_rl.ui.profile import RECENT, WORST, _points, facts_of, summary
from tabletop_rl.ui.review import COSTLY

SAMPLE = Path(__file__).resolve().parents[1] / "samples" / "seven_wonders" / "review-example_seed33.json"


@pytest.fixture(scope="module")
def reviewed():
    raw = json.loads(SAMPLE.read_text(encoding="utf-8"))
    return raw, PLUGIN.load_log(SAMPLE)


def test_facts_of_a_reviewed_game(reviewed):
    raw, log = reviewed
    f = facts_of(PLUGIN, raw, log, 0, raw["analysis"])
    assert (f["game"], f["players"], f["against"], f["analysed"]) == ("seven_wonders", 3, "trained", True)
    assert f["score"] == raw["final_scores"][0]["total"] == sum(mine for _, mine, _ in f["parts"])
    others = [s["total"] for s in raw["final_scores"][1:]]
    assert sum(theirs for *_, theirs in f["parts"]) == pytest.approx(sum(others) / 2, abs=.01)
    c = f["costly"]
    assert c["n"] >= len(c["worst"]) > 0 and c["loss"] >= sum(m["loss"] for m in c["worst"]) - 1e-3
    assert all(m["loss"] >= COSTLY and m["played"] != m["better"] and m["when"].startswith("Age") for m in c["worst"])
    assert "Scripted player" not in json.dumps(f)          # no names
    assert json.loads(json.dumps(f)) == f


def test_without_an_analysis_only_the_cost_is_missing(reviewed):
    raw, log = reviewed
    f, full = facts_of(PLUGIN, raw, log, 0, None), facts_of(PLUGIN, raw, log, 0, raw["analysis"])
    assert f == {**full, "analysed": False, "costly": None}
    assert facts_of(PLUGIN, raw, log, 1, raw["analysis"])["costly"] is None        # a seat nobody reviewed


def test_who_the_others_were(reviewed):
    raw, log = reviewed

    def against(*others):
        seats = [{"kind": "human"}] + [{"kind": "human"} if b is None else {"kind": "bot", "bot": b} for b in others]
        return facts_of(PLUGIN, {**raw, "seats": seats}, log, 0, None)["against"]
    assert [against("greedy", "greedy"), against("greedy", "agent:x"), against("agent:x", None)] == ["scripted", "trained", "people"]
    assert facts_of(PLUGIN, {**raw, "seats": None}, log, 0, None)["against"] is None


def test_categories_that_do_not_make_the_total_are_left_out():
    total = {"label": "Total", "values": [5, 3], "total": True}
    a, b = {"label": "A", "values": [4, 3]}, {"label": "B", "values": [1, 0]}
    assert _points({"rows": [a, b, total]}, 0) == (5, [["A", 4, 3], ["B", 1, 0]])
    assert _points({"rows": [a, total, b]}, 1) == (3, [])
    assert _points({"rows": [a, {**b, "values": [2, 0]}, total]}, 0) == (5, [])
    assert _points({"rows": []}, 0) == (None, [])


def _row(i, game="chess", place=1, players=2, score=None, costly=None, agreed=None, decisions=None, against="trained"):
    return {"path": f"play/{i:03}.json", "seat": 0, "place": place, "agreed": agreed, "decisions": decisions,
            "facts": {"game": game, "players": players, "score": score, "parts": [], "against": against, "costly": costly}}


def test_games_with_different_tables_are_added_up_apart():
    rows = [_row(1, place=2), _row(2, "wing", 4, 5, 60), _row(3, "wing", 1, 2, 80, against="people"), _row(4, "wing", 1, 5, 70)]
    wing, chess = summary(rows, {"wing": "Wing!"})
    assert (wing["name"], wing["title"], chess["title"]) == ("wing", "Wing!", "chess")
    assert (wing["played"], wing["won"], wing["even"], wing["places"]) == (3, 2, .9, [2, 0, 0, 1, 0])
    assert [(a["who"], a["played"], a["won"], a["even"]) for a in wing["against"]] == [("trained", 2, 1, .4), ("people", 1, 1, .5)]
    assert wing["score"] == {"average": 70, "best": 80, "path": "play/003.json", "seat": 0}
    assert "score" not in chess and "costly" not in chess and chess["places"] == [0, 1]
    assert summary([], {}) == []


def test_costs_are_per_reviewed_game():
    def cost(*losses):
        return {"n": len(losses), "loss": sum(losses), "worst": [{"step": 1, "loss": x, "played": "a", "better": "b", "when": ""} for x in losses]}
    rows = [_row(i, costly=cost(.1, .2 + i / 1000)) for i in range(RECENT + 5)] + [_row(98, costly=cost()), _row(99)]
    c = summary(rows, {})[0]["costly"]
    n = RECENT + 6
    assert c["games"] == n and c["per_game"] == round(2 * (n - 1) / n, 2)
    assert len(c["recent"]) == RECENT and c["recent"][-1]["path"] == "play/098.json" and c["recent"][-1]["loss"] == 0
    assert len(c["worst"]) == WORST and c["worst"][0] == {"path": "play/034.json", "seat": 0, "step": 1, "loss": .234, "played": "a", "better": "b", "when": ""}
