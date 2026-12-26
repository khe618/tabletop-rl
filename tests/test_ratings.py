"""The strength scale of ``tabletop_rl.rl.ratings``: the fit, the file and the matches behind it."""

import json

import numpy as np
import pytest

from tabletop_rl.rl import ratings as R
from tabletop_rl.rl.env import make_env


def made_up(n, true, deals=4000, seed=0):
    """A file whose results come from bots of known strength (``true``: rating by name)."""
    doc = {"title": "Made up", "game": "wingspan", "players": n, "anchor": "a", "bots": {k: {} for k in true}, "results": {}}
    rng = np.random.default_rng(seed)
    for pair in R.pairs_of(doc):
        a, b = pair.split(":")
        w = (rng.random((deals, n)) < R.chance(true[a] - true[b], n)).mean(1)
        p = rng.normal((true[a] - true[b]) / 40, 10, (deals, n)).mean(1)
        doc["results"][pair] = [deals, w.sum(), (w * w).sum(), p.sum(), (p * p).sum()]
    return doc


@pytest.mark.parametrize("n", [2, 4])
def test_the_fit_finds_the_strengths_behind_the_results(n):
    true = {"a": 1000, "b": 1060, "c": 1250, "d": 700}
    doc = made_up(n, true)
    fit = R.ratings(doc)
    for name, r in fit.items():
        assert abs(r["elo"] - true[name]) <= 1.6 * r["elo_margin"], name
        assert abs(r["points"] - (true[name] - 1000) / 40) <= 1.6 * r["points_margin"], name
    assert fit["a"]["elo"] == 1000 and 0 < fit["b"]["elo_margin"] < 15
    assert max(abs(x["off"]) for x in R.misfits(doc)) < 4


def test_margins_are_as_wide_as_the_ratings_really_spread():
    true = {"a": 1000, "b": 1050, "c": 1150}
    fits = [R.ratings(made_up(2, true, 300, s))["c"] for s in range(200)]
    spread = 1.96 * np.std([f["elo"] for f in fits])
    assert 0.85 < spread / np.mean([f["elo_margin"] for f in fits]) < 1.15


def test_deals_that_cancel_luck_narrow_the_margins():
    """The seat decides every game: each deal comes out 1 to 1, and nothing is left to doubt but a little."""
    lucky, fair = ({"title": "", "game": "wingspan", "players": 2, "anchor": "a", "bots": {"a": {}, "b": {}},
                    "results": {"a:b": [400, 200.0, q, 0.0, 400.0]}} for q in (150.0, 104.0))
    assert R.ratings(fair)["b"]["elo_margin"] < 0.4 * R.ratings(lucky)["b"]["elo_margin"]


def test_a_misfit_shows():
    doc = made_up(2, {"a": 1000, "b": 1000, "c": 1000})
    d = 4000
    doc["results"]["a:b"] = [d, .7 * d, .7 * d, 0.0, float(d)]       # a beats b, but both are level with c
    assert abs(R.misfits(doc)[0]["off"]) > 4


def test_always_won_and_never_played():
    doc = made_up(2, {"a": 1000, "b": 1000, "c": 1000}, 50)
    doc["results"] = {"a:b": [50, 50.0, 50.0, 100.0, 300.0]}
    fit = R.ratings(doc)
    assert fit["b"]["elo"] < 700 and np.isfinite(fit["b"]["elo_margin"])
    assert fit["c"]["games"] == 0 and "not played yet" in R.table(doc)


def test_games_go_where_they_tell_most():
    doc = made_up(2, {"a": 1000, "b": 1000, "c": 1000, "s": 400}, 100)
    doc["bots"]["s"] = {"scripted": "s"}
    pairs = R.pairs_of(doc)
    del doc["results"]["b:s"]
    assert R.next_pair(doc, pairs, {}, 10) == "b:s"             # everybody meets once
    planned = {"b:s": 10}
    for _ in range(30):
        k = R.next_pair(doc, pairs, planned, 10)
        planned[k] = planned.get(k, 0) + 10
    assert planned["b:s"] == 10 and "a:s" not in planned        # nothing to learn from a sure win
    assert min(planned["a:b"], planned["a:c"]) >= 80


def test_pairs():
    doc = {"game": "azul", "players": 2, "bots": {"x": {}, "y": {}, "s": {"scripted": "greedy"}, "t": {"scripted": "random"}}}
    assert R.pairs_of(doc) == ["x:y", "x:s", "x:t", "y:s", "y:t"]
    three = R.pairs_of({**doc, "players": 3})
    assert "x:s" in three and "y:x" in three and "s:x" not in three       # azul's engine can't seat that
    assert "s:x" in R.pairs_of({**doc, "players": 3, "game": "splendor"}) and "s:t" not in three


@pytest.mark.parametrize("game, core, players, weights", [
    ("azul", "azul_core", 2, "azul-v2"), ("carcassonne", "carcassonne_core", 3, "carcassonne-v1"),
    ("patchwork", "patchwork_core", 2, "patchwork-v1"), ("splendor", "splendor_core", 3, "splendor-v2"),
    ("ticket_to_ride", "ttr_core", 2, "ttr3-2p"), ("seven_wonders", "wonders_core", 3, "v2"),
    ("dominion", "dominion_core", 2, "dominion-v1"), ("catan", "catan_core", 3, "catan-3p-v1"),
    ("wingspan", "wingspan_core", 3, "wingspan-3p-v1")])
def test_every_game_plays_goes_on_and_repeats(game, core, players, weights, tmp_path):
    pytest.importorskip(core)
    bot = {"weights": f"models/{weights}/latest.npz"}
    rules = make_env(game).scripted_names[0]
    doc = {"title": game, "game": game, "players": players, "anchor": "net",
           "bots": {"net": {**bot, "think": None}, "same": {**bot, "think": None}, "rules": {"scripted": rules}}}
    file = tmp_path / "x.json"
    file.write_text(json.dumps(doc))
    first = R.play(file, 4 * players, ["net:rules"], workers=1, deals=2)
    again = tmp_path / "y.json"
    again.write_text(json.dumps(doc))
    assert R.play(again, 4 * players, ["net:rules"], workers=1, deals=2)["results"] == first["results"]
    more = R.play(file, 2 * players, ["net:rules"], workers=1, deals=2)
    assert more["results"]["net:rules"][0] == 6 and more["next"]["net:rules"] == 6
    assert json.loads(file.read_text()) == more
    # against itself, every deal comes out exactly even, as the same moves are played from every seat
    level = R.play(file, 2 * players, ["net:same"], workers=1, deals=2)["results"]["net:same"]
    assert level[1] == pytest.approx(2 / players, abs=1e-5) and level[3] == pytest.approx(0, abs=1e-5)


def test_what_the_site_does_is_written_down_and_a_change_is_noticed(tmp_path):
    pytest.importorskip("splendor_core")
    doc = {"title": "", "game": "splendor", "players": 3, "anchor": "a",
           "bots": {"a": {"weights": "models/splendor-v2/latest.npz", "think": "site"}}}
    got = R.ready(doc, [R.ROOT])["a"]["think"]
    assert got == doc["bots"]["a"]["settings"] and got["sims"] >= 16 and got["horizon"]
    doc["bots"]["a"]["settings"] = {**got, "sims": 1}
    with pytest.raises(SystemExit, match="another bot"):
        R.ready(doc, [R.ROOT])
    doc["bots"]["a"] |= {"settings": got, "sha": "0" * 12}
    with pytest.raises(SystemExit, match="name of its own"):
        R.ready(doc, [R.ROOT])


def test_the_files_in_the_repo_are_sound():
    for path in sorted(R.FOLDER.glob("*.json")):
        doc = json.loads(path.read_text())
        assert doc["anchor"] in doc["bots"] and set(doc["results"]) <= set(R.pairs_of(doc)), path.name
        assert all(len(r) == 5 for r in doc["results"].values()) and R.table(doc)


def test_the_faster_network_says_the_same():
    pytest.importorskip("torch")
    from tabletop_rl.rl.agents import load_params
    from tabletop_rl.rl.fastnet import forward
    from tabletop_rl.rl.npolicy import forward as plain
    from tabletop_rl.rl.npolicy import obs_dim, probs
    for name in ("wingspan-v1", "dominion-v1"):          # with blocks, and without
        p = load_params(R.ROOT / "models" / name / "latest.npz")[0]
        rng = np.random.default_rng(1)
        o = (rng.random((20, obs_dim(p))) < .1).astype(np.float32)
        m = rng.random((20, len(p["pi"][1]))) < .5
        (la, va), (lb, vb) = plain(p, o, m), forward(p, o, m)
        assert np.abs(probs(la) - probs(lb)).max() < .05 and np.abs(va - vb).max() < .05
