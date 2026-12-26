"""Teach a trained Azul bot to judge the positions between two rounds.

    python -m tabletop_rl.games.azul.between play --agent A.npz --out d1.npz --minutes 20 --seed 1
    python -m tabletop_rl.games.azul.between play --agent A.npz --out d2.npz --minutes 20 --seed 2 --last
    python -m tabletop_rl.games.azul.between fit --agent A.npz --data d1.npz d2.npz --out B.npz --minutes 8

Looking ahead stops where a round ends, because the next one's tiles aren't known. So the more
moves the bot looks at, the more its choice hangs on what the network says about those
positions. A game has only four or so of them among some fifty ordinary ones, and the network
learned them as an aside. Here a small network of their own learns nothing else, from quick
games of the bot against itself.

Who won one game says little about a position. ``play --last`` therefore plays on 8 times from
each position before the fifth round, with new tiles, and records the average. The network is
also shown each position from every seat (``net::Between`` in ``rust/azul_core`` averages them).
``B.npz`` is the bot with that network inside; everything else in it stays as it was.
"""

from __future__ import annotations

import argparse
import time

import numpy as np

from tabletop_rl.rl.agents import load_params, save_npz

from .env import AzulEnv
from .lookahead import rust_net

SIMS = 4                    # positions looked at per move: many quick games teach more than a few good ones
REPS, LAST = 8, 4           # how often `--last` plays on, and after which round
WEIGHT = 6.0                # of an average of REPS games; one game counts 1


def play(net, minutes: float, seed: int, last: bool, threads: int = 4, games: int = 1000) -> dict[str, np.ndarray]:
    """Positions between rounds and how they ended, for the seat that starts the next round first."""
    obs, result, begin, i = [], [], time.time(), 0
    while i == 0 or time.time() - begin < 60 * minutes:
        start = (seed << 40) + (i << 20)
        if last:
            o, r = net.redeals(games, REPS, SIMS, start, threads, at=LAST)
            r = r.mean(1)
        else:
            d = net.selfplay(games, SIMS, SIMS, 0.0, start, threads, noise=0.5)
            between = ~d["mask"].any(1)
            o, r = d["obs"][between], d["result"][between]
        obs.append(o.astype(np.float16))
        result.append(r)
        i += 1
    x = np.concatenate(obs)
    return {"obs": x, "result": np.concatenate(result), "weight": np.full(len(x), WEIGHT if last else 1.0, np.float32)}


def fit(n: int, data: list[dict[str, np.ndarray]], minutes: float, hidden: int = 256, lr: float = 1e-3,
        minibatch: int = 2048, seed: int = 0, threads: int = 4) -> dict[str, np.ndarray]:
    """The network's weights as ``rust_net`` reads them (``extra``)."""
    import torch
    from torch import nn

    torch.set_num_threads(threads)
    torch.manual_seed(seed)
    obs, result, weight = (np.concatenate([d[k] for d in data]) for k in ("obs", "result", "weight"))
    if n == 2:
        result = np.concatenate([result, -result], 1)
    # the table is empty between rounds, so most of what comes before the seats is always 0
    start = AzulEnv(n_players=n).obs_layout["me.wall"].start
    used = np.flatnonzero(obs[:, :start].any(0))
    table, seats = torch.from_numpy(obs[:, used]), torch.from_numpy(obs[:, start:].reshape(len(obs), n, -1))
    width, result, weight = obs.shape[1], torch.from_numpy(result).float(), torch.from_numpy(weight)
    del obs
    first = nn.Linear(len(used) + n * seats.shape[2] + n, hidden)
    second, v = nn.Linear(hidden, hidden), nn.Linear(hidden, n)
    net = nn.Sequential(first, nn.ReLU(), second, nn.ReLU(), v)
    opt = torch.optim.AdamW(net.parameters(), lr=lr, weight_decay=1e-3)
    who, begin = torch.eye(n), time.time()
    while (done := (time.time() - begin) / (60 * minutes)) < 1:
        for g in opt.param_groups:
            g["lr"] = lr * min(1.0, 1.6 * (1 - done) + 0.02)
        i, k = torch.randint(0, len(table), (minibatch,)), int(torch.randint(0, n, (1,)))
        x = torch.cat([table[i].float(), seats[i].roll(-k, 1).flatten(1).float(), who[k].expand(minibatch, n)], 1)
        loss = (((net(x) - result[i].roll(-k, 1)) ** 2).mean(1) * weight[i]).mean()
        opt.zero_grad(set_to_none=True)
        loss.backward()
        opt.step()

    def layer(x):
        return x.weight.detach().numpy().T.copy(), x.bias.detach().numpy().copy()
    w, b = layer(first)
    whole = np.zeros((width, hidden), np.float32)
    whole[used], whole[start:] = w[:len(used)], w[len(used):-n]
    (w2, b2), (wv, bv) = layer(second), layer(v)
    outs = 1 if n == 2 else n
    return {"between.W0": whole, "between.b0": b, "between.seat": w[-n:].copy(), "between.W1": w2, "between.b1": b2,
            "between.v_W": wv[:, :outs].copy(), "between.v_b": bv[:outs].copy()}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("what", choices=("play", "fit"))
    ap.add_argument("--agent", required=True, help="the trained bot (.npz)")
    ap.add_argument("--out", required=True)
    ap.add_argument("--minutes", type=float, default=10)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--threads", type=int, default=4)
    ap.add_argument("--last", action="store_true", help="only positions before round 5, each played on 8 times")
    ap.add_argument("--games", type=int, default=1000, help="games played at a time")
    ap.add_argument("--data", nargs="+", default=[], help="files of `play`")
    a = ap.parse_args(argv)
    params, meta = load_params(a.agent)
    net = rust_net(params)
    if a.what == "play":
        rows = play(net, a.minutes, a.seed, a.last, a.threads, a.games)
        np.savez(a.out, **rows)
        print(f"{len(rows['obs'])} positions")
        return 0
    if not a.data:
        ap.error("fit needs --data")
    data = []
    for name in a.data:
        with np.load(name) as z:
            data.append({k: z[k] for k in ("obs", "result", "weight")})
    params["extra"] = {**params.get("extra", {}), **fit(net.n_players, data, a.minutes, threads=a.threads, seed=a.seed)}
    save_npz(a.out, params, meta)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
