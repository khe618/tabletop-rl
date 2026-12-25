"""One game at several table sizes, over the API. Azul's rules take two to four; here
its environment offers all three, with scripted bots and a tiny agent for some."""

import json
import random

import numpy as np
import pytest

pytest.importorskip("fastapi")
pytest.importorskip("azul_core")
from fastapi.testclient import TestClient  # noqa: E402

from tabletop_rl.games.azul.env import AzulEnv  # noqa: E402
from tabletop_rl.rl.agents import save_npz  # noqa: E402
from tabletop_rl.rl.env import make_env, player_counts  # noqa: E402
from tabletop_rl.ui.app import create_app  # noqa: E402
from tabletop_rl.ui.play import bot_counts, table_size  # noqa: E402

FOUR, TWO = "agent:four/latest.npz", "agent:two/latest.npz"
SCRIPTED = AzulEnv.scripted_names[0]


def tiny(path, meta, n):
    spec = AzulEnv(n_players=n).spec
    zeros = lambda *shape: np.zeros(shape, np.float32)   # noqa: E731
    save_npz(path, {"trunk": [(zeros(spec.obs_dim, 4), zeros(4))], "pi": (zeros(4, spec.action_dim), zeros(spec.action_dim)),
                    "v": (zeros(4, 1), zeros(1))},
             {"game": "azul", "net": {"obs_dim": spec.obs_dim, "action_dim": spec.action_dim}, **meta})


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(AzulEnv, "player_counts", (2, 3, 4), raising=False)
    monkeypatch.setenv("LOOKAHEAD_SAMPLES", "0")
    tiny(tmp_path / "runs/two/latest.npz", {"env_kwargs": {}}, 2)
    tiny(tmp_path / "runs/four/latest.npz", {"env_kwargs": {"n_players": 4}}, 4)
    return TestClient(create_app(tmp_path / "logs", runs_dir=tmp_path / "runs"))


def bots(client, **kw):
    return [b["id"] for b in client.get("/api/play/bots", params={"game": "azul", **kw}).json() if b["kind"] == "agent"]


def test_counts_of_an_environment_and_a_checkpoint(monkeypatch):
    monkeypatch.setattr(AzulEnv, "player_counts", (4, 2), raising=False)
    assert player_counts(make_env("azul")) == (2, 4)
    assert player_counts(make_env("toy")) == (3,)
    assert bot_counts({}, 2) == (2,) and bot_counts({"env_kwargs": {"n_players": 4}}, 2) == (4,)
    assert bot_counts({"players": [2, 3], "env_kwargs": {"n_players": 2}}, 2) == (2, 3)
    assert table_size({"n_players": 4}, 2) == 4 and table_size({"seats": [{}] * 3}, 2) == 3
    assert table_size({"players": ["a"] * 4}, 2) == 4 and table_size({}, 2) == 2


def test_each_table_gets_the_bots_trained_for_it(client):
    game = next(g for g in client.get("/api/play/games").json() if g["name"] == "azul")
    assert game["n_players"] == 2 and game["player_counts"] == [2, 3, 4]
    about = {g["name"]: g["about"] for g in client.get("/api/games").json() if "about" in g}
    assert about["azul"]["players"] == "2–4 players" and about["carcassonne"]["players"] == "3 players"
    assert bots(client) == bots(client, players=2) == [TWO]
    assert bots(client, players=4) == [FOUR] and bots(client, players=3) == []
    for n in (1, 5):
        r = client.get("/api/play/bots", params={"game": "azul", "players": n})
        assert r.status_code == 400 and "2 or 3 or 4" in r.json()["detail"]


@pytest.mark.parametrize("n", [2, 3, 4])
def test_a_game_of_each_size_is_played_saved_and_reviewed(client, n):
    trained = {2: TWO, 4: FOUR}.get(n)
    seats = [{"kind": "human", "name": "Ann"}] + [{"kind": "bot", "bot": trained or SCRIPTED}] * (n - 1)
    r = client.post("/api/play/new", json={"game": "azul", "seats": seats})
    assert r.status_code == 200, r.text
    d, rng = r.json(), random.Random(1)
    env = client.app.state.play.sessions[d["id"]].env
    assert env.spec.n_players == n
    while not d["done"]:
        a = int(rng.choice(np.flatnonzero(env.legal_mask(0))))
        r = client.post(f"/api/play/{d['id']}/act", json={"seat": 0, "action_index": a}, headers={"X-Play-Token": d["token"]})
        d = {**d, **r.json()}
    raw = json.loads((client.app.state.store.root / d["log_path"]).read_text(encoding="utf-8"))
    assert raw["n_players"] == n and len(d["final"]["players"]) == n
    assert d["reviewed"] == ([0] if trained else [])        # nobody can review a size no bot knows
    page = client.get(f"/api/logs/{d['log_path']}").json()
    assert len(page["meta"]["players"]) == n and page["final"] == d["final"]


def test_wrong_tables_are_refused(client):
    def new(n, bot=SCRIPTED, **options):
        seats = [{"kind": "human"}] + [{"kind": "bot", "bot": bot}] * (n - 1)
        return client.post("/api/play/new", json={"game": "azul", "seats": seats, "options": options})
    assert new(5).status_code == 400
    assert new(3, n_players=4).status_code == 400           # the seats and the option disagree
    assert new(4, n_players=4).status_code == 200
    for bad in (True, "4", [4]):
        assert new(4, n_players=bad).status_code == 400
    r = new(3, FOUR)
    assert r.status_code == 400 and "plays with 4 players" in r.json()["detail"]


def test_a_host_changes_the_size_of_the_table(client):
    made = client.post("/api/rooms", json={"game": "azul", "name": "Ann", "options": {"n_players": 4}}).json()
    rid, host = made["room"]["id"], {"X-Host-Token": made["host_token"]}
    assert made["room"]["n_players"] == 4 and made["room"]["player_counts"] == [2, 3, 4]

    def resize(n):
        return client.post(f"/api/rooms/{rid}/options", json={"options": {"n_players": n}}, headers=host)

    def seat(i, **body):
        r = client.post(f"/api/rooms/{rid}/seats/{i}", json=body, headers=host)
        assert r.status_code == 200, r.text

    def names():
        return [s["name"] or s["kind"] for s in client.get(f"/api/rooms/{rid}").json()["seats"]]

    seat(1, kind="bot", bot=FOUR)
    bob = client.post(f"/api/rooms/{rid}/join", json={"seat": 3, "name": "Bob"}).json()["seat_token"]
    with client.websocket_connect(f"/ws/rooms/{rid}") as ws:
        ws.send_json({"type": "auth", "token": bob})
        ws.receive_json()
        # the open seat goes first; the bot can't play with three, so another takes over
        r = resize(3).json()
        assert [s["kind"] for s in r["seats"]] == ["human", "bot", "human"] and names()[2] == "Bob"
        assert r["seats"][1]["bot"] not in (FOUR, TWO) and r["options"] == {"n_players": 3}
        # then the bot; Bob keeps a seat, with his token and his connection
        r = resize(2).json()
        assert names() == ["Ann", "Bob"]
        mine = client.get(f"/api/rooms/{rid}", headers={"X-Seat-Token": bob}).json()
        assert mine["you"] == 1 and mine["seats"][1]["connected"]
        room = client.app.state.rooms.rooms[rid]
        assert [c.seat for c in room.conns.values()] == [1]
    assert resize(5).status_code == 400
    # options that don't mention the size leave it alone
    client.post(f"/api/rooms/{rid}/options", json={"options": {}}, headers=host)
    assert names() == ["Ann", "Bob"]
    assert resize(3).json()["n_players"] == 3
    client.post(f"/api/rooms/{rid}/join", json={"seat": 2, "name": "Cy"})
    r = resize(2)
    assert r.status_code == 409 and names() == ["Ann", "Bob", "Cy"]     # nobody is thrown out
    r = client.post(f"/api/rooms/{rid}/start", headers=host)
    assert r.status_code == 200 and len(r.json()["status"]["seats"]) == 3
    assert resize(4).status_code == 409


def test_bots_with_one_name_are_told_apart(client):
    bot = {"kind": "bot", "bot": SCRIPTED}
    seats = [{"kind": "human", "name": "Kim"}, {**bot, "name": "Bot"}, {**bot, "name": "Ada"}, {**bot, "name": "Bot"}]
    d = client.post("/api/play/new", json={"game": "azul", "seats": seats}).json()
    assert [s.name for s in client.app.state.play.sessions[d["id"]].seats] == ["Kim", "Bot 1", "Ada", "Bot 2"]
