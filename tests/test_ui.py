"""Replay viewer: generic shell API, the 7 Wonders plugin, and the boundary
between them."""

from __future__ import annotations

import ast
import json
import subprocess
import sys
from collections import Counter
from pathlib import Path

import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

from wonders.bots import make_bot  # noqa: E402
from wonders.engine.log import load, replay, save  # noqa: E402
from wonders.engine.scoring import CATEGORIES  # noqa: E402
from wonders.games.seven_wonders import PLUGIN  # noqa: E402
from wonders.sim import run_game  # noqa: E402
from wonders.ui.app import create_app  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
LOGS = ROOT / "logs"
SAMPLE = "samples/greedy-random-random_seed1.json"
ANNOTATED = "samples/annotated-greedy_seed7.json"
UI_DIR = ROOT / "wonders" / "ui"


@pytest.fixture(scope="module")
def client():
    return TestClient(create_app(LOGS))


# --------------------------------------------------------------------------- #
# API
# --------------------------------------------------------------------------- #
def test_list_logs(client):
    r = client.get("/api/logs")
    assert r.status_code == 200
    entries = {e["path"]: e for e in r.json()}
    assert SAMPLE in entries and ANNOTATED in entries
    e = entries[SAMPLE]
    assert e["game"] == "seven_wonders"
    assert e["seed"] == 1
    assert len(e["players"]) == 3 and "greedy" in e["players"][0]
    assert e["winner"] and "error" not in e
    assert entries[ANNOTATED]["annotated"] is True
    assert e["annotated"] is False


def test_view_count_and_final_scores(client):
    log = load(LOGS / SAMPLE)
    r = client.get(f"/api/logs/{SAMPLE}")
    assert r.status_code == 200
    d = r.json()
    assert len(d["views"]) == len(log.actions) + 1
    assert d["renderer"].endswith(".js") and d["game"] == "seven_wonders"
    assert all(isinstance(v["title"], str) and isinstance(v["events"], list) for v in d["views"])
    assert [v["marker"] for v in d["views"] if v.get("marker")] == ["Age I", "Age II", "Age III", "End"]
    rows = {row["label"]: row["values"] for row in d["final"]["rows"]}
    for i, cat in enumerate(CATEGORIES):
        assert d["final"]["rows"][i]["values"] == [b[cat] for b in log.final_scores]
    assert rows["Total"] == [b["total"] for b in log.final_scores]
    assert d["final"]["placing"] == log.placing
    # the last view's running VP agrees with the final totals
    assert [p["vp"] for p in d["views"][-1]["players"]] == rows["Total"]


def test_annotations_pass_through(client):
    log = load(LOGS / ANNOTATED)
    assert log.annotations
    d = client.get(f"/api/logs/{ANNOTATED}").json()
    ann = d["annotations"]
    assert set(ann) == {str(i) for i in log.annotations}
    for i, per in log.annotations.items():
        rows = {row["seat"]: row for row in ann[str(i)]}
        assert set(rows) == set(per)
        for p, a in per.items():
            row = rows[p]
            assert row["value"] == pytest.approx(a["value"])
            assert sorted(m["p"] for m in row["moves"]) == pytest.approx(sorted(a["probs"].values()))
            assert sum(m["chosen"] for m in row["moves"]) == 1   # the logged action
            assert all(m["label"] for m in row["moves"])


def test_bad_paths(client):
    assert client.get("/api/logs/../pyproject.toml").status_code == 404
    assert client.get("/api/logs/samples/nope.json").status_code == 404
    assert client.get("/").status_code == 200
    assert client.get("/static/app.js").status_code == 200
    assert client.get("/static/games/seven_wonders.js").status_code == 200


# --------------------------------------------------------------------------- #
# Plugin over random games (incl. pay and power decisions)
# --------------------------------------------------------------------------- #
def test_plugin_views_json_for_random_games(tmp_path):
    kinds: Counter = Counter()
    for i in range(20):
        names = ["greedy", "random", "greedy"] if i % 2 else ["random", "greedy", "greedy"]
        sides = ["night", "day" if i % 3 else "night", "day" if i % 2 else "night"]
        log, _ = run_game(1000 + i, [make_bot(n) for n in names],
                          wonders=["babylon", "halikarnassos", "olympia"], sides=sides)
        path = tmp_path / f"g{i}.json"
        save(log, path)
        lg = PLUGIN.load_log(path)
        views = PLUGIN.views(lg)
        assert len(views) == len(lg.actions) + 1
        json.dumps({"views": views, "final": PLUGIN.final(lg), "meta": PLUGIN.meta(lg),
                    "context": PLUGIN.context(lg),
                    "annotations": {str(k): v for k, v in PLUGIN.annotations(lg).items()}})
        for v in views:
            kinds[v["decision"]["kind"]] += 1
            assert v["events"] or v["step"] == 0
            for p, pl in enumerate(v["players"]):
                if pl["next"] is not None:
                    assert pl["next"]["label"]
    assert {"pick", "pay", "seventh", "discard_build", "done"} <= set(kinds)
    # and the API serves such a directory
    c = TestClient(create_app(tmp_path))
    listed = c.get("/api/logs").json()
    assert len(listed) == 20 and not any("error" in e for e in listed)
    assert c.get("/api/logs/g3.json").status_code == 200


def test_events_describe_powers(tmp_path):
    texts = []
    for i in range(6):
        log, _ = run_game(2000 + i, [make_bot("greedy")] * 3,
                          wonders=["babylon", "halikarnassos", "olympia"],
                          sides=["night", "day", "day"])
        texts += [e for v in PLUGIN.views(log) for e in v["events"]]
    joined = "\n".join(texts)
    assert "seventh card (Babylon)" in joined
    assert "from the discard pile for free (Halikarnassos)" in joined
    assert "Military (Age I)" in joined


# --------------------------------------------------------------------------- #
# Game-agnostic boundary
# --------------------------------------------------------------------------- #
FORBIDDEN = ("wonders.engine", "wonders.games.seven_wonders", "wonders.bots", "wonders.sim")


def _imports(path: Path) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    out = []
    pkg = "wonders.ui"
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            out += [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                base = pkg.rsplit(".", node.level - 1)[0] if node.level > 1 else pkg
                out.append(f"{base}.{node.module}" if node.module else base)
            else:
                out.append(node.module or "")
    return out


def test_shell_does_not_import_games():
    files = list(UI_DIR.glob("*.py"))
    assert files
    for f in files:
        for mod in _imports(f):
            assert not mod.startswith(FORBIDDEN), f"{f.name} imports {mod}"
        text = f.read_text(encoding="utf-8")
        assert "seven_wonders" not in text and "7 Wonders" not in text, f.name
    for f in ("index.html", "app.js", "app.css"):
        text = (UI_DIR / "static" / f).read_text(encoding="utf-8")
        assert "seven_wonders" not in text and "7 Wonders" not in text, f
    # and at runtime: importing the shell loads no game code
    code = ("import sys, wonders.ui, wonders.ui.app, wonders.ui.plugins, wonders.ui.__main__; "
            f"bad = [m for m in sys.modules if m.startswith({FORBIDDEN!r})]; "
            "assert not bad, bad")
    subprocess.run([sys.executable, "-c", code], check=True, cwd=ROOT)


class ToyPlugin:
    """A made-up game, to show the shell serves any plugin unchanged."""
    name = "toy"
    title = "Toy game"
    renderer = "games/toy.js"
    stylesheet = None

    def matches(self, raw):
        return raw.get("game") == "toy"

    def load_log(self, path):
        return json.loads(Path(path).read_text(encoding="utf-8"))

    def meta(self, log):
        return {"title": "toy", "seed": log["seed"], "players": ["A", "B"], "winner": "A",
                "decisions": len(log["moves"]), "annotated": False}

    def views(self, log):
        return [{"title": f"move {i}", "events": [], "board": m} for i, m in enumerate([None] + log["moves"])]

    def final(self, log):
        return {"players": ["A", "B"], "rows": [{"label": "Total", "values": [1, 0], "total": True}],
                "placing": [0, 1]}

    def annotations(self, log):
        return {}

    def context(self, log):
        return {}


def test_toy_plugin_through_generic_shell(tmp_path):
    (tmp_path / "t.json").write_text(json.dumps({"game": "toy", "seed": 3, "moves": [1, 2]}))
    (tmp_path / "other.json").write_text(json.dumps({"something": "else"}))
    c = TestClient(create_app(tmp_path, plugins=[ToyPlugin()]))
    listed = c.get("/api/logs").json()
    assert [e["path"] for e in listed] == ["t.json"]
    d = c.get("/api/logs/t.json").json()
    assert d["game"] == "toy" and len(d["views"]) == 3 and d["renderer"] == "/static/games/toy.js"
