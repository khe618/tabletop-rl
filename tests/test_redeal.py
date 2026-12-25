"""`VecEnv.fork`: copies for search must show the player exactly what they already see."""

from collections import Counter

import numpy as np
import pytest

from tabletop_rl.games.seven_wonders.env import NI as CARD_INDEX, OBS_LAYOUT, obs_layout

w = pytest.importorskip("wonders_core")
if not hasattr(w.VecEnv, "fork"):
    pytest.skip("wonders_core is older than VecEnv.fork; rebuild it", allow_module_level=True)


def _step(v, bot, seed):
    e, s = v.to_act()
    if len(e):
        v.step(e, s, v.bot_act(e, s, bot, seed))
    return len(e)


@pytest.mark.parametrize("bot, n", [("random", 3), ("mixed", 3), ("random", 4), ("mixed", 5), ("random", 6), ("mixed", 7)])
def test_copies_look_the_same_to_the_player_and_differ_elsewhere(bot, n):
    v, f = w.VecEnv(12, seed=7, n_players=n), w.VecEnv(8, seed=0, n_players=n)
    ids = np.arange(8)
    changed = checked = 0
    for t in range(60):
        for env in range(12):
            if v.done(np.array([env]))[0]:
                continue
            seat = (env + t) % n
            f.fork(v, env, seat, ids, ids + 100 * t)
            here, st = v.observe(env, seat), v.game(env).to_state_dict()
            allc = lambda s: sorted(sum(s["hands"], []) + s["discard"] + sum(s["wonder_cards"], [])   # noqa: E731
                                    + sum(s["decks"], []) + s["removed"])
            for i in range(8):
                np.testing.assert_array_equal(f.observe(i, seat), here)
                assert (f.legal_mask(i, seat) == v.legal_mask(env, seat)).all()
                g = f.game(i).to_state_dict()
                assert allc(g) == allc(st)
                assert [len(h) for h in g["hands"]] == [len(h) for h in st["hands"]]
                assert g["cities"] == st["cities"] and g["hands"][seat] == st["hands"][seat]
                changed += g["hands"] != st["hands"] or g["decks"] != st["decks"]
                checked += 1
        if not _step(v, bot, t):
            break
    assert checked > 1000 and changed > 0.7 * checked


def test_copies_play_on_and_equal_seeds_deal_equally():
    v, f = w.VecEnv(1, seed=3), w.VecEnv(64, seed=0)
    for t in range(9):
        _step(v, "greedy", t)
    f.fork(v, 0, 1, np.arange(64), np.arange(64) // 2)
    assert f.game(0).to_state_dict() == f.game(1).to_state_dict()
    for t in range(100):
        if not _step(f, "random", t):
            break
    assert f.done().all()


@pytest.mark.parametrize("n", [3, 5])
def test_first_turn_hands_are_uniform(n):
    v, f = w.VecEnv(1, seed=3, n_players=n), w.VecEnv(4000, seed=0, n_players=n)
    f.fork(v, 0, 0, np.arange(4000), np.arange(4000))
    count = {}
    for i in range(4000):
        for c in f.game(i).to_state_dict()["hands"][1]:
            count[c] = count.get(c, 0) + 1
    unseen = Counter(sum(v.game(0).to_state_dict()["hands"][1:], []))       # five players: some come twice
    assert count.keys() == unseen.keys()
    assert all(abs(k / 4000 - unseen[c] / (n - 1)) < 0.05 for c, k in count.items())


def test_search_keeps_probabilities_and_prefers_better_moves():
    pytest.importorskip("torch")
    from tabletop_rl.games.seven_wonders.search import Searcher
    from tabletop_rl.rl.npolicy import forward, log_softmax
    from tabletop_rl.rl.policy import PolicyNet
    v = w.VecEnv(6, seed=11)
    e, s = v.to_act()
    o, m = np.empty((len(e), 1227), np.float32), np.empty((len(e), 533), bool)
    v.observe_into(o, e, s)
    v.masks_into(m, e, s)
    net = PolicyNet(1227, 533, (16,)).numpy_params()
    logits, _ = forward(net, o, m)
    before = [v.game(i).to_state_dict() for i in range(6)]
    for horizon in (0, 1, None):
        new, info = Searcher(net, sims=6, top=4, horizon=horizon).improve(v, e, s, o, logits)
        np.testing.assert_allclose(np.exp(new).sum(1), 1, atol=1e-4)
        assert (np.exp(new)[~m] < 1e-6).all()
        old = log_softmax(logits)
        for i, q in enumerate(info):
            best, worst = max(q, key=q.get), min(q, key=q.get)
            assert len(q) == 4 and new[i, best] - old[i, best] >= new[i, worst] - old[i, worst]
    assert before == [v.game(i).to_state_dict() for i in range(6)]      # the real game is untouched


def _memory(v, env, seat):
    """What ``seat`` remembers, by card name, fits where the cards really are."""
    o = v.observe(env, seat)
    part = lambda k: Counter({int(i): int(o[layout[k]][i]) for i in np.flatnonzero(o[layout[k]])})    # noqa: E731
    g = v.game(env).to_state_dict()
    layout, n = obs_layout(g["n_players"]), g["n_players"]
    names = lambda ids: Counter(CARD_INDEX[c] for c in ids)             # noqa: E731
    pile = names(g["discard"])
    down = pile + names(sum(g["wonder_cards"], []))
    for k, side in (("track_left", (seat + 1) % n), ("track_right", (seat - 1) % n)):
        held = part(k)
        assert not held or names(g["hands"][side]) <= held, k
        assert held - names(g["hands"][side]) <= down, k
    assert part("own_discards") <= pile
    assert part("gone") <= down


@pytest.mark.parametrize("n", [3, 4, 6])
def test_opponents_remember_cards_where_the_new_deal_put_them(n):
    # (a card built from the discard pile may still be remembered in a hand: no Halikarnassos)
    wonders = ["gizah", "babylon", "rhodes", "olympia", "ephesos", "alexandria"][:n]
    v = w.VecEnv(6, seed=21, n_players=n, wonders=wonders)
    f = w.VecEnv(4, seed=0, n_players=n, wonders=wonders)
    ids, checked = np.arange(4), 0
    for t in range(60):
        for env in range(6):
            if v.done(np.array([env]))[0]:
                continue
            for q in range(n):
                _memory(v, env, q)           # true in the real game ...
            for seat in range(n) if n == 3 else [(env + t) % n]:
                f.fork(v, env, seat, ids, ids + 50 * t)
                for i in range(4):
                    for q in range(n):
                        _memory(f, i, q)     # ... so in every copy of it
                        checked += 1
        if not _step(v, "random", t):
            break
    assert checked > 1500


def test_face_down_cards_of_earlier_ages_are_redealt_too():
    from tabletop_rl.games.seven_wonders.engine.state import CARDS
    v, f = w.VecEnv(20, seed=5), w.VecEnv(16, seed=0)
    ids, moved = np.arange(16), 0
    while v.game(0).to_state_dict()["age"] < 3:
        assert _step(v, "random", 1 + moved)
    for env in range(20):
        st, me = v.game(env).to_state_dict(), v.observe(env, 0)
        known = set(np.flatnonzero(me[OBS_LAYOUT["own_discards"]]).tolist())
        f.fork(v, env, 0, ids, ids)
        for i in range(16):
            g = f.game(i).to_state_dict()
            for a, b in [(st["discard"], g["discard"]), *zip(st["wonder_cards"], g["wonder_cards"])]:
                assert [CARDS[c].age for c in a] == [CARDS[c].age for c in b]       # public
            assert g["wonder_cards"][0] == st["wonder_cards"][0]
            assert known <= {CARD_INDEX[c] for c in g["discard"]}
            moved += sorted(c for c in g["discard"] if CARDS[c].age < 3) != sorted(
                c for c in st["discard"] if CARDS[c].age < 3)
    assert moved > 100
