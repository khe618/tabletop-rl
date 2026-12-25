"""A head start for self-play: a network that has watched the scripted ``merchant`` play itself.

    python -m tabletop_rl.games.fairweather.teach --out runs/fairweather/init.pt
    python -m tabletop_rl.rl.train --game fairweather --run-dir runs/fairweather --minutes 60 \\
        --config tabletop_rl/games/fairweather/training.json --set init_from=runs/fairweather/init.pt

From random play, games are four times as long, almost nobody builds, and self-play takes hours
to get anywhere. The network learns the merchant's moves, with some of the chance spread over all
others (``--open``) so that it goes on trying things, and who won.
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import numpy as np
import torch

from tabletop_rl.rl.policy import make_net

from .env import N_ACTIONS, OBS_DIM
from .vec_env import FairweatherVecEnv


def watch(games: int, seed: int) -> tuple[np.ndarray, ...]:
    """Every decision of that many games of merchants: (observations, legal moves, move, result)."""
    v = FairweatherVecEnv(games, seed)
    parts, turn = [], 0
    while True:
        e, s = v.to_act()
        if not len(e):
            break
        o, m = np.empty((len(e), OBS_DIM), np.float32), np.empty((len(e), N_ACTIONS), bool)
        v.observe_into(o, e, s)
        v.masks_into(m, e, s)
        a = v.scripted_act("merchant", e, s, seed + turn)
        parts.append((o.astype(np.float16), m, a, e, s))
        v.step(e, s, a)
        turn += 1
    o, m, a, e, s = (np.concatenate(x) for x in zip(*parts))
    results = np.stack([v.rewards(i) for i in range(games)])
    return o, m, a, results[e, s]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", required=True)
    ap.add_argument("--config", default=str(Path(__file__).parent / "training.json"), help="the network's sizes")
    ap.add_argument("--games", type=int, default=4000)
    ap.add_argument("--open", type=float, default=0.1)
    ap.add_argument("--batch", type=int, default=2048)
    ap.add_argument("--lr", type=float, default=1e-3)
    x = ap.parse_args(argv)
    config = json.loads(Path(x.config).read_text())
    net = {"obs_dim": OBS_DIM, "action_dim": N_ACTIONS, "hidden": config["hidden"], "items": config["items"],
           "item_width": config["item_width"]}
    torch.manual_seed(0)
    model = make_net(net)
    opt = torch.optim.Adam(model.parameters(), lr=x.lr)
    t, chunk = time.time(), 500
    for k in range(max(1, x.games // chunk)):
        obs, mask, act, res = watch(chunk, 1_000_000 + k * chunk)
        sums, n = np.zeros(3), 0
        for idx in np.array_split(np.random.default_rng(k).permutation(len(act)), len(act) // x.batch):
            m, a = torch.from_numpy(mask[idx]), torch.from_numpy(act[idx])
            logits, value = model(torch.from_numpy(obs[idx]).float(), m)
            logp = torch.log_softmax(logits, -1)
            theirs = -logp.gather(1, a[:, None]).mean()
            spread = -(torch.where(m, logp, 0.0).sum(-1) / m.sum(-1)).mean()
            miss = 0.5 * ((value - torch.from_numpy(res[idx])) ** 2).mean()
            loss = (1 - x.open) * theirs + x.open * spread + 0.5 * miss
            opt.zero_grad(set_to_none=True)
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            opt.step()
            sums += [theirs.item(), miss.item(), (logits.argmax(1) == a).float().mean().item()]
            n += 1
        print(f"{(k + 1) * chunk} games, {time.time() - t:.0f}s: loss {sums[0] / n:.3f}, value {sums[1] / n:.3f}, "
              f"same move {100 * sums[2] / n:.1f}%", flush=True)
    Path(x.out).parent.mkdir(parents=True, exist_ok=True)
    torch.save({"model": model.state_dict(), "net": net, "config": config, "iteration": 0, "total_games": 0}, x.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
