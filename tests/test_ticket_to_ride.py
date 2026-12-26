"""Ticket to Ride: the map, the rules, the observations and the scripted bots."""

from __future__ import annotations

import itertools
import json
import random
from collections import Counter
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient

from tabletop_rl.games.ticket_to_ride import PLUGIN, engine as g
from tabletop_rl.games.ticket_to_ride.convert import convert, players_of
from tabletop_rl.games.ticket_to_ride.env import OBS_DIM, OBS_LAYOUT, obs_dim, obs_layout, seat_names, useful_routes
from tabletop_rl.rl.agents import load_params, save_npz
from tabletop_rl.rl.env import GameEnv, available_envs, make_env, random_rollout
from tabletop_rl.ui.app import create_app
from tabletop_rl.ui.play import PlayManager
from tabletop_rl.ui.plugins import Registry, discover

GAME = "ticket_to_ride"
TTR3 = Path(__file__).resolve().parent.parent / "models" / "ttr3" / "latest.npz"


def positions(games, seed=0, n=3):
    """An env before every step of some random games."""
    rng = np.random.default_rng(seed)
    env = make_env(GAME, n_players=n)
    for i in range(games):
        env.reset(1000 * seed + i)
        while not env.done:
            yield env
            env.step({p: int(rng.choice(np.flatnonzero(env.legal_mask(p)))) for p in env.to_act()})


def started(seed=1):
    """A game past the choice of tickets, seat 0 to play with an empty hand."""
    s = g.State(seed)
    s.step({p: g.KEEP + 6 for p in range(3)})
    s.discard = [a + b for a, b in zip(s.discard, s.hands[0])]
    s.hands[0] = [0] * g.N_CARDS
    return s


def give(s, p, **cards):
    for k, n in cards.items():
        s.hands[p][g.CARDS.index(k)] = n


# --------------------------------------------------------------------------- #
# Map
# --------------------------------------------------------------------------- #
def test_board_matches_published_facts():
    """The rulebook's counts, seven routes of every colour, and the figures in
    https://rstudio-pubs-static.s3.amazonaws.com/106327_15c0789cbb20440da66f27606134956e.html"""
    assert (g.N_CITIES, g.N_ROUTES, g.N_TICKETS) == (36, 100, 30)
    assert sum(g.COPIES) == 110 and g.COPIES == (12,) * 8 + (14,) and g.TRAINS == 45
    assert g.ROUTE_POINTS == {1: 1, 2: 2, 3: 4, 4: 7, 5: 10, 6: 15}
    lengths = {c: sorted(t[2] for t in g.ROUTES if t[3] == c) for c in (*range(8), None)}
    for c in range(8):
        assert len(lengths[c]) == 7 and sum(lengths[c]) == 27 and lengths[c].count(6) == 1
        assert lengths[c].count(5) == (2 if g.COLORS[c] in ("green", "white") else 1)
    assert len(lengths[None]) == 44 and lengths[None].count(6) == 1
    # orange at 4 and 5, and pink at 5, are only found in double routes
    single = {(g.COLORS[t[3]], t[2]) for i, t in enumerate(g.ROUTES) if t[3] is not None and g.TWIN[i] < 0}
    assert not {("orange", 4), ("orange", 5), ("pink", 5)} & single and ("orange", 6) in single
    ends = Counter(g.CITIES[x] for c in g.TICKETS for x in c[:2])
    assert {k: n for k, n in ends.items() if n >= 3} == {
        "Los Angeles": 5, "New York": 4, "Chicago": 3, "Montreal": 3, "Houston": 3, "Atlanta": 3, "Miami": 3}
    pts = np.array([c[2] for c in g.TICKETS])
    assert (pts.min(), pts.max(), np.median(pts), round(pts.mean(), 2)) == (4, 22, 11, 11.63)
    assert [*np.percentile(pts, [25, 75])] == [8.25, 13]


def test_board_holds_together():
    for i, (a, b, n, c) in enumerate(g.ROUTES):
        j = g.TWIN[i]
        if j >= 0:
            assert g.TWIN[j] == i and {*g.ROUTES[j][:2]} == {a, b} and g.ROUTES[j][2] == n
            assert (g.ROUTES[j][3] is None) == (c is None)
    assert (g.TWIN >= 0).sum() == 44
    d = g.distances(np.full(g.N_ROUTES, -1), 0)
    assert d.max() < g.FAR                                       # everything can be reached
    for a, b, points in g.TICKETS:
        assert 0 <= points - d[a, b] <= 2                        # a ticket pays its shortest way, or a little more


# --------------------------------------------------------------------------- #
# Rules
# --------------------------------------------------------------------------- #
def test_nothing_is_lost_in_random_games():
    for env in positions(25):
        s = env.state
        cards = [sum(h[c] for h in s.hands) + s.discard[c] + s.market.count(c) + s.deck.count(c)
                 for c in range(g.N_CARDS)]
        assert tuple(cards) == g.COPIES
        held = [c for x in (*s.tickets, *s.offers, s.ticket_deck) for c in x]
        assert sorted(held) == list(range(g.N_TICKETS))
        for p in range(3):
            used = sum(g.ROUTES[t][2] for t in np.flatnonzero(s.owner == p))
            assert s.trains[p] == g.TRAINS - used >= 0
            assert all(0 <= k <= h for k, h in zip(s.seen[p], s.hands[p]))
        assert len(s.market) == g.MARKET or not s.cards_to_draw()


def test_setup_keeps_two_or_three():
    s = g.State(4)
    assert s.to_act() == [0, 1, 2]
    legal = np.flatnonzero(s.legal_mask(1))
    assert [(a - g.KEEP + 1).bit_count() for a in legal] == [2, 2, 2, 3]
    offer = list(s.offers[1])
    s.step({0: g.KEEP + 6, 1: g.KEEP + 4, 2: g.KEEP + 2})        # 1: the first and the third
    assert s.tickets[1] == [offer[0], offer[2]] and s.ticket_deck[0] != offer[0]
    assert s.phase == g.TURN and s.to_act() == [0]


def test_drawing():
    s = started()
    s.market = [0, 0, 1, g.LOCO, 2]
    s.deck.append(3)
    s.step({0: g.DRAW_OPEN})
    assert s.phase == g.SECOND and s.turn == 0 and s.hands[0][0] == 1 == s.seen[0][0]
    s.market = [1, 1, 1, g.LOCO, 2]
    m = s.legal_mask(0)
    assert not m[g.DRAW_OPEN + g.LOCO] and not m[g.BUILD:].any() and not m[g.DRAW_TICKETS]
    s.deck.append(g.LOCO)
    s.step({0: g.DRAW_DECK})                                     # a locomotive from the deck is one card
    assert s.turn == 1 and s.phase == g.TURN and s.hands[0][g.LOCO] == 1 and sum(s.seen[0]) == 1
    s.deck.append(g.LOCO)
    s.step({1: g.DRAW_DECK})
    assert s.phase == g.SECOND and s.turn == 1                   # also as the first card
    s.step({1: g.DRAW_DECK})
    s.market = [1, 1, 1, g.LOCO, 2]
    s.deck.append(3)
    s.step({2: g.DRAW_OPEN + g.LOCO})                            # a face-up locomotive is the whole turn
    assert s.turn == 0


def test_three_locomotives_are_replaced():
    s = started()
    s.market = [0, 1, 2, g.LOCO, g.LOCO]
    s.deck += [7, 6, 5, 4, 3, g.LOCO]                            # taken from the end
    thrown = list(s.discard)
    s.step({0: g.DRAW_OPEN})
    assert s.market == [3, 4, 5, 6, 7]
    assert [a - b for a, b in zip(s.discard, thrown)] == [0, 1, 1, 0, 0, 0, 0, 0, 3]
    assert [e["kind"] for e in s.last] == ["draw", "replaced"] and s.phase == g.SECOND
    # too few other cards left to get out of it: they stay
    s.deck, s.discard, s.market = [g.LOCO], [0] * g.N_CARDS, [0, 1, g.LOCO, g.LOCO, 2]
    s.step({0: g.DRAW_OPEN + 2})
    assert s.market.count(g.LOCO) == 3
    for env in positions(6, seed=12):
        assert env.state.market.count(g.LOCO) < 3


def test_discards_make_a_new_deck():
    s = started()
    s.deck, s.discard = [3], [0, 2, 0, 0, 0, 0, 0, 0, 0]
    s.market = [1, 1, 1, 2, 2]
    s.step({0: g.DRAW_DECK})
    s.step({0: g.DRAW_DECK})
    assert s.hands[0][3] == 1 and s.hands[0][1] == 1 and s.deck == [1] and not any(s.discard)
    s.deck = []
    assert not s.legal_mask(1)[g.DRAW_DECK] and s.legal_mask(1)[g.DRAW_OPEN + 1]


def test_the_new_deck_is_made_as_soon_as_the_old_one_runs_out():
    s = started()
    s.deck, s.discard = [3], [0, 2, 0, 0, 0, 0, 0, 0, 0]
    s.market = [1, 1, 1, 2, 2]
    s.step({0: g.DRAW_DECK})
    assert s.deck == [1, 1] and not any(s.discard)          # before the next card is drawn
    s = started()                                           # no discards yet: the next ones make the deck
    t = next(i for i, r in enumerate(g.ROUTES) if r[2] == 2 and r[3] is None)
    s.deck, s.discard, s.market = [], [0] * 9, [1, 1, 1, 2, 2]
    s.hands[0] = [2, 0, 0, 0, 0, 0, 0, 0, 0]
    s.step({0: g.BUILD_INDEX[t, 0, 0]})
    assert s.deck == [0, 0] and not any(s.discard)


def pays(s, p, t):
    return {(g.COLORS[c] if c < g.LOCO else "all", k) for t2, c, k in g.BUILDS
            if t2 == t and s.legal_mask(p)[g.BUILD_INDEX[t2, c, k]]}


def test_claiming_and_paying():
    s = started()
    t = next(i for i in range(g.N_ROUTES) if g.ROUTES[i][2:] == (4, g.COLORS.index("blue")))
    give(s, 0, blue=2, locomotive=1)
    assert pays(s, 0, t) == set()
    give(s, 0, blue=3, locomotive=2, red=6)
    assert pays(s, 0, t) == {("blue", 1), ("blue", 2)}           # the player's choice
    give(s, 0, blue=4, locomotive=4, red=1)
    assert pays(s, 0, t) == {("blue", 0), ("blue", 1), ("blue", 2), ("blue", 3), ("all", 4)}
    s.step({0: g.BUILD_INDEX[t, g.COLORS.index("blue"), 1]})
    assert s.owner[t] == 0 and s.trains[0] == 41 and s.route_points(0) == 7 and s.turn == 1
    assert s.hands[0] == [1, 0, 0, 0, 1, 0, 0, 0, 3]
    give(s, 1, blue=5)
    assert pays(s, 1, t) == set()                                # taken
    grey = next(i for i in range(g.N_ROUTES) if g.ROUTES[i][2:] == (3, None))
    s.hands[1] = [0] * g.N_CARDS
    give(s, 1, red=3, pink=2, locomotive=1, white=1)
    assert pays(s, 1, grey) == {("red", 0), ("red", 1), ("pink", 1)}     # one colour, not a mixture
    s.trains[1] = 2
    assert pays(s, 1, grey) == set()


@pytest.mark.parametrize("n", [2, 3, 4, 5])
def test_double_routes(n):
    s = g.State(3, n)
    s.step({p: g.KEEP + 6 for p in range(n)})
    t = next(i for i in range(g.N_ROUTES) if g.TWIN[i] >= 0 and g.ROUTES[i][2] == 3)
    s.hands = [[6] * g.N_CARDS for _ in range(n)]
    s.step({0: g.BUILD_INDEX[t, g.ROUTES[t][3], 0]})
    assert pays(s, 0, t) == set() and s.turn == 1
    assert bool(pays(s, 1, g.TWIN[t])) == (n >= 4)
    a, b = g.ROUTES[t][:2]
    assert s.dist(1)[a, b] == 3 if n >= 4 else s.dist(1)[a, b] > 3
    for _ in range(n - 1):
        s.step({s.turn: g.DRAW_DECK})
        s.step({s.turn: g.DRAW_DECK})
    assert s.turn == 0 and pays(s, 0, g.TWIN[t]) == set()        # never both


@pytest.mark.parametrize("n", [2, 4, 5])
def test_whole_games_with_other_player_counts(n):
    rng = np.random.default_rng(n)
    for seed in range(4):
        s = g.State(seed, n)
        while not s.done:
            s.step({p: int(rng.choice(np.flatnonzero(s.legal_mask(p)))) for p in s.to_act()})
        for i in np.flatnonzero((g.TWIN >= 0) & (s.owner >= 0)):
            assert s.owner[g.TWIN[i]] < 0 if n < 4 else s.owner[g.TWIN[i]] != s.owner[i]
        assert len(s.scores()) == n
    with pytest.raises(ValueError):
        g.State(1, 6)


def test_last_call_gives_everyone_one_more_turn():
    s = started()
    s.trains[0] = 5
    t = next(i for i in range(g.N_ROUTES) if g.ROUTES[i][2] == 3 and g.ROUTES[i][3] == 0)
    give(s, 0, red=3)
    s.step({0: g.BUILD_INDEX[t, 0, 0]})
    assert s.final_turns == 3 and s.last[-1]["kind"] == "last_call"
    seats = []
    while not s.done:
        if s.phase == g.TURN:
            seats.append(s.turn)
        s.step({s.turn: g.DRAW_DECK})
    assert seats == [1, 2, 0]


def test_everybody_passing_ends_the_game():
    s = started()
    s.deck, s.discard, s.market, s.ticket_deck = [], [0] * g.N_CARDS, [], []
    s.hands = [[0] * g.N_CARDS for _ in range(3)]
    for p in range(3):
        assert np.flatnonzero(s.legal_mask(p)).tolist() == [g.PASS]
        s.step({p: g.PASS})
    assert s.done and s.to_act() == []


def test_scoring():
    s = started()
    s.tickets = [[0], [], []]
    a, b, pts = g.TICKETS[0]
    assert s.scores()[0] == {"routes": 0, "tickets": 0, "missed": -pts, "path": 0, "total": -pts}
    s.owner[:] = -1
    at = a
    while at != b:                                               # a way from one city to the other
        t = next(i for i, x in enumerate(g.ROUTES) if at in x[:2] and s.dist(0)[at, b]
                 == x[2] + s.dist(0)[x[0] + x[1] - at, b])
        s.owner[t] = 0
        at = sum(g.ROUTES[t][:2]) - at
    s.board += 1
    got = s.scores()
    assert got[0]["tickets"] == pts and got[0]["missed"] == 0
    assert got[0]["path"] == g.PATH_BONUS and got[1]["path"] == 0
    s.owner[:] = -1
    s.board += 1
    sixes = [i for i in range(g.N_ROUTES) if g.ROUTES[i][2] == 6]
    s.owner[sixes[0]], s.owner[sixes[1]] = 0, 1
    got = s.scores()
    assert [x["path"] for x in got] == [10, 10, 0] and got[1]["total"] == 25     # all who tie


def test_ties_go_to_tickets_then_the_longest_path():
    s = started()
    s.tickets, s.owner[:] = [[], [], []], -1
    six = next(i for i in range(g.N_ROUTES) if g.ROUTES[i][2] == 6)
    s.owner[six] = 1
    s.board += 1
    assert s.rank_keys() == [(0, 0, 0), (25, 0, 10), (0, 0, 0)]


def test_longest_path_against_trying_everything():
    def plain(routes):
        best = 0

        def walk(x, left, n):
            nonlocal best
            best = max(best, n)
            for t in left:
                a, b, k, _ = g.ROUTES[t]
                if x in (a, b):
                    walk(a + b - x, left - {t}, n + k)
        for c in range(g.N_CITIES):
            walk(c, frozenset(routes), 0)
        return best
    rng = random.Random(4)
    for _ in range(150):                                         # grown from one place, so with loops
        routes = {rng.randrange(g.N_ROUTES)}
        for _ in range(rng.randrange(11)):
            near = {x for t in routes for x in g.ROUTES[t][:2]}
            routes.add(rng.choice([i for i, t in enumerate(g.ROUTES) if near & {*t[:2]}]))
        owner = np.full(g.N_ROUTES, -1)
        owner[list(routes)] = 2
        assert g.longest_path(owner, 2) == plain(routes)
        assert g.longest_path(owner, 0) == 0


def test_distances_against_a_plain_search():
    for env in itertools.islice(positions(3, seed=5), 0, None, 40):
        s = env.state
        for p in range(3):
            best = {0: 0}                                        # Bellman-Ford from city 0
            for _ in range(g.N_CITIES):
                for t, (a, b, n, _) in enumerate(g.ROUTES):
                    if s.owner[t] == p or g.open_routes(s.owner, p)[t]:
                        w = 0 if s.owner[t] == p else n
                        for x, y in ((a, b), (b, a)):
                            if x in best and best[x] + w < best.get(y, g.FAR):
                                best[y] = best[x] + w
            assert [best.get(i, g.FAR) for i in range(g.N_CITIES)] == s.dist(p)[0].tolist()


# --------------------------------------------------------------------------- #
# Environment
# --------------------------------------------------------------------------- #
def test_env_ticket():
    assert GAME in available_envs()
    env = make_env(GAME)
    assert isinstance(env, GameEnv)
    assert (env.spec.obs_dim, env.spec.action_dim, env.spec.n_players) == (OBS_DIM, g.N_ACTIONS, 3)
    for n in (1, 6):
        with pytest.raises(ValueError):
            make_env(GAME, n_players=n)
    env.reset(3)
    with pytest.raises(ValueError):
        env.step({0: g.DRAW_DECK, 1: g.DRAW_DECK, 2: g.DRAW_DECK})
    for seed in range(5):
        random_rollout(env, seed)
        r = env.rewards()
        assert r[int(np.argmax([k[0] for k in env.state.rank_keys()]))] == r.max() > .5


@pytest.mark.parametrize("n", [2, 3, 5])
def test_observations_hide_what_a_seat_cannot_know(n):
    """Shuffling everything hidden from a seat leaves its observation as it was."""
    rng = random.Random(2)
    for env in itertools.islice(positions(12, seed=3, n=n), 0, None, 7):
        s = env.state
        for p in range(n):
            before = env.observe(p).copy()
            assert before.shape == (obs_dim(n),) and np.isfinite(before).all() and abs(before).max() <= 8
            other = make_env(GAME, n_players=n)
            other.reset(env.seed)
            t = other.state = s.copy()
            rest = [x for x in range(n) if x != p]
            pool = list(t.deck)
            sizes = {}
            for x in rest:                                     # keep the cards seen being taken
                extra = [c for c in range(g.N_CARDS) for _ in range(t.hands[x][c] - t.seen[x][c])]
                sizes[x] = len(extra)
                pool += extra
            rng.shuffle(pool)
            for x in rest:
                t.hands[x] = list(t.seen[x])
                for _ in range(sizes[x]):
                    t.hands[x][pool.pop()] += 1
            t.deck = pool
            secret = t.ticket_deck + [c for x in rest for c in t.tickets[x] + t.offers[x]]
            rng.shuffle(secret)
            for pile in (t.tickets, t.offers):
                for x in rest:
                    pile[x] = [secret.pop() for _ in pile[x]]
            t.ticket_deck = secret
            assert np.array_equal(before, other.observe(p))


def test_observation_says_what_the_state_says():
    for env in itertools.islice(positions(6, seed=8), 0, None, 11):
        s = env.state
        for p in range(3):
            o = env.observe(p)
            part = lambda k: o[OBS_LAYOUT[k]]                    # noqa: E731, B023
            assert np.array_equal(part("route.mine") > 0, s.owner == p)
            assert np.array_equal(part("route.left") > 0, s.owner == (p + 1) % 3)
            assert (part("hand") * 8).round().astype(int).tolist() == s.hands[p]
            done = {c for c, f in zip(s.tickets[p], s.finished(p)) if f}
            assert set(np.flatnonzero(part("ticket.done"))) == done
            assert set(np.flatnonzero(part("ticket.open"))) == set(s.tickets[p]) - done
            assert np.array_equal(part("route.useful") > 0, useful_routes(s, p, s.tickets[p]) > 0)


@pytest.mark.parametrize("n", [2, 4, 5])
def test_every_seat_is_seen_once_at_each_table_size(n):
    for env in itertools.islice(positions(4, seed=8, n=n), 0, None, 11):
        s, names = env.state, seat_names(n)
        for p in range(n):
            o = env.observe(p)
            part = lambda k: o[env.obs_layout[k]]                # noqa: E731, B023
            for i, who in enumerate(names):
                q = (p + i) % n
                assert np.array_equal(part("route.mine" if i == 0 else f"route.{who}") > 0, s.owner == q)
                assert part(f"{who}.trains")[0] * g.TRAINS == pytest.approx(s.trains[q])
            turns = [*part("last_call"), *(part("last_call.more") if n > 3 else ())]
            assert np.flatnonzero(turns).tolist() == ([] if s.final_turns is None else [s.final_turns])
            assert np.array_equal(part("route.open") > 0, g.open_routes(s.owner, p, n))


@pytest.mark.parametrize("n", [2, 4, 5])
def test_a_converted_network_keeps_what_both_sizes_have(n):
    rng = np.random.default_rng(0)
    layer = lambda a, b: (rng.normal(0, .05, (a, b)).astype(np.float32), np.zeros(b, np.float32))   # noqa: E731
    params = {"trunk": [layer(OBS_DIM, 8)], "pi": layer(8, g.N_ACTIONS), "v": layer(8, 1)}
    new = convert(params, n)
    assert players_of(params) == 3 and players_of(new) == n
    W, old = new["trunk"][0][0], params["trunk"][0][0]
    for name, at in obs_layout(n).items():
        assert np.array_equal(W[at], old[OBS_LAYOUT[name]]) if name in OBS_LAYOUT else not W[at].any()
    kept = [k for k in OBS_LAYOUT if k in obs_layout(n)]
    assert len(kept) == len(OBS_LAYOUT) if n > 3 else all("right" in k for k in OBS_LAYOUT if k not in kept)


def test_a_log_replays_the_same_game():
    env = make_env(GAME)
    random_rollout(env, 11)
    log = json.loads(json.dumps(env.export_log(players=["a", "b", "c"])))
    again = make_env(GAME)
    again.reset(log["seed"])
    for step in log["actions"]:
        again.step({p: a for p, a in step})
    assert again.done and again.score_breakdown() == log["final"]


def test_copies_do_not_share_state():
    for env in itertools.islice(positions(4, seed=9), 0, None, 25):
        s, before = env.state, json.dumps(env.state.scores())
        t = s.copy()
        rng = np.random.default_rng(0)
        while not t.done:
            t.step({p: int(rng.choice(np.flatnonzero(t.legal_mask(p)))) for p in t.to_act()})
        assert json.dumps(s.scores()) == before and not s.done


def test_bots_play_legal_games_and_beat_random():
    env = make_env(GAME)
    rng = random.Random(0)
    for name in ("builder", "sprinter"):
        bots = [env.scripted(name), env.scripted("random"), env.scripted("random")]
        won = 0
        for i in range(12):
            env.reset(i)
            while not env.done:
                env.step({p: bots[(p + i) % 3](env, p, rng) for p in env.to_act()})
            keys = env.state.rank_keys()
            won += keys[-i % 3] == max(keys)
        assert won >= 11, name


# --------------------------------------------------------------------------- #
# The site
# --------------------------------------------------------------------------- #
def test_play_views_show_a_seat_only_its_own():
    for env in itertools.islice(positions(6, seed=4), 0, None, 9):
        s = env.state
        for seat in (0, 1, 2, None):
            v = json.loads(json.dumps(PLUGIN.play_view(env, seat, None, 0)))
            assert v["you"] == seat and ("legal" in v) == (seat in s.to_act())
            for p, pl in enumerate(v["players"]):
                assert ("hand" in pl) == ("offer" in pl) == ("tickets" in pl) == (p == seat)
            if seat in s.to_act():
                assert [m["index"] for m in v["legal"]] == np.flatnonzero(env.legal_mask(seat)).tolist()
            told = PLUGIN.play_events(0, env, seat) + [t for p, pl in enumerate(v["players"]) if p != seat
                                                       for t in pl["recent"]]
            for text in told:
                if seat is None or not text.startswith(f"P{seat + 1} "):
                    # a secret would be named after one of these
                    assert not (text.endswith(" from the deck") and "drew from" not in text), text
                    assert "finishing" not in text and "ticket: " not in text and "tickets: " not in text


def test_replay_views_and_final_table(tmp_path):
    env = make_env(GAME)
    env.reset(21)
    rng, notes, i = np.random.default_rng(3), {}, 0
    while not env.done:
        legal = {p: np.flatnonzero(env.legal_mask(p)) for p in env.to_act()}
        notes[i] = {p: {"probs": {int(a): 1 / len(x) for a in x}, "value": 0.1} for p, x in legal.items()}
        env.step({p: int(rng.choice(x)) for p, x in legal.items()})
        i += 1
    path = tmp_path / "g.json"
    path.write_text(json.dumps(env.export_log(annotations=notes, players=["Ann", "Bo", "Cy"])))
    log = PLUGIN.load_log(path)
    views = json.loads(json.dumps(PLUGIN.views(log)))
    assert len(views) == i + 1 and [v["step"] for v in views] == list(range(i + 1))
    assert views[0]["marker"] == "Start" and views[-1]["marker"] == "End"
    rows = PLUGIN.annotations(log)
    assert set(rows) == set(range(i))
    for step, per in rows.items():
        for row in per:
            assert sum(m["chosen"] for m in row["moves"]) == 1
            assert not any(m["label"].startswith("action") for m in row["moves"])
            chosen = next(m for m in row["moves"] if m["chosen"])
            assert views[step]["next"][str(row["seat"])]["index"] == chosen["action"]
    final = PLUGIN.final(log)
    totals = next(r for r in final["rows"] if r.get("total"))["values"]
    assert totals == [x["total"] for x in env.score_breakdown()] and totals[final["placing"][0]] == max(totals)
    assert PLUGIN.meta(log)["winner"].endswith(f"({max(totals)})")
    PLUGIN.rename(log, ["Guest", "Bo", "Cy"])
    assert "Ann" not in json.dumps(PLUGIN.views(log)) + json.dumps(PLUGIN.meta(log)) + json.dumps(PLUGIN.context(log))


def test_site_page_assets():
    """The picture, the sample game and the bot the plugin's page names all exist."""
    root = Path(__file__).resolve().parent.parent
    client = TestClient(create_app(root / "samples", runs_dir=root / "models", samples_dir=root / "samples"))
    about = next(x for x in client.get("/api/games").json() if x["name"] == GAME)["about"]
    assert client.get(about["image"]).headers["content-type"] == "image/jpeg"
    log = client.get(f"/api/logs/{about['sample']}").json()
    assert log["annotations"] and log["views"][-1]["phase"] == "over"
    assert any(b["run"] == about["bot"]["name"] for b in client.get(f"/api/play/bots?game={GAME}").json()
               if b["kind"] == "agent")


def test_clone_data():
    """The builder's moves recorded for a head start are legal, one row each."""
    from tabletop_rl.games.ticket_to_ride.clone import play
    obs, masks, acts, results = play(([3, 4], 3))
    legal = np.unpackbits(masks, axis=1, count=g.N_ACTIONS).astype(bool)
    assert len(obs) == len(acts) == len(results) > 100 and obs.shape[1] == OBS_DIM
    assert legal[np.arange(len(acts)), acts].all()


@pytest.mark.parametrize("n", (2, 4, 5))
def test_a_person_plays_bots_made_for_the_table(tmp_path, monkeypatch, n):
    monkeypatch.setenv("LOOKAHEAD_SAMPLES", "2")
    params, meta = load_params(TTR3)
    save_npz(tmp_path / "runs/many/latest.npz", convert(params, n),
             {**meta, "net": {**meta["net"], "obs_dim": obs_dim(n)}, "env_kwargs": {"n_players": n}})
    pm = PlayManager(Registry(discover()), tmp_path / "logs", tmp_path / "runs")
    bot = "agent:many/latest.npz"
    assert bot in [b["id"] for b in pm.bots("ticket_to_ride", n)]
    assert bot not in [b["id"] for b in pm.bots("ticket_to_ride", 3)]
    s = pm.new("ticket_to_ride", [{"kind": "human", "name": "Kim"}] + [{"kind": "bot", "bot": bot}] * (n - 1), 5)
    while not s.env.done:
        view = pm.view(s, 0)["view"]
        assert len(view["players"]) == n
        pm.act(s, 0, int(np.flatnonzero(s.env.legal_mask(0))[-1]))
    final = pm.status(s)["final"]
    assert s.log_path and sorted(final["placing"]) == list(range(n)) and len(final["players"]) == n
