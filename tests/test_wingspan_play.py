"""Wingspan at the table: what each seat is shown, events, replays, undo and
answers sent in advance."""

from __future__ import annotations

import itertools
import json
import random
import re
from pathlib import Path

import numpy as np
import pytest

wc = pytest.importorskip(
    "wingspan_core", reason="wingspan_core is not built (see rust/wingspan_core/README.md)")
pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

from tabletop_rl.games.wingspan import PLUGIN  # noqa: E402
from tabletop_rl.games.wingspan.analysis import Analyst, candidates  # noqa: E402
from tabletop_rl.games.wingspan.env import ACTIONS, WingspanEnv, env_spec, replay  # noqa: E402
from tabletop_rl.games.wingspan.replay_plugin import ALL, BIRDS, BONUS, answer_label, bonus_progress, goal_count  # noqa: E402
from tabletop_rl.ui.app import create_app  # noqa: E402

GAMES = 6
# who sits at the tables tried: two players' most, and one of each bigger size
TABLES = [(seed, ("greedy", "random")) for seed in range(GAMES)] + [
    (31, ("greedy", "random", "eggs")), (41, ("random", "greedy", "random", "eggs")),
    (51, ("greedy", "random", "random", "eggs", "greedy"))]


def play(seed: int, bots=("greedy", "random"), strong=False):
    """(env, prev snapshot, step) at every decision of a game, the end included."""
    env = WingspanEnv(strong, n_players=len(bots))
    env.reset(seed)
    rng = random.Random(seed)
    prev, step = None, 0
    yield env, prev, step
    while not env.done:
        prev = PLUGIN.play_snapshot(env)
        env.step({p: env.scripted(bots[p])(env, p, rng) for p in env.to_act()})
        step += 1
        yield env, prev, step


class Swapped:
    """An env showing another deal of the same position."""

    def __init__(self, env, game):
        self.game, self.done, self.to_act = game, env.done, game.to_act
        self.observe = game.observe
        self.last = env.last


@pytest.mark.parametrize("seed, bots", TABLES)
def test_a_view_holds_nothing_the_seat_may_not_know(seed, bots):
    """Deal again everything a seat can't see: its view must not change."""
    for env, _, step in play(seed, bots):
        if env.done:
            break
        for seat in range(len(bots)):
            mine = PLUGIN.play_view(env, seat, None, step)
            other = PLUGIN.play_view(Swapped(env, env.game.redeal(seat, step * 7 + seed)), seat, None, step)
            assert mine == other
            for them in mine["players"][:seat] + mine["players"][seat + 1:]:
                assert them["hand"] is None and them["bonus"] is None and them["score"]["bonus_cards"] is None
                assert them["dealt"] is None and them["dealt_bonus"] is None
        watching = PLUGIN.play_view(env, None, None, step)
        assert watching["ask"] is None and all(p["hand"] is None and p["bonus"] is None for p in watching["players"])


@pytest.mark.parametrize("seed, bots", TABLES)
def test_events_name_no_hidden_card(seed, bots):
    for env, prev, step in play(seed, bots):
        if prev is None:
            continue
        s = json.loads(env.game.state())
        for seat in (*range(len(bots)), None):
            text = " | ".join(PLUGIN.play_events(prev, env, seat))
            for p in set(range(len(bots))) - {seat}:
                hidden = (set(s["players"][p]["hand"]) | set(s["players"][p]["tucked_hand"])) - set(s["players"][p]["shown"])
                # a card may have a longer name that holds a shorter one
                public = " | ".join(BIRDS[b]["name"] for b in BIRDS if b not in hidden)
                assert not [b for b in hidden if BIRDS[b]["name"] in text and BIRDS[b]["name"] not in public]


@pytest.mark.parametrize("seed, bots", [(2, ("greedy", "random")), TABLES[-1]])
def test_what_led_to_a_position_names_no_hidden_card(seed, bots):
    """The cause of a step: the same for everyone, and a bird only if it is on a mat."""
    kinds = set()
    for env, prev, step in play(seed, bots):
        causes = [PLUGIN.play_view(env, seat, prev, step)["cause"] for seat in (*range(len(bots)), None)]
        assert all(c == causes[0] for c in causes)
        c = causes[0]
        if prev is None or prev["setup"]:
            assert c is None
            continue
        assert c["seat"] in prev["asked"] and not c.get("answer", "").startswith(("bird", "food", "bonus"))
        kinds.add(c["kind"])
        if "bird" in c:
            h, _, col = c["place"].partition(":")
            assert prev["players"][c["owner"]]["board"][h][int(col)]["bird"] == c["bird"]
    assert {"turn", "take_die"} <= kinds


@pytest.mark.parametrize("seed, bots", [(s, ("greedy", "eggs")) for s in range(GAMES)] + TABLES[GAMES:])
def test_counts_agree_with_the_engine(seed, bots):
    before = None
    for env, prev, _ in play(seed, bots, strong=bool(seed % 2)):
        s = json.loads(env.game.state())
        for p, x in enumerate(s["players"]):
            pts = sum(bonus_progress(b, x["board"], len(x["hand"]))[1] for b in x["bonus"])
            assert pts == env.game.scores()[p]["bonus_cards"]
        for r in range(4):         # a goal scored in this step
            if before and s["round"] > before["round"] == r + 1:
                n = [goal_count(s["goals"][r], x["board"]) for x in s["players"]]
                pts = [x["goal_points"][r] for x in s["players"]]
                for (a, x), (b, y) in itertools.combinations(zip(n, pts), 2):
                    # equal counts share; places without points can't tell counts apart
                    assert (a != b or x == y) and (a <= b or x > y or x == y == 0) and (a >= b or x < y or x == y == 0)
        before = s


def test_every_bonus_card_counts_as_the_engine_does():
    birds = [b for b in BIRDS if "optional" not in BIRDS[b]["tags"]]
    rng = random.Random(5)
    for card in BONUS:
        for _ in range(12):
            some, board = iter(rng.sample(birds, 15)), {}
            for h in ("forest", "grassland", "wetland"):
                board[h] = [{"bird": b, "eggs": rng.randint(0, BIRDS[b]["eggs"]), "cached": 0, "tucked": 0}
                            for b in (next(some) for _ in range(rng.randint(0, 5)))]
            g = wc.Game.from_state(json.dumps({"players": [{"board": board, "bonus": [card]}, {}]}))
            hand = len(json.loads(g.state())["players"][0]["hand"])
            assert bonus_progress(card, board, hand)[1] == g.scores()[0]["bonus_cards"], card


@pytest.mark.parametrize("seed, bots", [(11, ("greedy", "random")), *TABLES[GAMES:]])
def test_replay_views_and_score_table(seed, bots):
    for env, _, _ in play(seed, bots):
        pass
    log = json.loads(json.dumps(env.export_log(players=list("ABCDE"[:len(bots)]))))
    views = PLUGIN.views(log)
    assert len(views) == len(log["actions"]) + 1
    assert [v["marker"] for v in views if v.get("marker")] == ["Setup", "Round 1", "Round 2", "Round 3", "Round 4", "End"]
    for v, step in zip(views, log["actions"]):
        assert v["ask"]["chosen"] in [o[0] for o in v["ask"]["options"]] and v["ask"]["chosen"] in [a for _, a in step]
    assert views[-1]["over"] and views[-1]["ask"] is None
    json.dumps(views)
    final = PLUGIN.final(log)
    total = next(r for r in final["rows"] if r["label"] == "Total")["values"]
    assert total == [s["total"] for s in env.game.scores()] == [p["score"]["total"] for p in views[-1]["players"]]
    assert final["placing"][0] in env.game.winners() and sorted(final["placing"]) == list(range(len(bots)))
    assert [total[p] for p in final["placing"]] == sorted(total, reverse=True)
    place = next(r for r in final["rows"] if r["label"] == "Place")["values"]
    assert [p for p, x in enumerate(place) if x == "1st"] == sorted(env.game.winners())
    assert PLUGIN.meta(log)["winner"]


def test_who_goes_first_is_asked_by_seat():
    assert [answer_label(a, None, 3, 4) for a in ("me_first", "opponent_first", "opponent2_first", "opponent3_first")] == [
        "P4 goes first", "P1 goes first", "P2 goes first", "P3 goes first"]
    assert answer_label("opponent_first") == "My opponent goes first"


def test_every_question_has_words_and_plays_are_right():
    seen = set()
    for seed in range(30):
        for env, _, step in play(seed, ("random", "random"), strong=True):
            for seat in env.to_act():
                ask = PLUGIN.play_view(env, seat, None, step)["ask"]
                seen.add(ask["kind"])
                assert ask["text"] and all(label for _, _, label in ask["options"])
                legal = env.game.legal(seat)
                assert [a for _, a, _ in ask["options"]] == legal
                for bird, homes in ask.get("plays", {}).items():
                    g = env.game.copy()
                    g.apply(f"bird:{bird}", seat)
                    d = g.current(seat)
                    asked = d and d["kind"] == "habitat" and d["bird"] == bird
                    assert homes and (len(homes) > 1) == bool(asked)
                    if asked:
                        assert g.legal(seat) == [f"habitat:{h}" for h in homes]
    from tabletop_rl.games.wingspan.env import DECISIONS
    assert set(DECISIONS) - seen <= {"draft_pick", "keep_bonus", "repeat"}, "questions never met"


# --------------------------------------------------------------------------- #
# Over HTTP
# --------------------------------------------------------------------------- #
@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setattr("tabletop_rl.ui.play.random_seed", lambda: 4)      # one deal: nothing below is left to luck
    # entered: one event loop for all of a test's requests
    with TestClient(create_app(tmp_path / "logs", runs_dir=tmp_path / "runs")) as c:
        yield c


def new(client, *seats):
    r = client.post("/api/play/new", json={"game": "wingspan", "seats": list(seats)})
    assert r.status_code == 200, r.text
    d = r.json()
    return d, {"X-Play-Token": d["token"]}


ME, BOT = {"kind": "human", "name": "Me"}, {"kind": "bot", "bot": "greedy"}
at = ACTIONS.index


def ask_of(client, d, h, seat=0):
    return client.get(f"/api/play/{d['id']}/view?seat={seat}", headers=h).json()["view"]["ask"]


def set_up(client, d, h, seat=0, keep=2):
    """Setup as the table sends it: everything in one go."""
    v = client.get(f"/api/play/{d['id']}/view?seat={seat}", headers=h).json()["view"]["players"][seat]
    birds = [at(f"bird:{b}") for b in v["dealt"][:keep]]
    foods = [at(f"food:{f}") for f in ("fish", "fruit", "rodent", "seed", "invertebrate")[:keep]]
    acts = [*birds, at("done"), *foods, at(f"bonus:{v['dealt_bonus'][0]}")]
    r = client.post(f"/api/play/{d['id']}/act", json={"seat": seat, "action_index": acts[0], "then": acts[1:]}, headers=h)
    assert r.status_code == 200, r.text
    return r.json()


def test_a_new_game_offers_greedy_first_and_leaves_out_the_strong_birds(client):
    assert client.get("/api/play/bots?game=wingspan").json()[0]["id"] == "greedy"
    d, _ = new(client, ME, BOT)
    assert d["context"]["strong_birds"] is False


def test_the_strong_birds_can_be_switched_on(client):
    games = {g["name"]: g for g in client.get("/api/play/games").json()}
    (c,) = games["wingspan"]["choices"]
    assert c["option"] in PLUGIN.play_options and "choices" not in games["seven_wonders"]
    named = {b["name"] for b in BIRDS.values() if "optional" in b["tags"]}
    assert len(named) == 4 and all(n in c["hint"] for n in named)
    r = client.post("/api/play/new", json={"game": "wingspan", "seats": [ME, BOT], "options": {c["option"]: True}})
    assert r.json()["context"]["strong_birds"] is True
    for on in (True, False):
        room = client.post("/api/rooms", json={"game": "wingspan", "name": "Ann", "options": {c["option"]: on}}).json()
        assert room["room"]["chosen"] == ([c["on"]] if on else [])
        rid, host = room["room"]["id"], {"X-Host-Token": room["host_token"]}
        assert client.post(f"/api/rooms/{rid}/seats/1", json={"kind": "bot", "bot": "greedy"}, headers=host).status_code == 200
        started = client.post(f"/api/rooms/{rid}/start", headers=host)
        assert started.status_code == 200, started.text
        assert client.get(f"/api/rooms/{rid}").json()["context"]["strong_birds"] is on


def test_the_rules_link_goes_to_the_publisher(client):
    games = {g["name"]: g for g in client.get("/api/games").json()}
    assert games["wingspan"]["rules"].startswith("https://stonemaiergames.com/")
    assert games["seven_wonders"]["rules"] == "/rules/seven_wonders"


MODELS = Path(__file__).resolve().parents[1] / "models"
AGENT = "agent:wingspan-v1/latest.npz"


def test_the_trained_bot_is_offered_first_and_reviews_a_game_with_undos(tmp_path, monkeypatch):
    monkeypatch.setattr("tabletop_rl.ui.play.random_seed", lambda: 4)      # one deal: the margin below isn't left to luck
    with TestClient(create_app(tmp_path / "logs", runs_dir=MODELS)) as client:
        bots = client.get("/api/play/bots?game=wingspan").json()
        assert [b["id"] for b in bots][:2] == [AGENT, "greedy"]
        assert AGENT not in [b["id"] for b in client.get("/api/play/bots?game=seven_wonders").json()]
        d, h = new(client, ME, {"kind": "bot", "bot": AGENT})
        url = f"/api/play/{d['id']}"
        st, rng, undone = set_up(client, d, h), random.Random(4), 0
        while not st["done"]:
            assert st["reviewed"] == []
            act = rng.choice(ask_of(client, d, h)["options"])[0]
            st = client.post(f"{url}/act", json={"seat": 0, "action_index": act}, headers=h).json()
            if st["undo"] == 0 and rng.random() < 0.3:
                st = client.post(f"{url}/undo", json={"seat": 0}, headers=h).json()
                undone += 1
        assert undone and st["reviewed"] == [0]
        got = client.get(f"/api/logs/{st['log_path']}").json()
    log = json.loads((tmp_path / "logs" / st["log_path"]).read_text(encoding="utf-8"))
    mine = [i for i, step in enumerate(log["actions"]) if any(p == 0 for p, _ in step)]
    assert log["review"] == {"by": AGENT, "steps": {"0": mine}}
    rows = [r for per in got["annotations"].values() for r in per]
    assert len(rows) == sum(len(step) for step in log["actions"])
    assert all(sum(m["chosen"] for m in r["moves"]) == 1 for r in rows)
    scores = [s["total"] for s in log["final"]["scores"]]
    assert scores[1] > scores[0] + 20          # against random moves


@pytest.mark.parametrize("n", [3, 4, 5])
def test_each_number_of_players_has_its_own_bot(tmp_path, n):
    from tabletop_rl.ui.plugins import Registry, discover
    from tabletop_rl.ui.play import PlayManager
    play_ = PlayManager(Registry(discover()), tmp_path / "logs", MODELS)
    bots = play_.bots("wingspan", n)
    assert [b["id"] for b in bots if b["kind"] == "agent"] == [bots[0]["id"]] == [f"agent:wingspan-{n}p-v1/latest.npz"]
    s = play_.new("wingspan", [{"kind": "bot", "bot": bots[0]["id"]}, *[{"kind": "bot", "bot": "greedy"}] * (n - 1)], seed=n)
    assert s.env.done and len(s.final["placing"]) == n and s.annotations


def test_setup_in_one_go(client):
    d, h = new(client, ME, BOT)
    st = set_up(client, d, h)
    v = client.get(f"/api/play/{d['id']}/view?seat=0", headers=h).json()["view"]
    assert not v["setup"] and st["waiting"] == [0]
    assert len(v["players"][0]["hand"]) >= 2 and v["players"][0]["bonus_n"] == 1


def test_two_people_set_up_without_waiting_for_each_question(client):
    d, h = new(client, ME, {"kind": "human", "name": "You"})
    assert set_up(client, d, h, 0)["waiting"] == [1]
    st = set_up(client, d, h, 1, keep=4)
    assert len(st["waiting"]) == 1
    assert not client.get(f"/api/play/{d['id']}/view?seat=0", headers=h).json()["view"]["setup"]


def test_the_moves_a_seat_missed_come_as_it_would_have_seen_them(tmp_path):
    from tabletop_rl.ui.play import TRAIL, PlayManager
    from tabletop_rl.ui.plugins import Registry, discover

    play_ = PlayManager(Registry(discover()), tmp_path / "logs", MODELS)
    s = play_.new("wingspan", [ME, {"kind": "human", "name": "You"}], seed=3)
    rng, seen = random.Random(1), {0: {}, 1: {}, None: {}}
    while not s.env.done:
        for p in seen:
            seen[p][s.step] = {**play_.view(s, p)["view"], "ask": None}
        since = max(0, s.step - rng.randint(0, 12))
        for p, views in seen.items():
            assert play_.view(s, p, since)["steps"] == [views[i] for i in range(since, s.step)]
        for seat in s.env.to_act():
            if seat not in s.chosen:
                play_.act(s, seat, rng.choice([o[0] for o in play_.view(s, seat)["view"]["ask"]["options"]]))
                if s.undos and rng.random() < 0.3:
                    play_.undo(s, seat)
                    break
    assert "steps" not in play_.view(s, 0) and play_.view(s, 0, s.step)["steps"] == []
    assert len(play_.view(s, 0, 0)["steps"]) == TRAIL


def test_a_bots_turn_is_sent_move_by_move(client):
    d, h = new(client, ME, BOT)
    url, st, rng, most = f"/api/play/{d['id']}", set_up(client, d, h), random.Random(3), 0
    while not st["done"]:
        since = st["step"]
        act = rng.choice(ask_of(client, d, h)["options"])[0]
        st = client.post(f"{url}/act", json={"seat": 0, "action_index": act}, headers=h).json()
        got = client.get(f"{url}/view?seat=0&since={since}", headers=h).json()
        assert [v["step"] for v in got["steps"]] == list(range(since, st["step"]))
        assert all(v["players"][1]["hand"] is None and v["ask"] is None for v in got["steps"])
        most = max(most, len(got["steps"]))
    assert most > 4


def test_answers_in_advance_stop_at_one_that_is_not_legal(client, monkeypatch):
    monkeypatch.setattr("tabletop_rl.ui.play.random_seed", lambda: 4)      # one deal, where no bird of the bot's asks us for a die
    d, h = new(client, ME, BOT)
    set_up(client, d, h)
    r = client.post(f"/api/play/{d['id']}/act", headers=h,
                    json={"seat": 0, "action_index": at("lay_eggs"), "then": [at("yes"), at("gain_food")]})
    assert r.status_code == 200
    ask = ask_of(client, d, h)      # a turn with no eggs to lay is over; the next one is untouched
    assert ask["kind"] != "take_die"
    for bad in ("x", [True], [1.5], [0] * 33):
        r = client.post(f"/api/play/{d['id']}/act", json={"seat": 0, "action_index": 0, "then": bad}, headers=h)
        assert r.status_code == 400


def test_undo_until_something_is_revealed(client):
    seen = {"undone": 0, "refused": 0}
    for _ in range(12):
        d, h = new(client, ME, BOT)
        url = f"/api/play/{d['id']}"
        st = set_up(client, d, h)
        rng = random.Random(4)
        for _ in range(25):
            if st["done"]:
                break
            before = client.get(f"{url}/view?seat=0", headers=h).json()
            act = rng.choice(before["view"]["ask"]["options"])[0]
            st = client.post(f"{url}/act", json={"seat": 0, "action_index": act}, headers=h).json()
            if st["undo"] == 0:
                assert client.post(f"{url}/undo", json={"seat": 0}).status_code == 403      # no token
                back = client.post(f"{url}/undo", json={"seat": 0}, headers=h).json()
                after = client.get(f"{url}/view?seat=0", headers=h).json()
                assert after["view"] == before["view"] and after["history"] == before["history"]
                assert back["step"] == before["status"]["step"]
                seen["undone"] += 1
                st = client.post(f"{url}/act", json={"seat": 0, "action_index": act}, headers=h).json()
            else:
                assert client.post(f"{url}/undo", json={"seat": 0}, headers=h).status_code == 409
                seen["refused"] += 1
    assert min(seen.values()) > 10, seen


def test_a_card_from_the_deck_can_not_be_put_back():
    env = WingspanEnv(False)
    env.reset(1)
    rng = random.Random(0)
    drawn = 0
    while not env.done:
        for p in env.to_act()[:1]:
            deck = len(json.loads(env.game.state())["deck"])
            point = env.undo_point(p)
        env.step({p: env.scripted("random")(env, p, rng) for p in env.to_act()})
        if len(json.loads(env.game.state())["deck"]) != deck:
            assert not env.can_undo(point)
            drawn += 1
    assert drawn > 10


def test_a_finished_game_with_undos_replays_to_the_same_score(client, tmp_path):
    d, h = new(client, ME, BOT)
    url = f"/api/play/{d['id']}"
    st, rng = set_up(client, d, h), random.Random(9)
    while not st["done"]:
        act = rng.choice(ask_of(client, d, h)["options"])[0]
        st = client.post(f"{url}/act", json={"seat": 0, "action_index": act}, headers=h).json()
        if st["undo"] == 0 and rng.random() < 0.3:
            st = client.post(f"{url}/undo", json={"seat": 0}, headers=h).json()
    log = json.loads((tmp_path / "logs" / st["log_path"]).read_text(encoding="utf-8"))
    env = replay(log)
    assert env.done and env.game.scores() == log["final"]["scores"]
    got = client.get(f"/api/logs/{st['log_path']}").json()
    assert got["renderer"] == "/static/games/wingspan.js" and len(got["views"]) == len(log["actions"]) + 1


def test_undo_in_a_room(client):
    room = client.post("/api/rooms", json={"game": "wingspan", "name": "Ann"}).json()
    rid, host = room["room"]["id"], {"X-Host-Token": room["host_token"]}
    seat = {"X-Seat-Token": room["seat_token"]}
    client.post(f"/api/rooms/{rid}/seats/1", json={"kind": "bot", "bot": "greedy"}, headers=host)
    assert client.post(f"/api/rooms/{rid}/start", json={}, headers=host).status_code == 200
    view = lambda: client.get(f"/api/rooms/{rid}/view", headers=seat).json()  # noqa: E731
    rng, undone = random.Random(2), 0
    for _ in range(80):
        v = view()
        if v["status"]["done"]:
            break
        act = rng.choice(v["view"]["ask"]["options"])[0]
        assert client.post(f"/api/rooms/{rid}/act", json={"action_index": act}, headers=seat).status_code == 200
        if view()["status"]["undo"] == 0:
            assert client.post(f"/api/rooms/{rid}/undo", headers=seat).status_code == 200
            assert view()["view"] == v["view"]
            undone += 1
            client.post(f"/api/rooms/{rid}/act", json={"action_index": act}, headers=seat)
    assert undone > 5


def test_views_for_a_spectator_match_no_seat():
    env, _, step = next(play(3))
    v = PLUGIN._view(PLUGIN.play_snapshot(env), ALL, None, step, {})
    assert v["players"][0]["dealt"] and v["asks"]


def test_a_game_with_undos_and_answers_in_advance_goes_on_after_a_restart(tmp_path):
    """``dump`` and ``restore`` (play.py) at every move, the setup of two people included."""
    from tabletop_rl.ui.play import PlayManager
    from tabletop_rl.ui.plugins import Registry, discover

    play_ = PlayManager(Registry(discover()), tmp_path / "logs", MODELS)
    again = lambda s: play_.restore(json.loads(json.dumps(play_.dump(s))))  # noqa: E731
    s = play_.new("wingspan", [ME, {"kind": "human", "name": "You"}], seed=3)
    for seat in (0, 1):
        v = PLUGIN.play_view(s.env, seat, None, 0)["players"][seat]
        acts = [at(f"bird:{v['dealt'][0]}"), at("done"), at("food:fish"), at(f"bonus:{v['dealt_bonus'][0]}")]
        play_.act(s, seat, acts[0], acts[1:], step=0)
        s = again(s)                # what seat 0 sent in advance is still to be given
    assert not play_.view(s, 0)["view"]["setup"]
    rng, undone = random.Random(1), 0
    while not s.env.done:
        (seat,) = s.env.to_act()
        act = rng.choice([o[0] for o in play_.view(s, seat)["view"]["ask"]["options"]])
        before = json.dumps([play_.view(s, p)["view"] for p in (0, 1)])
        play_.act(s, seat, act, step=s.step)
        if s.undos and rng.random() < 0.5:
            play_.undo(s, seat, step=s.step)
            undone += 1
            assert json.dumps([play_.view(s, p)["view"] for p in (0, 1)]) == before
        if not s.env.done and rng.random() < 0.3:
            views = [play_.view(s, p) for p in (0, 1)]
            s = again(s)
            now = [play_.view(s, p) for p in (0, 1)]
            assert [(v["view"], v["history"]) for v in now] == [(v["view"], v["history"]) for v in views]
    assert undone > 10


# ------------------------------------------------------------------ game reviews
def small_params(players: int) -> dict:
    """An untrained network: these tests are about the bookkeeping."""
    rng = np.random.default_rng(0)
    layer = lambda a, b: (rng.normal(0, .05, (a, b)).astype(np.float32), np.zeros(b, np.float32))  # noqa: E731
    spec = env_spec(players)
    return {"trunk": [layer(spec.obs_dim, 8)], "pi": layer(8, spec.action_dim), "v": layer(8, 1)}


@pytest.mark.parametrize("players", [2, 3, 5])
def test_win_chances_and_what_moves_cost(players):
    env = WingspanEnv(False, n_players=players)
    env.reset(4)
    rng, notes, steps, turns = random.Random(4), {}, [], 0
    while not env.done:
        i = len(env._actions)
        turns += i == 0 or env.game.current()["kind"] == "turn"
        if 0 in env.to_act() and i % 12 == 0:
            legal = np.flatnonzero(env.legal_mask(0))
            notes[i] = {0: {"probs": {int(a): 1 / len(legal) for a in legal[:3]}, "value": 0.0}}
            steps.append(i)
        env.step({p: env.scripted("random")(env, p, rng) for p in env.to_act()})
    log = env.export_log(annotations=notes)
    log["review"] = {"by": "x", "steps": {"0": steps}}
    raw, small = json.loads(json.dumps(log)), dict(rough=2, more=2, few=2, many=2)
    *_, (share, block) = Analyst(small_params(players), **small).run(raw)
    assert share == 1.0 and len(block["wins"]) == turns + 1
    assert all(sum(w) == pytest.approx(1, abs=1e-3) for w in block["wins"].values())
    assert np.argmax(block["wins"][str(len(raw["actions"]))]) in raw["final"]["winners"]
    assert block["moves"]
    for i, seats in block["moves"].items():
        played = dict(raw["actions"][int(i)])[0]
        assert str(played) in seats["0"] and min(x[1] for x in seats["0"].values()) == 0
    # going on from there does nothing twice
    *_, (_, again) = Analyst(small_params(players), seed=1, **small).run(raw, block)
    assert again == block


def test_an_answer_the_bot_would_give_is_not_tried():
    assert candidates(5, {5: 0.7, 6: 0.3}) == []
    assert candidates(6, {5: 0.7, 6: 0.3}) == [5, 6]
    assert candidates(9, {5: 0.96, 6: 0.04}) == [5, 9]
    assert candidates(5, {5: 1.0}) == []


def test_every_sound_has_its_recording():
    games = Path(__file__).parents[1] / "tabletop_rl/ui/static/games"
    listed = re.search(r"const NAMES = \[(.*?)\];", (games / "wingspan_sound.js").read_text(encoding="utf-8"), re.S)[1]
    assert set(re.findall(r'"(\w+)"', listed)) == {f.stem for f in (games / "wingspan_sounds").iterdir()}
