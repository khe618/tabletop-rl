"""The batched (``VecGameEnv``) path of the trainer and evaluation: rollouts
from the Rust ``VecEnv``, determinism, resume, the per-env fallback for games
without a batched env, the batched eval runner, and log v3 export/replay."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

torch = pytest.importorskip("torch")
pytest.importorskip(
    "wonders_core",
    reason="wonders_core is not built: run `.venv/Scripts/maturin develop --release "
           "-m rust/wonders_core/Cargo.toml` (see rust/wonders_core/README.md)")

from tabletop_rl.games.seven_wonders.engine.game import PAY_BASE  # noqa: E402
from tabletop_rl.games.seven_wonders.engine.log import GameLog, replay  # noqa: E402
from tabletop_rl.games.seven_wonders.env import OBS_LAYOUT  # noqa: E402
from tabletop_rl.rl.evaluate import AGENT, SCRIPTED, VecRunner, make_jobs, make_tables  # noqa: E402
from tabletop_rl.rl.env import make_env  # noqa: E402
from tabletop_rl.rl.opponents import Mix  # noqa: E402
from tabletop_rl.rl.policy import PolicyNet  # noqa: E402
from tabletop_rl.rl.rollout import Collector, RolloutPool, gae, gae_segments  # noqa: E402
from tabletop_rl.rl.train import Trainer, TrainConfig  # noqa: E402
from tabletop_rl.rl.vecenv import VecGameEnv, VecUnavailable, make_vec_env, resolve_vec  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
SW = "seven_wonders"


def _params(seed=0, hidden=(32,)):
    torch.manual_seed(seed)
    env = make_env(SW)
    net = PolicyNet(env.spec.obs_dim, env.spec.action_dim, hidden)
    with torch.no_grad():
        net.pi.weight.normal_(0, 0.3)
    return net.numpy_params()


def _sl(name):
    s = OBS_LAYOUT[name]
    return slice(s.start, s.stop)


# --------------------------------------------------------------------------- #
# Discovery / fallback
# --------------------------------------------------------------------------- #
def test_discovery_and_fallback():
    assert resolve_vec(SW, "auto") and resolve_vec(SW, "on")
    assert not resolve_vec(SW, "off")
    assert not resolve_vec("toy", "auto")          # the toy game stays per-env
    with pytest.raises(VecUnavailable):
        resolve_vec("toy", "on")
    with pytest.raises(ValueError):
        resolve_vec(SW, "sometimes")
    v = make_vec_env(SW, 3, seed=5)
    assert isinstance(v, VecGameEnv) and v.n_envs == 3 and v.spec == make_env(SW).spec
    assert set(v.scripted_names) == set(make_env(SW).scripted_names)
    toy = RolloutPool("toy", None, workers=0, envs_per_worker=2)
    assert toy.vec is False and toy._local.vec is None and len(toy._local.envs) == 2
    sw = RolloutPool(SW, None, workers=0, envs_per_worker=2)
    assert sw.vec is True and sw._local.envs == []
    assert RolloutPool(SW, None, workers=0, envs_per_worker=2, vec_env="off").vec is False


def test_missing_module_falls_back_with_a_warning(tmp_path):
    code = ("import sys; sys.modules['wonders_core'] = None\n"
            "from tabletop_rl.rl.vecenv import resolve_vec\n"
            "assert resolve_vec('seven_wonders', 'auto') is False\n"
            "try:\n    resolve_vec('seven_wonders', 'on')\nexcept Exception as e:\n"
            "    print('raised', type(e).__name__)\n")
    r = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True,
                       timeout=60)
    assert r.returncode == 0, r.stderr
    assert "raised VecUnavailable" in r.stdout
    warn = [x for x in r.stderr.splitlines() if x.startswith("warning:")]
    assert len(warn) == 1 and "per-env path" in warn[0]


# --------------------------------------------------------------------------- #
# GAE over interleaved trajectories
# --------------------------------------------------------------------------- #
def test_gae_segments_matches_per_trajectory_gae():
    rng = np.random.default_rng(0)
    lens = rng.integers(1, 30, size=40)
    queues = [list(range(n)) for n in lens]
    vals_by = [rng.normal(size=n).astype(np.float32) for n in lens]
    final = {k: float(rng.normal()) for k in range(len(lens))}
    tids, vals = [], []
    live = list(range(len(lens)))
    while live:                       # random interleaving, each trajectory in time order
        k = live[int(rng.integers(len(live)))]
        i = queues[k].pop(0)
        tids.append(k)
        vals.append(vals_by[k][i])
        if not queues[k]:
            live.remove(k)
    tids, vals = np.asarray(tids), np.asarray(vals, np.float32)
    for gamma, lam in ((1.0, 0.95), (0.99, 1.0), (1.0, 0.0)):
        adv, ret = gae_segments(vals, tids, final, gamma, lam)
        for k in range(len(lens)):
            a0, r0 = gae(vals_by[k], final[k], gamma, lam)
            np.testing.assert_allclose(adv[tids == k], a0, rtol=1e-5, atol=1e-5)
            np.testing.assert_allclose(ret[tids == k], r0, rtol=1e-5, atol=1e-5)


# --------------------------------------------------------------------------- #
# Rollouts
# --------------------------------------------------------------------------- #
def test_vec_rollout_trajectories_are_valid():
    col = Collector(SW, None, n_envs=6, vec=True)
    col.params = _params()
    # vs 2x scripted (one learner seat per game), lambda = gamma = 1
    batch, st = col.collect(range(10), [0], Mix(0, 0, 1, ("random", "greedy"), 2, 2), 1.0, 1.0)
    n = len(batch["act"])
    assert st["games"] == 10 and st["games/scripted"] == 10 and st["lseat/scripted"] == 10
    assert n == st["decisions"] and 10 * 18 <= n <= 10 * 40
    assert batch["obs"].shape == (n, 1227) and batch["obs"].dtype == np.float32
    assert batch["mask"].shape == (n, 533) and batch["mask"].dtype == bool
    assert all(len(batch[k]) == n for k in ("logp", "val", "adv", "ret"))
    assert batch["mask"][np.arange(n), batch["act"]].all()            # masks respected
    assert np.isfinite(batch["logp"]).all() and (batch["logp"] <= 1e-6).all()
    # obs and mask rows belong together: pay rows show their options in the obs
    obs, mask = batch["obs"], batch["mask"]
    assert (obs[:, _sl("decision")].sum(1) == 1).all()
    pay = obs[:, _sl("decision")][:, 1] == 1
    assert pay.any()
    np.testing.assert_array_equal(obs[pay][:, _sl("pay_options")], mask[pay][:, PAY_BASE:])
    assert not mask[~pay][:, PAY_BASE:].any()
    # terminal reward only: with lambda = gamma = 1 each row's return is its
    # game's learner reward, and the 10 games give at most 10 distinct returns
    assert len(np.unique(batch["ret"].round(4))) <= 10
    np.testing.assert_allclose(batch["adv"] + batch["val"], batch["ret"], atol=1e-5)
    # per-trajectory step count: 18 picks + pays / powers (learner takes every pick)
    assert st["steps"] >= 18 * 10
    assert set(k.split(":", 1)[1] for k in st if k.startswith("lseat/s:")) <= {"random", "greedy"}


def test_vec_rollout_self_play_and_frozen():
    col = Collector(SW, None, n_envs=4, vec=True)
    col.params = _params(1)
    col.pool = {3: _params(2), 7: _params(3)}
    batch, st = col.collect(range(30), [1], Mix(0.4, 0.4, 0.2, ("military",), 1, 2), 1.0, 0.95)
    assert st["games"] == 30
    assert st["games/self"] + st["games/frozen"] + st["games/scripted"] == 30
    assert st["games/frozen"] > 0 and st["games/self"] > 0
    seats = st["lseat/self"] + st["lseat/frozen"] + st["lseat/scripted"]
    assert st["lseat/self"] == 3 * st["games/self"]
    assert len(batch["act"]) == st["decisions"] >= 18 * seats
    assert batch["mask"][np.arange(len(batch["act"])), batch["act"]].all()
    assert abs(st["lrew/self"]) < 1e-3 * st["games/self"] + 0.2 * st["games/self"]


def test_vec_collect_is_deterministic():
    mix = Mix(0.5, 0.3, 0.2, ("greedy", "random"), 1, 2)
    out = []
    for n_col in range(2):          # a fresh collector (fresh VecEnv) gives the same result
        col = Collector(SW, None, n_envs=5, vec=True)
        col.params, col.pool = _params(4), {1: _params(5)}
        out.append(col.collect(range(100, 112), [9, 2], mix))
        if n_col == 1:              # ... and so does the same one again, after an eval
            jobs = make_jobs(make_tables([("greedy", (SCRIPTED, "greedy"))], 3, False), 3, 1)
            col.eval_runner({AGENT: _params(4)}).run(jobs)
            out.append(col.collect(range(100, 112), [9, 2], mix))
    for b, s in out[1:]:
        for k in out[0][0]:
            np.testing.assert_array_equal(out[0][0][k], b[k])
        assert {k: v for k, v in s.items() if not k.startswith("t_")} == \
            {k: v for k, v in out[0][1].items() if not k.startswith("t_")}
    # different rng seed -> different games
    col = Collector(SW, None, n_envs=5, vec=True)
    col.params, col.pool = _params(4), {1: _params(5)}
    other, _ = col.collect(range(100, 112), [9, 3], mix)
    assert len(other["act"]) != len(out[0][0]["act"]) or \
        not np.array_equal(other["act"], out[0][0]["act"])


def test_vec_workers_collect_and_eval():
    pool = RolloutPool(SW, None, workers=2, envs_per_worker=4)
    try:
        assert pool.vec
        pids = pool.pids()
        pool.set_params(_params(), {2: _params(6)})
        batch, st = pool.collect(range(10), [0], Mix(0.5, 0.25, 0.25, ("greedy",)))
        assert st["games"] == 10 and len(batch["act"]) == st["decisions"]
        assert st["torch_loaded"] == 0 and st["t_collect"] > 0
        jobs = make_jobs(make_tables([("greedy", (SCRIPTED, "greedy"))], 3, False), 6, 0)
        res = pool.run_eval(jobs, {AGENT: _params()})
        assert [r["id"] for r in res] == [j["id"] for j in jobs]
        assert all(r["breakdown"] and len(r["rewards"]) == 3 for r in res)
        assert len(pids) == 2
    finally:
        pool.close()


# --------------------------------------------------------------------------- #
# Evaluation runner
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("greedy", [True, False])
def test_vec_runner_results_do_not_depend_on_batching(greedy):
    tables = make_tables([("random", (SCRIPTED, "random")), ("mixed", (SCRIPTED, "mixed"))], 3)
    jobs = make_jobs(tables, 6, seed=3)
    nets = {AGENT: _params(7)}
    a = VecRunner(make_vec_env(SW, 3), nets, greedy).run(jobs)
    b = VecRunner(make_vec_env(SW, 16), nets, greedy).run(jobs)
    strip = lambda rs: [{k: v for k, v in r.items() if k != "log"} for r in rs]  # noqa: E731
    assert strip(a) == strip(b)
    assert [r["id"] for r in a] == [j["id"] for j in jobs]
    for r in a:
        assert len(r["rewards"]) == 3 and abs(sum(r["rewards"])) < 1.0
        assert r["breakdown"][0]["total"] >= 0 and r["decisions"] >= 18


# --------------------------------------------------------------------------- #
# Logs v3
# --------------------------------------------------------------------------- #
def _vec_log(seed=11, annotate=True):
    v = make_vec_env(SW, 2, seed=seed)
    while not v.done().all():
        e, s = v.to_act()
        v.step(e, s, v.scripted_act("greedy", e, s, 3))
    ann = {0: {1: {"probs": {5: 0.25, 6: 0.75}, "value": 0.5}}} if annotate else None
    return v, v.export_log(1, ann, ["a", "b", "c"])


def test_vec_log_is_v3_and_replays():
    v, d = _vec_log()
    assert d["version"] == 3 and d["game"] == SW and "initial" in d
    assert d["seed"] == seed_of(v, 1)
    d2 = json.loads(json.dumps(d))
    log = GameLog.from_dict(d2)
    assert log.initial == d["initial"] and log.to_dict() == {k: x for k, x in d2.items() if k != "game"}
    states = replay(log)                      # checks final scores and placing
    assert states[-1].is_terminal
    assert [b for b in log.final_scores] == v.score_breakdown(1)
    assert states[0].hands == d["initial"]["hands"][0]
    # tampering with the deal is detected
    bad = json.loads(json.dumps(d))
    bad["initial"]["decks"][1][0], bad["initial"]["decks"][1][1] = \
        bad["initial"]["decks"][1][1], bad["initial"]["decks"][1][0]
    with pytest.raises(Exception):
        replay(GameLog.from_dict(bad))
    # v3 without a deal is rejected; v2 logs still load from the seed
    with pytest.raises(ValueError):
        GameLog.from_dict({k: x for k, x in d.items() if k != "initial"})
    env = make_env(SW)
    env.reset(4)
    while not env.done:
        env.step({p: int(np.flatnonzero(env.legal_mask(p))[0]) for p in env.to_act()})
    v2 = env.export_log()
    assert v2["version"] == 2 and "initial" not in v2
    replay(GameLog.from_dict(v2))


def seed_of(v, env_id):
    return v.seed(env_id)


def test_v3_log_opens_in_viewer(tmp_path):
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient
    from tabletop_rl.ui.app import create_app
    _, d = _vec_log(seed=21)
    (tmp_path / "v3.json").write_text(json.dumps(d))
    c = TestClient(create_app(tmp_path))
    listed = c.get("/api/logs").json()
    assert len(listed) == 1 and "error" not in listed[0], listed
    assert listed[0]["game"] == SW and listed[0]["annotated"] is True
    r = c.get("/api/logs/v3.json")
    assert r.status_code == 200
    j = r.json()
    assert len(j["views"]) == len(d["actions"]) + 1
    rows = {row["label"]: row["values"] for row in j["final"]["rows"]}
    assert rows["Total"] == [b["total"] for b in d["final_scores"]]
    assert [v["marker"] for v in j["views"] if v.get("marker")] == ["Age I", "Age II", "Age III", "End"]
    assert j["annotations"]["0"]


# --------------------------------------------------------------------------- #
# Training on the vec path: resume stays exact
# --------------------------------------------------------------------------- #
VOLATILE = {"time", "t_sim", "t_learn", "games_per_s", "decisions_per_s", "worker_t_env",
            "worker_t_infer", "worker_t_bot", "worker_t_collect", "elapsed", "rss_learner_mb",
            "rss_workers_mb", "t_eval"}


def _sw_cfg(**kw):
    base = dict(game=SW, workers=0, envs_per_worker=6, games_per_iter=12, hidden=[32],
                device="cpu", minibatch=256, epochs=1, ckpt_every=0, seed=5,
                p_self=0.4, p_frozen=0.3, p_scripted=0.3, pool_every=1, pool_size=2,
                eval_every=2, eval_games=3)
    base.update(kw)
    return TrainConfig.from_dict(base)


def test_vec_training_resume_is_exact(tmp_path):
    a = Trainer(_sw_cfg(), tmp_path / "a")
    assert a.vec
    ma = a.run(iters=3, log=None)
    b = Trainer(_sw_cfg(), tmp_path / "b")
    mb = b.run(iters=1, log=None)
    b2 = Trainer(None, tmp_path / "b", resume=True)
    mb += b2.run(iters=2, log=None)
    stable = lambda m: {k: v for k, v in m.items() if k not in VOLATILE}  # noqa: E731
    assert [stable(m) for m in ma] == [stable(m) for m in mb]
    assert all(m["vec_env"] is True for m in ma)
    assert "eval_vs_military_first" in ma[1]
    sa, sb = a.model.state_dict(), b2.model.state_dict()
    for k in sa:
        assert torch.equal(sa[k], sb[k]), k
    # an old config without the key resumes on the batched path ("auto")
    cfg = json.loads((tmp_path / "b" / "config.json").read_text())
    assert cfg["vec_env"] == "auto"
