"""Train the Azul bot on its own look-ahead (AlphaZero's idea, on ordinary processors).

    python -m tabletop_rl.games.azul.train --run-dir runs/azul --minutes 60
    python -m tabletop_rl.games.azul.train --run-dir runs/azul3 --players 3 --minutes 60
    python -m tabletop_rl.games.azul.train --match A.npz planner --sims 200 --games 1000

Each round plays games between copies of the network, all thinking ahead
(``azul_core.Net.selfplay``), and then teaches the network what the search found: which moves
it preferred, and how good the positions were (halfway between the search's estimate and who
won). A network plays with one number of players (``--players``); with more than two it values
the position for everyone, itself first. Started again with the same ``--run-dir``, it goes on; ``--start`` begins from the
weights of another checkpoint, such as one of the ordinary trainer (``rl.train``).

``latest.npz`` is what the site and the other tools read.
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import numpy as np

from tabletop_rl.rl.agents import ckpt_meta, load_params, save_npz, state_dict_to_params

from .env import BOTS, N_PLAYERS, AzulEnv
from .lookahead import rust_net


def match(a: dict, b: dict | str, games: int, sims: int = 0, other_sims: int = 0, seed: int = 1, threads: int = 4,
          **kw) -> dict:
    """One seat for ``a``, the others for ``b`` (weights, or a scripted bot's name): wins in %
    with ties split, the 95% margin, and average points. Even is 50 for two, 25 for four."""
    net = rust_net(a)
    n = net.n_players
    x = net.matches(b if isinstance(b, str) else rust_net(b), games, sims, other_sims, seed, threads, **kw)
    groups = x[: len(x) // n * n, 0].reshape(-1, n).mean(1)     # games of a group share their tiles
    return {"win": 100 * float(x[:, 0].mean()), "margin": 196 * float(groups.std()) / len(groups) ** 0.5,
            "points": float(x[:, 1].mean()), "other": float(x[:, 2].mean()), "games": len(x)}


def make_net(spec, hidden):
    """The ordinary network; with more than two players its value head has a number for each."""
    import torch

    from tabletop_rl.rl.policy import PolicyNet
    net = PolicyNet(spec.obs_dim, spec.action_dim, hidden)
    if spec.n_players > 2:
        net.v = torch.nn.Linear(net.v.in_features, spec.n_players)
        torch.nn.init.orthogonal_(net.v.weight)
        torch.nn.init.zeros_(net.v.bias)
    return net


def train(a: argparse.Namespace) -> None:
    import torch

    torch.set_num_threads(a.threads)
    run = Path(a.run_dir)
    run.mkdir(parents=True, exist_ok=True)
    latest = run / "latest.pt"
    ck = {"config": {"game": "azul", "env_kwargs": {"n_players": a.players or N_PLAYERS}}, "iteration": 0, "total_games": 0,
          "net": {"hidden": a.hidden, "blocks": 0}}
    torch.manual_seed(a.seed)
    if latest.exists():
        ck = torch.load(latest, map_location="cpu", weights_only=False)
    elif a.start:
        ck |= {k: v for k, v in torch.load(a.start, map_location="cpu", weights_only=False).items() if k in ("net", "model")}
    env = AzulEnv(**ck["config"]["env_kwargs"])
    spec = env.spec
    if a.players and a.players != spec.n_players:
        raise SystemExit(f"{latest} is for {spec.n_players} players")
    ck["net"] = {**ck["net"], "obs_dim": spec.obs_dim, "action_dim": spec.action_dim}
    net = make_net(spec, ck["net"]["hidden"])
    opt = torch.optim.AdamW(net.parameters(), lr=a.lr, weight_decay=1e-4)
    if "model" in ck:
        net.load_state_dict(ck["model"])
    if "search_opt" in ck:
        opt.load_state_dict(ck["search_opt"])
    for g in opt.param_groups:
        g["lr"] = a.lr
    parent = None
    if a.vs:
        parent = {Path(x).stem: x if x in BOTS else load_params(x)[0] for x in a.vs}
    rng = np.random.default_rng([a.seed, ck["iteration"]])
    buf: list[dict] = []
    old = run / "buffer.npz"
    if old.exists() and latest.exists():
        with np.load(old) as z:
            buf = [{k: z[k] for k in z.files}]
        buf[0]["target"] = buf[0]["target"].reshape(len(buf[0]["obs"]), -1)
    begin = time.time()
    while time.time() - begin < 60 * a.minutes:
        t0, it = time.time(), ck["iteration"]
        d = rust_net(state_dict_to_params(net.state_dict())).selfplay(
            a.games, a.sims, a.quick, a.full, (a.seed << 40) + (it << 20), a.threads, a.top, a.scale)
        new = {"obs": d["obs"].astype(np.float16), "mask": np.packbits(d["mask"], axis=1),
               "policy": d["policy"].astype(np.float16), "searched": d["searched"],
               "target": (a.mix * d["result"] + (1 - a.mix) * d["value"]).astype(np.float32)}
        surprise = float(np.mean((d["value"] - d["result"]) ** 2))
        buf.append(new)
        while len(buf) > 1 and sum(len(x["target"]) for x in buf[1:]) >= a.buffer:
            buf.pop(0)
        t1 = time.time()
        sizes = np.array([len(x["target"]) for x in buf])
        steps = max(1, round(a.reuse * len(new["target"]) / a.minibatch))
        sums = np.zeros(3)
        for _ in range(steps):
            some = [(x, rng.integers(0, len(x["target"]), k))
                    for x, k in zip(buf, rng.multinomial(a.minibatch, sizes / sizes.sum()))]
            obs, bits, pi, on, z = (torch.from_numpy(np.concatenate([x[k][i] for x, i in some]))
                                    for k in ("obs", "mask", "policy", "searched", "target"))
            mask = torch.from_numpy(np.unpackbits(bits.numpy(), axis=1, count=spec.action_dim).astype(bool))
            mask[~mask.any(1)] = True                # between rounds there is nothing to choose
            logits, v = net(obs.float(), mask)
            logp, pi = torch.log_softmax(logits, -1), pi.float()
            # how far the network is from what the search found (their entropy taken off)
            kl = (torch.where(pi > 0, pi * (pi.clamp_min(1e-9).log() - logp), 0.0).sum(-1) * on).sum() / on.sum().clamp_min(1)
            miss = ((v.reshape(z.shape) - z) ** 2).mean()
            opt.zero_grad(set_to_none=True)
            (kl + a.value_weight * miss).backward()
            torch.nn.utils.clip_grad_norm_(net.parameters(), 1.0)
            opt.step()
            sums += kl.item(), miss.item(), 1
        ck.update(model=net.state_dict(), search_opt=opt.state_dict(), iteration=it + 1,
                  total_games=ck["total_games"] + a.games)
        torch.save(ck, run / "latest.pt.tmp")
        (run / "latest.pt.tmp").replace(latest)
        params = state_dict_to_params(net.state_dict())
        save_npz(run / "latest.npz", params, ckpt_meta(ck))
        row = {"round": it + 1, "games": ck["total_games"], "rows": len(new["target"]), "t_play": t1 - t0,
               "t_learn": time.time() - t1, "rounds_per_game": d["rounds"] / a.games, "points": d["points"] / spec.n_players / a.games,
               "policy_gap": sums[0] / sums[2], "value_error": sums[1] / sums[2], "surprise": surprise}
        if (it + 1) % a.eval_every == 0:
            for name, b in (parent or {}).items():
                m = match(params, b, a.eval_games, a.eval_sims, a.eval_sims, seed=77, threads=a.threads)
                row[f"win_vs_{name}"] = m["win"]
        if a.keep and (it + 1) % a.keep == 0:
            save_npz(run / f"ckpt_{it + 1:04d}.npz", params, ckpt_meta(ck))
        with (run / "metrics.jsonl").open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(row) + "\n")
        print(" ".join(f"{k} {x:.4g}" for k, x in row.items()), flush=True)
    if buf:
        with (run / "buffer.tmp").open("wb") as fh:
            np.savez(fh, **{k: np.concatenate([x[k] for x in buf]) for k in buf[0]})
        (run / "buffer.tmp").replace(old)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--match", nargs=2, metavar=("A", "B"), help="play A (.npz) against B (.npz or a scripted bot)")
    ap.add_argument("--run-dir")
    ap.add_argument("--start", help="a .pt checkpoint whose weights a new run starts from")
    ap.add_argument("--players", type=int, help=f"2 to 4, for a new run (default {N_PLAYERS})")
    ap.add_argument("--minutes", type=float, default=30)
    ap.add_argument("--hidden", type=int, nargs="+", default=[512, 512])
    ap.add_argument("--games", type=int, default=256, help="per round (or in a match)")
    ap.add_argument("--sims", type=int, default=64, help="positions looked at for a move that is learned from")
    ap.add_argument("--quick", type=int, default=16, help="for the other moves")
    ap.add_argument("--full", type=float, default=0.5, help="share of moves learned from")
    ap.add_argument("--top", type=int, default=16, help="moves compared")
    ap.add_argument("--scale", type=float, default=0.25, help="weight of measured results against the network's opinion")
    ap.add_argument("--mix", type=float, default=0.5, help="share of the game's result in the value's target")
    ap.add_argument("--buffer", type=int, default=400_000, help="positions kept")
    ap.add_argument("--reuse", type=float, default=4, help="times each position is learned from")
    ap.add_argument("--minibatch", type=int, default=1024)
    ap.add_argument("--lr", type=float, default=5e-4)
    ap.add_argument("--value-weight", type=float, default=1.0)
    ap.add_argument("--threads", type=int, default=4)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--eval-every", type=int, default=10)
    ap.add_argument("--eval-games", type=int, default=600)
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
