"""Trainer pieces: policy (torch vs numpy), rollout workers, PPO, resume, CLI."""

from __future__ import annotations

import json
import random
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import pytest

torch = pytest.importorskip("torch")
psutil = pytest.importorskip("psutil")

from tabletop_rl.rl import npolicy  # noqa: E402
from tabletop_rl.rl.env import make_env  # noqa: E402
from tabletop_rl.rl.opponents import CURRENT, Mix, OpponentPool, sample_seating  # noqa: E402
from tabletop_rl.rl.policy import PolicyNet  # noqa: E402
from tabletop_rl.rl.rollout import Collector, RolloutPool, gae  # noqa: E402
from tabletop_rl.rl.train import Trainer, TrainConfig  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent

VS_RANDOM = dict(p_self=0.0, p_frozen=0.0, p_scripted=1.0, scripted=["random"],
                 min_opp_seats=2, max_opp_seats=2)


def _toy_cfg(**kw) -> TrainConfig:
    base = dict(game="toy", workers=0, envs_per_worker=16, games_per_iter=256, hidden=[64, 64],
                device="cpu", minibatch=512, lr=1e-3, ckpt_every=0, seed=3)
    base.update(kw)
    return TrainConfig.from_dict(base)


def _random_masks(rng, n, a):
    m = rng.random((n, a)) < 0.3
    m[np.arange(n), rng.integers(0, a, n)] = True     # at least one legal action per row
    return m


# --------------------------------------------------------------------------- #
# Policy
# --------------------------------------------------------------------------- #
def test_torch_and_numpy_forward_match():
    torch.manual_seed(0)
    net = PolicyNet(40, 17, hidden=(32, 24))
    with torch.no_grad():   # make the heads non-trivial
        net.pi.weight.normal_(0, 0.5)
    rng = np.random.default_rng(0)
    obs = rng.normal(size=(64, 40)).astype(np.float32)
    mask = _random_masks(rng, 64, 17)
    with torch.no_grad():
        tl, tv = net(torch.from_numpy(obs), torch.from_numpy(mask))
    nl, nv = npolicy.forward(net.numpy_params(), obs, mask)
    assert nl.dtype == np.float32 and nv.shape == (64,)
    np.testing.assert_allclose(nv, tv.numpy(), rtol=1e-4, atol=1e-5)
    np.testing.assert_allclose(np.where(mask, nl, 0), np.where(mask, tl.numpy(), 0),
                               rtol=1e-4, atol=1e-5)
    assert (nl[~mask] == npolicy.MASK_VALUE).all()
    np.testing.assert_allclose(npolicy.probs(nl), torch.softmax(tl, -1).numpy(), atol=1e-5)


def test_residual_network_matches_in_numpy_and_survives_saving(tmp_path):
    from tabletop_rl.rl.agents import load_npz, save_npz
    rng = np.random.default_rng(0)
    net = PolicyNet(40, 9, (32, 24), blocks=2)
    with torch.no_grad():
        for p in net.parameters():
            p += 0.1 * torch.randn_like(p)
    obs, mask = rng.normal(size=(50, 40)).astype(np.float32), _random_masks(rng, 50, 9)
    with torch.no_grad():
        want = net(torch.from_numpy(obs), torch.from_numpy(mask))
    save_npz(tmp_path / "n.npz", net.numpy_params())
    for params in (net.numpy_params(), load_npz(tmp_path / "n.npz")[0]):
        got = npolicy.forward(params, obs, mask)
        for w, g in zip(want, got):
            np.testing.assert_allclose(g, w.numpy(), atol=2e-5)


def test_masked_sampling_never_picks_illegal_actions():
    rng = np.random.default_rng(1)
    n, a = 2000, 30
    logits = rng.normal(scale=5, size=(n, a)).astype(np.float32)
    mask = _random_masks(rng, n, a)
    logits[~mask] = npolicy.MASK_VALUE
    logits[:, 0] = np.where(mask[:, 0], logits[:, 0], npolicy.MASK_VALUE)
    for _ in range(5):
        act, lp = npolicy.sample(logits, rng)
        assert mask[np.arange(n), act].all()
        assert np.isfinite(lp).all() and (lp <= 1e-6).all()
    # frequencies follow the softmax over the legal actions
    one = np.tile(np.array([[1.0, 0.0, -1.0, 3.0]], np.float32), (20000, 1))
    m = np.array([[True, True, True, False]] * 20000)
    one = np.where(m, one, np.float32(npolicy.MASK_VALUE))
    act, _ = npolicy.sample(one, rng)
    freq = np.bincount(act, minlength=4) / len(act)
    p = np.exp([1.0, 0.0, -1.0]) / np.exp([1.0, 0.0, -1.0]).sum()
    np.testing.assert_allclose(freq[:3], p, atol=0.02)
    assert freq[3] == 0


# --------------------------------------------------------------------------- #
# Opponents
# --------------------------------------------------------------------------- #
def test_seating_mix_and_pool():
    rng = np.random.default_rng(0)
    mix = Mix(0.5, 0.25, 0.25, ("random", "heuristic"), 1, 2)
    kinds = {"self": 0, "frozen": 0, "scripted": 0}
    for _ in range(4000):
        s = sample_seating(rng, 3, mix, [10, 20])
        n_cur = sum(k == CURRENT for k, _ in s)
        assert 1 <= n_cur <= 3
        others = {k for k, _ in s if k != CURRENT}
        assert len(others) <= 1
        kinds["self" if not others else others.pop()] += 1
    assert abs(kinds["self"] / 4000 - 0.5) < 0.04
    assert abs(kinds["frozen"] / 4000 - 0.25) < 0.04
    # empty pool -> frozen share falls back to self-play
    assert all(k == CURRENT for k, _ in sample_seating(np.random.default_rng(1), 3,
                                                       Mix(0, 1, 0), []))
    pool = OpponentPool(size=2, every=3)
    for it in range(1, 13):
        pool.maybe_add(it, {"it": it})
    assert pool.ids() == [9, 12] and pool.version == 4
    assert OpponentPool.from_state(pool.state()).ids() == [9, 12]


# --------------------------------------------------------------------------- #
# Rollout
# --------------------------------------------------------------------------- #
def test_gae_matches_hand_computation():
    v = np.array([0.1, 0.4, -0.2], np.float32)
    adv, ret = gae(v, 1.0, gamma=1.0, lam=0.5)
    d = [0.4 - 0.1, -0.2 - 0.4, 1.0 + 0.2]
    want = [d[0] + 0.5 * (d[1] + 0.5 * d[2]), d[1] + 0.5 * d[2], d[2]]
    np.testing.assert_allclose(adv, want, atol=1e-6)
    np.testing.assert_allclose(ret, adv + v, atol=1e-6)
    adv1, ret1 = gae(v, -0.7, gamma=1.0, lam=1.0)
    np.testing.assert_allclose(ret1, [-0.7] * 3, atol=1e-6)   # lambda=1: Monte-Carlo return


def _toy_params(seed=0, hidden=(32,)):
    torch.manual_seed(seed)
    env = make_env("toy")
    return PolicyNet(env.spec.obs_dim, env.spec.action_dim, hidden).numpy_params()


def test_rollout_trajectories_are_consistent():
    col = Collector("toy", None, n_envs=7)
    col.params = _toy_params()
    # vs 2x random: exactly one learner seat per game, 5 decisions each
    batch, st = col.collect(range(50), [0], Mix(0, 0, 1, ("random",), 2, 2), 1.0, 1.0)
    assert st["games"] == 50 and st["lseat/scripted"] == 50
    assert len(batch["act"]) == st["decisions"] == 250
    assert batch["obs"].shape == (250, 34) and batch["mask"].shape == (250, 5)
    assert batch["mask"][np.arange(250), batch["act"]].all()
    # lambda = 1, gamma = 1: every step's return is the seat's terminal reward
    ret = batch["ret"].reshape(50, 5)
    assert np.allclose(ret, ret[:, :1], atol=1e-6)      # float32: advantage + value rounds
    assert abs(ret[:, 0].sum() - st["lrew/scripted"]) < 1e-4
    # a learner seat's 5 decisions spend each bid card exactly once
    acts = batch["act"].reshape(50, 5)
    assert (np.sort(acts, axis=1) == np.arange(5)).all()
    hands = batch["obs"][:, slice(*_part("hand"))].reshape(50, 5, 5).sum(axis=2)
    assert (hands == [5, 4, 3, 2, 1]).all()
    # all self-play: three learner seats per game
    batch2, st2 = col.collect(range(20), [1], Mix(1, 0, 0), 1.0, 0.95)
    assert st2["games/self"] == 20 and len(batch2["act"]) == 20 * 3 * 5
    assert abs(st2["lrew/self"]) < 20 * 3 * 0.25        # placings sum to 0 (+ small margins)
    # deterministic given seeds
    again, _ = col.collect(range(20), [1], Mix(1, 0, 0), 1.0, 0.95)
    for k in batch2:
        np.testing.assert_array_equal(batch2[k], again[k])


def _part(name):
    sl = make_env("toy").obs_layout[name]
    return sl.start, sl.stop


def test_rollout_module_does_not_import_torch():
    code = ("import sys, tabletop_rl.rl.rollout, tabletop_rl.rl.npolicy, tabletop_rl.rl.opponents; "
            "assert 'torch' not in sys.modules, 'torch imported'")
    subprocess.run([sys.executable, "-c", code], check=True, cwd=ROOT)


def _gone(pids, timeout=10.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        alive = []
        for p in pids:
            try:
                if psutil.Process(p).status() != psutil.STATUS_ZOMBIE:
                    alive.append(p)
            except psutil.NoSuchProcess:
                pass
        if not alive:
            return True
        time.sleep(0.2)
    return False


def test_workers_are_torch_free_and_shut_down_cleanly():
    pool = RolloutPool("toy", None, workers=2, envs_per_worker=4)
    try:
        pids = pool.pids()
        assert len(pids) == 2 and all(psutil.pid_exists(p) for p in pids)
        assert not any(i["torch_loaded"] for i in pool.info())
        pool.set_params(_toy_params())
        batch, st = pool.collect(range(9), [0], Mix(1, 0, 0))
        assert st["games"] == 9 and len(batch["act"]) == 9 * 15 and st["torch_loaded"] == 0
    finally:
        pool.close()
    assert _gone(pids)


def test_workers_exit_when_parent_is_killed():
    code = ("import os, time\n"
            "from tabletop_rl.rl.rollout import RolloutPool\n"
            "if __name__ == '__main__':\n"
            "    p = RolloutPool('toy', None, workers=2, envs_per_worker=2)\n"
            "    p.info()\n"                       # workers are up and in their command loop
            "    print(os.getpid(), *p.pids(), flush=True)\n"
            "    time.sleep(120)\n")
    proc = subprocess.Popen([sys.executable, "-c", code], cwd=ROOT, stdout=subprocess.PIPE,
                            text=True)
    try:
        # (sys.executable may be a venv launcher: the real interpreter is its child)
        parent, *pids = [int(x) for x in proc.stdout.readline().split()]
        assert len(pids) == 2 and all(psutil.pid_exists(p) for p in pids)
        psutil.Process(parent).kill()     # hard kill: no cleanup handlers run in the parent
    finally:
        proc.kill()
        proc.wait()
    assert _gone(pids), "rollout workers outlived their parent"


# --------------------------------------------------------------------------- #
# PPO learns the toy game
# --------------------------------------------------------------------------- #
def _eval_vs_random(params, n=900, greedy=True):
    env = make_env("toy")
    rnd = env.scripted("random")
    rng = np.random.default_rng(123)
    total = 0.0
    for g in range(n):
        seat = g % 3
        prng = random.Random(g)
        env.reset(10_000 + g)
        while not env.done:
            acts = {}
            for p in env.to_act():
                if p == seat:
                    logits, _ = npolicy.forward(params, env.observe(p)[None], env.legal_mask(p)[None])
                    acts[p] = int(npolicy.greedy(logits)[0] if greedy else npolicy.sample(logits, rng)[0][0])
                else:
                    acts[p] = rnd(env, p, prng)
            env.step(acts)
        total += env.rewards()[seat]
    return total / n


def test_ppo_learns_toy_game_vs_random(tmp_path):
    torch.manual_seed(0)
    before = _eval_vs_random(_toy_params(seed=5, hidden=(64, 64)))
    tr = Trainer(_toy_cfg(games_per_iter=512, **VS_RANDOM), tmp_path / "run")
    t = time.monotonic()
    ms = tr.run(iters=25, log=None)
    assert time.monotonic() - t < 60
    after = _eval_vs_random(tr.model.numpy_params())
    assert abs(before) < 0.12          # an untrained net plays like random (baseline ~0)
    assert after > 0.2, (before, after, [m["reward_scripted"] for m in ms])
    assert ms[-1]["reward_scripted"] > ms[0]["reward_scripted"] + 0.15


# --------------------------------------------------------------------------- #
# Checkpoints / resume
# --------------------------------------------------------------------------- #
MIXED = dict(p_self=0.4, p_frozen=0.3, p_scripted=0.3, pool_every=1, pool_size=2)
VOLATILE = {"time", "t_sim", "t_learn", "games_per_s", "decisions_per_s", "worker_t_env",
            "worker_t_infer", "worker_t_bot", "worker_t_collect", "elapsed", "rss_learner_mb",
            "rss_workers_mb"}


def _stable(m):
    return {k: v for k, v in m.items() if k not in VOLATILE}


def test_resume_continues_exactly(tmp_path):
    a = Trainer(_toy_cfg(**MIXED), tmp_path / "a")
    ma = a.run(iters=3, log=None)

    b = Trainer(_toy_cfg(**MIXED), tmp_path / "b")
    mb = b.run(iters=1, log=None)
    with pytest.raises(FileExistsError):
        Trainer(_toy_cfg(**MIXED), tmp_path / "b")
    b2 = Trainer(None, tmp_path / "b", resume=True)
    assert b2.iteration == 1 and b2.pool.ids() == [1]
    assert b2.opt.state_dict()["state"], "optimiser state restored"
    mb += b2.run(iters=2, log=None)

    assert [_stable(m) for m in ma] == [_stable(m) for m in mb]
    sa, sb = a.model.state_dict(), b2.model.state_dict()
    for k in sa:
        assert torch.equal(sa[k], sb[k]), k
    oa, ob = a.opt.state_dict()["state"], b2.opt.state_dict()["state"]
    for k in oa:
        for kk in ("exp_avg", "exp_avg_sq"):
            assert torch.equal(oa[k][kk], ob[k][kk])
    assert torch.equal(a.gen.get_state(), b2.gen.get_state())
    lines = (tmp_path / "b" / "metrics.jsonl").read_text().splitlines()
    assert [json.loads(x)["iteration"] for x in lines] == [1, 2, 3]
    ck = torch.load(tmp_path / "b" / "latest.pt", weights_only=False)
    assert ck["iteration"] == 3 and ck["config"]["game"] == "toy"


def test_cli_runs_in_chunks_with_workers(tmp_path):
    run = tmp_path / "cli"
    base = [sys.executable, "-m", "tabletop_rl.rl.train", "--run-dir", str(run), "--device", "cpu"]
    r = subprocess.run(base + ["--game", "toy", "--workers", "2", "--envs-per-worker", "4",
                               "--games-per-iter", "40", "--iters", "2",
                               "--set", "hidden=[16]", "--set", "ckpt_every=2",
                               "--set", "pool_every=1"],
                       cwd=ROOT, capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr
    assert "it    2" in r.stdout
    r = subprocess.run(base + ["--resume", "--minutes", "0.0001"],
                       cwd=ROOT, capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr
    lines = [json.loads(x) for x in (run / "metrics.jsonl").read_text().splitlines()]
    assert [m["iteration"] for m in lines] == [1, 2, 3]
    assert all("warning" not in m for m in lines)       # no torch in the workers
    assert len(lines[-1]["rss_workers_mb"]) == 2
    assert (run / "ckpt_0002.pt").exists() and (run / "config.json").exists()


def test_resume_can_change_the_learning_rate(tmp_path):
    a = Trainer(_toy_cfg(), tmp_path / "a")
    a.run(iters=1, log=None)
    b = Trainer(None, tmp_path / "a", resume=True, overrides={"lr": 1e-5})
    assert [g["lr"] for g in b.opt.param_groups] == [1e-5]


def test_extras_hold_the_hidden_hands_and_outcome():
    pytest.importorskip("wonders_core")
    from tabletop_rl.games.seven_wonders.env import N_NAMES, OBS_LAYOUT
    from tabletop_rl.rl.vecenv import make_vec_env
    v = make_vec_env("seven_wonders", 3, seed=5)
    ids, seats = v.to_act()
    priv = v.privileged(ids, seats)
    buf = np.empty((len(ids), 1227), np.float32)
    v.observe_into(buf, ids, seats)
    hand = {(int(e), int(s)): buf[i, OBS_LAYOUT["hand"]] for i, (e, s) in enumerate(zip(ids, seats))}
    for i, (e, s) in enumerate(zip(ids.tolist(), seats.tolist())):
        np.testing.assert_array_equal(priv[i, :N_NAMES], hand[e, (s + 1) % 3])
        np.testing.assert_array_equal(priv[i, N_NAMES:], hand[e, (s + 2) % 3])


def test_training_with_the_critic_and_resuming(tmp_path):
    pytest.importorskip("wonders_core")
    cfg = TrainConfig(game="seven_wonders", hidden=(32,), games_per_iter=12, minibatch=128, epochs=1,
                      eval_every=0, device="cpu", critic=True, critic_width=32, critic_blocks=1,
                      critic_warmup=1)
    a = Trainer(cfg, tmp_path / "a")
    before = {k: t.clone() for k, t in a.model.state_dict().items()}
    a.run(iters=1, log=str)                       # the value network alone
    assert all(torch.equal(before[k], t) for k, t in a.model.state_dict().items())
    m = a.run(iters=1, log=str)[-1]
    assert not all(torch.equal(before[k], t) for k, t in a.model.state_dict().items())
    assert m["mse_critic"] > 0 and m["outcome_loss"] > 0
    b = Trainer(None, tmp_path / "a", resume=True)
    assert b.critic_iters == 2
    for k, t in a.critic.state_dict().items():
        assert torch.equal(t, b.critic.state_dict()[k])
    c = Trainer(TrainConfig(game="seven_wonders", hidden=(32,), device="cpu",
                            init_from=str(tmp_path / "a" / "latest.pt")), tmp_path / "c")
    for k, t in a.model.state_dict().items():
        assert torch.equal(t, c.model.state_dict()[k])


def test_extras_rows_line_up_with_outcomes():
    pytest.importorskip("wonders_core")
    from tabletop_rl.rl.rollout import gae_segments
    net = PolicyNet(1227, 533, (16,)).numpy_params()
    batches = []
    for extras in (False, True):
        pool = RolloutPool("seven_wonders", {}, 0, 8)
        try:
            pool.set_params(net, [])
            batches.append(pool.collect(range(20), [3, 1], Mix(1.0, 0.0, 0.0), extras=extras)[0])
        finally:
            pool.close()
    plain, b = batches
    for k in ("act", "adv", "ret", "mask"):       # the games themselves don't change
        np.testing.assert_array_equal(plain[k], b[k])
    adv, _ = gae_segments(b["val"], b["tid"], b["final"], 1.0, 0.95)
    np.testing.assert_allclose(adv, b["adv"], atol=1e-6)
    pts = b["outcome"].reshape(len(b["final"]), 3, 8)
    np.testing.assert_allclose(pts[:, :, :7].sum(2) * 20, pts[:, :, 7] * 80, atol=1e-3)
    lead = pts[:, 0, 7] - pts[:, 1:, 7].max(1)
    assert np.corrcoef(lead, b["final"])[0, 1] > 0.5


def test_update_is_the_same_with_the_batch_already_on_the_device():
    from tabletop_rl.rl.ppo import PPOConfig, ppo_update
    rng = np.random.default_rng(0)
    n = 64
    batch = {"obs": rng.integers(0, 3, (n, 10)).astype(np.float16), "mask": np.ones((n, 5), bool),
             "act": rng.integers(0, 5, n), "logp": np.full(n, -np.log(5), np.float32),
             "val": np.zeros(n, np.float32), "adv": rng.normal(size=n).astype(np.float32),
             "ret": rng.normal(size=n).astype(np.float32)}
    out = []
    for on_device in (False, True):
        torch.manual_seed(1)
        net = PolicyNet(10, 5, (16,))
        opt = torch.optim.Adam(net.parameters(), 1e-3)
        b = {**batch, **({k: torch.from_numpy(batch[k]) for k in ("obs", "mask")} if on_device else {})}
        ppo_update(net, opt, b, PPOConfig(epochs=2, minibatch=16), 0.01,
                   torch.Generator().manual_seed(2), torch.device("cpu"))
        out.append(torch.cat([p.flatten() for p in net.parameters()]))
    assert torch.equal(*out)


def test_collecting_in_parts_plays_the_same_number_of_games(tmp_path):
    tr = Trainer(_toy_cfg(collect_parts=3), tmp_path / "a")
    m = tr.step()
    tr.close()
    assert m["games"] == tr.cfg.games_per_iter and m["decisions"] > 0 and m["games_per_s"] > 0


def test_extras_with_fewer_games_than_workers():
    pytest.importorskip("wonders_core")
    pool = RolloutPool("seven_wonders", workers=3, envs_per_worker=2, vec_env="on")
    try:
        pool.set_params(PolicyNet(1227, 533, (8,)).numpy_params(), {})
        batch, st = pool.collect([1, 2], [0], Mix(p_self=1.0, p_frozen=0.0, p_scripted=0.0), extras=True)
    finally:
        pool.close()
    assert st["games"] == 2 and len(batch["final"]) == 6 and batch["tid"].max() == 5
    assert len(batch["priv"]) == len(batch["obs"]) == len(batch["act"])


def test_exported_weights_do_not_follow_the_live_network():
    net = PolicyNet(10, 5, (16,), 2)
    old = net.numpy_params()
    with torch.no_grad():
        for p in net.parameters():
            p.add_(1)
    new = net.numpy_params()
    flat = lambda t: [t] if isinstance(t, np.ndarray) else [a for x in t for a in flat(x)]   # noqa: E731
    for k in old:
        for a, b in zip(flat(old[k]), flat(new[k])):
            np.testing.assert_allclose(a + 1, b, atol=1e-6)
