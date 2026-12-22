"""Teach a new network to play like an existing one, as a head start.

    python -m tabletop_rl.rl.distill --teacher runs/v2/latest.pt --out runs/x/init.pt \\
        --hidden 768 --blocks 3 --games 60000

Self-play games of the teacher; the student learns its move probabilities and
the games' results. The output is a checkpoint for ``train --set init_from=...``
(the teacher's training-only value network is carried over).
"""

from __future__ import annotations

import argparse
import time
from pathlib import Path

import numpy as np
import torch

from .agents import state_dict_to_params
from .opponents import Mix
from .policy import PolicyNet
from .rollout import RolloutPool


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--teacher", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--hidden", type=int, nargs="+", default=[512])
    ap.add_argument("--blocks", type=int, default=3)
    ap.add_argument("--games", type=int, default=60000)
    ap.add_argument("--chunk", type=int, default=3000)
    ap.add_argument("--epochs", type=int, default=3)
    ap.add_argument("--lr", type=float, default=1e-3)
    ap.add_argument("--workers", type=int, default=6)
    a = ap.parse_args(argv)
    dev = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    src = torch.load(a.teacher, map_location="cpu", weights_only=False)
    net, cfg = src["net"], src["config"]
    torch.manual_seed(0)
    teacher = PolicyNet(net["obs_dim"], net["action_dim"], net["hidden"], net.get("blocks", 0)).to(dev)
    teacher.load_state_dict(src["model"])
    student = PolicyNet(net["obs_dim"], net["action_dim"], a.hidden, a.blocks).to(dev)
    opt = torch.optim.Adam(student.parameters(), lr=a.lr, eps=1e-5)
    chunks = max(1, a.games // a.chunk)
    pool = RolloutPool(cfg["game"], cfg.get("env_kwargs") or {}, a.workers, 64)
    rng = np.random.default_rng(0)
    try:
        pool.set_params(state_dict_to_params(src["model"]), [])
        for c in range(chunks):
            t0 = time.time()
            b, _ = pool.collect(rng.integers(0, 2 ** 31 - 1, a.chunk), [7, c], Mix(1.0, 0.0, 0.0), lam=1.0)
            for g in opt.param_groups:
                g["lr"] = a.lr * (1 - 0.95 * c / chunks)
            kls, same = [], []
            for _ in range(a.epochs):
                for idx in np.array_split(rng.permutation(len(b["act"])), max(1, len(b["act"]) // 4096)):
                    idx = np.sort(idx)
                    o, m, r = (torch.from_numpy(b[k][idx]).to(dev) for k in ("obs", "mask", "ret"))
                    with torch.no_grad():
                        lt = torch.log_softmax(teacher(o, m)[0], -1)
                    logits, v = student(o, m)
                    ls = torch.log_softmax(logits, -1)
                    kl = torch.where(m, lt.exp() * (lt - ls), torch.zeros_like(lt)).sum(-1).mean()
                    opt.zero_grad(set_to_none=True)
                    (kl + 0.25 * ((v - r) ** 2).mean()).backward()
                    torch.nn.utils.clip_grad_norm_(student.parameters(), 1.0)
                    opt.step()
                    kls.append(kl.item())
                    same.append((ls.argmax(-1) == lt.argmax(-1)).float().mean().item())
            print(f"{c + 1}/{chunks}: kl {np.mean(kls):.4f} same move {np.mean(same):.3f} "
                  f"({time.time() - t0:.1f}s)", flush=True)
    finally:
        pool.close()
    out = {"model": student.state_dict(), "net": {**net, "hidden": a.hidden, "blocks": a.blocks}, "config": cfg}
    if src.get("critic"):
        out["critic"] = src["critic"]
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    torch.save(out, a.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
