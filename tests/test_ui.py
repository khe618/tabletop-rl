"""Replay viewer: generic shell API, the 7 Wonders plugin, and the boundary
between them."""

from __future__ import annotations

import ast
import importlib.util
import json
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path

import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

from tabletop_rl.games.seven_wonders.bots import make_bot  # noqa: E402
from tabletop_rl.games.seven_wonders.engine.log import load, replay, save  # noqa: E402
from tabletop_rl.games.seven_wonders.engine.scoring import CATEGORIES  # noqa: E402
from tabletop_rl.games.seven_wonders import PLUGIN  # noqa: E402
from tabletop_rl.games.seven_wonders.sim import run_game  # noqa: E402
from tabletop_rl.ui.app import create_app  # noqa: E402
from tabletop_rl.ui.plugins import discover  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
SAMPLE = "samples/greedy-random-random_seed1.json"
ANNOTATED = "samples/annotated-greedy_seed7.json"
UI_DIR = ROOT / "tabletop_rl" / "ui"


@pytest.fixture(scope="module")
def logs(tmp_path_factory):
    """A logs directory with one plain and one annotated game."""
    spec = importlib.util.spec_from_file_location("make_annotated_sample", ROOT / "scripts" / "make_annotated_sample.py")
    script = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(script)
    root = tmp_path_factory.mktemp("logs")
    save(run_game(1, [make_bot(n) for n in ("greedy", "random", "random")])[0], root / SAMPLE)
    save(run_game(7, [script.AnnotatedGreedyBot(), script.AnnotatedGreedyBot(), make_bot("random")])[0], root / ANNOTATED)
    return root


@pytest.fixture(scope="module")
def client(logs):
    return TestClient(create_app(logs))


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


def test_view_count_and_final_scores(client, logs):
    log = load(logs / SAMPLE)
    r = client.get(f"/api/logs/{SAMPLE}")
    assert r.status_code == 200
    d = r.json()
    assert len(d["views"]) == len(log.actions) + 1
    assert d["renderer"].endswith(".js") and d["game"] == "seven_wonders"
    assert all(isinstance(v["title"], str) and isinstance(v["events"], list) for v in d["views"])
    assert [v["marker"] for v in d["views"] if v.get("marker")] == ["Age I", "Age II", "Age III", "End"]
    rows = {row["label"]: row["values"] for row in d["final"]["rows"]}
    # Place first, then one row per scoring category, then Total and extra stats.
    ordinal = {1: "1st", 2: "2nd", 3: "3rd"}
    assert rows["Place"] == [ordinal[log.placing.index(p) + 1] for p in range(log.n_players)]
    for i, cat in enumerate(CATEGORIES, start=1):
        assert d["final"]["rows"][i]["values"] == [b[cat] for b in log.final_scores]
    assert rows["Total"] == [b["total"] for b in log.final_scores]
    assert {"Coins left (tiebreak)", "Cards built", "Wonder stages"} <= rows.keys()
    assert d["final"]["placing"] == log.placing
    # the last view's running VP agrees with the final totals
    assert [p["vp"] for p in d["views"][-1]["players"]] == rows["Total"]


def test_annotations_pass_through(client, logs):
    log = load(logs / ANNOTATED)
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
            # the renderer's demo mode puts each move's odds on its card
            assert all(m.get("card") and m.get("kind") for m in row["moves"] if not m["label"].startswith("pay "))
            # ... which needs the id of the copy in hand (Age II Glassworks, not Age I's)
            view = d["views"][i]
            if view["decision"]["kind"] == "pick":
                hand = {c if isinstance(c, str) else c["id"] for c in view["players"][p]["hand"]}
                assert {m["card"] for m in row["moves"]} <= hand


def test_bad_paths(client):
    assert client.get("/api/logs/../pyproject.toml").status_code == 404
    assert client.get("/api/logs/samples/nope.json").status_code == 404
    assert client.get("/").status_code == 200
    assert client.get("/play").status_code == 200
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
# the generic shell must not import any game (or the native 7W core); games
# plug in through tabletop_rl.games discovery at runtime
FORBIDDEN = ("tabletop_rl.games", "wonders_core")


def _imports(path: Path) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    out = []
    pkg = "tabletop_rl.ui"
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
    statics = [f for f in (UI_DIR / "static").iterdir() if f.is_file()]  # not games/
    assert {"index.html", "app.js", "app.css", "play.js", "replay.js", "common.js"} <= {f.name for f in statics}
    for f in statics:
        text = f.read_text(encoding="utf-8")
        assert "seven_wonders" not in text and "7 Wonders" not in text, f.name
    # and at runtime: importing the shell loads no game code
    code = ("import sys, tabletop_rl.ui, tabletop_rl.ui.app, tabletop_rl.ui.plugins, tabletop_rl.ui.__main__; "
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


# --------------------------------------------------------------------------- #
# Table renderer data: structured cards / boards and per-step moves
# --------------------------------------------------------------------------- #
def test_context_has_structured_cards_and_boards(logs):
    log = load(logs / SAMPLE)
    ctx = PLUGIN.context(log)
    temple = next(c for c in ctx["cards"].values() if c["name"] == "Temple")
    assert temple["cost_data"] == {"wood": 1, "clay": 1, "glass": 1}
    assert temple["effects"] == [{"type": "vp", "n": 4}]
    statue = next(c for c in ctx["cards"].values() if c["name"] == "Statue")
    assert statue["chain_in"] == ["hammer"] and "Well" in statue["free_from"]
    for seat, wid in zip(ctx["seats"], log.wonders):
        assert seat["wonder_id"] == wid
        for st in seat["stages"]:
            assert isinstance(st["cost_data"], dict) and st["effects"]


def test_moves_account_for_every_card(tmp_path):
    """Each view's moves explain exactly how cities, wonders and the discard
    pile changed since the previous view."""
    for i in range(6):
        log, _ = run_game(3000 + i, [make_bot("greedy"), make_bot("random"), make_bot("greedy")],
                          wonders=["babylon", "halikarnassos", "olympia"],
                          sides=["night", "day" if i % 2 else "night", "night"])
        views = PLUGIN.views(log)
        for prev, v in zip(views, views[1:]):
            to_discard = []
            for p, (a, b) in enumerate(zip(prev["players"], v["players"])):
                city_new = sum(len(x) for x in b["city"].values()) - sum(len(x) for x in a["city"].values())
                moves = b["moves"]
                assert sum(m["dst"] == "city" for m in moves) == city_new
                assert sum(m["dst"] == "wonder" for m in moves) == b["stages_built"] - a["stages_built"]
                assert b["coins_delta"] == b["coins"] - a["coins"]
                assert b["military_new"] == b["military"][len(a["military"]):]
                for m in moves:
                    assert m["src"] in ("hand", "discard") and m["dst"] in ("city", "wonder", "discard")
                    if m["src"] == "hand":
                        assert m["card"] in a["hand"]
                    if m["dst"] == "discard":
                        to_discard.append(m["card"])
                    if m["dst"] == "wonder":
                        assert b["wonder_cards"][m["stage"]] == m["card"]
            from_discard = [m["card"] for pl in v["players"] for m in pl["moves"] if m["src"] == "discard"]
            assert Counter(v["discard"]) == Counter(prev["discard"]) - Counter(from_discard) + Counter(to_discard)


def test_renderer_is_a_table():
    js = (UI_DIR / "static" / "games" / "seven_wonders.js").read_text(encoding="utf-8")
    for name in ("renderCard", "renderCity", "renderHand", "renderTable", "renderChooser", "setInteraction"):
        assert f"export function {name}" in js
    assert "<img" not in js and "url(" not in js   # our own inline SVG, no image assets


def _style_selectors(css: str) -> list[str]:
    """Every selector of the style rules in ``css``, @media blocks included."""
    css = re.sub(r'/\*.*?\*/|"[^"]*"', "", css, flags=re.S)
    out, opened = [], []
    for before, mark in re.findall(r"([^{};]*)([{};])", css):
        if mark == "{":
            opened.append(before.strip())
            if not before.strip().startswith("@") and not any(o.startswith("@keyframes") for o in opened):
                # commas inside :is(...) don't separate selectors
                out += [s.strip() for s in re.split(r",(?![^(]*\))", re.sub(r"\([^()]*\([^()]*\)[^()]*\)", "()", before))]
        elif mark == "}":
            opened.pop()
    assert not opened
    return out


@pytest.mark.parametrize("plugin", [p for p in discover() if p.stylesheet], ids=lambda p: p.name)
def test_game_styles_stay_under_the_games_root_class(plugin):
    static = UI_DIR / "static"
    selectors = _style_selectors((static / plugin.stylesheet).read_text(encoding="utf-8"))
    assert selectors
    assert [s for s in selectors if not s.startswith(f":where(.game-{plugin.name})")] == []
    assert f"game-{plugin.name}" in (static / plugin.renderer).read_text(encoding="utf-8")


# --------------------------------------------------------------------------- #
# Public mode: the log list shows only the newest finished games
# --------------------------------------------------------------------------- #
SAMPLES = ROOT / "samples"
BUNDLED = "@samples/seven_wonders/v2-agent-selfplay_seed2044.json"
ALL_SAMPLES = ["@samples/" + p.relative_to(SAMPLES).as_posix() for p in sorted(SAMPLES.rglob("*.json"))]


@pytest.fixture()
def public_dirs(tmp_path):
    import shutil
    src = SAMPLES / "seven_wonders" / "v2-agent-selfplay_seed2044.json"
    logs = tmp_path / "logs"
    for rel in ("play/a.json", "play/b.json", "samples/c.json", "eval/d.json"):
        (logs / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, logs / rel)
    (logs / "play" / "notes.txt").write_text("x", encoding="utf-8")
    shutil.copyfile(src, tmp_path / "outside.json")
    return logs


def test_bundled_sample_is_an_annotated_agent_game():
    log = load(SAMPLES / "seven_wonders" / "v2-agent-selfplay_seed2044.json")
    assert log.n_players == 3 and log.annotations and len(log.annotations) == len(log.actions)


def test_public_listing_shows_only_finished_games(public_dirs, tmp_path):
    c = TestClient(create_app(public_dirs, public=True, samples_dir=SAMPLES))
    assert c.get("/api/logs").json() == []        # neither samples nor files that aren't a finished game's
    raw = json.loads((public_dirs / "play/a.json").read_text(encoding="utf-8"))
    rel = "play/20260101-000000_A_seed5_0123abcd.json"
    (public_dirs / rel).write_text(json.dumps({**raw, "public": True}), encoding="utf-8")
    (entry,) = c.get("/api/logs").json()
    assert entry["path"] == rel and entry["latest"] and entry["annotated"]
    # the decision shown beside each listed replay: the one a bot was least sure of
    close = entry["closest"]
    assert 0 <= close["step"] < entry["decisions"] and len(close["moves"]) == 3
    assert close["moves"][0]["p"] < 0.7
    # every log still opens from its link, samples included
    assert c.get("/api/logs/play/b.json").status_code == 200
    d = c.get(f"/api/logs/{BUNDLED}").json()
    assert d["path"] == BUNDLED and d["annotations"] and d["final"]["placing"]
    # (httpx folds a literal "/../" itself; the encoded forms reach the server as-is)
    for rel in ("@samples/nope.json", "@samples", "@samplesx/a.json",
                "@samples/%2e%2e/play/a.json", "..%2Foutside.json"):
        assert c.get(f"/api/logs/{rel}").status_code == 404, rel
    store = c.app.state.store
    assert store.find("@samples/../play/a.json") is None
    assert store.find("@samples/../../pyproject.toml") is None
    assert store.find("../outside.json") is None
    assert store.find(str(tmp_path / "outside.json")) is None


def test_private_listing_lists_everything_plus_samples(public_dirs):
    c = TestClient(create_app(public_dirs, samples_dir=SAMPLES))
    listed = [e["path"] for e in c.get("/api/logs").json()]
    assert listed == [*ALL_SAMPLES, "eval/d.json", "play/a.json", "play/b.json", "samples/c.json"]
    # a "samples/" folder in the logs directory is not the samples directory
    assert c.get("/api/logs/samples/c.json").json()["path"] == "samples/c.json"
    c2 = TestClient(create_app(public_dirs))
    assert BUNDLED not in [e["path"] for e in c2.get("/api/logs").json()]
    assert c2.get(f"/api/logs/{BUNDLED}").status_code == 404


def test_static_files_are_revalidated(client):
    for url in ("/", "/play", "/static/app.js"):
        r = client.get(url)
        assert r.status_code == 200
        assert r.headers.get("cache-control") == "no-cache"


def test_every_sound_has_its_recording():
    games = ROOT / "tabletop_rl/ui/static/games"
    lists = [re.search(r"^export const SOUNDS = \[(.*?)\];", f.read_text(encoding="utf-8"), re.S | re.M) for f in games.glob("*.js")]
    assert {name for m in lists if m for name in re.findall(r'"(\w+)"', m[1])} == {f.stem for f in (games / "sounds").iterdir()}
