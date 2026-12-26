"""Teach a trained network to judge positions better, with its way of playing held in place.

    python -m tabletop_rl.rl.value_train --start runs/x/latest.pt --run-dir runs/y --minutes 60

Looking ahead with a horizon (``search.Searcher``) asks the network who is ahead, so a better
judgment makes a stronger bot even if its moves stay the same. During ordinary training the value
only follows a policy that keeps changing. Here the network plays itself at full speed for
``--minutes`` without learning; a few decisions of each game are kept with the game's result. The
value then learns those results, while ``KL(old moves || new moves)`` holds the moves. Many games
with one result each taught it more than fewer positions played out 16 times each, for the same
time (docs/experiments/splendor-14).

The results are few for so many weights, so a twentieth of the games is held back: the weights that
judge those best are kept, not the last ones.

A decision takes about 1 KB of memory in Splendor. ``scripts/prediction_check.py`` measures how
well the result judges, and ``rl/search.py`` plays it against the network it came from.
"""

from __future__ import annotations

import argparse
import itertools
import time
from pathlib import Path

import numpy as np

from .agents import ckpt_meta, save_npz, state_dict_to_params
from .npolicy import forward, sample
from .search import one_thread_pool
from .vecenv import make_vec_env


def play(job) -> tuple[np.ndarray, ...]:
    """(observations, packed masks, results) at a share ``keep`` of all decisions in ``games`` self-play games."""
    game, params, env_kw, games, keep, seed = job
    rng, v = np.random.default_rng([seed, 7]), make_vec_env(game, games, seed=seed, **env_kw)
    obs_dim, n_actions = v.spec.obs_dim, v.spec.action_dim
    obs, masks, at = [], [], []
    while True:
        e, s = v.to_act()
        if not len(e):
            break
        o, m = np.empty((len(e), obs_dim), np.float32), np.empty((len(e), n_actions), bool)
        v.observe_into(o, e, s)
        v.masks_into(m, e, s)
        some = rng.random(len(e)) < keep
        obs.append(o[some].astype(np.float16))
        masks.append(np.packbits(m[some], axis=1))
        at.append(np.stack([e[some], s[some]], 1))
        v.step(e, s, sample(forward(params, o, m)[0], rng)[0])
    result = np.stack([v.rewards(i) for i in range(games)])
    e, s = np.concatenate(at).T
    return np.concatenate(obs), np.concatenate(masks), result[e, s].astype(np.float32)


def judge(net, block: tuple[np.ndarray, ...]) -> float:
    """Squared error of the network's guess on one of ``play``'s blocks."""
    import torch
    err = 0.0
    with torch.no_grad():
        for i in range(0, len(block[2]), 8192):
            o, m, z = (torch.from_numpy(x[i:i + 8192]) for x in block)
            err += ((net(o.float(), torch.ones(len(o), net.action_dim, dtype=torch.bool))[1] - z) ** 2).sum().item()
    return err / len(block[2])


def fit(net, blocks: list[tuple[np.ndarray, ...]], steps: int, lr: float = 1e-3, batch: int = 2048, hold: float = 1.0,
        seed: int = 0, every: int = 1000) -> None:
    """Trains ``net`` in place on ``play``'s blocks, all but the last twentieth of them (at least one),
    and leaves it with the weights that judged those best."""
    import copy

    import torch
    aside = max(1, len(blocks) // 20)
    blocks, unseen = blocks[:-aside], tuple(map(np.concatenate, zip(*blocks[-aside:])))
    best = judge(net, unseen)
    kept = copy.deepcopy(net.state_dict())
    print(f"at the start: error on unseen games {best:.4f}", flush=True)
    old, rng = copy.deepcopy(net).eval(), np.random.default_rng(seed)
    opt = torch.optim.AdamW(net.parameters(), lr=lr, eps=1e-5, weight_decay=0.0)
    sizes, seen, t = np.array([len(b[2]) for b in blocks]), [], time.time()
    for step in range(steps):
        for g in opt.param_groups:
            g["lr"] = lr * min(1, step / 100) * 0.5 * (1 + np.cos(np.pi * step / steps))
        take = [(b, rng.integers(0, len(b[2]), k)) for b, k in zip(blocks, rng.multinomial(batch, sizes / sizes.sum())) if k]
        o, m, z = (np.concatenate([b[j][i] for b, i in take]) for j in range(3))
        o, z = torch.from_numpy(o.astype(np.float32)), torch.from_numpy(z)
        m = torch.from_numpy(np.unpackbits(m, axis=1, count=net.action_dim).astype(bool))
        with torch.no_grad():
            p = old(o, m)[0].log_softmax(-1)
        logits, value = net(o, m)
        kl = (p.exp() * (p - logits.log_softmax(-1))).where(m, torch.zeros(())).sum(-1).mean()
        error = ((value - z) ** 2).mean()
        opt.zero_grad(set_to_none=True)
        (error + hold * kl).backward()
        torch.nn.utils.clip_grad_norm_(net.parameters(), 1.0)
        opt.step()
        seen.append((error.item(), kl.item()))
        if (step + 1) % every == 0 or step + 1 == steps:
            now = judge(net, unseen)
            print("step {}  value error {:.4f}  moves KL {:.4f}  error on unseen games {:.4f}  {:.0f} s".format(
                step + 1, *np.mean(seen, 0), now, time.time() - t), flush=True)
            seen.clear()
            if now < best:
                best, kept = now, copy.deepcopy(net.state_dict())
    net.load_state_dict(kept)


def main(argv=None) -> int:
    import torch

    from .policy import make_net
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--start", required=True, help="a trainer checkpoint (.pt)")
    ap.add_argument("--run-dir", required=True, type=Path)
    ap.add_argument("--minutes", type=float, default=30, help="of self-play")
    ap.add_argument("--games", type=int, default=256, help="at once in a worker")
    ap.add_argument("--keep", type=float, default=0.04, help="share of the decisions that are kept")
    ap.add_argument("--steps", type=int, default=20000)
    ap.add_argument("--lr", type=float, default=1e-3)
    ap.add_argument("--hold", type=float, default=1.0, help="how firmly the moves are held")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--seed", type=int, default=1)
    a = ap.parse_args(argv)
    torch.set_num_threads(a.workers)
    ck = torch.load(a.start, map_location="cpu", weights_only=False)
    net, meta = make_net(ck["net"]), ckpt_meta(ck)
    net.load_state_dict(ck["model"])
    params, blocks, t = state_dict_to_params(ck["model"]), [], time.time()
    with one_thread_pool(a.workers) as pool:
        for first in itertools.count(0, 4 * a.workers):
            seeds = [a.seed * 1_000_000_000 + (first + i) * a.games for i in range(4 * a.workers)]
            blocks += pool.map(play, [(meta["game"], params, meta.get("env_kwargs") or {}, a.games, a.keep, x) for x in seeds], 1)
            if time.time() - t >= a.minutes * 60:
                break
    games = len(blocks) * a.games
    print(f"{games} games, {sum(len(b[2]) for b in blocks)} decisions kept, {time.time() - t:.0f} s", flush=True)
    fit(net, blocks, a.steps, a.lr, hold=a.hold, seed=a.seed)
    ck.update(model=net.state_dict(), total_games=ck.get("total_games", 0) + games)
    ck.pop("optimizer", None)       # its averages belong to another loss
    a.run_dir.mkdir(parents=True, exist_ok=True)
    torch.save(ck, a.run_dir / "latest.pt")
    save_npz(a.run_dir / "latest.npz", state_dict_to_params(ck["model"]), ckpt_meta(ck))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
