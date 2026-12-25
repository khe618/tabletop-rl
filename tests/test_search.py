"""Thinking ahead and learning from it (``rl/search.py``, ``rl/expert.py``) in every game that can."""

import json

import numpy as np
import pytest

from tabletop_rl.rl.npolicy import forward, log_softmax
from tabletop_rl.rl.search import Searcher, match, thinks_about, win_share
from tabletop_rl.rl.vecenv import make_vec_env

CORE = {"wingspan": "wingspan_core", "seven_wonders": "wonders_core"}


@pytest.fixture(params=sorted(CORE))
def game(request):
    pytest.importorskip(CORE[request.param])
    return request.param


def net(game, seed=0):
    spec, rng = make_vec_env(game, 1).spec, np.random.default_rng(seed)

    def lin(a, b, scale):
        return rng.normal(0, scale / a ** 0.5, (a, b)).astype(np.float32), np.zeros(b, np.float32)
    return {"trunk": [lin(spec.obs_dim, 16, 1)], "pi": lin(16, spec.action_dim, 0.1), "v": lin(16, 1, 0.1)}


def rows(env):
    e, s = env.to_act()
    o, m = np.empty((len(e), env.spec.obs_dim), np.float32), np.empty((len(e), env.spec.action_dim), bool)
    env.observe_into(o, e, s)
    env.masks_into(m, e, s)
    return e, s, o, m


def test_search_all_game_long(game):
    env, params, rng = make_vec_env(game, 4, seed=5), net(game), np.random.default_rng(1)
    looks = [Searcher(game, params, sims=3, top=3, min_prob=0, horizon=h) for h in (0, 2, None)]
    t = searched = 0
    while True:
        e, s, o, m = rows(env)
        if not len(e):
            break
        lg = forward(params, o, m)[0]
        if t < 6 or t % 16 == 0:
            before = [str(env.score_breakdown(i)) for i in range(4)]
            for look in looks:
                new, info = look.improve(env._v, e, s, o, lg)
                np.testing.assert_allclose(np.exp(new).sum(1), 1, atol=1e-4)
                assert (np.exp(new)[~m] < 1e-6).all()
                old = log_softmax(lg)
                for i, q in enumerate(info):
                    assert (q is not None) == thinks_about(env, o)[i]
                    if q:
                        searched += 1
                        assert m[i, list(q)].all() and max(map(abs, q.values())) <= 1.3
                        best, worst = max(q, key=q.get), min(q, key=q.get)
                        assert new[i, best] - old[i, best] >= new[i, worst] - old[i, worst]
            e2, s2, o2, m2 = rows(env)          # the real games are untouched
            for a, b in ((e, e2), (s, s2), (o, o2), (m, m2)):
                np.testing.assert_array_equal(a, b)
            assert before == [str(env.score_breakdown(i)) for i in range(4)]
        env.step(e, s, np.where(m, rng.random(m.shape), -1).argmax(1))
        t += 1
    assert searched > 50


def test_match_shares(game):
    params = net(game)
    n = make_vec_env(game, 1).spec.n_players
    x, searched = match(game, params, params, 4 * n, 3, None)
    assert x.shape == (4, n) and searched == 0
    np.testing.assert_allclose(x.sum(1), 1)       # the same bot in every seat: each deal is won once
    x, searched = match(game, params, params, n, 3, dict(sims=1, top=2, min_prob=0, horizon=1))
    assert searched > 10 and ((0 <= x) & (x <= 1)).all()
    assert win_share([1, 1, 0], 0) == 0.5 and win_share([1, 0], 1) == 0 and win_share([1, 0], 0) == 1


def test_training_goes_on_where_it_stopped(game, tmp_path):
    torch = pytest.importorskip("torch")
    from tabletop_rl.rl import expert
    from tabletop_rl.rl.policy import PolicyNet
    spec = make_vec_env(game, 1).spec
    model = PolicyNet(spec.obs_dim, spec.action_dim, (16,), 1)
    torch.save({"model": model.state_dict(), "config": {"game": game, "env_kwargs": {}}, "iteration": 0,
                "net": {"obs_dim": spec.obs_dim, "action_dim": spec.action_dim, "hidden": [16], "blocks": 1}},
               tmp_path / "start.pt")
    args = ["--start", str(tmp_path / "start.pt"), "--run-dir", str(tmp_path / "run"), "--minutes", "0.0001", "--games", "4",
            "--threads", "2", "--sims", "1", "--top", "2", "--horizon", "0", "--frac", "0.3", "--minibatch", "64",
            "--buffer", "3", "--keep-buffer"]
    for _ in range(2):
        assert expert.main(args) == 0
    m = [json.loads(x) for x in (tmp_path / "run/metrics.jsonl").read_text().splitlines()]
    assert [x["round"] for x in m] == [1, 2] and all(0 < x["searched"] < x["rows"] for x in m)
    assert all(np.isfinite(list(x.values())).all() for x in m)
    buf = expert.load_buffer(tmp_path / "run/buffer.npy", "cpu")
    expert.save_buffer(buf, tmp_path / "again.npy", rows=7)
    for x, y in zip(buf, expert.load_buffer(tmp_path / "again.npy", "cpu"), strict=True):
        assert all(torch.equal(x[k], y[k]) for k in expert.FIELDS)
    assert len(buf) == 2 and buf[0]["obs"].shape[1] == spec.obs_dim
    assert not torch.equal(buf[0]["obs"][:5], buf[1]["obs"][:5])
    for b in buf:       # measured results only on searched rows, and only for legal moves
        assert (b["q"][~b["done"]] == 0).all() and (b["q"][~b["mask"]] == 0).all()
    ck = torch.load(tmp_path / "run/latest.pt", map_location="cpu", weights_only=False)
    assert any(not torch.equal(a, b) for a, b in zip(ck["model"].values(), model.state_dict().values()))
