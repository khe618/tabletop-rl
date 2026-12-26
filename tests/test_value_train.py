"""``rl/value_train.py``: the value learns the games' results while the moves stay."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

torch = pytest.importorskip("torch")
pytest.importorskip("splendor_core")

from tabletop_rl.rl import value_train  # noqa: E402
from tabletop_rl.rl.agents import load_npz, state_dict_to_params  # noqa: E402
from tabletop_rl.rl.npolicy import forward, log_softmax  # noqa: E402
from tabletop_rl.rl.policy import PolicyNet  # noqa: E402


def judged(params, block, n_actions):
    """(squared error of the value, log-probabilities of the legal moves) at ``play``'s positions."""
    obs, masks, z = block
    m = np.unpackbits(masks, axis=1, count=n_actions).astype(bool)
    logits, value = forward(params, obs.astype(np.float32), m)
    return ((value - z) ** 2).mean(), np.where(m, log_softmax(logits), 0)


def test_the_value_learns_and_the_moves_stay():
    torch.manual_seed(0)
    torch.set_num_threads(2)
    from tabletop_rl.rl.env import make_env
    spec = make_env("splendor", n_players=2).spec
    net = PolicyNet(spec.obs_dim, spec.action_dim, (64,))
    start, kw = state_dict_to_params(net.state_dict()), {"n_players": 2}
    blocks = [value_train.play(("splendor", start, kw, 128, 0.2, seed)) for seed in (1000, 2000)]
    new = value_train.play(("splendor", start, kw, 128, 0.2, 9000))
    assert all(len(b[0]) == len(b[1]) == len(b[2]) > 1000 for b in blocks) and set(np.sign(new[2])) == {-1, 1}
    value_train.fit(net, blocks, steps=150, batch=512)
    (before, old), (after, now) = (judged(p, new, spec.action_dim) for p in (start, state_dict_to_params(net.state_dict())))
    assert after < before - 0.05            # on games it hasn't seen
    assert (np.exp(old) * (old - now)).sum(1).mean() < 0.01


def test_a_run(tmp_path):
    from tabletop_rl.rl.env import make_env
    spec = make_env("splendor", n_players=2).spec
    shape = {"obs_dim": spec.obs_dim, "action_dim": spec.action_dim, "hidden": [16]}
    torch.save({"model": PolicyNet(spec.obs_dim, spec.action_dim, [16]).state_dict(), "net": shape, "total_games": 5,
                "config": {"game": "splendor", "env_kwargs": {"n_players": 2}}, "optimizer": {}}, tmp_path / "start.pt")
    assert value_train.main(["--start", str(tmp_path / "start.pt"), "--run-dir", str(tmp_path / "run"), "--minutes", "0",
                             "--games", "4", "--workers", "1", "--steps", "3"]) == 0
    params, meta = load_npz(Path(tmp_path / "run" / "latest.npz"))
    assert meta["total_games"] == 5 + 16 and meta["env_kwargs"] == {"n_players": 2}
