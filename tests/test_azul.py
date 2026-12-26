"""Azul: the environment, the batched path, the search, reviews and what the site shows. The
rules themselves are tested in Rust (``rust/azul_core/src/tests.rs``)."""

from __future__ import annotations

import json
import random

import numpy as np
import pytest

ac = pytest.importorskip("azul_core", reason="azul_core is not built (see rust/azul_core/README.md)")

from tabletop_rl.games.azul import PLUGIN  # noqa: E402
from tabletop_rl.games.azul.analysis import Analyst  # noqa: E402
from tabletop_rl.games.azul.env import AzulEnv, action_parts  # noqa: E402
from tabletop_rl.games.azul.lookahead import Lookahead, rust_net  # noqa: E402
from tabletop_rl.rl.env import GameEnv, make_env, margin_rewards, placement_rewards, random_rollout  # noqa: E402
from tabletop_rl.rl.npolicy import forward  # noqa: E402
from tabletop_rl.rl.vecenv import VecGameEnv, make_vec_env  # noqa: E402


def small_params(seed=0, width=24, n=2):
    rng = np.random.default_rng(seed)
    dims = AzulEnv(n_players=n).spec
    f = lambda i, o: (rng.normal(0, i ** -0.5, (i, o)).astype(np.float32), rng.normal(0, 0.1, o).astype(np.float32))  # noqa: E731
    return {"trunk": [f(dims.obs_dim, width), f(width, width)], "pi": f(width, dims.action_dim), "v": f(width, 1 if n == 2 else n)}


def played(seed=1, n_players=2, steps=None, bot="random"):
    env = AzulEnv(n_players=n_players)
    env.reset(seed)
    rng, act = random.Random(seed), env.scripted(bot)
    while not env.done and (steps is None or len(env.history) < steps):
        p, = env.to_act()
        env.step({p: act(env, p, rng)})
    return env


# ------------------------------------------------------------------ environment
@pytest.mark.parametrize("n", [2, 3, 4])
def test_env(n):
    env = make_env("azul", n_players=n)
    assert isinstance(env, GameEnv)
    assert (env.spec.action_dim, env.spec.n_players) == ((2 * n + 2) * 30, n)
    assert max(s.stop for s in env.obs_layout.values()) == env.spec.obs_dim
    for seed in range(5):
        random_rollout(env, seed)
        x = env.score_breakdown()
        assert all(q["total"] == q["tiles"] + q["floor"] + q["rows"] + q["columns"] + q["colors"] for q in x)
        want = (placement_rewards([(q["total"], q["full_rows"]) for q in x])
                + margin_rewards([q["total"] for q in x], env.margin_coef, env.margin_clip))
        assert np.allclose(env.rewards(), want)
    env.reset(3)
    with pytest.raises(ValueError):
        env.step({1: 0})
    with pytest.raises(ValueError):
        env.step({0: int(np.flatnonzero(~env.legal_mask(0))[0])})


def test_observation_does_not_know_the_draw():
    env = played(4, steps=12)
    other = env.game.copy()
    other.reseed(99)
    for p in range(2):
        assert np.array_equal(env.observe(p), other.observe(p))
        assert env.observe(p).min() >= 0 and env.observe(p).max() <= 1.5


def test_vec_env_is_the_same_game():
    v = make_vec_env("azul", 6, seed=50)
    assert isinstance(v, VecGameEnv)
    envs = [AzulEnv() for _ in range(6)]
    for i, e in enumerate(envs):
        e.reset(50 + i)
    rng = np.random.default_rng(0)
    while not v.done().all():
        e, s = v.to_act()
        obs = np.empty((len(e), v.spec.obs_dim), np.float32)
        mask = np.empty((len(e), v.spec.action_dim), bool)
        v.observe_into(obs, e, s)
        v.masks_into(mask, e, s)
        acts = np.array([rng.choice(np.flatnonzero(m)) for m in mask])
        for i, (x, p, a) in enumerate(zip(e, s, acts)):
            assert np.array_equal(obs[i], envs[x].observe(p)) and np.array_equal(mask[i], envs[x].legal_mask(p))
            envs[x].step({int(p): int(a)})
        v.step(e, s, acts)
    for i, e in enumerate(envs):
        assert v.export_log(i) == e.export_log()
        assert np.array_equal(v.rewards(i), e.rewards())


def test_bots_are_ranked():
    def wins(a, b, games=120):
        won = 0.0
        for i in range(games):
            env = AzulEnv()
            env.reset(i // 2)
            rng = random.Random(i)
            bots = [env.scripted(a), env.scripted(b)]
            while not env.done:
                p, = env.to_act()
                env.step({p: bots[(p + i) % 2](env, p, rng)})
            won += (np.sign(env.rewards()[i % 2]) + 1) / 2
        return won / games
    assert wins("planner", "simple") > 0.6
    assert wins("simple", "random") > 0.95


# ------------------------------------------------------------------ network and search
def test_the_rust_network_is_the_numpy_one():
    params, rows = small_params(), []
    net = rust_net(params)
    env = played(2, steps=9)
    p, = env.to_act()
    logits, value = forward(params, env.observe(p)[None], env.legal_mask(p)[None])
    action, moves, v, sims = net.search(env.game, 1)
    # one position looked at: everything not tried keeps the network's order
    best = max(moves, key=lambda m: logits[0, m[0]])[0]
    assert action == best and sims == 1
    assert sorted(m[0] for m in moves) == np.flatnonzero(env.legal_mask(p)).tolist()


def test_search_is_repeatable_and_stops_in_time():
    net, env = rust_net(small_params()), played(7, steps=5)
    a = net.search(env.game, 300, seed=4)
    assert a == net.search(env.game, 300, seed=4) and a[3] == 300
    before = env.observe(0)
    assert net.search(env.game, 10 ** 8, seconds=0.05)[3] < 10 ** 8
    assert np.array_equal(before, env.observe(0))
    with pytest.raises(ValueError):
        net.search(played(1).game, 10)
    with pytest.raises(ValueError):
        net.search(played(1, 3, 2).game, 10)


@pytest.mark.parametrize("n", [2, 3, 4])
def test_search_beats_its_own_network(n):
    net = rust_net(small_params(1, n=n))
    x = net.matches(net, 30 * n, sims=200, other_sims=0, seed=5)
    assert net.n_players == n and x[:, 0].mean() > 1.3 / n         # one searching seat; even is 1/n
    with pytest.raises(ValueError):
        net.matches(rust_net(small_params(n=5 - n if n < 4 else 2)), 4)


@pytest.mark.parametrize("players", [2, 3, 4])
def test_selfplay_rows(players):
    spec = AzulEnv(n_players=players).spec
    d = rust_net(small_params(n=players)).selfplay(4, 24, 8, 0.5, 11, 2)
    n = len(d["value"])
    assert d["obs"].shape == (n, spec.obs_dim) and d["mask"].shape == d["policy"].shape == (n, spec.action_dim)
    assert d["value"].shape == d["result"].shape == (n, 1 if players == 2 else players)
    if players > 2:                     # places add up to nothing; the rest is the small part for points
        assert (np.abs(d["result"].sum(1)) < 0.2 * players + 1e-3).all() and (d["result"] <= 1.2 + 1e-6).all()
    on = d["searched"]
    assert 0 < on.sum() < n
    assert np.allclose(d["policy"][on].sum(1), 1, atol=1e-4) and not d["policy"][~on].any()
    assert not d["policy"][~d["mask"]].any()
    assert (~d["mask"].any(1)).sum() == d["rounds"] - 4          # one row between any two rounds


def test_lookahead_in_a_live_game():
    look = Lookahead(small_params(), samples=1, seconds=5)
    env = played(3, steps=4)
    p, = env.to_act()
    logits = forward(small_params(), env.observe(p)[None], env.legal_mask(p)[None])[0][0]
    better = look.think(env, p, logits, random.Random(1))
    assert env.legal_mask(p)[better.argmax()] and better.shape == logits.shape
    assert look.stats()["moves"] == 1 and not look.stats()["failed"]
    env = played(3, 3, 4)
    assert look.think(env, env.to_act()[0], logits, random.Random(1)) is None      # not its game
    three, p = small_params(n=3), env.to_act()[0]
    logits, value = forward(three, env.observe(p)[None], env.legal_mask(p)[None])
    better = Lookahead(three, samples=1, seconds=5).think(env, p, logits[0], random.Random(1))
    assert env.legal_mask(p)[better.argmax()] and value.shape == (1,)


@pytest.mark.parametrize("n", [2, 3])
def test_training_goes_on(tmp_path, n):
    pytest.importorskip("torch")
    from tabletop_rl.games.azul.train import main
    args = ["--run-dir", str(tmp_path), "--hidden", "16", "--games", "4", "--sims", "8", "--quick", "2",
            "--minibatch", "64", "--minutes", "0.0001", "--eval-every", "1", "--eval-games", "6", "--threads", "2", "--players", str(n)]
    assert main(args) == 0 and main(args) == 0
    rows = [json.loads(x) for x in (tmp_path / "metrics.jsonl").read_text().splitlines()]
    assert [r["round"] for r in rows] == [1, 2] and rows[1]["games"] == 8 and "win_vs_planner" in rows[1]
    assert main(["--match", str(tmp_path / "latest.npz"), "simple", "--games", "6", "--sims", "4"]) == 0
    from tabletop_rl.rl.agents import load_npz
    params, meta = load_npz(tmp_path / "latest.npz")
    assert meta["env_kwargs"] == {"n_players": n} and rust_net(params).n_players == n
    with pytest.raises(SystemExit):
        main([*args[:-1], "4"])


@pytest.mark.parametrize("n", [2, 4])
def test_analysis(n):
    env = played(5, n, bot="planner")
    log = env.export_log()
    steps = [i for i, (p, _) in enumerate(log["actions"]) if p == 0]
    log["review"] = {"by": "x", "steps": {"0": steps[-6:]}}
    legal = {}
    again = AzulEnv(n_players=n)
    again.reset(5)
    for i, (p, a) in enumerate(log["actions"]):
        legal[i] = np.flatnonzero(again.legal_mask(p)).tolist()
        again.step({p: a})
    log["annotations"] = {str(i): {"0": {"probs": {str(a): 1 / len(legal[i]) for a in legal[i]}}} for i in steps[-6:]}
    with pytest.raises(ValueError):
        next(Analyst(small_params(n=3)).run(log))
    for share, block in Analyst(small_params(n=n)).run(log):
        pass
    assert share == 1 and sorted(map(int, block["wins"])) == list(range(len(log["actions"]) + 1))
    assert all(abs(sum(w) - 1) < 1e-3 for w in block["wins"].values())
    for i, seats in block["moves"].items():
        assert str(log["actions"][int(i)][1]) in seats["0"] and min(x[1] for x in seats["0"].values()) == 0
    # going on from an earlier part changes nothing that is known
    part = {"wins": {"0": [0.25, 0.75]}, "moves": {}}
    for _, more in Analyst(small_params(n=n)).run(log, part):
        pass
    assert more["wins"]["0"] == [0.25, 0.75]


# ------------------------------------------------------------------ the site
@pytest.mark.parametrize("n", [2, 3, 4])
def test_views_follow_the_game(n):
    names = ["Ann", "Bob", "Cy", "Di"][:n]
    env = played(6, n, bot="planner")
    log = env.export_log(annotations={0: {0: {"probs": {env.history[0][1]: 1.0}, "value": 0.1}}}, players=names)
    assert PLUGIN.matches(log)
    views = PLUGIN.views(log)
    assert len(views) == len(log["actions"]) + 1
    assert [v["marker"] for v in views if "marker" in v] == [f"Round {i + 1}" for i in range(env.game.round)] + ["End"]
    assert all(len(v["players"]) == n and len(v["factories"]) == 2 * n + 1 for v in views)
    for v, (p, a) in zip(views, log["actions"]):
        m = v["next"][str(p)]
        k = ([v["center"]] + v["factories"])[m["source"]][m["color"]]
        assert k > 0 and m["line"] == action_parts(a)[2]
        # the tiles the text names are the ones on the table as shown
        text = views[v["step"] + 1]["events"][0]
        where = f"factory {m['source']}" if m["source"] else "the center"
        assert text.startswith(f"P{p + 1} took {k} ") and f"from {where} to" in text
    final = PLUGIN.final(log)
    total = next(r for r in final["rows"] if r.get("total"))["values"]
    above = final["rows"][:[r.get("total", False) for r in final["rows"]].index(True)]
    assert total == [sum(r["values"][p] for r in above) for p in range(n)]
    assert views[-1]["over"] and [q["score"] for q in views[-1]["players"]] == total
    assert PLUGIN.annotations(log)[0][0]["moves"][0]["chosen"]
    assert str(max(total)) in PLUGIN.meta(log)["winner"]
    json.dumps([views, final, PLUGIN.context(log), PLUGIN.reference()])


def test_play_view():
    env = played(8, steps=7)
    p, = env.to_act()
    mine, other, nobody = (PLUGIN.play_view(env, s, None, 7) for s in (p, 1 - p, None))
    assert sorted(m["index"] for m in mine["legal"]) == np.flatnonzero(env.legal_mask(p)).tolist()
    assert "legal" not in other and "legal" not in nobody
    assert all(([mine["center"]] + mine["factories"])[m["source"]][m["color"]] for m in mine["legal"])


def test_a_tally_after_each_round():
    env = played(9, bot="planner")
    views = PLUGIN.views(env.export_log())
    for a, b in zip(views, views[1:]):
        if b["round"] > a["round"]:
            for before, after in zip(a["players"], b["players"]):
                t = after["tally"]
                assert after["score"] - before["score"] == t["points"] - t["floor"]
                assert all(after["wall"][r][c] and not before["wall"][r][c] for r, c in t["placed"])


@pytest.mark.parametrize("n", [2, 3, 4])
def test_a_network_for_positions_between_rounds(tmp_path, n):
    pytest.importorskip("torch")
    from tabletop_rl.games.azul.between import main
    from tabletop_rl.rl.agents import load_agent, load_npz, save_npz
    from tabletop_rl.ui.browser import network
    old, new, data = tmp_path / "old.npz", tmp_path / "new.npz", [str(tmp_path / x) for x in ("a.npz", "b.npz")]
    save_npz(old, small_params(n=n), {"game": "azul", "env_kwargs": {"n_players": n}})
    common = ["--agent", str(old), "--minutes", "0.001", "--threads", "2"]
    assert main(["play", *common, "--games", "6", "--out", data[0]]) == 0
    assert main(["play", *common, "--games", "6", "--last", "--out", data[1]]) == 0
    with np.load(data[1]) as z:
        assert z["result"].shape == (len(z["obs"]), 1 if n == 2 else n) and np.allclose(z["obs"][:, 2], 0.4, atol=1e-3)
        assert not z["obs"][:, 1].any()                                        # nothing to take
    assert main(["fit", *common, "--data", *data, "--out", str(new)]) == 0
    a, b = load_npz(old), load_npz(new)
    assert a[1] == b[1] and np.array_equal(a[0]["pi"][0], b[0]["pi"][0]) and "extra" not in a[0]
    env = played(3, n, {2: 8, 3: 12, 4: 26}[n])                                # near the end of a round
    with_it, without = (rust_net(x[0]).search(env.game, 400, seed=1) for x in (b, a))
    assert with_it != without and with_it == rust_net(b[0]).search(env.game, 400, seed=1)
    page = load_agent(network(new)[0], "x")[0].params                   # as a player's browser gets it
    assert rust_net(page).search(env.game, 1, seed=1)[0] == rust_net(b[0]).search(env.game, 1, seed=1)[0]
    b[0]["extra"]["between.seat"] = b[0]["extra"]["between.seat"][1:]
    with pytest.raises(ValueError):
        rust_net(b[0])
