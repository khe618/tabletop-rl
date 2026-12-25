"""Start a Splendor network with item layers (``policy.ItemLayers``) from an ordinary one.

    python scripts/splendor_items.py --teacher runs/x/latest.pt --out runs/y/start.pt --rows 1500000

The ordinary network judges a card partly by its place in the row, which means nothing in the
game. Averaged over random orders of each row it plays better, and that average is what the
new network copies, on positions from the ordinary one's self-play. ``--plain`` copies
into the ordinary design instead, for comparison.
"""

from __future__ import annotations

import argparse
import time
from pathlib import Path

import numpy as np

from tabletop_rl.games.splendor import engine as g
from tabletop_rl.games.splendor.env import ITEMS, OBS_DIM
from tabletop_rl.rl.agents import ckpt_meta, save_npz, state_dict_to_params
from tabletop_rl.rl.npolicy import forward, log_softmax
from tabletop_rl.rl.search import one_thread_pool

BOARD, _, WIDTH, ACTS = ITEMS[0]
ROW = g.N_BOARD // g.N_LEVELS


def reorder(rng) -> tuple[np.ndarray, np.ndarray]:
    """Columns of the observation, and actions, with each row of the board in a random order."""
    s = np.concatenate([ROW * lv + rng.permutation(ROW) for lv in range(g.N_LEVELS)])
    obs, act = np.arange(OBS_DIM), np.arange(g.N_ACTIONS)
    obs[BOARD:BOARD + len(s) * WIDTH] = (BOARD + s[:, None] * WIDTH + np.arange(WIDTH)).ravel()
    for a in ACTS:
        act[a:a + len(s)] = a + s
    return obs, act


def averaged(params, obs, mask, rng, k: int) -> tuple[np.ndarray, np.ndarray]:
    """Log-probabilities and values averaged over ``k`` orders of the board."""
    total, value = np.zeros(mask.shape, np.float32), np.zeros(len(obs), np.float32)
    for _ in range(k):
        o, a = reorder(rng)
        lg, v = forward(params, obs[:, o], mask[:, a])
        total[:, a] += log_softmax(lg).clip(-30)
        value += v
    return np.where(mask, total / k, -1e4), value / k


def play(job):
    from tabletop_rl.games.splendor.vec_env import SplendorVecEnv
    params, games, seed, k = job
    v, rng, out = SplendorVecEnv(games, seed=seed)._v, np.random.default_rng(seed), []
    while True:
        e, s = v.to_act()
        if not len(e):
            return [np.concatenate(x) for x in zip(*out)]
        o, m = np.empty((len(e), OBS_DIM), np.float32), np.empty((len(e), g.N_ACTIONS), bool)
        v.observe_into(o, e, s)
        v.masks_into(m, e, s)
        lp, val = averaged(params, o, m, rng, k)
        out.append((o.astype(np.float16), m, lp.astype(np.float16), val))
        v.step(e, s, np.where(m, lp + rng.gumbel(size=lp.shape), -np.inf).argmax(1))


def main() -> int:
    import torch

    from tabletop_rl.rl.policy import make_net
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--teacher", required=True, help=".pt of the trainer")
    ap.add_argument("--out", required=True)
    ap.add_argument("--rows", type=int, default=1_500_000)
    ap.add_argument("--layouts", type=int, default=8)
    ap.add_argument("--epochs", type=float, default=4)
    ap.add_argument("--lr", type=float, default=1e-3)
    ap.add_argument("--hidden", type=int, nargs="+", default=[512, 512])
    ap.add_argument("--item-width", type=int, default=64)
    ap.add_argument("--plain", action="store_true")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--data", help="keep the positions in this .npz, or use those already there")
    a = ap.parse_args()
    src, t = torch.load(a.teacher, map_location="cpu", weights_only=False), time.time()
    if a.data and Path(a.data).exists():
        data = [np.load(a.data)[k] for k in "omlv"]
    else:
        params, n = state_dict_to_params(src["model"]), 150
        jobs = [(params, n, 7_000_000 + i * n, a.layouts) for i in range(max(1, a.rows // (88 * n)))]
        with one_thread_pool(a.workers) as pool:
            data = [np.concatenate(x) for x in zip(*pool.map(play, jobs, chunksize=1))]
        if a.data:
            np.savez(a.data, **dict(zip("omlv", data)))
    print(f"{len(data[0])} positions, {time.time() - t:.0f}s", flush=True)
    data = [torch.from_numpy(x) for x in data]
    torch.set_num_threads(a.workers)
    torch.manual_seed(0)
    net = {"obs_dim": OBS_DIM, "action_dim": g.N_ACTIONS, "hidden": a.hidden, "blocks": 0}
    if not a.plain:
        net.update(items=[[s, k, w, list(x)] for s, k, w, x in ITEMS], item_width=a.item_width)
    model = make_net(net)
    opt = torch.optim.Adam(model.parameters(), lr=a.lr, eps=1e-5)
    held, size = len(data[0]) // 50, 2048
    steps = int(a.epochs * (len(data[0]) - held) / size)
    for step in range(steps + 1):
        test = step % 500 == 0 or step == steps
        for idx in ([torch.arange(0, held)] if test else []) + [torch.randint(held, len(data[0]), (size,))]:
            o, m, lt, vt = (x[idx] for x in data)
            lt = torch.log_softmax(lt.float().masked_fill(~m, -1e9), -1)
            with torch.set_grad_enabled(len(idx) == size):
                lg, v = model(o.float(), m)
                ls = torch.log_softmax(lg, -1)
                kl = torch.where(m, lt.exp() * (lt - ls), torch.zeros_like(lt)).sum(-1).mean()
                ve = ((v - vt) ** 2).mean()
            if len(idx) != size:
                same = (ls.argmax(-1) == lt.argmax(-1)).float().mean()
                print(f"step {step}/{steps}: new positions: kl {kl:.4f}, same move {same:.3f}, value error {ve:.4f}, "
                      f"{time.time() - t:.0f}s", flush=True)
                continue
            for p in opt.param_groups:
                p["lr"] = a.lr * max(0.02, 1 - step / max(1, steps))
            opt.zero_grad(set_to_none=True)
            (kl + 0.5 * ve).backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            opt.step()
    config = {**src["config"], "items": None, **{k: net[k] for k in ("hidden", "blocks", "items", "item_width") if k in net}}
    ck = {"model": model.state_dict(), "net": net, "config": config, "iteration": src.get("iteration"),
          "total_games": src.get("total_games")}
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    torch.save(ck, a.out)
    save_npz(Path(a.out).with_suffix(".npz"), state_dict_to_params(ck["model"]), ckpt_meta(ck))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
