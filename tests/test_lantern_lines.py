"""Lantern Lines: the map, the rules, the observations and the scripted bots."""

from __future__ import annotations

import itertools
import json
import random
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient

from tabletop_rl.games.lantern_lines import PLUGIN, engine as g
from tabletop_rl.games.lantern_lines.env import OBS_DIM, OBS_LAYOUT, useful_tracks
from tabletop_rl.rl.env import GameEnv, available_envs, make_env, random_rollout
from tabletop_rl.ui.app import create_app

GAME = "lantern_lines"


def positions(games, seed=0):
    """An env before every step of some random games."""
    rng = np.random.default_rng(seed)
    env = make_env(GAME)
    for i in range(games):
        env.reset(1000 * seed + i)
        while not env.done:
            yield env
            env.step({p: int(rng.choice(np.flatnonzero(env.legal_mask(p)))) for p in env.to_act()})


def started(seed=1):
    """A game past the choice of contracts, seat 0 to play with an empty hand."""
    s = g.State(seed)
    s.step({p: g.KEEP + 6 for p in range(3)})
    s.discard = [a + b for a, b in zip(s.discard, s.hands[0])]
    s.hands[0] = [0] * g.N_CARDS
    return s


def give(s, p, **cards):
    for k, n in cards.items():
        s.hands[p][g.CARDS.index(k)] = n


def track(length, cargo):
    want = None if cargo is None else g.CARGO.index(cargo)
    return next(i for i, t in enumerate(g.TRACKS) if t[2] == length and t[3] == want)


# --------------------------------------------------------------------------- #
# Map
# --------------------------------------------------------------------------- #
def test_map():
    assert len(set(g.TOWNS)) == g.N_TOWNS
    ends = [frozenset(t[:2]) for t in g.TRACKS]
    assert len(set(ends)) == len(ends) and all(len(e) == 2 for e in ends)
    assert {t[2] for t in g.TRACKS} <= set(g.TRACK_POINTS)
    assert all(sum(t[3] == c for t in g.TRACKS) == 6 for c in range(6))
    d = g.distances(np.full(g.N_TRACKS, -1), 0)
    assert d.max() < g.FAR                                       # everything can be reached
    for a, b, points in g.CONTRACTS:
        assert points == d[a, b] + 3                             # farther pays more
    at = [(t["x"], t["y"]) for t in g.MAP["towns"]]
    side = lambda a, b, c: (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])   # noqa: E731
    for s, t in itertools.combinations(g.TRACKS, 2):
        if not {s[0], s[1]} & {t[0], t[1]}:                      # no two tracks cross
            a, b, c, e = at[s[0]], at[s[1]], at[t[0]], at[t[1]]
            assert side(a, b, c) * side(a, b, e) >= 0 or side(c, e, a) * side(c, e, b) >= 0


# --------------------------------------------------------------------------- #
# Rules
# --------------------------------------------------------------------------- #
def test_nothing_is_lost_in_random_games():
    for env in positions(25):
        s = env.state
        cards = [sum(h[c] for h in s.hands) + s.discard[c] + s.market.count(c) + s.deck.count(c)
                 for c in range(g.N_CARDS)]
        assert tuple(cards) == g.COPIES
        held = [c for x in (*s.contracts, *s.offers, s.contract_deck) for c in x]
        assert sorted(held) == list(range(g.N_CONTRACTS))
        for p in range(3):
            used = sum(g.TRACKS[t][2] for t in np.flatnonzero(s.owner == p))
            assert s.pieces[p] == g.PIECES - used >= 0
            assert all(0 <= k <= h for k, h in zip(s.seen[p], s.hands[p]))
        assert len(s.market) == g.MARKET or not s.cards_to_draw()


def test_setup_keeps_two_or_three():
    s = g.State(4)
    assert s.to_act() == [0, 1, 2]
    legal = np.flatnonzero(s.legal_mask(1))
    assert [(a - g.KEEP + 1).bit_count() for a in legal] == [2, 2, 2, 3]
    offer = list(s.offers[1])
    s.step({0: g.KEEP + 6, 1: g.KEEP + 4, 2: g.KEEP + 2})        # 1: the first and the third
    assert s.contracts[1] == [offer[0], offer[2]] and s.contract_deck[0] != offer[0]
    assert s.phase == g.TURN and s.to_act() == [0]


def test_drawing():
    s = started()
    s.market = [0, 0, 1, g.LANTERN, 2]
    s.step({0: g.DRAW_OPEN})
    assert s.phase == g.SECOND and s.turn == 0 and s.hands[0][0] == 1 == s.seen[0][0]
    s.market = [1, 1, 1, g.LANTERN, 2]
    m = s.legal_mask(0)
    assert not m[g.DRAW_OPEN + g.LANTERN] and not m[g.BUILD:].any() and not m[g.DRAW_CONTRACTS]
    s.step({0: g.DRAW_DECK})
    assert s.turn == 1 and s.phase == g.TURN and sum(s.hands[0]) == 2 and sum(s.seen[0]) == 1
    s.market = [1, 1, 1, g.LANTERN, 2]
    s.step({1: g.DRAW_OPEN + g.LANTERN})                         # a face-up lantern is the whole turn
    assert s.turn == 2


def test_building_and_paying():
    s = started()
    t = track(3, "ore")
    a = g.BUILD_INDEX[t, g.CARGO.index("ore")]
    give(s, 0, lantern=5)
    assert not s.legal_mask(0)[a]                                # not with lanterns alone
    give(s, 0, ore=1, lantern=1)
    assert not s.legal_mask(0)[a]
    give(s, 0, ore=2, lantern=2, coal=1)
    assert s.legal_mask(0)[a]
    s.step({0: a})
    assert s.owner[t] == 0 and s.pieces[0] == g.PIECES - 3
    assert s.hands[0] == [1, 0, 0, 0, 0, 0, 1]                   # cargo first, one lantern for the gap
    assert s.track_points(0) == g.TRACK_POINTS[3] and s.turn == 1
    give(s, 1, ore=5)
    assert not s.legal_mask(1)[a]                                # taken
    open_ = track(2, None)
    give(s, 1, ore=2, coal=1, timber=0, grain=0, salt=0, wool=0, lantern=0)
    assert s.legal_mask(1)[g.BUILD_INDEX[open_, 3]] and not s.legal_mask(1)[g.BUILD_INDEX[open_, 0]]


def test_last_call_gives_everyone_one_more_turn():
    s = started()
    s.pieces[0] = 4
    t = track(2, "coal")
    give(s, 0, coal=2)
    s.step({0: g.BUILD_INDEX[t, 0]})
    assert s.final_turns == 3 and s.last[-1]["kind"] == "last_call"
    seats = []
    while not s.done:
        if s.phase == g.TURN:
            seats.append(s.turn)
        s.step({s.turn: g.DRAW_DECK})
    assert seats == [1, 2, 0]


def test_everybody_passing_ends_the_game():
    s = started()
    s.deck, s.discard, s.market, s.contract_deck = [], [0] * g.N_CARDS, [], []
    s.hands = [[0] * g.N_CARDS for _ in range(3)]
    for p in range(3):
        assert np.flatnonzero(s.legal_mask(p)).tolist() == [g.PASS]
        s.step({p: g.PASS})
    assert s.done and s.to_act() == []


def test_scoring_and_network():
    s = started()
    s.contracts = [[], [], []]
    s.owner[:] = -1
    a, b, _, _ = g.TRACKS[0]
    c = next(i for i, x in enumerate(g.CONTRACTS))
    s.contracts[0] = [c]
    assert s.scores()[0] == {"tracks": 0, "contracts": 0, "missed": -g.CONTRACTS[c][2], "network": 0,
                             "total": -g.CONTRACTS[c][2]}
    s.owner[:] = 0
    s.board += 1
    got = s.scores()
    assert got[0]["contracts"] == g.CONTRACTS[c][2] and got[0]["missed"] == 0
    assert got[0]["network"] == g.NETWORK_BONUS and got[1]["network"] == 0
    assert g.largest_network(s.owner, 0) == g.N_TOWNS and g.largest_network(s.owner, 1) == 0


def test_distances_against_a_plain_search():
    for env in itertools.islice(positions(3, seed=5), 0, None, 40):
        s = env.state
        for p in range(3):
            best = {0: 0}                                        # Bellman-Ford from town 0
            for _ in range(g.N_TOWNS):
                for t, (a, b, n, _) in enumerate(g.TRACKS):
                    if s.owner[t] in (-1, p):
                        w = 0 if s.owner[t] == p else n
                        for x, y in ((a, b), (b, a)):
                            if x in best and best[x] + w < best.get(y, g.FAR):
                                best[y] = best[x] + w
            assert [best.get(i, g.FAR) for i in range(g.N_TOWNS)] == s.dist(p)[0].tolist()


# --------------------------------------------------------------------------- #
# Environment
# --------------------------------------------------------------------------- #
def test_env_contract():
    assert GAME in available_envs()
    env = make_env(GAME)
    assert isinstance(env, GameEnv)
    assert (env.spec.obs_dim, env.spec.action_dim, env.spec.n_players) == (OBS_DIM, g.N_ACTIONS, 3)
    with pytest.raises(ValueError):
        make_env(GAME, n_players=4)
    env.reset(3)
    with pytest.raises(ValueError):
        env.step({0: g.DRAW_DECK, 1: g.DRAW_DECK, 2: g.DRAW_DECK})
    for seed in range(5):
        random_rollout(env, seed)
        r = env.rewards()
        assert r[int(np.argmax([k[0] for k in env.state.rank_keys()]))] == r.max() > .5


def test_observations_hide_what_a_seat_cannot_know():
    """Shuffling everything hidden from a seat leaves its observation as it was."""
    rng = random.Random(2)
    for env in itertools.islice(positions(12, seed=3), 0, None, 7):
        s = env.state
        for p in range(3):
            before = env.observe(p).copy()
            assert before.shape == (OBS_DIM,) and np.isfinite(before).all() and abs(before).max() <= 8
            other = make_env(GAME)
            other.reset(env.seed)
            t = other.state = s.copy()
            q, r = [x for x in range(3) if x != p]
            pool = list(t.deck)
            sizes = {}
            for x in (q, r):                                     # keep the cards seen being taken
                extra = [c for c in range(g.N_CARDS) for _ in range(t.hands[x][c] - t.seen[x][c])]
                sizes[x] = len(extra)
                pool += extra
            rng.shuffle(pool)
            for x in (q, r):
                t.hands[x] = list(t.seen[x])
                for _ in range(sizes[x]):
                    t.hands[x][pool.pop()] += 1
            t.deck = pool
            secret = t.contract_deck + t.contracts[q] + t.contracts[r] + t.offers[q] + t.offers[r]
            rng.shuffle(secret)
            for pile in (t.contracts, t.offers):
                for x in (q, r):
                    pile[x] = [secret.pop() for _ in pile[x]]
            t.contract_deck = secret
            assert np.array_equal(before, other.observe(p))


def test_observation_says_what_the_state_says():
    for env in itertools.islice(positions(6, seed=8), 0, None, 11):
        s = env.state
        for p in range(3):
            o = env.observe(p)
            part = lambda k: o[OBS_LAYOUT[k]]                    # noqa: E731, B023
            assert np.array_equal(part("track.mine") > 0, s.owner == p)
            assert np.array_equal(part("track.left") > 0, s.owner == (p + 1) % 3)
            assert (part("hand") * 8).round().astype(int).tolist() == s.hands[p]
            done = {c for c, f in zip(s.contracts[p], s.finished(p)) if f}
            assert set(np.flatnonzero(part("contract.done"))) == done
            assert set(np.flatnonzero(part("contract.open"))) == set(s.contracts[p]) - done
            assert np.array_equal(part("track.useful") > 0, useful_tracks(s, p, s.contracts[p]) > 0)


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
                assert ("hand" in pl) == ("offer" in pl) == ("contracts" in pl) == (p == seat)
            if seat in s.to_act():
                assert [m["index"] for m in v["legal"]] == np.flatnonzero(env.legal_mask(seat)).tolist()
            told = PLUGIN.play_events(0, env, seat) + [t for p, pl in enumerate(v["players"]) if p != seat
                                                       for t in pl["recent"]]
            for text in told:
                if seat is None or not text.startswith(f"P{seat + 1} "):
                    # a secret would be named after one of these
                    assert not (text.endswith(" from the deck") and "drew from" not in text), text
                    assert "finishing" not in text and "contract: " not in text and "contracts: " not in text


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
    about = next(x for x in client.get("/api/games").json() if x["name"] == "lantern_lines")["about"]
    assert client.get(about["image"]).headers["content-type"] == "image/jpeg"
    log = client.get(f"/api/logs/{about['sample']}").json()
    assert log["annotations"] and log["views"][-1]["phase"] == "over"
    assert any(b["run"] == about["bot"]["name"] for b in client.get("/api/play/bots?game=lantern_lines").json() if b["kind"] == "agent")
