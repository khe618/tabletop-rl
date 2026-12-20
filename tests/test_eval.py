"""Evaluation: npz checkpoints, PolicyAgent, eval tables, seat rotation, logs, ladder."""

from __future__ import annotations

import json
import random
import subprocess
import sys
from collections import Counter
from pathlib import Path

import numpy as np
import pytest

from tabletop_rl.rl import npolicy
from tabletop_rl.rl.agents import PolicyAgent, load_params, save_npz
from tabletop_rl.rl.env import make_env
from tabletop_rl.rl.evaluate import (
    NET, SCRIPTED, SUBJECT, evaluate, ladder, main, make_jobs, make_tables, placings, ranks,
    wilson,
)

ROOT = Path(__file__).resolve().parent.parent


def _params(obs_dim, action_dim, hidden=(16,), seed=0, scale=0.3):
    rng = np.random.default_rng(seed)
    trunk, d = [], obs_dim
    for h in hidden:
        trunk.append(((rng.normal(size=(d, h)) * scale).astype(np.float32),
                      (rng.normal(size=h) * 0.1).astype(np.float32)))
        d = h
    return {"trunk": trunk,
            "pi": ((rng.normal(size=(d, action_dim)) * scale).astype(np.float32),
                   np.zeros(action_dim, np.float32)),
            "v": ((rng.normal(size=(d, 1)) * scale).astype(np.float32), np.zeros(1, np.float32))}


def _toy_params(**kw):
    spec = make_env("toy").spec
    return _params(spec.obs_dim, spec.action_dim, **kw)


# --------------------------------------------------------------------------- #
# Checkpoint export / load
# --------------------------------------------------------------------------- #
def test_npz_export_matches_torch_forward(tmp_path):
    torch = pytest.importorskip("torch")
    from tabletop_rl.rl.policy import PolicyNet
    torch.manual_seed(0)
    net = PolicyNet(40, 9, (32, 16))
    for prm in net.parameters():               # non-trivial weights
        prm.data.normal_(0, 0.3)
    ck = {"model": net.state_dict(), "net": {"obs_dim": 40, "action_dim": 9, "hidden": [32, 16]},
          "config": {"game": "toy", "env_kwargs": {}}, "iteration": 7, "total_games": 99}
    pt = tmp_path / "ckpt_0007.pt"
    torch.save(ck, pt)
    # .pt without an .npz: torch fallback, which also writes the .npz
    p_pt, meta = load_params(pt)
    assert (tmp_path / "ckpt_0007.npz").exists()
    assert meta["iteration"] == 7 and meta["game"] == "toy" and meta["net"]["hidden"] == [32, 16]
    p_npz, meta2 = load_params(tmp_path / "ckpt_0007.npz")
    assert meta2 == meta
    # trainer-style export of numpy_params round-trips too
    save_npz(tmp_path / "x.npz", net.numpy_params(), meta)
    p_np, _ = load_params(tmp_path / "x.npz")

    rng = np.random.default_rng(1)
    obs = rng.normal(size=(32, 40)).astype(np.float32)
    mask = rng.random((32, 9)) < 0.5
    mask[:, 0] = True
    with torch.no_grad():
        tl, tv = net(torch.from_numpy(obs), torch.from_numpy(mask))
    for params in (p_pt, p_npz, p_np):
        lg, v = npolicy.forward(params, obs, mask)
        np.testing.assert_allclose(lg[mask], tl.numpy()[mask], rtol=1e-4, atol=1e-4)
        np.testing.assert_allclose(v, tv.numpy(), rtol=1e-4, atol=1e-4)


def test_agents_and_evaluate_do_not_import_torch():
    code = ("import sys, tabletop_rl.rl.agents, tabletop_rl.rl.evaluate; "
            "assert 'torch' not in sys.modules, 'torch imported'")
    subprocess.run([sys.executable, "-c", code], check=True, cwd=ROOT)


def test_trainer_writes_npz_twins(tmp_path):
    pytest.importorskip("torch")
    from tabletop_rl.rl.train import TrainConfig, Trainer
    cfg = TrainConfig.from_dict(dict(game="toy", workers=0, envs_per_worker=8, games_per_iter=24,
                                     hidden=[16], device="cpu", minibatch=128, ckpt_every=2,
                                     eval_every=2, eval_games=30, seed=1))
    tr = Trainer(cfg, tmp_path / "run")
    ms = tr.run(iters=2, log=None)
    run = tmp_path / "run"
    assert (run / "latest.npz").exists() and (run / "ckpt_0002.npz").exists()
    p, meta = load_params(run / "ckpt_0002.npz")
    assert meta["iteration"] == 2 and meta["game"] == "toy"
    ref = tr.model.numpy_params()
    np.testing.assert_array_equal(p["pi"][0], ref["pi"][0])
    # quick eval only on eval_every iterations, vs every toy bot
    assert "eval_vs_random_first" not in ms[0]
    assert 0 <= ms[1]["eval_vs_random_first"] <= 1 and 0 <= ms[1]["eval_vs_heuristic_first"] <= 1
    assert 1 <= ms[1]["eval_vs_random_place"] <= 3


# --------------------------------------------------------------------------- #
# PolicyAgent
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("greedy", [True, False])
def test_policy_agent_plays_legal_and_annotates(greedy):
    env = make_env("seven_wonders")
    agent = PolicyAgent(_params(env.spec.obs_dim, env.spec.action_dim, seed=2), greedy=greedy)
    rng = random.Random(0)
    env.reset(5)
    n = 0
    while not env.done:
        acts = {}
        for p in env.to_act():
            mask = env.legal_mask(p)
            a, info = agent.act_annotated(env, p, rng)
            assert mask[a]
            assert set(info["probs"]) == set(int(i) for i in np.flatnonzero(mask))
            assert abs(sum(info["probs"].values()) - 1) < 1e-6
            assert isinstance(info["value"], float)
            if greedy:
                assert info["probs"][a] == max(info["probs"].values())
                assert agent.act(env, p, rng) == a
            acts[p] = a
            n += 1
        env.step(acts)
    assert n > 50


def test_policy_agent_sampling_follows_probs():
    env = make_env("toy")
    agent = PolicyAgent(_toy_params(seed=4, scale=2.0), greedy=False)
    env.reset(0)
    _, info = agent.act_annotated(env, 0, random.Random(0))
    rng = random.Random(1)
    c = Counter(agent.act(env, 0, rng) for _ in range(4000))
    for a, p in info["probs"].items():
        assert abs(c[a] / 4000 - p) < 0.04


# --------------------------------------------------------------------------- #
# Tables
# --------------------------------------------------------------------------- #
def test_helpers():
    assert list(placings(np.array([1.0, 0.0, -1.0]))) == [1, 2, 3]
    assert list(placings(np.array([0.5, 0.5, -1.0]))) == [1.5, 1.5, 3]
    assert ranks(np.array([0.5, 0.5, -1.0])) == [0, 0, 2]
    assert ranks(np.array([-1.0, 0.0, 1.0])) == [2, 1, 0]
    lo, hi = wilson(50, 100)
    assert lo < 0.5 < hi and abs((hi - lo) - 0.19) < 0.01
    assert wilson(0, 10)[0] == 0 and wilson(10, 10)[1] == 1


def test_seat_rotation():
    opps = [("a", (SCRIPTED, "a")), ("b", (SCRIPTED, "b")), ("c", (SCRIPTED, "c"))]
    tables = make_tables(opps, 3)
    assert [t.name for t in tables] == ["a", "b", "c", "mixed"]
    jobs = make_jobs(tables, 10, seed=3)
    by = {}
    for j in jobs:
        by.setdefault(j["table"], []).append(j)
    assert len(by["a"]) == 12 and len(by["mixed"]) == 12       # rounded up: 3 / 6 per deal
    for name, js in by.items():
        deals = {}
        for j in js:
            assert j["seats"][j["subject"]] == list(SUBJECT)
            assert sum(s == list(SUBJECT) for s in j["seats"]) == 1
            deals.setdefault(j["deal"], []).append(j)
        for d, dj in deals.items():
            assert len({j["seed"] for j in dj}) == 1
            seats = Counter(j["subject"] for j in dj)
            assert set(seats) == {0, 1, 2} and len(set(seats.values())) == 1   # every seat equally
            assert len({tuple(map(tuple, j["seats"])) for j in dj}) == len(dj)  # distinct seatings
        if name == "mixed":
            assert all(len({tuple(s) for s in j["seats"]}) == 3 for j in js)
    # every table plays the same deals
    assert [j["seed"] for j in by["a"]] == [j["seed"] for j in by["b"]]
    assert {j["id"] for j in jobs} == set(range(len(jobs)))
    assert make_jobs(tables, 10, seed=3) == jobs                 # deterministic


def test_evaluate_toy_sane_numbers():
    env = make_env("toy")
    zero = _toy_params(scale=0.0)         # all-zero logits: uniform over legal actions
    r = evaluate("toy", None, zero, ["random", "heuristic"], games=300, workers=0,
                 greedy=False, seed=1)
    t = r["tables"]
    assert set(t) == {"random", "heuristic", "mixed"}
    assert t["random"]["games"] == 300 and t["mixed"]["games"] == 300
    for name, s in t.items():
        lo, hi = s["first_ci95"]
        assert 0 <= lo <= s["first"] <= hi <= 1
        assert 1 <= s["placing"] <= 3 and -1.3 <= s["reward"] <= 1.3
        assert "breakdown" not in s                      # toy has no score_breakdown
        assert all(x is not None for x in s["first_by_seat"])
    # a uniformly random agent vs random bots: about 1/3 first, mean place about 2
    assert t["random"]["first_ci95"][0] < 1 / 3 < t["random"]["first_ci95"][1]
    assert abs(t["random"]["placing"] - 2) < 0.15
    # two identical heuristic bots always tie each other's bids, so the pot
    # goes to the third player: a random agent mostly wins that table
    assert t["heuristic"]["first"] > 0.8 and t["heuristic"]["placing"] < 1.3
    # deterministic given the seed
    r2 = evaluate("toy", None, zero, ["random", "heuristic"], games=300, workers=0,
                  greedy=False, seed=1)
    assert r2["tables"] == t


def test_evaluate_workers_match_in_process():
    p = _toy_params(seed=3)
    a = evaluate("toy", None, p, ["random", "heuristic"], games=60, workers=0, seed=2, greedy=False)
    b = evaluate("toy", None, p, ["random", "heuristic"], games=60, workers=2, seed=2, greedy=False)
    assert a["tables"] == b["tables"]
    assert b["worker_info"]["torch_loaded"] is False


def test_evaluate_vs_checkpoint(tmp_path):
    p = _toy_params(seed=3)
    save_npz(tmp_path / "ckpt_0001.npz", p, {"game": "toy"})
    r = evaluate("toy", None, p, [f"ckpt:{tmp_path / 'ckpt_0001.npz'}"], games=30, workers=0,
                 greedy=True, seed=0)
    s = r["tables"]["ckpt_0001"]
    assert s["games"] == 30
    # identical greedy players: seat-symmetric totals, so agent and opponents split evenly
    assert abs(s["first"] - s["opp_first"]) < 1e-9


# --------------------------------------------------------------------------- #
# Annotated 7 Wonders logs open in the replay viewer
# --------------------------------------------------------------------------- #
def _seven_wonders_ckpt(tmp_path) -> Path:
    real = ROOT / "runs" / "smoke7w" / "latest.npz"
    if real.exists():
        return real
    env = make_env("seven_wonders")
    path = tmp_path / "ckpt_0001.npz"
    save_npz(path, _params(env.spec.obs_dim, env.spec.action_dim, hidden=(32,)),
             {"game": "seven_wonders", "env_kwargs": {}, "iteration": 1})
    return path


def test_annotated_seven_wonders_log_opens_in_viewer(tmp_path):
    from tabletop_rl.games.seven_wonders.engine.log import GameLog, replay
    from tabletop_rl.games.seven_wonders.replay_plugin import PLUGIN
    ck = _seven_wonders_ckpt(tmp_path)
    logs = tmp_path / "logs"
    rc = main(["--agent", str(ck), "--vs", "military,random", "--games", "3", "--workers", "0",
               "--save-logs", str(logs / "eval" / "t"), "--n-logs", "3",
               "--out", str(tmp_path / "eval.json")])
    assert rc == 0
    doc = json.loads((tmp_path / "eval.json").read_text())
    assert set(doc["tables"]) == {"military", "random", "mixed"}
    bd = doc["tables"]["military"]["breakdown"]
    assert set(bd["agent"]) >= {"military", "science", "total"}
    files = sorted((logs / "eval" / "t").glob("*.json"))
    assert len(files) == 3 and len(doc["logs"]) == 3
    for f in files:
        d = json.loads(f.read_text())
        assert PLUGIN.matches(d)
        log = GameLog.from_dict(d)
        replay(log)
        ann = PLUGIN.annotations(log)
        assert len(ann) > 18 and PLUGIN.meta(log)["annotated"]
        agent_seat = [i for i, b in enumerate(d["bots"]) if b == ck.stem]
        assert len(agent_seat) == 1
        first = next(iter(d["annotations"].values()))
        assert list(first) == [str(agent_seat[0])]
        assert abs(sum(first[str(agent_seat[0])]["probs"].values()) - 1) < 1e-5
    # the viewer app lists them
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient
    from tabletop_rl.ui.app import create_app
    client = TestClient(create_app(logs))
    listed = client.get("/api/logs").json()
    assert len(listed) == 3
    one = client.get(f"/api/logs/{listed[0]['path']}").json()
    assert one["annotations"]


# --------------------------------------------------------------------------- #
# Ladder
# --------------------------------------------------------------------------- #
def test_ladder_on_toy(tmp_path):
    pytest.importorskip("trueskill")
    run = tmp_path / "run"
    run.mkdir()
    (run / "config.json").write_text(json.dumps({"game": "toy"}))
    save_npz(run / "ckpt_0001.npz", _toy_params(scale=0.0), {"game": "toy"})
    save_npz(run / "ckpt_0002.npz", _toy_params(seed=9), {"game": "toy"})
    lr = ladder(run, games=240, workers=0, greedy=False, seed=0)
    assert lr.new_games == 240 and lr.total_games == 240
    r = lr.ratings
    assert set(r) == {"ckpt_0001", "ckpt_0002", "random", "heuristic"}
    assert sum(v["games"] for v in r.values()) == 240 * 3
    for v in r.values():
        assert v["sigma"] < 25 / 3 and abs(v["conservative"] - (v["mu"] - 3 * v["sigma"])) < 1e-9
    assert r["heuristic"]["mu"] > r["random"]["mu"]
    doc = json.loads((run / "ladder.json").read_text())
    assert doc["total_games"] == 240 and list(doc["ratings"])[0] == max(
        r, key=lambda k: r[k]["conservative"])
    # a second call continues from the saved ratings
    lr2 = ladder(run, games=30, workers=0, greedy=False, seed=0)
    assert lr2.total_games == 270
    assert sum(v["games"] for v in lr2.ratings.values()) == 270 * 3
