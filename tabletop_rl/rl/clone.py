"""Teach a new network to play like one of a game's scripted bots, as a head start.

    python -m tabletop_rl.rl.clone --game splendor --bot planner --out runs/splendor_clone.pt

Self-play from nothing can take long to find out what a game is about. A network that
starts from a sensible bot is soon past it. The output is a checkpoint for
``train --set init_from=...``. For games whose ``GameEnv`` runs in Python.
"""

from __future__ import annotations

import argparse
import multiprocessing as mp
import random
import time
from pathlib import Path

import numpy as np

from .env import make_env

PARTS = 16
FIRST_SEED = 10_000_000          # away from the seeds of training and evaluation


def play(job: tuple[str, str, range]) -> tuple[np.ndarray, ...]:
    """Observation, packed legal mask, move and result of every real choice (more than one
    legal move) that ``bot`` makes in these games, playing every seat."""
    game, bot, seeds = job
    env = make_env(game)
    act = env.scripted(bot)
    obs, masks, acts, results = [], [], [], []
    for seed in seeds:
        rng = random.Random(seed)
        env.reset(seed)
        who = []
        while not env.done:
            step = {}
            for p in env.to_act():
                mask = env.legal_mask(p)
                step[p] = act(env, p, rng)
                if mask.sum() > 1:
                    obs.append(env.observe(p).astype(np.float16))
                    masks.append(np.packbits(mask))
                    acts.append(step[p])
                    who.append(p)
            env.step(step)
        rewards = env.rewards()
        results += [rewards[p] for p in who]
    return np.array(obs), np.array(masks), np.array(acts), np.array(results, dtype=np.float32)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--game", required=True)
    ap.add_argument("--bot", required=True, help="the scripted bot to copy")
    ap.add_argument("--out", required=True)
    ap.add_argument("--hidden", type=int, nargs="+", default=[512, 512])
    ap.add_argument("--games", type=int, default=9600)
    ap.add_argument("--chunk", type=int, default=1600, help="games in memory at a time")
    ap.add_argument("--epochs", type=int, default=3)
    ap.add_argument("--lr", type=float, default=1e-3)
    ap.add_argument("--workers", type=int, default=4)
    a = ap.parse_args(argv)
    import torch                 # the workers do without it

    from .policy import PolicyNet

    spec = make_env(a.game).spec
    torch.manual_seed(0)
    net = PolicyNet(spec.obs_dim, spec.action_dim, a.hidden, 0)
    opt = torch.optim.Adam(net.parameters(), lr=a.lr, eps=1e-5)
    rng = np.random.default_rng(0)
    chunks = max(1, a.games // a.chunk)
    with mp.get_context("spawn").Pool(a.workers) as pool:
        for c in range(chunks):
            t0, first = time.time(), FIRST_SEED + c * a.chunk
            jobs = [(a.game, a.bot, range(first + i, first + a.chunk, PARTS)) for i in range(min(PARTS, a.chunk))]
            obs, masks, acts, results = (np.concatenate(x) for x in zip(*pool.map(play, jobs)))
            for g in opt.param_groups:
                g["lr"] = a.lr * (1 - 0.95 * c / chunks)
            same = []            # on moves it hasn't trained on yet
            for epoch in range(a.epochs):
                for idx in np.array_split(rng.permutation(len(acts)), max(1, len(acts) // 2048)):
                    legal = np.unpackbits(masks[idx], axis=1, count=spec.action_dim).astype(bool)
                    act = torch.from_numpy(acts[idx])
                    logits, v = net(torch.from_numpy(obs[idx].astype(np.float32)), torch.from_numpy(legal))
                    loss = (torch.nn.functional.cross_entropy(logits, act)
                            + 0.25 * ((v - torch.from_numpy(results[idx])) ** 2).mean())
                    opt.zero_grad(set_to_none=True)
                    loss.backward()
                    torch.nn.utils.clip_grad_norm_(net.parameters(), 1.0)
                    opt.step()
                    if epoch == 0:
                        same.append((logits.argmax(-1) == act).float().mean().item())
            print(f"{c + 1}/{chunks}: same move {np.mean(same):.3f} ({time.time() - t0:.0f}s)", flush=True)
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    torch.save({"model": net.state_dict(), "config": {"game": a.game, "env_kwargs": {}},
                "net": {"obs_dim": spec.obs_dim, "action_dim": spec.action_dim, "hidden": a.hidden, "blocks": 0}}, out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
