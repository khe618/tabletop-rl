"""Patchwork: the environment, the network and its trainer, reviews and what the site shows.
The rules themselves are tested in Rust (``rust/patchwork_core/src/tests.rs``)."""

from __future__ import annotations

import json
import random

import numpy as np
import pytest

lc = pytest.importorskip("patchwork_core", reason="patchwork_core is not built (see rust/patchwork_core/README.md)")
pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

from tabletop_rl.games.patchwork import PLUGIN  # noqa: E402
from tabletop_rl.games.patchwork.agent import SHOWN, Agent, rust_net  # noqa: E402
from tabletop_rl.games.patchwork.analysis import Analyst  # noqa: E402
from tabletop_rl.games.patchwork.env import FIRST_PLACE, LEATHER, PIECES, PLACES, PatchworkEnv  # noqa: E402
from tabletop_rl.rl.agents import save_npz  # noqa: E402
from tabletop_rl.rl.env import GameEnv, make_env, margin_rewards, random_rollout  # noqa: E402
from tabletop_rl.ui.app import create_app  # noqa: E402

GAME = "patchwork"


def small_params(seed=0, width=16):
    rng = np.random.default_rng(seed)
    f = lambda i, o: (rng.normal(0, i ** -0.5, (i, o)).astype(np.float32), rng.normal(0, 0.1, o).astype(np.float32))  # noqa: E731
    return {"trunk": [f(lc.OBS_DIM, width), f(width, width)], "pi": f(width, lc.HEAD_DIM), "v": f(width, 1)}


def played(seed=1, steps=None, bot="random"):
    env = PatchworkEnv()
    env.reset(seed)
    rng, act = random.Random(seed), env.scripted(bot)
    while not env.done and (steps is None or len(env.history) < steps):
        p, = env.to_act()
        env.step({p: act(env, p, rng)})
    return env


# ------------------------------------------------------------------ environment
def test_env():
    env = make_env(GAME)
    assert isinstance(env, GameEnv)
    assert env.spec.action_dim == FIRST_PLACE + max(map(len, PLACES))
    assert max(s.stop for s in env.obs_layout.values()) == env.spec.obs_dim
    for seed in range(5):
        random_rollout(env, seed)
        x = env.score_breakdown()
        assert all(q["total"] == q["buttons"] + q["square"] + q["open"] for q in x)
        best = max((0, 1), key=lambda p: (x[p]["total"], x[p]["first"]))
        want = np.array([1.0 if p == best else -1.0 for p in range(2)])
        want += margin_rewards([q["total"] for q in x], env.margin_coef, env.margin_clip)
        assert np.allclose(env.rewards(), want)
    env.reset(3)
    with pytest.raises(ValueError):
        env.step({1: 0})
    with pytest.raises(ValueError):
        env.step({0: FIRST_PLACE})
    assert not env.legal_mask(1).any()


def test_pieces_and_places():
    assert len(PIECES) == LEATHER + 1 == len(PLACES)
    for g, places in zip(PIECES, PLACES):
        assert g["size"] == sum(row.count("#") for row in g["shape"])
        assert len({tuple(x) for x in places}) == len(places)
        assert all(len(set(x)) == g["size"] and 0 <= min(x) and max(x) < 81 for x in places)


def test_a_game_can_be_played_again_from_its_log():
    a = played(6, bot="planner")
    b = PatchworkEnv()
    b.reset(6)
    for p, x in a.export_log()["actions"]:
        b.step({p: x})
    assert b.export_log() == a.export_log() and np.array_equal(a.observe(1), b.observe(1))


def test_bots_are_ranked():
    def wins(a, b, games=80):
        won = 0
        for i in range(games):
            env, rng = PatchworkEnv(), random.Random(i)
            env.reset(i // 2)
            bots = [env.scripted(a), env.scripted(b)]
            while not env.done:
                p, = env.to_act()
                env.step({p: bots[(p + i) % 2](env, p, rng)})
            won += env.rewards()[i % 2] > 0
        return won / games
    assert wins("planner", "simple") > 0.55
    assert wins("simple", "random") > 0.85


# ------------------------------------------------------------------ network, search, training
def test_the_network_plays_as_torch_trains_it():
    torch = pytest.importorskip("torch")
    from tabletop_rl.games.patchwork.train import make_net
    torch.manual_seed(0)
    net = make_net([16, 12])
    torch.nn.init.normal_(net.pi.weight)
    fast, memory = rust_net(net.params()), lc.Memory(1000)
    # positions drawn to learn from give the logits that the engine plays with, however turned
    fast.selfplay(memory, 2, 4, 4, 1.0, 5, 2)
    d = memory.draw(64, 1)
    head, _ = net(torch.from_numpy(d["obs"]))
    places = (torch.from_numpy(d["places"]) * head[:, FIRST_PLACE:][torch.from_numpy(d["of"])]).sum(1)
    assert len(places) > 0 and torch.isfinite(places).all()
    env = played(3, steps=7)
    kinds = set()
    while not env.done and len(kinds) < 2:
        p, = env.to_act()
        value, moves = fast.eval(env.game)
        with torch.no_grad():
            head, v = net(torch.from_numpy(env.observe(p))[None])
        assert float(v[0]) == pytest.approx(value, abs=1e-4)
        assert [m[0] for m in moves] == env.game.legal()
        view = env.game.view()
        if view["hand"] is None:
            assert [float(head[0, a]) for a, _ in moves] == pytest.approx([x for _, x in moves], abs=1e-4)
            kinds.add("choose")
        else:
            filled = set(view["players"][p]["filled"])
            a, x = moves[0]
            cells = PLACES[view["hand"]][a - FIRST_PLACE]
            near = {n for c in cells for n in (c - 9, c + 9, *([c - 1] if c % 9 else []), *([c + 1] if c % 9 < 8 else []))}
            near = {n for n in near if 0 <= n < 81} - filled - set(cells)
            # without the facts about the placement the rest is a plain sum
            only = small_params(1)
            only["pi"][0][:, FIRST_PLACE + 162:] = 0
            only["pi"][1][FIRST_PLACE + 162:] = 0
            from tabletop_rl.rl.npolicy import forward
            says = forward(only, env.observe(p)[None], np.ones((1, lc.HEAD_DIM), bool))[0][0][FIRST_PLACE:]
            x = rust_net(only).eval(env.game)[1][0][1]
            assert x == pytest.approx(sum(says[c] for c in cells) + sum(says[81 + c] for c in near), abs=1e-3)
            kinds.add("place")
        env.step({p: random.Random(1).choice(env.game.legal())})
    assert kinds == {"choose", "place"}


def test_search_is_repeatable_and_stops_in_time():
    net, env = rust_net(small_params()), played(7, steps=5)
    a = net.search(env.game, 200, seed=4)
    assert a == net.search(env.game, 200, seed=4) and a[3] == 200
    assert sorted(m[0] for m in a[1]) == env.game.legal()
    assert net.search(env.game, 10 ** 8, seconds=0.05)[3] < 10 ** 8
    with pytest.raises(ValueError):
        net.search(played(7).game, 10)
    with pytest.raises(ValueError):
        lc.Net(small_params()["trunk"], small_params()["v"], small_params()["v"])


def test_training_runs_and_goes_on(tmp_path):
    pytest.importorskip("torch")
    from tabletop_rl.games.patchwork.train import main
    args = ["--run-dir", str(tmp_path), "--hidden", "16", "12", "--games", "4", "--sims", "4", "--quick", "2", "--warm", "200",
            "--minibatch", "64", "--threads", "2", "--eval-every", "1", "--eval-games", "4", "--minutes", "0.01"]
    assert main(args) == main(args) == 0
    rows = [json.loads(x) for x in (tmp_path / "metrics.jsonl").read_text().splitlines()]
    assert rows[-1]["round"] > rows[0]["round"] and "win_vs_planner" in rows[-1]
    assert main(["--match", str(tmp_path / "latest.npz"), "random", "--games", "4", "--sims", "0"]) == 0


@pytest.mark.parametrize("samples", [0, 1])
def test_the_agent_chooses_legal_moves(samples):
    env, rng = make_env(GAME), random.Random(1)
    bot = Agent(small_params()).ahead(samples, 1.0)
    env.reset(8)
    for _ in range(14):
        p, = env.to_act()
        a, note = bot.act_annotated(env, p, rng)
        assert env.legal_mask(p)[a] and max(note["probs"], key=note["probs"].get) == a
        assert len(note["probs"]) <= SHOWN + 1 and sum(note["probs"].values()) <= 1 + 1e-6
        env.step({p: a})
    assert bot.stats()["moves"] == 14


def test_reviews():
    env = played(2, bot="planner")
    log = env.export_log()
    log["annotations"] = {"0": {"0": {"probs": {str(a): 0.3 for a in (0, 1)}}}}
    log["review"] = {"by": "x", "steps": {"0": [0]}}
    *_, (share, block) = Analyst(small_params()).run(json.loads(json.dumps(log)))
    assert share == 1.0 and len(block["wins"]) == len(log["actions"]) + 1
    assert all(sum(w) == pytest.approx(1) for w in block["wins"].values())
    worth = block["moves"]["0"]["0"]
    assert min(x[1] for x in worth.values()) == 0 and str(log["actions"][0][1]) in worth


# ------------------------------------------------------------------ the site
def test_replay_views_and_words():
    log = json.loads(json.dumps(played(4, bot="planner").export_log(players=["A", "B"])))
    views = PLUGIN.views(log)
    assert len(views) == len(log["actions"]) + 1
    assert [v["marker"] for v in views if v.get("marker")] == ["Start", "Space 13", "Space 26", "Space 40", "End"]
    assert all(v["title"] and v["events"] for v in views)
    for v in views:
        for q in v["players"]:
            cells = [c for _, cs in q["sewn"] for c in cs]
            assert len(set(cells)) == len(cells) == 81 - q["open"]
    final = PLUGIN.final(log)
    total = next(r for r in final["rows"] if r.get("total"))["values"]
    assert total == [s["total"] for s in log["final"]] == [q["score"] for q in views[-1]["players"]]


def test_every_choice_has_its_own_label():
    env, rng = make_env(GAME), random.Random(4)
    env.reset(1)
    while not env.done:
        legal, view = env.game.legal(), env.game.view()
        labels = [PLUGIN.action_label(view, a) for a in legal]
        assert len(set(labels)) == len(labels)
        env.step({env.to_act()[0]: rng.choice(legal)})


def test_a_game_on_the_site(tmp_path):
    run = tmp_path / "runs" / "t"
    run.mkdir(parents=True)
    save_npz(run / "latest.npz", small_params(), {"game": GAME, "net": {}, "total_games": 1})
    client = TestClient(create_app(tmp_path / "logs", runs_dir=tmp_path / "runs"))
    bots = [b["id"] for b in client.get("/api/play/bots", params={"game": GAME}).json()]
    assert bots == ["agent:t/latest.npz", *lc.BOT_NAMES]
    r = client.post("/api/play/new", json={"game": GAME, "seats": [
        {"kind": "human", "name": "Ann"}, {"kind": "bot", "bot": bots[0]}]}).json()
    sid, auth = r["id"], {"X-Play-Token": r["token"]}
    done = False
    while not done:
        d = client.get(f"/api/play/{sid}/view", params={"seat": 0}, headers=auth).json()
        done = d["status"]["done"]
        if not done:
            legal = d["view"]["legal"]
            assert legal and (d["view"]["hand"] is not None) == (legal[0]["kind"] == "place")
            r = client.post(f"/api/play/{sid}/act", json={"seat": 0, "action_index": legal[-1]["index"]}, headers=auth)
            assert r.status_code == 200, r.text
    log = client.get(f"/api/logs/{d['status']['log_path']}").json()
    assert log["renderer"].endswith("patchwork.js") and log["review"]["players"][0]["name"].endswith("Ann")
    rows = [r for rs in log["annotations"].values() for r in rs]
    # a move is always among those listed, even one the bot would hardly think of
    assert {r["seat"] for r in rows} == {0, 1} and all(sum(m["chosen"] for m in r["moves"]) == 1 for r in rows)
