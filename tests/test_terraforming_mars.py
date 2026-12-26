"""Terraforming Mars: the environment, what a seat may know, the network's view, thinking ahead, reviews
and what the site shows. The rules themselves are tested in Rust
(``rust/terraforming_mars_core/src/tests.rs``)."""

from __future__ import annotations

import json
import random

import numpy as np
import pytest

sc = pytest.importorskip("terraforming_mars_core", reason="terraforming_mars_core is not built (see rust/terraforming_mars_core/README.md)")
pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

from tabletop_rl.games.terraforming_mars import PLUGIN, analysis  # noqa: E402
from tabletop_rl.games.terraforming_mars.analysis import Analyst  # noqa: E402
from tabletop_rl.games.terraforming_mars.balance import play as balance_games  # noqa: E402
from tabletop_rl.games.terraforming_mars.env import (  # noqa: E402
    CARDS, AWARD, DONE, MILESTONE, ITEMS, K, KIND, LESS, N_ACTIONS, OBS_DIM, ORDER, PLACE, PLANT, SELL, TAKE, TARGET, USE, WARM, ALL, OPTION, TerraformingMarsEnv)
from tabletop_rl.games.terraforming_mars.lookahead import Lookahead  # noqa: E402
from tabletop_rl.games.terraforming_mars.plugin import event_texts  # noqa: E402
from tabletop_rl.games.terraforming_mars.search import match  # noqa: E402
from tabletop_rl.games.terraforming_mars.vec_env import TerraformingMarsVecEnv  # noqa: E402
from tabletop_rl.rl.agents import PolicyAgent, save_npz  # noqa: E402
from tabletop_rl.rl.npolicy import forward  # noqa: E402
from tabletop_rl.rl.env import GameEnv, make_env, margin_rewards, player_counts, random_rollout  # noqa: E402
from tabletop_rl.ui.app import create_app  # noqa: E402

GAME = "terraforming_mars"


def small_params(seed=0, width=16):
    rng = np.random.default_rng(seed)
    f = lambda i, o: (rng.normal(0, i ** -0.5, (i, o)).astype(np.float32), rng.normal(0, 0.1, o).astype(np.float32))  # noqa: E731
    return {"trunk": [f(OBS_DIM, width)], "pi": f(width, N_ACTIONS), "v": f(width, 1)}


def played(seed=1, steps=None, bot="planner", n=2):
    env = TerraformingMarsEnv(n_players=n)
    env.reset(seed)
    rng, act = random.Random(seed), env.scripted(bot)
    while not env.done and (steps is None or len(env.history) < steps):
        p, = env.to_act()
        env.step({p: act(env, p, rng)})
    return env


# ------------------------------------------------------------------ environment
@pytest.mark.parametrize("n", [2, 3, 4, 5])
def test_env(n):
    env = make_env(GAME, n_players=n)
    assert isinstance(env, GameEnv)
    assert max(s.stop for s in env.obs_layout.values()) == env.spec.obs_dim
    for seed in range(5):
        random_rollout(env, seed)
        x = env.score_breakdown()
        best = PLUGIN._placing(x, [])[0]
        want = np.array([1.0 if p == best else -1.0 / (n - 1) for p in range(n)])
        want += margin_rewards([q["total"] for q in x], env.margin_coef, env.margin_clip)
        assert np.allclose(env.rewards(), want)
    env.reset(3)
    with pytest.raises(ValueError):
        env.step({1: DONE})
    with pytest.raises(ValueError):
        env.step({0: DONE})     # a corporation to choose first
    assert not env.legal_mask(1).any() and env.legal_mask(0).sum() == 2


def test_alone():
    env = make_env(GAME, n_players=1)
    random_rollout(env, 0)
    assert (env.rewards()[0] >= 1 or -5.2 <= env.rewards()[0] <= -1) and env.spec.n_players == 1
    assert player_counts(env) == (2, 3, 4, 5)      # the site doesn't offer it
    with pytest.raises(ValueError):
        TerraformingMarsEnv(n_players=6)


def test_items_oxygen_the_observation_and_the_actions():
    (start, things, width, acts), (cells, n, w, place) = ITEMS
    assert start + things * width == cells and cells + n * w == OBS_DIM and things == K == len(CARDS)
    assert sorted(a + k for a in acts for k in range(things)) == list(range(PLACE)) and (*place, PLACE + n) == (PLACE, ORDER)


def test_things_with_numbers_of_their_own():
    torch = pytest.importorskip("torch")
    from tabletop_rl.rl.policy import PolicyNet
    net = PolicyNet(OBS_DIM, N_ACTIONS, (16,), items=ITEMS, item_width=8, item_ids=True)
    env = played(2, 60)
    o, m = env.observe(env.to_act()[0])[None], env.legal_mask(env.to_act()[0])[None]
    a, x = net(torch.from_numpy(o), torch.from_numpy(m))
    b, y = forward(net.numpy_params(), o, m)
    assert np.allclose(a.detach(), b, atol=1e-4) and np.allclose(x.detach(), y, atol=1e-4)


def test_a_game_can_be_played_again_from_its_log():
    a = played(6)
    b = TerraformingMarsEnv()
    b.reset(6)
    for p, x in json.loads(json.dumps(a.export_log()))["actions"]:
        b.step({p: x})
    assert b.export_log() == a.export_log() and np.array_equal(a.observe(1), b.observe(1))


@pytest.mark.parametrize("n", [1, 2, 5])
def test_batched_games_are_the_same_games(n):
    v, rng = TerraformingMarsVecEnv(4, seed=6, n_players=n), random.Random(6)
    a = played(6, n=n)
    for p, x in a.history:
        v.step([0], [p], [x])
    assert v.export_log(0) == a.export_log()
    assert v.scripted_act("random", *v.to_act(), seed=rng.getrandbits(60)).shape == (3,)


# ------------------------------------------------------------------ secrets
def test_a_seat_never_sees_what_it_may_not_know():
    rng, seen = random.Random(2), 0
    for seed, n in enumerate((2, 2, 4)):
        env = TerraformingMarsEnv(n_players=n)
        env.reset(seed)
        act = env.scripted("random")
        while not env.done:
            p, = env.to_act()
            for q in (*range(n), None):
                v = PLUGIN.play_view(env, q, None, 0)
                json.dumps(v)
                for o in range(n):
                    seat = v["seats"][o]
                    assert (seat["hand"] is not None) == (o == q)
                    if o != q:
                        assert not seat["look"] and not seat["costs"]
                assert ("legal" in v) == (q == p)
                # what another seat bought, sold or drew is told without names
                for what, who, card, _, _, secret in env.events[-1] if env.events else []:
                    if secret and who != q:
                        seen += 1
                        told = [x for x in v["events"] if x.startswith((f"P{who + 1} bought", f"P{who + 1} sold", f"P{who + 1} drew", f"P{who + 1} discarded"))]
                        assert told and not any(CARDS[card]["name"] in x for x in told)
            env.step({p: act(env, p, rng)})
    assert seen > 100


# ------------------------------------------------------------------ the network, thinking ahead, reviews
@pytest.mark.parametrize("n", [1, 2, 4])
def test_thinking_ahead_reads_the_live_game(n):
    look, env = Lookahead(small_params(), samples=2, seconds=30), played(3, 20, n=n)
    before = env.game.view(0)
    agent = PolicyAgent(look._search.params, think=look.think)
    p, = env.to_act()
    a, note = agent.act_annotated(env, p, random.Random(0))
    assert env.legal_mask(p)[a] and abs(sum(note["probs"].values()) - 1) < 1e-6
    assert look.moves == 1 and not look.failed
    assert env.game.view(0) == before


@pytest.mark.parametrize("n", [2, 5])
def test_match(n):
    r = match(small_params(), "planner", 20, workers=1, n_players=n)
    assert r["games"] == 240 and r["win"] < 30


def test_balance_counts():
    seen, won, kept, built, (n, first, generations, points) = balance_games((small_params(), 10, 5, 2))
    assert seen.sum() == 240 and won.sum() == 120 and (kept <= seen).all() and kept[sc.PROJECTS:].sum() == 20    # 12 cards each, one corporation kept
    assert n == 10 and 0 <= first <= 10 and generations <= 400 and built.max() <= 10


def env_phase(env, i):
    """What was to be done at step ``i``."""
    v = TerraformingMarsVecEnv(1, seed=env.seed, n_players=env.spec.n_players)
    for p, a in env.history[:i]:
        v.step([0], [p], [a])
    return v._v.view(0)["phase"]


@pytest.mark.parametrize("n", [1, 2, 3])
def test_review(n, monkeypatch):
    for name, few in {"CHANCES": 4, "BLOCK": 8, "FEW": 8, "MANY": 16}.items():
        monkeypatch.setattr(analysis, name, few)
    env = played(4, n=n)
    log = env.export_log({i: {p: {"probs": {a: 0.6, **{DONE: 0.1}}}} for i, (p, a) in enumerate(env.history)
                          if i < 40 and env_phase(env, i) == "work"})
    log["review"] = {"steps": {"0": list(range(40))}}
    assert log["annotations"]
    *_, (done, block) = Analyst(small_params()).run(log)
    assert done == 1.0 and len(block["wins"]) == len(env.history) + 1
    assert all(len(x) == n and (n == 1 or abs(sum(x) - 1) < 1e-3) for x in block["wins"].values())
    assert n == 1 or block["wins"][str(len(env.history))][PLUGIN._placing(env.score_breakdown(), [])[0]] == 1.0
    assert block["moves"]
    for per in block["moves"].values():
        for win, loss, se in per["0"].values():
            assert 0 <= win <= 1 and loss >= 0 and se >= 0


# ------------------------------------------------------------------ the site
@pytest.mark.parametrize("n", [1, 2, 5])
def test_replay(tmp_path, n):
    env = played(5, n=n)
    a = env.history[0][1]
    notes = {0: {0: {"probs": {a: 0.75, DONE: 0.25}, "value": 0.1}}}
    path = tmp_path / "g.json"
    path.write_text(json.dumps(env.export_log(notes, players=["Ann", "Bot", "Cy", "Di", "Ed"][:n])))
    log = PLUGIN.load_log(path)
    views = PLUGIN.views(log)
    assert len(views) == len(env.history) + 1 and views[0]["marker"] == "Start" and views[-1]["over"]
    assert all(v["seats"][p]["hand"] is not None for v in views for p in range(n))
    final = PLUGIN.final(log)
    total = next(r for r in final["rows"] if r.get("total"))
    parts = final["rows"][:final["rows"].index(total)]
    assert [sum(r["values"][p] for r in parts) for p in range(n)] == total["values"]
    if n == 1:
        assert final["placing"] == [] and PLUGIN.meta(log)["winner"] is None      # the planner can't do it in time
    else:
        assert PLUGIN.meta(log)["winner"].startswith(PLUGIN._names(log)[final["placing"][0]])
    rows = PLUGIN.annotations(log)[0]
    assert {m["label"] for m in rows[0]["moves"]} == {f"Choose {CARDS[a - TAKE]['name']}", "Done, or pass"}


def test_beginner_corporations(tmp_path):
    env = make_env(GAME, n_players=3, beginners=True)
    random_rollout(env, 4)
    path = tmp_path / "g.json"
    path.write_text(json.dumps(env.export_log()))
    views = PLUGIN.views(PLUGIN.load_log(path))
    assert views[0]["phase"] == "work" and [(q["goods"][0], len(q["hand"])) for q in views[0]["seats"]] == [(42, 10)] * 3
    assert views[-1]["over"] and [q["points"] for q in views[-1]["seats"]] == [x["total"] for x in env.score_breakdown()]


def test_labels():
    label = PLUGIN.action_label
    k = KIND["Birds"]
    acts = (k, USE + k, TAKE + k, SELL + k, TAKE + K - 1, PLACE + 5, ORDER + 1, PLANT, WARM, MILESTONE, AWARD + 4, DONE, LESS, ALL, OPTION + 1, TARGET, TARGET + 2)
    assert [label(a) for a in acts] == [
        "Play Birds", "Use Birds", "Take Birds", "Sell Birds", "Choose Saturn Systems", "Place it at B1", "Standard project: Asteroid",
        "Turn plants into a greenery", "Turn heat into temperature", "Claim the milestone Terraformer", "Fund the award Miner", "Done, or pass",
        "One less", "As much as possible", "The second choice", "Choose yourself", "Choose the second player on"]
    assert len({label(a) for a in range(N_ACTIONS)}) == N_ACTIONS


def test_the_story_of_a_game():
    env, told = played(9, bot="random"), []
    for e in env.events:
        told += event_texts(e, None, everything=True)
    for part in ("P1 raised the temperature to", "P2 bought", " for 14 M€", " production", "placed an ocean at ", "P1 passed for this generation", "a terraform rating of"):
        assert any(part in x for x in told), part


@pytest.mark.parametrize("n", [2, 4])
def test_a_game_on_the_site(tmp_path, n):
    save_npz(tmp_path / "runs/tiny/latest.npz", small_params(), {"game": GAME, "net": {}, "total_games": 1, "players": [2, 4]})
    client = TestClient(create_app(tmp_path / "logs", runs_dir=tmp_path / "runs"))
    bots = [b["id"] for b in client.get("/api/play/bots", params={"game": GAME, "players": n}).json()]
    assert bots == ["agent:tiny/latest.npz", *sc.BOT_NAMES]
    r = client.post("/api/play/new", json={"game": GAME, "seats": [
        {"kind": "human", "name": "Ann"}, *[{"kind": "bot", "bot": "digger"}] * (n - 1)]}).json()
    sid, auth = r["id"], {"X-Play-Token": r["token"]}
    while True:
        d = client.get(f"/api/play/{sid}/view", params={"seat": 0}, headers=auth).json()
        if d["status"]["done"]:
            break
        r = client.post(f"/api/play/{sid}/act", json={"seat": 0, "action_index": d["view"]["legal"][-1]["index"]}, headers=auth)
        assert r.status_code == 200, r.text
    log = client.get(f"/api/logs/{d['status']['log_path']}").json()
    assert log["renderer"].endswith("terraforming_mars.js") and log["review"]["players"][0]["name"].endswith("Ann")
    assert client.get(f"/rules/{GAME}").status_code == 200
    assert len(client.get(f"/api/games/{GAME}/reference").json()["cards"]) == K
