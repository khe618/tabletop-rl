"""What each move of a finished game was worth (``seven_wonders/analysis.py``, ``ui/analysis.py``)."""

import json
import random
import shutil
import threading
import time
from pathlib import Path

import numpy as np
import pytest

w = pytest.importorskip("wonders_core")
if not hasattr(w.VecEnv, "fork"):
    pytest.skip("wonders_core is older than VecEnv.fork; rebuild it", allow_module_level=True)
pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

from tabletop_rl.games.seven_wonders import analysis  # noqa: E402
from tabletop_rl.games.seven_wonders.env import OBS_DIM, SevenWondersEnv  # noqa: E402
from tabletop_rl.ui.analysis import Analyses, still_true  # noqa: E402
from tabletop_rl.ui.app import create_app  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
MODEL = ROOT / "models/v2/latest.npz"
SAMPLES = ROOT / "samples" / "seven_wonders"


@pytest.fixture(scope="module")
def params():
    """A tiny untrained network: these tests are about the bookkeeping, not good play."""
    rng, n = np.random.default_rng(0), analysis.N_ACT
    layer = lambda a, b: (rng.normal(0, .05, (a, b)).astype(np.float32), np.zeros(b, np.float32))  # noqa: E731
    return {"trunk": [layer(OBS_DIM, 16)], "pi": layer(16, n), "v": layer(16, 1)}


def random_game(seed: int) -> dict:
    """A game of random moves, all of seat 0's reviewed: it reaches the rare decisions."""
    env, rng, ann, steps, i = SevenWondersEnv(), random.Random(seed), {}, [], 0
    env.reset(seed)
    while not env.done:
        acts = {p: int(rng.choice(np.flatnonzero(env.legal_mask(p)))) for p in env.to_act()}
        if 0 in acts:
            legal = np.flatnonzero(env.legal_mask(0))
            ann[i] = {0: {"probs": {int(a): 1 / len(legal) for a in legal}, "value": 0.0}}
            steps.append(i)
        env.step(acts)
        i += 1
    return {**env.export_log(annotations=ann, players=["a", "b", "c"]), "review": {"by": "x", "steps": {"0": steps}}}


def test_every_kind_of_decision_can_be_worked_out(params):
    kinds = set()
    for seed in range(8):
        raw = random_game(seed * 101 + 3)
        kinds |= {a[0] for acts in raw["actions"] for a in acts.values()}
        *_, (share, block) = analysis.Analyst(params, few=2, many=2).run(raw)
        assert share == 1.0
        for win in block["wins"].values():
            assert len(win) == 3 and abs(sum(win) - 1) < 1e-3
        for i, seats in block["moves"].items():
            acts = raw["actions"][int(i)]
            assert acts["0"][0] != "pay"
            assert min(loss for _, loss, _ in seats["0"].values()) == 0
    assert "pay" in kinds


def test_the_last_step_is_the_result(params):
    raw = random_game(5)
    *_, (_, block) = analysis.Analyst(params, few=2, many=2).run(raw)
    assert int(np.argmax(block["wins"][str(len(raw["actions"]))])) == raw["placing"][0]


def test_goes_on_from_where_it_was(params, monkeypatch):
    """Following a game move by move does every step once, and ends with all of them."""
    raw = random_game(7)
    done = []
    real = analysis.Analyst._decision
    monkeypatch.setattr(analysis.Analyst, "_decision", lambda self, src, i, p, *a: done.append((i, p)) or real(self, src, i, p, *a))
    known, seen = None, {}
    for n in range(1, len(raw["actions"]) + 1):
        over = n == len(raw["actions"])
        part = {**raw, "actions": raw["actions"][:n], "placing": raw["placing"] if over else [],
                "final_scores": raw["final_scores"] if over else []}
        *_, (share, known) = analysis.Analyst(params, few=2, many=2).run(part, known)
        assert share == 1.0 and all(known["wins"][i] == w for i, w in seen.items())
        assert (str(n) in known["wins"]) == over        # no result before the end
        seen = dict(known["wins"])
    kept = [(int(i), int(p)) for i, s in known["moves"].items() for p in s]
    assert all(done.count(x) == 1 for x in kept)
    *_, (_, whole) = analysis.Analyst(params, few=2, many=2).run(raw)
    assert whole["wins"].keys() == known["wins"].keys() and whole["moves"].keys() == known["moves"].keys()


def test_a_game_is_gone_over_while_it_is_played(tmp_path, monkeypatch):
    """Ready soon after the last move, without anybody opening it, and nothing shows before."""
    monkeypatch.setenv("LIVE_ANALYSIS", "1")
    monkeypatch.setenv("LOOKAHEAD_SAMPLES", "0")
    made = analysis.Analyst.__init__
    monkeypatch.setattr(analysis.Analyst, "__init__", lambda self, params, pause=None: made(self, params, pause, few=2, many=2))
    app = create_app(tmp_path, runs_dir=ROOT / "models")
    play, c = app.state.play, TestClient(app)
    bot = {"kind": "bot", "bot": "greedy"}
    s = play.new("seven_wonders", [{"kind": "human"}, bot, bot], seed=8)
    rng, a = random.Random(1), play.analyses
    ahead = 0
    while not s.env.done:
        play.act(s, 0, int(rng.choice(np.flatnonzero(s.env.legal_mask(0)))))
        for _ in range(500):        # a person takes longer than this over a move
            if s.env.done or (not a._live and s.id in a._parts):
                break
            time.sleep(0.01)
        ahead = max(ahead, len(a._parts.get(s.id, {}).get("wins", ())))
        if not s.env.done:
            text = json.dumps([play.view(s, 0), c.get(f"/api/play/{s.id}").json()])
            assert '"wins"' not in text and '"loss"' not in text
            assert c.get(f"/api/analysis/{s.id}").status_code == 404
    assert ahead > 10
    for _ in range(500):
        if any(k.endswith(s.log_path) for k in a._done):
            break
        time.sleep(0.02)
    got = c.get(f"/api/analysis/{s.log_path}").json()
    assert got["state"] == "done" and got["review"]["players"][0]["judged"] > 0
    assert str(s.step) in got["wins"] and not a._parts and not a._live


def test_nothing_is_kept_about_moves_taken_back():
    known = {"by": "x", "wins": {"0": [1, 0], "1": [1, 0], "2": [1, 0], "3": [1, 0]}, "moves": {"0": {}, "1": {}, "2": {}},
             "actions": [[[0, 4]], [[0, 5]], [[0, 6]]]}
    kept = still_true(known, {"actions": [[(0, 4)], [(0, 9)], [(1, 6)], [(1, 7)]]})
    assert list(kept["wins"]) == ["0", "1"] and list(kept["moves"]) == ["0"]
    kept = still_true(known, {"actions": [[(0, 4)], [(0, 5)]]})
    assert list(kept["wins"]) == ["0", "1", "2"] and list(kept["moves"]) == ["0", "1"]


def test_samples_carry_theirs():
    for path in SAMPLES.glob("*.json"):
        raw = json.loads(path.read_text(encoding="utf-8"))
        assert raw["analysis"]["wins"], path.name
        # the home page's demo also has what its front seat's moves cost
        demo = path.name == "v2-agent-selfplay_seed2044.json"
        assert bool(raw["analysis"]["moves"]) == (demo or bool(raw.get("review"))), path.name
        if demo:
            assert all(len(seats["0"]) > 1 for seats in raw["analysis"]["moves"].values()) and len(raw["analysis"]["moves"]) > 15
            # what it plays most is never clearly worse than another move: that would puzzle people on the home page
            for i, seats in raw["analysis"]["moves"].items():
                probs = raw["annotations"][i]["0"]["probs"]
                assert seats["0"][max(probs, key=probs.get)][1] < 0.03, i


class Slow:
    """Stands in for the game's analyst: one step, then waits to be let go."""
    go = threading.Event()
    runs = 0

    def __init__(self, params, pause):
        self.pause = pause

    def run(self, raw, known=None):
        Slow.runs += 1
        block = {"wins": {"0": [1, 0, 0]}, "moves": {}}
        yield 0.5, block
        while not Slow.go.wait(0.01):
            self.pause()
        yield 1.0, block


def ask(client, rel, state):
    for _ in range(500):
        got = client.get(f"/api/analysis/{rel}").json()
        if got["state"] == state and (got.get("wins") or state == "off"):
            return got
        time.sleep(0.02)
    raise AssertionError(got)


def test_worked_out_once_and_kept(tmp_path, monkeypatch):
    Slow.runs = 0
    Slow.go.clear()
    monkeypatch.setattr(Analyses, "_factory", lambda self, game, raw: Slow)
    logs = tmp_path / "logs"
    (logs / "play").mkdir(parents=True)
    raw = json.loads((SAMPLES / "review-example_seed33.json").read_text(encoding="utf-8"))
    del raw["analysis"]
    (logs / "play" / "g.json").write_text(json.dumps(raw), encoding="utf-8")
    c = TestClient(create_app(logs, runs_dir=ROOT / "models"))
    got = ask(c, "play/g.json", "working")
    assert got["progress"] == 0.5 and got["review"]["players"][0]["judged"] == 0
    Slow.go.set()
    ask(c, "play/g.json", "done")
    assert len(c.get("/api/logs").json()) == 1                  # what is kept isn't taken for a game
    c = TestClient(create_app(logs, runs_dir=ROOT / "models"))  # a restart
    ask(c, "play/g.json", "done")
    assert Slow.runs == 1
    game = logs / "play" / "g.json"
    game.write_text(json.dumps({**raw, "bots": ["Guest", "b", "c"]}), encoding="utf-8")     # an account was deleted
    ask(c, "play/g.json", "done")
    assert Slow.runs == 1
    game.write_text(json.dumps({**raw, "review": {"by": "x", "steps": {"0": raw["review"]["steps"]["0"][1:]}}}), encoding="utf-8")         # another log, same name
    for now in (c, TestClient(create_app(logs, runs_dir=ROOT / "models"))):
        assert now.get("/api/analysis/play/g.json").json()["state"] in ("working", "done")
        ask(now, "play/g.json", "done")
    assert Slow.runs == 2
    assert c.get("/api/analysis/play/nope.json").status_code == 404


def test_off_without_a_trained_bot_or_when_it_fails(tmp_path, monkeypatch):
    logs = tmp_path / "logs"
    logs.mkdir()
    raw = json.loads((SAMPLES / "review-example_seed33.json").read_text(encoding="utf-8"))
    del raw["analysis"]
    (logs / "g.json").write_text(json.dumps(raw), encoding="utf-8")
    ask(TestClient(create_app(logs, runs_dir=tmp_path / "none")), "g.json", "off")
    runs = tmp_path / "runs" / "v"
    runs.mkdir(parents=True)
    shutil.copy(MODEL, runs / "latest.npz")
    monkeypatch.setattr(Slow, "run", lambda self, raw, known=None: 1 / 0)
    monkeypatch.setattr(Analyses, "_factory", lambda self, game, raw: Slow)
    ask(TestClient(create_app(logs, runs_dir=tmp_path / "runs")), "g.json", "off")


def test_gives_way_to_bots_in_live_games(tmp_path):
    from tabletop_rl.ui.play import PlayManager
    from tabletop_rl.ui.plugins import Registry, discover
    play = PlayManager(Registry(discover()), tmp_path, tmp_path)
    t = time.monotonic()
    play.wait_quiet()
    assert time.monotonic() - t < 0.5
    play._acting = 1
    t = time.monotonic()
    play.wait_quiet(0.2)
    assert time.monotonic() - t >= 0.15
