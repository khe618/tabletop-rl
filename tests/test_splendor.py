"""Splendor: the cards, the rules, the environment and what the site shows."""

from __future__ import annotations

import json
import random
from collections import Counter
from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

from tabletop_rl.games.splendor import PLUGIN, engine as g  # noqa: E402
from tabletop_rl.games.splendor.env import LAYOUTS, OBS_DIM  # noqa: E402
from tabletop_rl.rl.env import GameEnv, available_envs, make_env, random_rollout  # noqa: E402
from tabletop_rl.ui.app import create_app  # noqa: E402
from tabletop_rl.ui.play import table_size  # noqa: E402

GAME = "splendor"
W, U, G, R, K = range(5)


def positions(games: int, seed: int = 0, bot: str = "random", n: int = 3):
    """The env before every step of some games (always the same object)."""
    env, rng = make_env(GAME, n_players=n), random.Random(seed)
    play = env.scripted(bot)
    for i in range(games):
        env.reset(seed * 1000 + i)
        while not env.done:
            yield env
            env.step({p: play(env, p, rng) for p in env.to_act()})


def act(s: g.State, a: int) -> None:
    s.step({s.turn: a})


def find(level=None, color=None, points=None, cost=None) -> int:
    return next(i for i, c in enumerate(g.CARDS) if (level is None or c.level == level - 1)
                and (color is None or c.color == color) and (points is None or c.points == points)
                and (cost is None or c.cost == tuple(cost)))


def take(*colors: int) -> int:
    return g.PAIR + colors[0] if len(colors) == 2 and colors[0] == colors[1] else g.TAKES.index(tuple(sorted(colors)))


def give(s: g.State, p: int, tokens) -> None:
    """Move tokens from the bank to a seat."""
    for c, n in enumerate(tokens):
        s.tokens[p][c] += n
        s.bank[c] -= n


# --------------------------------------------------------------------------- #
# Cards
# --------------------------------------------------------------------------- #
def test_the_deck():
    assert Counter(c.level for c in g.CARDS) == {0: 40, 1: 30, 2: 20} and len(set(g.CARDS)) == 90
    assert set(Counter((c.level, c.color) for c in g.CARDS).values()) == {8, 6, 4}
    points = {lv: Counter(c.points for c in g.CARDS if c.level == lv) for lv in range(3)}
    assert points == {0: {0: 35, 1: 5}, 1: {1: 10, 2: 15, 3: 5}, 2: {3: 5, 4: 10, 5: 5}}
    for lv in range(3):          # every color is asked for equally often
        assert len({sum(c.cost[k] for c in g.CARDS if c.level == lv) for k in range(5)}) == 1


def test_the_nobles():
    assert Counter(tuple(sorted(n)) for n in g.NOBLES) == {(0, 0, 0, 4, 4): 5, (0, 0, 3, 3, 3): 5}
    assert len(set(g.NOBLES)) == 10 and {sum(n[c] > 0 for n in g.NOBLES) for c in range(5)} == {5}


# --------------------------------------------------------------------------- #
# Rules
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("n,gems", [(2, 4), (3, 5), (4, 7)])
def test_setup(n, gems):
    s = g.State(1, n)
    assert s.bank == [gems] * 5 + [5] and len(s.nobles) == n + 1 and [len(d) for d in s.decks] == [36, 26, 16]
    assert [g.CARDS[c].level for c in s.board] == [0] * 4 + [1] * 4 + [2] * 4
    with pytest.raises(ValueError):
        g.State(1, 5)


def test_taking_gems():
    s = g.State(1)
    s.bank = [3, 4, 0, 1, 2, 5]
    legal = s.legal()
    takes = [g.TAKES[a] for a in legal if a < g.PAIR]
    assert takes == [(W, U, R), (W, U, K), (W, R, K), (U, R, K)]
    assert [a - g.PAIR for a in legal if g.PAIR <= a < g.RESERVE] == [U]       # two only from four or more
    act(s, take(U, U))
    assert s.bank == [3, 2, 0, 1, 2, 5] and s.tokens[0] == [0, 2, 0, 0, 0, 0] and s.turn == 1
    s.bank = [0, 5, 0, 1, 0, 5]                                               # two colors left, then one, then none
    assert [g.TAKES[a] for a in s.legal() if a < g.PAIR] == [(U, R)]
    s.bank = [0, 0, 0, 1, 0, 5]
    assert [g.TAKES[a] for a in s.legal() if a < g.PAIR] == [(R,)]
    s.bank = [0, 0, 0, 0, 0, 5]
    assert not [a for a in s.legal() if a < g.RESERVE]


def test_ten_tokens_at_most():
    s = g.State(1)
    give(s, 0, [2, 2, 2, 2, 0, 1])
    act(s, take(W, U, K))
    assert s.phase == g.RETURN and s.turn == 0 and s.legal() == [g.GIVE + c for c in range(6)]
    act(s, g.GIVE + K)                                                        # a gem just taken, and gold, are fine
    act(s, g.GIVE + g.GOLD)
    assert s.tokens[0] == [3, 3, 2, 2, 0, 0] and s.bank == [2, 2, 3, 3, 5, 5] and (s.phase, s.turn) == (g.TURN, 1)


def test_reserving():
    s = g.State(1)
    card, below = s.board[5], s.decks[1][-1]
    act(s, g.RESERVE + 5)
    assert s.hand[0] == [(card, True)] and s.board[5] == below and s.tokens[0][g.GOLD] == 1 and s.bank[g.GOLD] == 4
    top = s.decks[2][-1]
    act(s, g.RESERVE_DECK + 2)
    assert s.hand[1] == [(top, False)] and len(s.decks[2]) == 15
    s.bank[g.GOLD] = 0
    act(s, g.RESERVE)
    assert len(s.hand[2]) == 1 and s.tokens[2][g.GOLD] == 0                    # allowed without gold
    s.hand[0] *= 3
    assert not [a for a in s.legal() if g.RESERVE <= a < g.BUY]                # three at most


def test_a_ten_token_seat_that_reserves_gives_one_back():
    s = g.State(1)
    give(s, 0, [2, 2, 2, 2, 2, 0])
    act(s, g.RESERVE)
    assert s.phase == g.RETURN
    act(s, g.GIVE + W)
    assert sum(s.tokens[0]) == 10 and s.tokens[0][g.GOLD] == 1 and s.turn == 1


def test_buying_uses_cards_then_gems_then_gold():
    s = g.State(1)
    card = find(3, W, 3)                                                      # 3 blue, 3 green, 5 red, 3 black
    assert g.CARDS[card].cost == (0, 3, 3, 5, 3)
    s.board[8] = card
    s.bonus[0] = [2, 4, 1, 1, 1]
    give(s, 0, [1, 0, 2, 3, 1, 1])
    assert g.BUY + 8 not in s.legal()                                         # one red and one black short
    give(s, 0, [0, 0, 0, 0, 0, 1])
    act(s, g.BUY + 8)
    assert s.tokens[0] == [1, 0, 0, 0, 0, 0] and s.bank == [4, 5, 5, 5, 5, 5]
    assert s.points[0] == 3 and s.bonus[0][W] == 3 and s.bought[0] == [card] and s.board[8] != card


def test_buying_a_reserved_card():
    s = g.State(1)
    card = find(1, K, 1)                                                      # 4 blue
    s.hand[0] = [(find(3), True), (card, False)]
    give(s, 0, [0, 4, 0, 0, 0, 0])
    board = list(s.board)
    act(s, g.BUY + g.N_BOARD + 1)
    assert s.bought[0] == [card] and s.hand[0] == [(find(3), True)] and s.board == board


def test_paying_with_more_gold_than_needed():
    s = g.State(1)
    card = find(1, K, 1)
    s.board[0] = card
    give(s, 0, [0, 3, 0, 0, 0, 3])
    a = g.BUY_CHOOSE
    assert g.BUY in s.legal() and a in s.legal()
    act(s, a)
    assert s.phase == g.PAY and s.turn == 0 and s.board[0] == card
    assert s.legal() == [g.SWAP + U, g.PAID]
    act(s, g.SWAP + U)
    act(s, g.SWAP + U)
    assert s.legal() == [g.PAID]                                              # no more gold
    act(s, g.PAID)
    assert s.tokens[0] == [0, 2, 0, 0, 0, 0] and s.bank[g.GOLD] == 5 and s.bought[0] == [card] and s.turn == 1
    give(s, 1, [0, 1, 0, 0, 0, 0])                                            # nothing to choose without spare gold
    s.board[0] = card
    s.bonus[1][U] = 3
    assert g.BUY in s.legal() and a not in s.legal()


def test_nobles_visit_one_at_a_time():
    s = g.State(1)
    s.nobles = [g.NOBLES.index((4, 4, 0, 0, 0)), g.NOBLES.index((3, 3, 3, 0, 0)), g.NOBLES.index((0, 0, 0, 4, 4)), None]
    s.bonus[0] = [4, 4, 3, 0, 0]
    act(s, take(W, U, G))
    assert s.phase == g.NOBLE and s.turn == 0 and s.legal() == [g.VISIT, g.VISIT + 1]
    act(s, g.VISIT + 1)
    assert s.points[0] == 3 and s.nobles[1] is None and s.turn == 1
    s.bonus[1] = [0, 0, 0, 4, 4]                                              # only one: no choice to make
    act(s, take(W, U, G))
    assert s.points[1] == 3 and s.nobles[2:] == [None, None] and s.turn == 2
    act(s, take(R, K, G))
    act(s, take(R, K, W))                                                     # the other one comes a turn later
    assert s.points[0] == 6 and s.turn == 1


def test_the_round_is_played_out():
    s = g.State(1)
    s.points = [0, 14, 0]
    act(s, take(W, U, G))
    s.board[0] = find(1, points=1)
    s.bonus[1] = [4] * 5
    s.nobles = [None] * 4
    act(s, g.BUY)
    assert s.points[1] == 15 and s.last_round and not s.done and s.turn == 2
    act(s, take(W, U, G))
    assert s.done and s.legal() == [] and s.to_act() == []
    with pytest.raises(ValueError):
        s.step({0: 0})


def test_fewer_cards_win_a_tie():
    s = g.State(1)
    s.points = [16, 16, 16]
    s.bought = [[1, 2, 3], [4, 5], [6, 7]]
    assert s.rank_keys()[1] == s.rank_keys()[2] == max(s.rank_keys()) > s.rank_keys()[0]
    env = make_env(GAME)
    env.reset(1)
    env.state = s
    r = env.rewards()
    assert r[1] == r[2] == pytest.approx(.5) and r[0] == -1


def test_a_seat_that_can_do_nothing_passes():
    s = g.State(1)
    s.bank = [0] * 6
    for p in range(3):
        s.hand[p] = [(find(3, points=5), True)] * 3
    s.board = [find(3, points=5)] * g.N_BOARD
    for _ in range(3):
        assert s.legal() == [g.PASS] and not s.done
        act(s, g.PASS)
    assert s.done


def test_illegal_moves_are_refused():
    s = g.State(1)
    for bad in ({0: g.PASS}, {1: 0}, {0: 0, 1: 0}, {}, {0: g.BUY}, {0: g.N_ACTIONS}):
        with pytest.raises(ValueError):
            s.step(bad)


@pytest.mark.parametrize("n", [2, 3, 4])
def test_nothing_gets_lost(n):
    """Gems, cards, nobles and points add up at every step of random games."""
    for seed in range(8):
        s, rng = g.State(seed, n), random.Random(seed)
        while not s.done:
            for c in range(6):
                assert s.bank[c] + sum(t[c] for t in s.tokens) == (g.GEMS[n] if c < 5 else 5) and s.bank[c] >= 0
            cards = [c for d in s.decks for c in d] + [c for c in s.board if c is not None]
            for p in range(n):
                cards += s.bought[p] + [c for c, _ in s.hand[p]]
                assert min(s.tokens[p]) >= 0 and len(s.hand[p]) <= 3
                assert s.phase == g.RETURN and p == s.turn or sum(s.tokens[p]) <= 10
                assert s.bonus[p] == [sum(g.CARDS[c].color == k for c in s.bought[p]) for k in range(5)]
                assert s.points[p] == sum(g.CARDS[c].points for c in s.bought[p]) + 3 * len(s.visits[p])
            assert sorted(cards) == list(range(90))
            assert sum(map(len, s.visits)) + sum(k is not None for k in s.nobles) == n + 1
            legal = s.legal()
            assert legal and len(set(legal)) == len(legal)
            act(s, rng.choice(legal))
        assert max(s.points) >= 15 and s.turn == 0


# --------------------------------------------------------------------------- #
# Environment
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("n", (2, 3, 4))
def test_env_contract(n):
    assert GAME in available_envs() and make_env(GAME).spec.n_players == 3
    env = make_env(GAME, n_players=n)
    assert isinstance(env, GameEnv)
    assert (env.spec.obs_dim, env.spec.action_dim, env.spec.n_players) == (LAYOUTS[n].dim, g.N_ACTIONS, n)
    with pytest.raises(ValueError):
        make_env(GAME, n_players=5)
    for seed in range(4):
        random_rollout(env, seed)
        r = env.rewards()
        assert env.state.rank_keys()[int(np.argmax(r))] == max(env.state.rank_keys())


@pytest.mark.parametrize("n", (2, 3, 4))
def test_observations_hide_what_a_seat_cannot_know(n):
    """Shuffling the decks and the cards others drew from them changes nothing."""
    rng, hidden = random.Random(2), 0
    for i, env in enumerate(positions(8, seed=3, n=n)):
        if i % 5:
            continue
        for p in range(n):
            before = env.observe(p).copy()
            assert np.isfinite(before).all() and abs(before).max() <= 3
            real, t = env.state, env.state.copy()
            for lv in range(3):
                spots = [(q, j) for q in range(n) if q != p for j, (c, seen) in enumerate(t.hand[q])
                         if not seen and g.CARDS[c].level == lv]
                hidden += len(spots)
                pool = t.decks[lv] + [t.hand[q][j][0] for q, j in spots]
                rng.shuffle(pool)
                for q, j in spots:
                    t.hand[q][j] = (pool.pop(), False)
                t.decks[lv] = pool
            env.state = t
            assert np.array_equal(before, env.observe(p))
            env.state = real
    assert hidden > 20


@pytest.mark.parametrize("n", (2, 3, 4))
def test_observation_says_what_the_state_says(n):
    layout = LAYOUTS[n]
    for i, env in enumerate(positions(4, seed=8, bot="planner", n=n)):
        s = env.state
        for p in range(n) if i % 4 == 0 else ():
            part = lambda k: env.observe(p)[layout.at[k]]                    # noqa: E731, B023
            assert (part("me.gems") * 5).round().tolist() == s.tokens[p]
            others = [(who, (p + k) % n) for k, who in enumerate(layout.seats) if k]
            for who, q in others:
                assert (part(f"{who}.bonus") * 5).round().tolist() == s.bonus[q]
                assert part(f"{who}.points")[0] == pytest.approx(s.points[q] / 15)
            assert part("nobles").reshape(n + 1, -1)[:, 0].tolist() == [k is not None for k in s.nobles]
            board = part("board").reshape(g.N_BOARD, -1)
            for place, card in enumerate(s.board):
                assert board[place, 0] == (card is not None)
                can = card is not None and s.payment(p, card) is not None
                assert board[place, -n] == can                                # the last ones: can buy, how far others are
                for k, (_, q) in enumerate(others, 1 - n):
                    assert (board[place, k] == 0) == (card is None or s.payment(q, card) is not None)


def test_a_log_replays_the_same_game():
    env = make_env(GAME)
    random_rollout(env, 11)
    log = json.loads(json.dumps(env.export_log(players=["a", "b", "c"])))
    again = make_env(GAME)
    again.reset(log["seed"])
    for p, a in log["actions"]:
        again.step({p: a})
    assert again.done and again.score_breakdown() == log["final"]


def test_copies_do_not_share_state():
    whole = lambda s: json.dumps({**s.__dict__, "last": None})                # noqa: E731
    for i, env in enumerate(positions(2, seed=9)):
        if i % 25:
            continue
        before, t, rng = whole(env.state), env.state.copy(), random.Random(0)
        while not t.done:
            act(t, rng.choice(t.legal()))
        assert whole(env.state) == before


def test_bots_beat_the_ones_below_them():
    env, rng = make_env(GAME), random.Random(0)
    for name, others, least in (("planner", "shopper", .5), ("shopper", "random", .8)):
        bots, won = [env.scripted(name), env.scripted(others), env.scripted(others)], 0
        for i in range(60):
            env.reset(i)
            while not env.done:
                env.step({p: bots[(p + i) % 3](env, p, rng) for p in env.to_act()})
            keys = env.state.rank_keys()
            won += keys[-i % 3] == max(keys)
        assert won >= least * 60, name


# --------------------------------------------------------------------------- #
# The site
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("n", (2, 3, 4))
def test_play_views_keep_secrets(n):
    secrets = 0
    for i, env in enumerate(positions(8, seed=4, n=n)):
        s = env.state
        if i % 4:
            continue
        for seat in (*range(n), None):
            v = json.loads(json.dumps(PLUGIN.play_view(env, seat, None, 0)))
            assert v["you"] == seat and ("legal" in v) == (seat in s.to_act())
            for p, pl in enumerate(v["players"]):
                for h, (card, seen) in zip(pl["hand"], s.hand[p]):
                    assert h["card"] == (card if seen or p == seat else None)
                    secrets += h["card"] is None
            if seat in s.to_act():
                assert [m["index"] for m in v["legal"]] == np.flatnonzero(env.legal_mask(seat)).tolist()
            told = PLUGIN.play_events(0, env, seat)
            for e, text in zip(env.events[-1] if env.events else [], told):
                if e["kind"] == "reserve" and not e["seen"]:
                    assert ("level" in text) and (" card (" in text) == (e["p"] == seat), text
    assert secrets > 20


@pytest.mark.parametrize("n", (2, 3, 4))
def test_replay_views_and_final_table(tmp_path, n):
    env = make_env(GAME, n_players=n)
    env.reset(23)
    rng, notes, i = np.random.default_rng(3), {}, 0
    while not env.done:
        (p,) = env.to_act()
        legal = np.flatnonzero(env.legal_mask(p))
        notes[i] = {p: {"probs": {int(a): 1 / len(legal) for a in legal}, "value": 0.1}}
        env.step({p: int(rng.choice(legal))})
        i += 1
    path = tmp_path / "g.json"
    path.write_text(json.dumps(env.export_log(annotations=notes, players=["Ann", "Bo", "Cy", "Di"][:n])))
    assert table_size(json.loads(path.read_text()), 3) == n      # so its analysis asks the right bot
    log = PLUGIN.load_log(path)
    views = json.loads(json.dumps(PLUGIN.views(log)))
    assert [v["step"] for v in views] == list(range(i + 1))
    assert [v["marker"] for v in views if "marker" in v] == ["Start", "Last round", "End"]
    rows = PLUGIN.annotations(log)
    assert set(rows) == set(range(i))
    for step, (row,) in rows.items():
        (chosen,) = [m for m in row["moves"] if m["chosen"]]
        assert views[step]["next"][str(row["seat"])]["index"] == chosen["action"]
        assert len({m["label"] for m in row["moves"]}) == len(row["moves"])   # every move has its own name
    final = PLUGIN.final(log)
    totals = next(r for r in final["rows"] if r.get("total"))["values"]
    assert totals == env.state.points and totals[final["placing"][0]] == max(totals)
    assert PLUGIN.meta(log)["winner"].endswith(f"({max(totals)})")
    PLUGIN.rename(log, ["Guest", "Bo", "Cy", "Di"][:n])
    assert "Ann" not in json.dumps([PLUGIN.views(log), PLUGIN.meta(log), PLUGIN.context(log)])


# the trained bot for each number of players, and how often it must beat planners in 30 games
TRAINED = {2: ("splendor-2p-v1", 18), 3: ("splendor-v2", 15), 4: ("splendor-4p-v1", 12)}


@pytest.mark.parametrize("n", TRAINED)
def test_a_game_through_the_play_api(tmp_path, n):
    root = Path(__file__).resolve().parent.parent
    client = TestClient(create_app(tmp_path, runs_dir=root / "models", samples_dir=root / "samples"))
    assert {"name": GAME, "title": "Splendor", "n_players": 3, "player_counts": [2, 3, 4]} in client.get("/api/play/games").json()
    bots = client.get(f"/api/play/bots?game={GAME}&players={n}").json()
    assert bots[0]["id"] == f"agent:{TRAINED[n][0]}/latest.npz"          # the trained bot is offered first
    game = client.post("/api/play/new", json={"game": GAME, "seats": [
        {"kind": "human", "name": "Ann"}, {"kind": "bot", "bot": bots[0]["id"]}, *[{"kind": "bot", "bot": "planner"}] * (n - 2)]}).json()
    head, rng = {"X-Play-Token": game["token"]}, random.Random(1)
    while not game["done"]:
        view = client.get(f"/api/play/{game['id']}/view?seat=0", headers=head).json()["view"]
        move = rng.choice(view["legal"])["index"]
        game = client.post(f"/api/play/{game['id']}/act", headers=head, json={"seat": 0, "action_index": move}).json()
    assert len(game["final"]["placing"]) == n
    assert client.get(f"/api/logs/{game['log_path']}").json()["game"] == GAME
    assert client.get(f"/rules/{GAME}").status_code == client.get(f"/games/{GAME}").status_code == 200
    about = next(x for x in client.get("/api/games").json() if x["name"] == GAME)["about"]
    assert client.get(about["image"]).headers["content-type"] == "image/jpeg"
    sample = client.get(f"/api/logs/{about['sample']}").json()       # what the home page plays, with the bot's odds
    assert sample["game"] == GAME and len(sample["annotations"]) > 80


@pytest.mark.parametrize("n", TRAINED)
def test_the_trained_bot_beats_the_scripted_ones(n):
    from tabletop_rl.rl.agents import PolicyAgent, load_npz
    params, meta = load_npz(Path(__file__).resolve().parent.parent / "models" / TRAINED[n][0] / "latest.npz")
    assert meta["game"] == GAME and (n != 3 or meta["total_games"] == PLUGIN.about["bot"]["trained_games"])
    bot, env, rng, first = PolicyAgent(params), make_env(GAME, n_players=n), random.Random(0), 0
    for seed in range(30):
        env.reset(seed)
        while not env.done:
            p, = env.to_act()
            env.step({p: bot.act(env, p, rng) if p == seed % n else env.scripted("planner")(env, p, rng)})
        keys = env.state.rank_keys()
        first += keys[seed % n] == max(keys)
    assert first >= TRAINED[n][1]


def test_a_head_start_from_a_scripted_bot(tmp_path):
    """``rl/clone.py``: the bot's moves are recorded legally, and the trainer can start from the result."""
    torch = pytest.importorskip("torch")
    from tabletop_rl.rl import clone
    from tabletop_rl.rl.policy import PolicyNet
    obs, masks, acts, results = clone.play((GAME, "planner", range(3)))
    legal = np.unpackbits(masks, axis=1, count=g.N_ACTIONS).astype(bool)
    assert len(obs) == len(acts) == len(results) > 100 and obs.shape[1] == OBS_DIM
    assert legal[np.arange(len(acts)), acts].all()
    out = tmp_path / "c.pt"
    clone.main(["--game", GAME, "--bot", "planner", "--out", str(out), "--games", "8", "--chunk", "8",
                "--epochs", "1", "--workers", "1", "--hidden", "16"])
    net = PolicyNet(OBS_DIM, g.N_ACTIONS, [16], 0)
    net.load_state_dict(torch.load(out, weights_only=False)["model"])
