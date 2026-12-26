"""Teach a new network to play like the scripted ``builder``, as a head start.

    python -m tabletop_rl.games.ticket_to_ride.clone --out runs/ttr_clone.pt

Self-play from nothing settles on rushing long routes: a ticket pays only once its whole
way is built, so the network never finds out what finishing one is worth. Starting from a
bot that does finish them, it keeps doing so. The output is a checkpoint for
``train --set init_from=...``.
"""

from __future__ import annotations

import argparse
import multiprocessing as mp
import random
import time
from pathlib import Path

import numpy as np

from tabletop_rl.rl.env import make_env

GAME = "ticket_to_ride"
PARTS = 16


def play(job) -> tuple[np.ndarray, ...]:
    """Observation, packed legal mask, move and result of every real choice the builders
    make in these games (a third of them with a ``sprinter`` in one seat)."""
    seeds, n = job
    env = make_env(GAME, n_players=n)
    obs, masks, acts, results = [], [], [], []
    for s in seeds:
        rng = random.Random(s)
        env.reset(s)
        names = ["builder"] * n
        if s % 3 == 0:
            names[s // 3 % n] = "sprinter"
        bots = [env.scripted(n) for n in names]
        who = []
        while not env.done:
            step = {}
            for p in env.to_act():
                m = env.legal_mask(p)
                step[p] = bots[p](env, p, rng)
                if names[p] == "builder" and m.sum() > 1:
                    obs.append(env.observe(p).astype(np.float16))
                    masks.append(np.packbits(m))
                    acts.append(step[p])
                    who.append(p)
            env.step(step)
        r = env.rewards()
        results += [r[p] for p in who]
    return np.array(obs), np.array(masks), np.array(acts), np.array(results, dtype=np.float32)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", required=True)
    ap.add_argument("--players", type=int, default=3)
    ap.add_argument("--hidden", type=int, nargs="+", default=[512, 512])
    ap.add_argument("--games", type=int, default=11200)
    ap.add_argument("--chunk", type=int, default=1600)
    ap.add_argument("--epochs", type=int, default=3)
    ap.add_argument("--lr", type=float, default=1e-3)
    ap.add_argument("--workers", type=int, default=4)
    a = ap.parse_args(argv)
    import torch                    # the workers do without it
    from tabletop_rl.rl.policy import PolicyNet

    spec = make_env(GAME, n_players=a.players).spec
    torch.manual_seed(0)
    net = PolicyNet(spec.obs_dim, spec.action_dim, a.hidden, 0)
    opt = torch.optim.Adam(net.parameters(), lr=a.lr, eps=1e-5)
    rng = np.random.default_rng(0)
    chunks = max(1, a.games // a.chunk)
    with mp.get_context("spawn").Pool(a.workers) as pool:
        for c in range(chunks):
            t0 = time.time()
            first = 10_000_000 + c * a.chunk
            got = pool.map(play, [(range(first + i, first + a.chunk, PARTS), a.players) for i in range(min(PARTS, a.chunk))])
            obs, masks, acts, results = (np.concatenate(x) for x in zip(*got))
            for g in opt.param_groups:
                g["lr"] = a.lr * (1 - 0.95 * c / chunks)
            same = []               # on moves it hasn't trained on yet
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
    torch.save({"model": net.state_dict(), "config": {"game": GAME, "env_kwargs": {"n_players": a.players}},
                "net": {"obs_dim": spec.obs_dim, "action_dim": spec.action_dim, "hidden": a.hidden, "blocks": 0}}, out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
