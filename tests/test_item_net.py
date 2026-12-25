"""Networks with item layers: numpy plays like torch, and things in a set are interchangeable."""

from __future__ import annotations

import numpy as np
import pytest

torch = pytest.importorskip("torch")

from tabletop_rl.games.splendor import engine as g  # noqa: E402
from tabletop_rl.games.splendor.env import ITEMS, OBS_DIM, SplendorEnv  # noqa: E402
from tabletop_rl.rl.agents import load_npz, save_npz  # noqa: E402
from tabletop_rl.rl.npolicy import MASK_VALUE, forward  # noqa: E402
from tabletop_rl.rl.policy import make_net  # noqa: E402

NET = {"obs_dim": OBS_DIM, "action_dim": g.N_ACTIONS, "hidden": [32, 24], "blocks": 0,
       "items": [[s, k, w, list(a)] for s, k, w, a in ITEMS], "item_width": 16}


@pytest.fixture(scope="module")
def net():
    torch.manual_seed(1)
    net = make_net(NET)
    with torch.no_grad():
        for p in net.parameters():
            p.add_(0.1 * torch.randn_like(p))         # the heads start near zero
    return net


@pytest.fixture(scope="module")
def seen():
    env, rng, obs, mask = SplendorEnv(), np.random.default_rng(0), [], []
    for seed in range(3):
        env.reset(seed)
        while not env.done:
            p = env.to_act()[0]
            obs.append(env.observe(p))
            mask.append(env.legal_mask(p))
            env.step({p: int(rng.choice(np.flatnonzero(mask[-1])))})
    return np.array(obs, np.float32), np.array(mask)


@pytest.mark.parametrize("blocks", [0, 2])
def test_numpy_plays_like_torch_also_after_saving(net, seen, tmp_path, blocks):
    if blocks:
        net = make_net({**NET, "blocks": blocks})
    with torch.no_grad():
        logits, value = net(torch.from_numpy(seen[0]), torch.from_numpy(seen[1]))
    save_npz(tmp_path / "n.npz", net.numpy_params())
    for params in (net.numpy_params(), load_npz(tmp_path / "n.npz")[0]):
        lg, v = forward(params, *seen)
        np.testing.assert_allclose(lg, logits.numpy(), atol=2e-4)
        np.testing.assert_allclose(v, value.numpy(), atol=2e-4)
        assert (lg[~seen[1]] == np.float32(MASK_VALUE)).all()


def test_the_order_of_things_in_a_set_changes_nothing_else(net, seen):
    obs, mask = seen
    rng, col, act = np.random.default_rng(3), np.arange(OBS_DIM), np.arange(g.N_ACTIONS)
    for start, k, width, acts in ITEMS:
        order = rng.permutation(k)
        col[start:start + k * width] = (start + order[:, None] * width + np.arange(width)).ravel()
        for a in acts:
            act[a:a + k] = a + order
    params = net.numpy_params()
    lg, v = forward(params, obs, mask)
    lg2, v2 = forward(params, obs[:, col], mask[:, act])
    assert not (obs == obs[:, col]).all() and lg.std() > 0
    np.testing.assert_allclose(lg2, lg[:, act], atol=2e-4)
    np.testing.assert_allclose(v2, v, atol=2e-4)


def test_the_sets_are_where_the_observation_and_actions_put_them():
    """Every action on a place belongs to the set with that place."""
    acts = sorted(a + i for _, k, _, starts in ITEMS for a in starts for i in range(k))
    want = [*range(g.RESERVE, g.RESERVE + g.N_BOARD), *range(g.BUY, g.GIVE), *range(g.VISIT, g.VISIT + 4)]
    assert acts == want
