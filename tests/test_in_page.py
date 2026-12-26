"""The bots' Python in a web page (``ui/browser.py``, ``ui/in_page.py``): the engines there are the
ones the server has, reviews can be shared out, and the server takes the result from players only."""

import json
import random
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

from tabletop_rl.rl.env import available_envs, game_attr, make_env, player_counts  # noqa: E402
from tabletop_rl.ui import browser  # noqa: E402
from tabletop_rl.ui.app import create_app  # noqa: E402
from tabletop_rl.ui.in_page import Bot, shown  # noqa: E402
from tabletop_rl.ui.play import PlayError  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
GAMES = [g for g in available_envs() if browser.engine(g)]

DIGEST = '''
import hashlib, random
import numpy as np
from tabletop_rl.rl.env import game_attr, make_env, player_counts

def seen(x):
    """Rounded: the last digit of a logarithm or a power differs between machines."""
    return (np.round(np.asarray(x, np.float64), 4) + 0.0).tobytes()

def digest(game):
    """Of random games at every size of table, as far as the players and the batched engine see them."""
    h = hashlib.sha256()
    for n in player_counts(make_env(game)):
        kw = {"n_players": n} if len(player_counts(make_env(game))) > 1 else {}
        env, rng = make_env(game, **kw), random.Random(n)
        env.reset(n)
        for _ in range(150):
            if env.done:
                break
            picks = {}
            for p in env.to_act():
                mask = np.asarray(env.legal_mask(p))
                h.update(seen(env.observe(p)) + mask.tobytes())
                picks[p] = int(rng.choice(np.flatnonzero(mask).tolist()))
            env.step(picks)
    many = game_attr(game, "VEC_ENV_FACTORY")
    if many:
        v = many(3, seed=5)
        v = getattr(v, "_v", v)
        for _ in range(100):
            e, s = v.to_act()
            if not len(e):
                break
            spec = make_env(game).spec
            o, m = np.empty((len(e), spec.obs_dim), np.float32), np.empty((len(e), spec.action_dim), bool)
            v.observe_into(o, e, s)
            v.masks_into(m, e, s)
            h.update(seen(o) + m.tobytes())
            v.step(e, s, np.array([rng.choice(np.flatnonzero(x).tolist()) for x in m]))
    return h.hexdigest()
'''


def test_every_engine_is_there():
    assert set(GAMES) == set(available_envs()) - {"toy"}


@pytest.mark.skipif(shutil.which("node") is None, reason="needs node")
def test_a_page_plays_the_same_games(tmp_path):
    """If this fails, an engine has changed since rust/browser/python/build.sh was run."""
    (tmp_path / "code.zip").write_bytes(browser.code()[0])
    (tmp_path / "digest.py").write_text(DIGEST + f"\n' '.join(digest(g) for g in {GAMES})\n", encoding="utf-8")
    out = subprocess.run(["node", ROOT / "tests/in_page.mjs", browser.FILES, tmp_path / "code.zip", tmp_path / "digest.py",
                          "dense_core", *map(browser.engine, GAMES)], capture_output=True, text=True, timeout=300)
    assert out.returncode == 0, out.stderr[-3000:]
    here: dict = {}
    exec(DIGEST, here)  # noqa: S102 - the same code on both sides
    assert dict(zip(GAMES, out.stdout.split())) == {g: here["digest"](g) for g in GAMES}


def finished(client, play, game="seven_wonders"):
    """A game of random moves by a person against the scripted bots."""
    n = make_env(game).spec.n_players
    s = play.new(game, [{"kind": "human"}] + [{"kind": "bot", "bot": make_env(game).scripted_names[0]}] * (n - 1), seed=11)
    rng = random.Random(3)
    while not s.env.done:
        play.act(s, 0, int(rng.choice(np.flatnonzero(s.env.legal_mask(0)))), reviews=True)
    return s


@pytest.fixture()
def site(tmp_path, monkeypatch):
    monkeypatch.setenv("LIVE_ANALYSIS", "1")
    monkeypatch.setenv("LOOKAHEAD_SAMPLES", "0")
    app = create_app(tmp_path, runs_dir=ROOT / "models")
    with TestClient(app) as c:
        yield c, app.state.play


def test_a_review_made_by_two_workers(site):
    c, play = site
    s = finished(c, play)
    assert not play.analyses._live and not play.analyses._queue and play.analyses._thread is None      # the page does it
    url = f"/api/analysis/{s.log_path}"
    got = c.get(url, params={"here": 1}).json()
    job = got["job"]
    assert got["state"] == "yours" and job["engines"] == ["wonders_core"]
    network, code = c.get(job["network"]), c.get(job["code"])
    assert network.status_code == code.status_code == 200 and "immutable" in network.headers["cache-control"]

    bot, log = Bot("seven_wonders", network.content), json.dumps(job["log"])
    kind = game_attr("seven_wonders", "ANALYSIS_FACTORY")
    quick = lambda params, pause, seed: kind(params, pause, seed, few=2, many=2)  # noqa: E731
    parts = []
    with pytest.MonkeyPatch.context() as m:
        m.setattr("tabletop_rl.ui.in_page.game_attr", lambda game, attr: quick)
        for i in range(2):
            *_, last = bot.review(log, i, 2)
            parts.append(json.loads(last)[1])
        *_, last = bot.review(log)
        whole = json.loads(last)[1]
        *_, last = bot.review(log, known=json.dumps(whole))
        assert json.loads(last)[1]["moves"] == {}            # all of it was known
    assert not parts[0]["wins"].keys() & parts[1]["wins"].keys() and not parts[0]["moves"].keys() & parts[1]["moves"].keys()
    block = {k: parts[0][k] | parts[1][k] for k in ("wins", "moves")}
    assert block["wins"].keys() == whole["wins"].keys() and block["moves"].keys() == whole["moves"].keys()

    page = c.get(f"/api/logs/{s.log_path}").json()
    seen = json.loads(shown(log, json.dumps(page["annotations"]), json.dumps(page["meta"]["players"]), json.dumps(block)))
    claim = {"play": s.id, "token": s.token}
    for wrong in ({}, {**claim, "token": "x"}, {**claim, "play": "x"}, {"room": s.id, "token": s.token}):
        assert c.post(url, json={"block": block, **wrong}).status_code == 403
    end = str(len(job["log"]["actions"]))
    at, seats = next(iter(block["moves"].items()))
    for bad in (None, {}, {"wins": {}, "moves": {}}, {**block, "wins": {**block["wins"], end: [1, 1, 1]}},
                {**block, "wins": {**block["wins"], "999": [1, 0, 0]}}, {**block, "wins": {**block["wins"], "x": [1, 0, 0]}},
                {**block, "moves": {at: {"1": seats["0"]}}}, {**block, "moves": {at: {"0": {"1": ["a", 0, 0]}}}}):
        assert c.post(url, json={"block": bad, **claim}).status_code == 400, bad
    assert c.post(url, json={"block": block, **claim}).json() == {"kept": True}
    assert c.post(url, json={"block": block, **claim}).json() == {"kept": False}
    got = c.get(url).json()
    assert got["state"] == "done" and {k: got[k] for k in seen} == seen


def test_the_server_does_it_for_pages_that_cannot(site, monkeypatch):
    c, play = site
    monkeypatch.setattr(browser, "engine", lambda game: None)
    monkeypatch.setattr(type(play.analyses), "_wake", lambda self: None)
    s = finished(c, play)
    assert c.get(f"/api/analysis/{s.log_path}", params={"here": 1}).json()["state"] == "working"


# ------------------------------------------------------------- playing
def table_for(play, game, bots=None, **kw):
    first = play.bots(game)[0]["id"]
    n = make_env(game).spec.n_players
    return play.new(game, [{"kind": "human"}] + [{"kind": "bot", "bot": b} for b in bots or [first] * (n - 1)], seed=5, **kw)


def test_bots_play_in_the_page(tmp_path, monkeypatch):
    """The page's copy of a game goes the way the server's does, from the seed and the moves."""
    app = create_app(tmp_path, runs_dir=ROOT / "models")
    c, play = TestClient(app), app.state.play
    monkeypatch.setattr(play, "samples", 1)
    for game in ("azul", "carcassonne", "seven_wonders", "splendor", "wingspan"):
        s = table_for(play, game, browser=True)
        url, head = f"/api/play/{s.id}", {"X-Play-Token": s.token}
        needs = c.get(url).json()["python"]
        assert needs["game"] == game and needs["samples"] == 1
        bot = Bot(game, c.get(needs["network"]).content)
        bot.ahead(1, 5.0)
        rng, rounds, st = random.Random(2), 0, None
        while not s.env.done and rounds < 12:
            if st and st.get("thinking"):
                assert "table" not in c.get(url).json()["thinking"]            # the id alone tells nobody the seed
                t = c.get(url, headers=head).json()["thinking"]
                assert t == st["thinking"] and t["step"] == s.step
                moves = json.loads(bot.play_on(json.dumps(t["table"])))
                assert moves and all(m["seat"] != 0 for m in moves)
                r = c.post(f"{url}/bot", json={"step": t["step"], "moves": moves}, headers=head)
                assert r.status_code == 200, r.text
                st = r.json()
                assert "thinking" not in st and (st["done"] or st["waiting"] == [0])
                assert bot.moves == s.moves
                rounds += 1
            else:
                a = int(rng.choice(np.flatnonzero(s.env.legal_mask(0))))
                r = c.post(f"{url}/act", json={"seat": 0, "action_index": a, "browser": True}, headers=head)
                assert r.status_code == 200, r.text
                st = r.json()
        assert play.agents and not play._thinking[needs["network"].split("/network/")[1].split("?")[0]][2].stats()["moves"]
        if hasattr(s.env, "undo_point"):
            continue
        # a table that isn't the last one plus some moves is played from the start
        bot.play_on(json.dumps({"options": s.options, "seed": s.seed, "moves": s.moves[:3], "chosen": {}, "bots": []}))
        assert bot.moves == s.moves[:3]


def test_a_move_that_is_refused(tmp_path):
    play = create_app(tmp_path, runs_dir=ROOT / "models").state.play
    s = table_for(play, "seven_wonders")
    play.act(s, 0, int(np.flatnonzero(s.env.legal_mask(0))[0]), browser=True)
    step, legal = s.step, [int(np.flatnonzero(s.env.legal_mask(p))[0]) for p in range(3)]
    move = lambda p, a: {"seat": p, "action": a, "value": 0, "probs": {str(a): 1}}  # noqa: E731
    with pytest.raises(PlayError):
        play.bot_move(s, step, [move(1, legal[1]), move(1, legal[1])])
    assert s.chosen.keys() == {1} and play.status(s)["thinking"]["seat"] == 2           # the first one stands
    with pytest.raises(PlayError):
        play.bot_move(s, step, [move(0, legal[0])])
    play.bot_move(s, step, [move(2, legal[2])])
    assert s.step == step and "thinking" not in play.status(s)          # they had chosen before the person did
    play.act(s, 0, legal[0], browser=True)
    assert s.step == step + 1 and "table" not in play.status(s)["thinking"]
    play.bot_move(s, s.step, None)                  # the page can't any more
    assert "thinking" not in play.status(s) and play.status(s)["waiting"] == [0]


def test_which_games_think_in_the_page(tmp_path):
    play = create_app(tmp_path, runs_dir=ROOT / "models").state.play
    bot = play.bots("seven_wonders")[0]["id"]
    two = play.new("seven_wonders", [{"kind": "human"}, {"kind": "human"}, {"kind": "bot", "bot": bot}])
    assert play.python(two) is None                 # the other person's cards are theirs
    play.act(two, 0, int(np.flatnonzero(two.env.legal_mask(0))[0]), browser=True)
    assert "thinking" not in play.status(two)
    assert play.python(table_for(play, "seven_wonders", [make_env("seven_wonders").scripted_names[0], bot]))
    assert play.python(table_for(play, "patchwork")) is None         # has its own engine for pages


def test_what_a_page_loads_before_the_game(tmp_path):
    """The same as the game will ask for: then the page has it already."""
    app = create_app(tmp_path, runs_dir=ROOT / "models")
    c, play = TestClient(app), app.state.play
    for game in ("splendor", "patchwork", "wingspan"):
        s = table_for(play, game)
        got = c.get("/api/play/ahead", params={"game": game, "bot": play.bots(game)[0]["id"], "players": len(s.seats)}).json()
        assert got["table"]["renderer"].endswith(f"/{game}.js")
        assert got["python"] == play.python(s) and got["brains"] == play.brains(s)[:1]
        assert bool(got["python"]) == (game != "patchwork") and bool(got["brains"]) == (game == "patchwork")
    assert c.get("/api/play/ahead", params={"game": "splendor", "bot": "agent:nobody/latest.npz"}).status_code == 400


def test_the_files_of_every_page_are_small_and_kept(site):
    c, _ = site
    base = browser.needs("splendor", "splendor-v2/latest.npz", ROOT / "models/splendor-v2/latest.npz")["files"]
    for name, kind in (("pyodide.asm.wasm", "application/wasm"), ("pyodide.asm.mjs", "text/javascript"), ("numpy.zip", "application/octet-stream")):
        whole = (browser.FILES / name).read_bytes()
        plain = c.get(base + name, headers={"Accept-Encoding": "identity"})
        assert plain.content == whole and "content-encoding" not in plain.headers
        got = c.get(base + name, headers={"Accept-Encoding": "gzip"})
        assert got.content == whole and got.headers["content-type"].split(";")[0] == kind
        assert "immutable" in got.headers["cache-control"] and got.headers["vary"] == "Accept-Encoding"
        if not name.endswith(".zip"):
            assert got.headers["content-encoding"] == "gzip" and int(got.headers["content-length"]) < len(whole) / 2
    assert c.get("/api/python/files/older/numpy.zip").headers["cache-control"] == "no-cache"
    assert c.get(base + "nothing.wasm").status_code == c.get(base + "..%2Fpython.js").status_code == 404


def test_a_slow_start_costs_a_page_one_move():
    bot = Bot("splendor", browser.network(ROOT / "models/splendor-v2/latest.npz")[0])
    bot.ahead(1, 0.0)
    env, look, rests = make_env("splendor"), bot.look, []
    env.reset(3)
    p, = env.to_act()
    for _ in range(12):
        look._rest = 0
        assert look.think(env, p, np.zeros(env.spec.action_dim, np.float32), random.Random(1)) is None
        rests.append(look._rest)
    assert rests[:6] == [1, 2, 4, 8, 16, 20] and rests[-1] == 20
    look.seconds, look._rest = 30.0, 0
    assert look.think(env, p, np.zeros(env.spec.action_dim, np.float32), random.Random(1)) is not None and look._again == 0


@pytest.mark.parametrize("game, n", [("seven_wonders", 4), ("splendor", 2), ("carcassonne", 5), ("wingspan", 5)])
def test_a_table_of_another_size(tmp_path, monkeypatch, game, n):
    play = create_app(tmp_path, runs_dir=ROOT / "models").state.play
    s = play.new(game, [{"kind": "human"}] + [{"kind": "bot", "bot": play.bots(game, n)[0]["id"]}] * (n - 1), seed=5)
    if 0 not in s.env.to_act():
        pytest.skip("a bot goes first")
    while "thinking" not in play.status(s):
        play.act(s, 0, int(np.flatnonzero(s.env.legal_mask(0))[0]), browser=True)
    needs = play.python(s)
    bot = Bot(game, browser.network(play.agents.resolve(needs["network"].split("/network/")[1].split("?")[0]))[0])
    bot.ahead(1, 5.0)
    for table in (s, play.restore(json.loads(json.dumps({**play.dump(s), "options": {}})))):
        t = play.status(table, private=True)["thinking"]
        play.bot_move(table, t["step"], json.loads(bot.play_on(json.dumps(t["table"]))))
        assert "thinking" not in play.status(table) and table.moves == bot.moves


TRAINED = {"catan": "catan-v1", "carcassonne": "carcassonne-v1", "splendor": "splendor-v2", "seven_wonders": "v2"}


@pytest.mark.parametrize("game", TRAINED)
def test_workers_share_the_thinking(game):
    """Each finds something else, and with what all found they play the same moves."""
    net, n = browser.network(ROOT / f"models/{TRAINED[game]}/latest.npz")[0], make_env(game).spec.n_players
    team = [Bot(game, net) for _ in range(2)]
    table = json.dumps({"options": {}, "seed": 5, "moves": [], "chosen": {}, "bots": list(range(n))})
    for b in team:
        b.ahead(1, 60.0)
        assert b.shares()
    steps = [b.play(table, i, 2) for i, b in enumerate(team)]
    said, thought = [json.loads(next(s)) for s in steps], 0
    for k in range(40):
        assert said[0]["moves"] == said[1]["moves"] and len(said[0]["moves"]) == k
        a, b = (x["found"] for x in said)
        assert (a is None) == (b is None)
        thought += a is not None and a != b
        if thought == 3:
            break
        said = [json.loads(s.send(json.dumps([a, b]))) for s in steps]
    assert thought == 3
    # one of them can go on alone from here, as far as the moves have gone
    alone = json.loads(team[0].play_on(json.dumps({**json.loads(table), "moves": team[1].moves, "bots": [team[1].env.to_act()[0]]})))
    assert alone and team[0].look.given is None


def test_what_several_found_is_their_average():
    look = Bot("catan", browser.network(ROOT / "models/catan-v1/latest.npz")[0])
    look.ahead(1, 60.0)
    look = look.look
    logits = np.log(np.array([0.5, 0.3, 0.2], np.float32))
    look.in_page(0, 2)
    assert (look._search.horizon, look._search.eta) == (15, 30.0)
    look.given = [{"actions": [0, 2], "results": [0.0, 0.3], "lots": 1}, {"actions": [0, 2], "results": [0.0, 0.0], "lots": 2}]
    p = np.exp(look._conclude(logits))
    assert np.isclose(p[1], 0.3) and np.isclose(p[2] / p[0], 0.4 * np.exp(30 * 0.1)) and np.isclose(p.sum(), 1)
    look.given = []
    assert look._conclude(logits) is None
    look.in_page()
    assert (look._search.horizon, look._search.eta) == (6, 15.0)


@pytest.mark.skipif(shutil.which("node") is None, reason="needs node")
def test_the_worker_runs_networks_fast(tmp_path):
    """static/python_worker.js (only Node wants a path where pages have a URL), for one game and then another."""
    (tmp_path / "code.zip").write_bytes(browser.code()[0])
    asks = []
    for game, model in (("splendor", "splendor-v2"), ("azul", "azul-v2")):
        (tmp_path / model).write_bytes(browser.network(ROOT / f"models/{model}/latest.npz")[0])
        env = make_env(game)
        table = {"options": {}, "seed": 5, "moves": [], "chosen": {}, "bots": list(range(env.spec.n_players))}
        asks += [("start", {"game": game, "engines": [browser.engine(game)], "files": f"{browser.FILES}/", "code": str(tmp_path / "code.zip"),
                            "network": str(tmp_path / model), "samples": 1, "seconds": 9}),
                 ("fast", None), ("playOn", {"table": json.dumps(table)})]
    asks += [("play", {"table": json.dumps(table), "worker": 0, "workers": 2}), ("found", {"found": "[null, null]"})]
    (tmp_path / "asks.json").write_text(json.dumps(asks))
    code = (browser.FILES.parent / "python_worker.js").read_text(encoding="utf-8")
    whole = "new URL(files, self.location?.href).href"
    assert whole in code
    (tmp_path / "worker.mjs").write_text(code.replace(whole, "files"), encoding="utf-8")
    out = subprocess.run(["node", ROOT / "tests/worker.mjs", tmp_path / "worker.mjs", tmp_path / "asks.json"],
                         capture_output=True, text=True, timeout=120)
    assert out.returncode == 0, out.stderr[-3000:]
    replies = json.loads(out.stdout)
    assert not [r["error"] for r in replies if "error" in r]
    assert replies[1]["reply"] is replies[4]["reply"] is True
    assert json.loads(replies[2]["reply"]) and json.loads(replies[5]["reply"])
    assert replies[0]["reply"] == {"shares": True} and replies[3]["reply"] == {"shares": False}
    assert [len(json.loads(r["reply"])["moves"]) for r in replies[6:]] == [0, 1]
