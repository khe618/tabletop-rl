"""Looking ahead in Splendor: copies of a game must look the same to the player who
thinks and be freshly dealt otherwise, and the search and its trainer must run on them."""

from __future__ import annotations

import json

import numpy as np
import pytest

sc = pytest.importorskip("splendor_core", reason="splendor_core is not built (see rust/splendor_core/README.md)")

from tabletop_rl.games.splendor.env import LAYOUTS, OBS_DIM, OBS_LAYOUT  # noqa: E402
from tabletop_rl.games.splendor.search import Searcher  # noqa: E402
from tabletop_rl.games.splendor.vec_env import SplendorVecEnv  # noqa: E402
from tabletop_rl.rl import search  # noqa: E402
from tabletop_rl.rl.npolicy import forward, log_softmax  # noqa: E402

GAMES, COPIES = 24, 8


def look(v, e, s, n=3):
    o, m = np.empty((len(e), sc.obs_dim(n)), np.float32), np.empty((len(e), sc.N_ACTIONS), bool)
    v.observe_into(o, e, s)
    v.masks_into(m, e, s)
    return o, m


def positions(every: int = 4, n: int = 3):
    """Positions of random games: the games, and who is to act."""
    v, rng = SplendorVecEnv(GAMES, seed=5, n_players=n)._v, np.random.default_rng(0)
    for t in range(400):
        e, s = v.to_act()
        if not len(e):
            return
        o, m = look(v, e, s, n)
        if t % every == 0:
            yield v, e, s, o, m
        v.step(e, s, np.array([rng.choice(np.flatnonzero(x)) for x in m]))


@pytest.mark.parametrize("n", (2, 3, 4))
def test_copies_look_the_same_to_the_player_but_not_to_the_others(n):
    f, ids, rng = SplendorVecEnv(COPIES, n_players=n)._v, np.arange(COPIES), np.random.default_rng(1)
    hands = [LAYOUTS[n].at["hand"]]
    checked = redealt = 0
    for v, e, s, _, _ in positions(n=n):
        for i, p in zip(e.tolist(), s.tolist()):
            f.fork(v, i, p, ids, rng.integers(0, 2 ** 62, COPIES))
            for q in range(n):
                real, copy = look(v, [i], [q], n)[0], look(f, ids, np.full(COPIES, q), n)[0]
                if q != p:                    # another seat's hand may hold a card drawn blind
                    redealt += any((copy[:, h] != real[:, h]).any() for h in hands)
                    for h in hands:
                        copy[:, h] = real[:, h]
                assert (copy == real).all()
                checked += 1
    assert checked > 1000 and redealt > 100


def test_copies_are_dealt_the_unseen_cards_fairly():
    """The next level-1 card of a new game is any of the 36 left, equally often."""
    v, n = SplendorVecEnv(1, seed=3)._v, 7200
    f = SplendorVecEnv(n)._v
    f.fork(v, 0, 0, np.arange(n), np.arange(n) * 977)
    e, first = np.arange(n), next(a for a in range(sc.N_ACTIONS) if look(v, [0], [0])[1][0, a] and a >= 30)
    f.step(e, np.zeros(n, int), np.full(n, first))         # reserve a face-up card: the deck fills the gap
    board = look(f, e, np.zeros(n, int))[0][:, OBS_LAYOUT["board"]]
    counts = np.unique(board[:, :board.shape[1] // 12], axis=0, return_counts=True)[1]
    assert len(counts) == 36 and counts.min() > 130 and counts.max() < 275      # 200 each, sd 14


def small_net(n=3):
    pytest.importorskip("torch")
    from tabletop_rl.rl.policy import PolicyNet
    return PolicyNet(sc.obs_dim(n), sc.N_ACTIONS, (16,)).numpy_params()


def test_search_keeps_probabilities_and_the_real_game():
    net = small_net()
    v, e, s, o, m = next(positions())
    logits = forward(net, o, m)[0]
    old = log_softmax(logits)
    for horizon in (0, 1, None):
        new, info = Searcher(net, sims=6, top=4, min_prob=0.0, horizon=horizon).improve(v, e, s, o, logits)
        np.testing.assert_allclose(np.exp(new).sum(1), 1, atol=1e-4)
        assert (np.exp(new)[~m] < 1e-6).all()
        for i, q in enumerate(info):
            best, worst = max(q, key=q.get), min(q, key=q.get)
            assert len(q) == 4 and new[i, best] - old[i, best] >= new[i, worst] - old[i, worst]
    assert (look(v, e, s)[0] == o).all()


@pytest.mark.parametrize("n", (2, 3, 4))
def test_a_match_counts_each_first_place_once(n):
    share, searched, _ = search._match(("splendor", small_net(n), "random", 6, 1, dict(sims=2, horizon=0), None,
                                          {"n_players": n}))
    assert len(share) == 6 and ((share >= 0) & (share <= 1)).all() and searched > 0


def test_training_from_search_runs_and_goes_on(tmp_path):
    torch = pytest.importorskip("torch")
    from tabletop_rl.rl.policy import PolicyNet
    from tabletop_rl.rl.search_train import main
    net = {"obs_dim": OBS_DIM, "action_dim": sc.N_ACTIONS, "hidden": [16], "blocks": 0}
    model = PolicyNet(net["obs_dim"], net["action_dim"], net["hidden"])
    torch.save({"model": model.state_dict(), "net": net, "config": {"game": "splendor", "hidden": [16]}, "iteration": 0,
                "total_games": 0}, tmp_path / "start.pt")
    args = ["--game", "splendor", "--start", str(tmp_path / "start.pt"), "--run-dir", str(tmp_path / "run"),
            "--minutes", "0.001", "--games", "4", "--workers", "1", "--sims", "2", "--horizon", "0",
            "--minibatch", "64", "--eval-every", "2", "--eval-games", "30"]
    assert main(args) == 0 and main(args) == 0
    rows = [json.loads(x) for x in (tmp_path / "run" / "metrics.jsonl").read_text().splitlines()]
    assert [r["round"] for r in rows] == [1, 2] and rows[0]["searched"] > 0 and "first_vs_start" in rows[1]
    from tabletop_rl.rl.train import Trainer          # the ordinary trainer can take over
    trainer = Trainer(None, tmp_path / "run", resume=True)
    saved = torch.load(tmp_path / "run" / "latest.pt", weights_only=False)["model"]
    assert all(torch.equal(v, saved[k]) for k, v in trainer.model.state_dict().items())


@pytest.mark.parametrize("n", (2, 3, 4))
def test_a_live_game_is_copied_exactly_and_thought_about(n):
    import random

    from tabletop_rl.games.splendor.env import SplendorEnv
    from tabletop_rl.games.splendor.lookahead import Lookahead
    from tabletop_rl.rl.agents import PolicyAgent
    net = small_net(n)
    ahead = Lookahead(net, samples=2, seconds=60)
    ahead._search.min_prob = 0.0                  # an untrained network finds every move likely enough
    agent, env, rng = PolicyAgent(net, think=ahead.think), SplendorEnv(n_players=n), random.Random(2)
    for seed in (4, 2 ** 40 + 1):
        env.reset(seed)
        for _ in range(60):
            if env.done:
                break
            p = env.to_act()[0]
            v = ahead.mirror(env)
            o, m = look(v, np.zeros(n, int), np.arange(n), n)
            assert all((o[q] == env.observe(q)).all() for q in range(n)) and (m[p] == env.legal_mask(p)).all()
            env.step({p: agent.act(env, p, rng)})
    assert ahead.stats()["moves"] > 40 and ahead.stats()["failed"] == ahead.stats()["too_slow"] == 0



@pytest.mark.parametrize("n", (2, 3, 4))
def test_what_the_moves_of_a_game_were_worth(n):
    import random

    from tabletop_rl.games.splendor import engine as g
    from tabletop_rl.games.splendor.analysis import Analyst
    from tabletop_rl.games.splendor.env import SplendorEnv
    env, rng, notes, steps, pays = SplendorEnv(n_players=n), random.Random(n), {}, [], set()
    env.reset(n)
    while not env.done:
        i, (p,) = len(env.history), env.to_act()
        legal = np.flatnonzero(env.legal_mask(p)).tolist()
        if env.state.phase == g.PAY:
            pays.add(i)
        if p == 0:
            notes[i] = {0: {"probs": {a: 1 / len(legal) for a in legal}, "value": 0.0}}
            steps.append(i)
        env.step({p: rng.choice(legal)})
    log = json.loads(json.dumps(env.export_log(annotations=notes, players=list("abcd"[:n]))))
    log["review"] = {"by": "x", "steps": {"0": steps[-20:]}}
    few = dict(chances=n, few=2, many=2)
    *_, (share, block) = Analyst(small_net(n), **few).run(log)
    last = len(log["actions"])
    assert share == 1 and set(map(int, block["wins"])) == set(range(last + 1)) - pays
    assert all(len(w) == n and abs(sum(w) - 1) < 1e-3 for w in block["wins"].values())
    keys = env.state.rank_keys()
    assert [w > 0 for w in block["wins"][str(last)]] == [k == max(keys) for k in keys]
    assert len(block["moves"]) > 5
    for i, seats in block["moves"].items():
        assert str(log["actions"][int(i)][1]) in seats["0"] and min(x[1] for x in seats["0"].values()) == 0
    known = {"wins": {"0": [1.0] + [0.0] * (n - 1)}, "moves": {}}          # going on keeps what is known
    *_, (_, more) = Analyst(small_net(n), **few).run(log | {"review": None}, known)
    assert more["wins"]["0"] == known["wins"]["0"]
    with pytest.raises(ValueError):
        next(Analyst(small_net(5 - n if n != 4 else 3), **few).run(log))


def test_a_page_thinks_longer_if_there_is_time():
    from tabletop_rl.games.splendor.env import SplendorEnv
    from tabletop_rl.games.splendor.lookahead import Lookahead
    env = SplendorEnv()
    env.reset(4)
    p = env.to_act()[0]
    logits = np.where(env.legal_mask(p), 0.0, -1e9).astype(np.float32)

    def lots(seconds, page=True):
        look = Lookahead(small_net(3), samples=1, seconds=seconds)
        if page:
            look.in_page()
        made, measure = [], look._search.measure
        look._search.measure = lambda *a: made.append(measure(*a)) or made[-1]
        assert look.think(env, p, logits, np.random.default_rng(1)) is not None
        return len(made), look._search.horizon
    assert lots(60) == (4, 6) and lots(60, page=False) == (1, 3)


def test_later_lots_of_samples_are_only_made_in_time():
    import time
    s = Searcher(small_net(3), sims=4, horizon=1, min_prob=0.0, seed=3)
    v = s.make(1)
    v.reset(0, 5)
    e, p = v.to_act()
    o, m = look(v, e, p, 3)
    logits = np.where(m, 0.0, -1e9).astype(np.float32)
    late = time.perf_counter()
    first, info = s.improve(v, e, p, o, logits, times=9, more_until=late)
    s.rng = np.random.default_rng(3)
    s.net = s.numpy_net()
    once, same = s.improve(v, e, p, o, logits)
    assert info == same and np.array_equal(first, once)
    with pytest.raises(TimeoutError):
        s.improve(v, e, p, o, logits, deadline=late, times=9)
