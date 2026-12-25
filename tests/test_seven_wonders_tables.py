"""7 Wonders at a table of four or more: networks moved to it, and whole games on the site."""

import importlib
import sys
import types
from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("wonders_core")

from tabletop_rl.games.seven_wonders.convert import convert, players_of  # noqa: E402
from tabletop_rl.games.seven_wonders.env import OBS_DIM, obs_dim, obs_layout  # noqa: E402
from tabletop_rl.rl.agents import load_params, save_npz  # noqa: E402
from tabletop_rl.rl.npolicy import forward  # noqa: E402
from tabletop_rl.ui.play import PlayManager  # noqa: E402
from tabletop_rl.ui.plugins import Registry, discover  # noqa: E402

V2 = Path(__file__).resolve().parent.parent / "models" / "v2" / "latest.npz"


def test_a_converted_network_plays_as_before_and_keeps_what_both_sizes_have():
    params, _ = load_params(V2)
    rng = np.random.default_rng(0)
    seen = rng.random((3, OBS_DIM), dtype=np.float32)
    mask = np.ones((3, params["pi"][1].shape[0]), bool)
    want = forward(params, seen, mask)[0]
    five = convert(params, 5)
    assert players_of(params) == 3 and players_of(five) == 5
    obs = rng.random((3, obs_dim(5)), dtype=np.float32)
    obs[:, :OBS_DIM] = seen
    np.testing.assert_allclose(forward(five, obs, mask)[0], want, atol=1e-4)

    W = five["trunk"][0][0]
    W[OBS_DIM:] = rng.random((W.shape[0] - OBS_DIM, W.shape[1]))
    seven = convert(five, 7)["trunk"][0][0]
    for name, sl in obs_layout(7).items():
        old = obs_layout(5).get(name)
        assert (seven[sl] == (0 if old is None else W[old])).all(), name


@pytest.mark.parametrize("n", (4, 7))
def test_a_game_with_a_person_and_bots(tmp_path, monkeypatch, n):
    monkeypatch.setenv("LOOKAHEAD_SAMPLES", "2")
    params, meta = load_params(V2)
    save_npz(tmp_path / "runs/many/latest.npz", convert(params, n),
             {**meta, "net": {**meta["net"], "obs_dim": obs_dim(n)}, "env_kwargs": {"n_players": n}})
    pm = PlayManager(Registry(discover()), tmp_path / "logs", tmp_path / "runs")
    bot = "agent:many/latest.npz"
    assert bot in [b["id"] for b in pm.bots("seven_wonders", n)]
    assert bot not in [b["id"] for b in pm.bots("seven_wonders", 3)]
    s = pm.new("seven_wonders", [{"kind": "human", "name": "Kim"}] + [{"kind": "bot", "bot": bot}] * (n - 1), 5)
    while not s.env.done:
        view = pm.view(s, 0)["view"]
        assert len(view["players"]) == n
        assert not any(p["hand"] for p in view["players"][1:]), "the others' hands stay hidden"
        pm.act(s, 0, int(np.flatnonzero(s.env.legal_mask(0))[0]))
    final = pm.status(s)["final"]
    assert s.log_path and sorted(final["placing"]) == list(range(n)) and len(final["players"]) == n


def test_an_older_engine_build_counts_as_missing(monkeypatch):
    """So that training falls back to the Python engine (``vec_factory`` catches ImportError)."""
    name = "tabletop_rl.games.seven_wonders.vec_env"
    old = types.SimpleNamespace(OBS_DIM=OBS_DIM, obs_layout=lambda: [("all", 0, OBS_DIM)])
    monkeypatch.setitem(sys.modules, "wonders_core", old)
    monkeypatch.delitem(sys.modules, name, raising=False)
    with pytest.raises(ImportError, match="rebuild"):
        importlib.import_module(name)
