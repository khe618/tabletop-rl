"""Train the Patchwork bot on its own look-ahead (AlphaZero's idea, on ordinary processors).

    python -m tabletop_rl.games.patchwork.train --run-dir runs/patchwork --minutes 60
    python -m tabletop_rl.games.patchwork.train --match A.npz planner --sims 200 --games 1000

Each round plays games between two copies of the network, both thinking ahead
(``patchwork_core.Net.selfplay``), and then teaches the network what the search found: which
moves it preferred, and how good the positions were (halfway between the search's estimate and
who won). Started again with the same ``--run-dir``, it goes on, with positions it plays anew.

The network treats a patch the same wherever it lies on the circle: what a patch says is shared
between the places of the circle, in the first layer (``Circle``). It is multiplied out for the
files, so whoever plays with the network sees an ordinary layer.

``latest.npz`` is what the site and the other tools read.
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import patchwork_core as _lc
import numpy as np

from tabletop_rl.rl.agents import ckpt_meta, load_params, save_npz

from .agent import rust_net
from .env import BOTS, PIECES, PatchworkEnv


def match(a: dict, b: dict | str, games: int, sims: int = 0, other_sims: int = 0, seed: int = 1, threads: int = 4,
          **kw) -> dict:
    """``a`` against ``b`` (weights, or a scripted bot's name): wins in %, the 95% margin, and
    average points. 50 is even."""
    x = rust_net(a).matches(b if isinstance(b, str) else rust_net(b), games, sims, other_sims, seed, threads, **kw)
    pairs = x[: len(x) // 2 * 2, 0].reshape(-1, 2).mean(1)      # games of a pair have the same circle
    return {"win": 100 * float(x[:, 0].mean()), "margin": 196 * float(pairs.std()) / len(pairs) ** 0.5,
            "points": float(x[:, 1].mean()), "other": float(x[:, 2].mean()), "games": len(x)}


def make_net(hidden: list[int], ranks: int = 10):
    """The network as a torch module (torch is only needed here)."""
    import torch
    from torch import nn

    circle = PatchworkEnv.obs_layout["circle"]
    patches = _lc.PATCHES

    class Circle(nn.Module):
        """The first layer's weights for the circle: (place, patch) to hidden units. A place is
        ``ranks`` numbers and a patch says the same to each of them everywhere."""

        def __init__(self, out: int):
            super().__init__()
            at = torch.arange(patches, dtype=torch.float32)
            # near and far: the first places apart, then slower and slower fading
            basis = [(at == i).float() for i in range(6)] + [torch.exp(-at / t) for t in (3.0, 6.0, 12.0, 30.0)]
            self.place = nn.Parameter(torch.stack(basis, 1)[:, :ranks].clone())
            facts = [[p["cost"] / 10, p["time"] / 6, p["income"] / 3, p["size"] / 8, 1.0] for p in PIECES[:patches]]
            self.register_buffer("facts", torch.cat([torch.eye(patches), torch.tensor(facts)], 1), persistent=False)
            self.says = nn.Parameter(torch.randn(self.facts.shape[1], ranks, out) * 0.02)

        def weight(self):
            says = torch.einsum("kf,fro->kro", self.facts, self.says)
            return torch.einsum("pr,kro->pko", self.place, says).reshape(patches * patches, -1)

    class PatchworkNet(nn.Module):
        def __init__(self):
            super().__init__()
            dims = [circle.start, *hidden]
            self.trunk = nn.ModuleList(nn.Linear(a, b) for a, b in zip(dims, dims[1:]))
            self.circle = Circle(hidden[0])
            self.pi, self.v = nn.Linear(hidden[-1], _lc.HEAD_DIM), nn.Linear(hidden[-1], 1)
            nn.init.zeros_(self.pi.weight)
            nn.init.zeros_(self.pi.bias)

        def forward(self, obs):
            """(what the head says, value)"""
            h = self.trunk[0](obs[:, :circle.start]) + obs[:, circle.start:] @ self.circle.weight()
            for layer in self.trunk[1:]:
                h = layer(torch.relu(h))
            h = torch.relu(h)
            return self.pi(h), self.v(h)[:, 0]

        def params(self) -> dict:
            f = lambda x: np.ascontiguousarray(x.detach().cpu().numpy(), dtype=np.float32)  # noqa: E731
            wb = lambda m: (f(m.weight.T), f(m.bias))  # noqa: E731
            trunk = [wb(m) for m in self.trunk]
            trunk[0] = np.concatenate([trunk[0][0], f(self.circle.weight())]), trunk[0][1]
            return {"trunk": trunk, "pi": wb(self.pi), "v": wb(self.v)}

    return PatchworkNet()


def losses(net, d: dict, mix: float):
    """How far the network is from what the search found (its entropy taken off), and the value's
    squared error."""
    import torch

    t = {k: torch.from_numpy(v) for k, v in d.items()}
    head, v = net(t["obs"])
    n, first = len(v), _lc.FIRST_PLACE
    # which patch: only rows with a policy have choices
    on = t["choices"].any(1)
    logp = torch.log_softmax(head[on, :first].masked_fill(~t["choices"][on], -1e9), -1)
    pi = t["choice_policy"][on]
    kl = torch.where(pi > 0, pi * (pi.clamp_min(1e-9).log() - logp), 0.0).sum()
    # where: a softmax over the places of each row
    of, pi = t["of"], t["place_policy"]
    if len(of):
        logit = (t["places"] * head[:, first:][of]).sum(1)
        top = torch.full((n,), -torch.inf).scatter_reduce(0, of, logit.detach(), "amax")
        total = torch.zeros(n).index_add(0, of, (logit - top[of]).exp())
        logp = logit - top[of] - total[of].log()
        kl = kl + torch.where(pi > 0, pi * (pi.clamp_min(1e-9).log() - logp), 0.0).sum()
    rows = on.sum() + (torch.bincount(of, minlength=n) > 0).sum()
    target = mix * t["result"] + (1 - mix) * t["value"]
    return kl / rows.clamp_min(1), ((v - target) ** 2).mean()


def train(a: argparse.Namespace) -> None:
    import torch

    torch.set_num_threads(a.threads)
    run = Path(a.run_dir)
    run.mkdir(parents=True, exist_ok=True)
    latest = run / "latest.pt"
    ck = {"config": {"game": "patchwork", "env_kwargs": {}}, "iteration": 0, "total_games": 0,
          "net": {"obs_dim": _lc.OBS_DIM, "action_dim": _lc.N_ACTIONS, "hidden": a.hidden, "blocks": 0}}
    torch.manual_seed(a.seed)
    if latest.exists():
        ck = torch.load(latest, map_location="cpu", weights_only=False)
    elif a.start:
        ck |= {k: v for k, v in torch.load(a.start, map_location="cpu", weights_only=False).items()
               if k in ("net", "model", "average")}
    net = make_net(ck["net"]["hidden"])
    opt = torch.optim.AdamW(net.parameters(), lr=a.lr, weight_decay=1e-4)
    # a running average of the weights plays the games and is what is saved to play with
    smooth = make_net(ck["net"]["hidden"])
    if "model" in ck:
        net.load_state_dict(ck["model"])
    smooth.load_state_dict(ck.get("average", net.state_dict()))
    if "opt" in ck:
        opt.load_state_dict(ck["opt"])
    for g in opt.param_groups:
        g["lr"] = a.lr
    rivals = {Path(x).stem: x if x in BOTS else load_params(x)[0] for x in a.vs}
    memory = _lc.Memory(a.buffer)
    rng = np.random.default_rng([a.seed, ck["iteration"]])
    begin = time.time()
    while time.time() - begin < 60 * a.minutes:
        t0, it = time.time(), ck["iteration"]
        d = rust_net(smooth.params()).selfplay(
            memory, a.games, a.sims, a.quick, a.full, (a.seed << 40) + (it << 20), a.threads, a.top, a.scale)
        t1 = time.time()
        if len(memory) < min(a.warm, a.buffer):      # started, or started again: more to draw from first
            ck.update(iteration=it + 1, total_games=ck["total_games"] + a.games)
            continue
        steps = max(1, round(a.reuse * d["rows"] / a.minibatch))
        sums = np.zeros(2)
        for _ in range(steps):
            kl, miss = losses(net, memory.draw(a.minibatch, int(rng.integers(2 ** 62))), a.mix)
            opt.zero_grad(set_to_none=True)
            (kl + a.value_weight * miss).backward()
            torch.nn.utils.clip_grad_norm_(net.parameters(), 1.0)
            opt.step()
            with torch.no_grad():
                for x, y in zip(smooth.parameters(), net.parameters()):
                    x.lerp_(y, 1 - a.average)
            sums += kl.item(), miss.item()
        ck.update(model=net.state_dict(), average=smooth.state_dict(), opt=opt.state_dict(), iteration=it + 1,
                  total_games=ck["total_games"] + a.games)
        torch.save(ck, run / "latest.pt.tmp")
        (run / "latest.pt.tmp").replace(latest)
        params = smooth.params()
        save_npz(run / "latest.npz", params, ckpt_meta(ck))
        row = {"round": it + 1, "games": ck["total_games"], "rows": d["rows"], "t_play": t1 - t0,
               "t_learn": time.time() - t1, "points": d["points"] / 2 / a.games, "open": d["open"] / 2 / a.games,
               "first_wins": 100 * d["starts"] / a.games, "squares": 100 * d["squares"] / a.games,
               "policy_gap": sums[0] / steps, "value_error": sums[1] / steps, "surprise": d["surprise"]}
        if (it + 1) % a.eval_every == 0:
            for name, b in rivals.items():
                row[f"win_vs_{name}"] = match(params, b, a.eval_games, a.eval_sims, a.eval_sims, seed=77,
                                              threads=a.threads)["win"]
        if a.keep and (it + 1) % a.keep == 0:
            save_npz(run / f"ckpt_{it + 1:04d}.npz", params, ckpt_meta(ck))
        with (run / "metrics.jsonl").open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(row) + "\n")
        print(" ".join(f"{k} {x:.4g}" for k, x in row.items()), flush=True)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--match", nargs=2, metavar=("A", "B"), help="play A (.npz) against B (.npz or a scripted bot)")
    ap.add_argument("--run-dir")
    ap.add_argument("--start", help="a .pt checkpoint whose weights a new run starts from")
    ap.add_argument("--minutes", type=float, default=30)
    ap.add_argument("--hidden", type=int, nargs="+", default=[384, 256])
    ap.add_argument("--games", type=int, default=256, help="per round (or in a match)")
    ap.add_argument("--sims", type=int, default=64, help="positions looked at for a move that is learned from")
    ap.add_argument("--quick", type=int, default=12, help="for the other moves")
    ap.add_argument("--full", type=float, default=0.4, help="share of moves learned from")
    ap.add_argument("--top", type=int, default=16, help="moves compared")
    ap.add_argument("--scale", type=float, default=0.25, help="weight of measured results against the network's opinion")
    ap.add_argument("--mix", type=float, default=0.5, help="share of the game's result in the value's target")
    ap.add_argument("--buffer", type=int, default=400_000, help="positions kept")
    ap.add_argument("--warm", type=int, default=30_000, help="positions to have before learning")
    ap.add_argument("--reuse", type=float, default=4, help="times each position is learned from")
    ap.add_argument("--minibatch", type=int, default=1024)
    ap.add_argument("--lr", type=float, default=1e-3)
    ap.add_argument("--average", type=float, default=0.995, help="how slowly the average follows the weights")
    ap.add_argument("--value-weight", type=float, default=1.0)
    ap.add_argument("--threads", type=int, default=4)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--eval-every", type=int, default=10)
    ap.add_argument("--eval-games", type=int, default=400)
    ap.add_argument("--eval-sims", type=int, default=0)
    ap.add_argument("--other-sims", type=int, help="in a match, B's --sims (the same as A's if left out)")
    ap.add_argument("--vs", nargs="*", default=["planner"], help="opponents to measure against (.npz or scripted bots)")
    ap.add_argument("--keep", type=int, default=0, help="also keep every so many rounds' weights")
    a = ap.parse_args(argv)
    if a.match:
        x, y = (p if p in BOTS else load_params(p)[0] for p in a.match)
        t = time.time()
        m = match(x, y, a.games, a.sims, a.sims if a.other_sims is None else a.other_sims, a.seed, a.threads)
        print(f"A wins {m['win']:.1f}% +/- {m['margin']:.1f} of {m['games']} games, {m['points']:.1f} to "
              f"{m['other']:.1f} points ({time.time() - t:.0f}s)", flush=True)
        return 0
    if not a.run_dir:
        ap.error("--run-dir or --match is required")
    train(a)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
