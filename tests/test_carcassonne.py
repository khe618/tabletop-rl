"""Carcassonne: the environment, its bot and what the site shows. The rules themselves are
tested in Rust (``cargo test`` in ``rust/carcassonne_core``)."""

from __future__ import annotations

import json
import random
from pathlib import Path

import numpy as np
import pytest

tc = pytest.importorskip("carcassonne_core", reason="carcassonne_core is not built (see rust/carcassonne_core/README.md)")
pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

from tabletop_rl.games.carcassonne import PLUGIN, agent as ag, analysis  # noqa: E402
from tabletop_rl.games.carcassonne.env import KINDS, OBS_DIM, PLAYER_COUNTS, CarcassonneEnv  # noqa: E402
from tabletop_rl.rl.env import GameEnv, make_env, random_rollout  # noqa: E402
from tabletop_rl.ui.app import create_app  # noqa: E402

GAME = "carcassonne"
MODELS = Path(__file__).resolve().parents[1] / "models"
BOTS = {n: MODELS / f"carcassonne{'' if n == 3 else f'-{n}p'}-v1/latest.npz" for n in PLAYER_COUNTS}


def layers(seed: int = 0) -> list[tuple[np.ndarray, np.ndarray]]:
    """An untrained network."""
    rng, dims = np.random.default_rng(seed), [(tc.TOKEN_DIM, 8), (8, 8), (tc.PLACE_DIM, 6), (6, 6), (tc.GLOBAL_DIM + 14, 12), (12, 8), (8, 2)]
    return [(rng.normal(0, .3, d).astype(np.float32), np.zeros(d[1], np.float32)) for d in dims]


def played(seed: int = 3, bot: str = "planner", players: int = 3):
    env, rng = CarcassonneEnv(n_players=players), random.Random(seed)
    env.reset(seed)
    policy = env.scripted(bot)
    while not env.done:
        p, = env.to_act()
        env.step({p: policy(env, p, rng)})
    return env


# ------------------------------------------------------------------ game reviews
@pytest.mark.parametrize("n", PLAYER_COUNTS)
def test_futures_can_be_played_to_the_end(n):
    env, net = played(5, players=n), tc.Net(layers())
    actions = [a for _, a in env.history]
    env.reset(5)
    for a in actions[:-40]:
        env.step({env.to_act()[0]: a})
    first = env.game.legal()[:2]
    x = net.outlook(env.game, first, 72, 3, 1)
    assert x.shape == (2, 3, n, 3) and (x[..., 2] == -1).all() and np.allclose(x[..., 0].sum(-1), 1)
    assert (x == net.outlook(env.game, first, 72, 3, 1)).all()
    x = net.outlook(env.game, [-1], n, 3, 1)
    left = env.view()["left"]
    assert sorted(x[0, 0, :, 2]) == list(range(left - n, left))     # all have moved
    with pytest.raises(ValueError):
        net.outlook(env.game, [9999], 3, 1, 1)


@pytest.mark.parametrize("n", PLAYER_COUNTS)
def test_reviews(monkeypatch, n):
    monkeypatch.setattr(analysis, "CHANCES", 2)
    env = played(2, players=n)
    log = env.export_log()
    legal = {}
    env.reset(2)
    for i, (p, a) in enumerate(log["actions"]):
        legal[i] = [int(x) for x in env.game.legal()]
        env.step({p: a})
    steps = [i for i in legal if len(legal[i]) > 2 and log["actions"][i][0] == 0][-3:]
    log["annotations"] = {str(i): {"0": {"probs": {str(a): 0.3 for a in legal[i][:3]}}} for i in steps}
    log["review"] = {"by": "x", "steps": {"0": steps}}
    *_, (share, block) = analysis.Analyst(tc.Net(layers())).run(json.loads(json.dumps(log)))
    assert share == 1.0 and len(block["wins"]) == 72        # where each of 71 tiles is drawn, and the end
    assert all(sum(w) == pytest.approx(1, abs=1e-3) for w in block["wins"].values())
    score = [s["total"] for s in env.game.scores()]
    assert block["wins"][str(len(log["actions"]))][score.index(max(score))] > 0
    for i in steps:
        worth = block["moves"][str(i)]["0"]
        assert min(x[1] for x in worth.values()) == 0 and str(log["actions"][i][1]) in worth


@pytest.mark.parametrize("n", PLAYER_COUNTS)
def test_win_chances_match_how_games_end(n):
    """The site's networks, on games ``FIT`` wasn't made from."""
    rows = ag.load(BOTS[n]).trace(100, 77, n)
    p = 1 / (1 + np.exp(-analysis.features(*rows[:, :3].T.astype(float)) @ np.array(analysis.FIT[n])))
    for lo, hi in ((0, .15), (.15, .5), (.5, .85), (.85, 1)):
        m = (p >= lo) & (p < hi)
        assert abs(p[m].mean() - rows[m, 3].mean()) < 0.1


# ------------------------------------------------------------------ the environment
def test_random_games_through_the_protocol():
    env = make_env(GAME)
    assert isinstance(env, GameEnv)
    for seed in range(5):
        r = random_rollout(env, seed)
        assert env.done and env.to_act() == [] and not env.legal_mask(0).any()
        assert abs(r.rewards.sum()) < 0.6 and max(r.rewards) > 0
        scores = env.score_breakdown()
        assert all(sum(s[k] for k in tc.CATEGORIES) == s["total"] for s in scores)


@pytest.mark.parametrize("n", PLAYER_COUNTS)
def test_masks_and_observations(n):
    env, rng = CarcassonneEnv(n_players=n), random.Random(0)
    env.reset(11)
    phases = set()
    while not env.done:
        (p,), v = env.to_act(), env.view()
        phases.add(v["phase"])
        mask = env.legal_mask(p)
        assert not any(env.legal_mask(q).any() for q in range(n) if q != p)
        assert mask.sum() == (len(v["places"]) if v["phase"] == "lay" else 1 + len(v["parts"]))
        for q in range(n):
            o = env.observe(q)
            assert o.shape == (OBS_DIM,) and o.dtype == np.float32 and np.isfinite(o).all()
        with pytest.raises(ValueError):
            env.step({(p + 1) % n: 0})
        with pytest.raises(ValueError):
            env.step({p: tc.N_ACTIONS})
        env.step({p: int(rng.choice(np.flatnonzero(mask)))})
    assert phases == {"lay", "settle"}


def test_only_two_to_five_players():
    assert PLAYER_COUNTS == (2, 3, 4, 5)
    for n in (1, 6):
        with pytest.raises(ValueError):
            CarcassonneEnv(n_players=n)


def test_a_seed_and_the_actions_give_the_same_game():
    env = played()
    again = make_env(GAME)
    again.reset(env.seed)
    for p, a in env.history:
        again.step({p: a})
    assert again.view() == env.view() and (again.rewards() == env.rewards()).all()


def test_the_view_does_not_tell_the_draw_order():
    env = make_env(GAME)
    env.reset(5)
    v = env.view()
    assert v["left"] == 70 and sum(v["left_by_kind"]) == 70          # the first tile and the one drawn are out
    assert "bag" not in json.dumps(v)


# ------------------------------------------------------------------ the bot
@pytest.mark.parametrize("n", PLAYER_COUNTS)
def test_the_network_plays_as_torch_trains_it(n):
    torch = pytest.importorskip("torch")
    from tabletop_rl.games.carcassonne.train import Config, Games, Values, batch
    net = Values(Config(token=8, place=6, head=(12, 8)))
    torch.nn.init.normal_(net.head[2].weight)
    env, rng, player = CarcassonneEnv(n_players=n), random.Random(0), tc.Net(net.layers())
    env.reset(2)
    while not env.done:
        for p in range(n):
            g, t, h = env.game.features(p)
            row = Games((g[None], t, [len(t)], h, [len(h)], np.zeros((1, 2), np.float32)))
            row.rows[0].items, row.rows[1].items = t, h     # half precision is for training: compare in full
            inputs, _ = batch([row], [np.array([0])])
            assert net(*inputs)[0].tolist() == pytest.approx(player.value(env.game, p), abs=1e-4)
        env.step({env.to_act()[0]: rng.choice(env.game.legal())})


@pytest.mark.parametrize("ahead,players", [(0.0, 3), (0.2, 3), (0.0, 2), (0.2, 5)])
def test_training_runs_and_resumes(tmp_path, ahead, players):
    pytest.importorskip("torch")
    from tabletop_rl.games.carcassonne.train import Config, Run
    c = Config(players=players, token=8, place=6, head=(12, 8), start_games=4, games=2, batch=64, test_every=1000, threads=2, ahead=ahead, sims=2, top=3)
    run = Run(tmp_path, c, resume=False)
    assert run.round()["games"] == 4
    m = run.round()
    assert m["games"] == 6 and ("loss_compared" in m) == (ahead > 0)
    again = Run(tmp_path, c, resume=True)
    assert again.round()["round"] == 3
    r = ag.strength(ag.load(tmp_path / "latest.npz"), "random", 6, players=players)
    assert 0 <= r["first"] <= 100
    assert len((tmp_path / "metrics.jsonl").read_text().splitlines()) == 3


def test_training_goes_on_from_another_bot(tmp_path):
    pytest.importorskip("torch")
    from tabletop_rl.games.carcassonne.train import Config, Run
    ag.save(tmp_path / "bot.npz", layers(), 10)
    run = Run(tmp_path / "r", Config(players=4, token=8, place=6, head=(12, 8), games=2, batch=64, threads=2), False, tmp_path / "bot.npz")
    for (w, b), (v, c) in zip(run.net.layers(), layers()):
        assert (w == v).all() and (b == c).all()
    assert run.round()["games"] == 2                 # self-play at once, no planner games


@pytest.mark.parametrize("sims,n", [(0, 3), (2, 3), (2, 2), (2, 4), (2, 5)])
def test_the_agent_chooses_legal_moves(sims, n):
    env, rng = CarcassonneEnv(n_players=n), random.Random(1)
    bot = ag.Agent(tc.Net(layers()), sims=sims)
    env.reset(8)
    for _ in range(12):
        p, = env.to_act()
        a, note = bot.act_annotated(env, p, rng)
        assert env.legal_mask(p)[a] and set(note["probs"]) == set(np.flatnonzero(env.legal_mask(p)))
        assert sum(note["probs"].values()) == pytest.approx(1) and max(note["probs"], key=note["probs"].get) == a
        env.step({p: a})


def test_bots_on_the_site_think_ahead():
    env = make_env(GAME)
    env.reset(4)
    deep = ag.Agent(tc.Net(layers())).ahead(3, 1.0)
    a, _ = deep.act_annotated(env, env.to_act()[0], random.Random(0))
    assert env.legal_mask(env.to_act()[0])[a]
    assert deep.stats()["moves"] == 1 and deep.stats()["samples"] == 3


def test_wrong_weights_are_refused():
    with pytest.raises(ValueError):
        tc.Net(layers()[:4])


# ------------------------------------------------------------------ the site
@pytest.mark.parametrize("n", PLAYER_COUNTS)
def test_replay_views_and_words(n):
    log = played(players=n).export_log(players=list("ABCDE"[:n]))
    log = json.loads(json.dumps(log))
    views = PLUGIN.views(log)
    assert len(views) == len(log["actions"]) + 1
    assert [v["marker"] for v in views if v.get("marker")] == ["Start", "48 tiles left", "24 tiles left", "8 tiles left", "End"]
    final = PLUGIN.final(log)
    total = next(r for r in final["rows"] if r.get("total"))["values"]
    assert total == [s["total"] for s in log["final"]] == [p["score"] for p in views[-1]["players"]]
    assert [sum(r["values"][p] for r in final["rows"] if not r.get("total")) for p in range(n)] == total
    assert sorted(final["placing"]) == list(range(n)) and len(PLUGIN.context(log)["seats"]) == n
    assert total[final["placing"][0]] == max(total)
    assert "places" not in views[0] and all(v["title"] and v["events"] for v in views)


def test_every_choice_has_its_own_label():
    env, rng = make_env(GAME), random.Random(4)
    for seed in range(4):
        env.reset(seed)
        while not env.done:
            v, legal = env.view(), env.game.legal()
            labels = [PLUGIN.action_label(v, a) for a in legal]
            assert len(set(labels)) == len(labels), labels
            env.step({env.to_act()[0]: rng.choice(legal)})


@pytest.mark.parametrize("n", [2, 3, 5])
def test_a_game_on_the_site(tmp_path, n):
    run = tmp_path / "runs" / "t"
    run.mkdir(parents=True)
    ag.save(run / "latest.npz", layers(), 10, players=n)
    client = TestClient(create_app(tmp_path / "logs", runs_dir=tmp_path / "runs"))
    bots = [b["id"] for b in client.get("/api/play/bots", params={"game": GAME, "players": n}).json()]
    others = [b["id"] for b in client.get("/api/play/bots", params={"game": GAME, "players": 4}).json()]
    assert others == list(tc.BOT_NAMES)
    assert bots == ["agent:t/latest.npz", *tc.BOT_NAMES]
    r = client.post("/api/play/new", json={"game": GAME, "seats": [
        {"kind": "human", "name": "Ann"}, {"kind": "bot", "bot": bots[0]}, *[{"kind": "bot", "bot": "greedy"}] * (n - 2)]}).json()
    sid, auth = r["id"], {"X-Play-Token": r["token"]}
    done = False
    while not done:
        d = client.get(f"/api/play/{sid}/view", params={"seat": 0}, headers=auth).json()
        done = d["status"]["done"]
        if not done:
            assert d["view"]["legal"] and d["view"]["you"] == 0
            r = client.post(f"/api/play/{sid}/act", json={"seat": 0, "action_index": d["view"]["legal"][-1]["index"]}, headers=auth)
            assert r.status_code == 200, r.text
    log = client.get(f"/api/logs/{d['status']['log_path']}").json()
    assert log["renderer"].endswith("carcassonne.js") and log["review"]["players"][0]["name"].endswith("Ann")
    rows = [r for rs in log["annotations"].values() for r in rs]
    assert {r["seat"] for r in rows} == {0, 1}
    assert all(sum(m["chosen"] for m in r["moves"]) == 1 for r in rows)


def test_the_site_has_a_bot_for_every_count(tmp_path):
    client = TestClient(create_app(tmp_path / "logs", runs_dir=MODELS))
    for n in PLAYER_COUNTS:
        first = client.get("/api/play/bots", params={"game": GAME, "players": n}).json()[0]
        assert first["kind"] == "agent" and first["players"] == [n]
        bot, env = client.app.state.play.agents.agent(first["id"].removeprefix("agent:"))[0], CarcassonneEnv(n_players=n)
        env.reset(1)
        assert env.legal_mask(0)[bot.act(env, 0, random.Random(0))]


def test_kinds_cover_72_tiles():
    assert len(KINDS) == 24 and sum(k["count"] for k in KINDS) == 72
