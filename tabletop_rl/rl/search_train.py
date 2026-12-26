"""Train a bot on what looking ahead finds, instead of only on who won.

    python -m tabletop_rl.rl.search_train --game splendor --start runs/x/latest.pt --run-dir runs/y --minutes 30

Self-play with the network in every seat. At most decisions each likely move is tried
out (``search.Searcher``), on the same deals, so the network learns how the moves
compare there and not just how the whole game went. It maximises
``sum(pi * measured result) - KL(pi || pi_old) / eta``: the measurements enter linearly,
so their errors average out over positions, and the best answer is the search's own
``pi_old * exp(eta * result)``. Decisions without a search only hold the network in
place. The value learns the game's result, averaged with the search's estimate where
there is one.

For processors without a graphics card: the workers play on numpy, the learner uses
torch between their rounds. ``latest.pt`` can go on here (same ``--run-dir``) or in the
ordinary trainer (``--resume``).
"""

from __future__ import annotations

import argparse
import importlib
import json
import time
from pathlib import Path

import numpy as np

from .agents import ckpt_meta, load_params, save_npz, state_dict_to_params
from .npolicy import forward, log_softmax
from .search import match, one_thread_pool


def play(job) -> dict:
    """Self-play games as rows: obs, mask, log-probabilities then, measured results of the
    moves tried (minus their average, 0 elsewhere), searched?, value target."""
    game, params, games, seed, kw, frac = job
    rng = np.random.default_rng([seed, 5])
    s_ = importlib.import_module(f"tabletop_rl.games.{game}.search").Searcher(params, seed=seed, **kw)
    v = s_.make(games)
    for i in range(games):
        v.reset(i, seed + i)
    rows, final = [], None
    while True:
        e, s = v.to_act()
        if not len(e):
            break
        o, m = np.empty((len(e), s_.obs_dim), np.float32), np.empty((len(e), s_.n_actions), bool)
        v.observe_into(o, e, s)
        v.masks_into(m, e, s)
        lg = forward(params, o, m)[0]
        logp = log_softmax(lg)
        jobs = [j for j in s_.candidates(o, lg) if rng.random() < frac]
        q, done, root = np.zeros(logp.shape, np.float16), np.zeros(len(e), bool), np.zeros(len(e), np.float32)
        for (i, c), x in zip(jobs, s_.measure(v, e, s, jobs)):
            w, r = np.exp(logp[i, c]), x.mean(1)
            root[i] = (w * r).sum() / w.sum()
            q[i, c] = r - root[i]
            done[i] = True
        a = np.where(m, logp + rng.gumbel(size=logp.shape), -np.inf).argmax(1)
        rows.append((o.astype(np.float16), m, logp.clip(-1e4).astype(np.float16), q, done, root, e, s))
        for d in v.step(e, s, a).tolist():
            r = np.asarray(v.rewards(d))
            final = np.zeros((games, len(r)), np.float32) if final is None else final
            final[d] = r
    obs, mask, logp, q, done, root, e, s = (np.concatenate(x) for x in zip(*rows))
    z = final[e, s]
    return {"obs": obs, "mask": mask, "logp": logp, "q": q, "done": done, "z": np.where(done, (z + root) / 2, z)}


def main(argv=None) -> int:
    import torch

    from .policy import make_net
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--game", required=True)
    ap.add_argument("--start", required=True, help="a trainer checkpoint (.pt)")
    ap.add_argument("--run-dir", required=True)
    ap.add_argument("--minutes", type=float, default=30)
    ap.add_argument("--games", type=int, default=192, help="per round")
    ap.add_argument("--buffer", type=int, default=6, help="rounds of games kept for training")
    ap.add_argument("--epochs", type=float, default=3, help="passes over a round's worth of new rows")
    ap.add_argument("--sims", type=int, default=16)
    ap.add_argument("--horizon", type=int, default=2, help="own decisions played on before the value network; -1: to the end")
    ap.add_argument("--top", type=int, default=5)
    ap.add_argument("--min-prob", type=float, default=0.02)
    ap.add_argument("--eta", type=float, default=10.0)
    ap.add_argument("--frac", type=float, default=1.0, help="share of decisions searched")
    ap.add_argument("--lr", type=float, default=1e-4)
    ap.add_argument("--minibatch", type=int, default=4096)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--eval-every", type=int, default=10, help="rounds between matches against --vs")
    ap.add_argument("--eval-games", type=int, default=6000)
    ap.add_argument("--vs", nargs="*", default=[], help="weights (.npz) or scripted bots; the start is always played")
    a = ap.parse_args(argv)
    torch.set_num_threads(a.workers)
    run = Path(a.run_dir)
    run.mkdir(parents=True, exist_ok=True)
    cont = (run / "latest.pt").exists()
    first = torch.load(a.start, map_location="cpu", weights_only=False)
    ck = torch.load(run / "latest.pt", map_location="cpu", weights_only=False) if cont else first
    against = {"start": state_dict_to_params(first["model"])}
    for x in a.vs:
        name = Path(x).parent.name if Path(x).stem == "latest" else Path(x).stem
        against[name] = load_params(x)[0] if x.endswith(".npz") else x
    model = make_net(ck["net"])
    model.load_state_dict(ck["model"])
    opt = torch.optim.Adam(model.parameters(), lr=a.lr, eps=1e-5)
    if "search_opt" in ck:
        opt.load_state_dict(ck["search_opt"])
        for g in opt.param_groups:
            g["lr"] = a.lr
    r = ck.get("search_rounds", 0)
    kw = dict(sims=a.sims, top=a.top, min_prob=a.min_prob, horizon=None if a.horizon < 0 else a.horizon)
    rng = np.random.default_rng([a.seed, r])
    part = max(1, a.games // (2 * a.workers))
    buf = []
    with one_thread_pool(a.workers) as pool:
        begin = time.time()         # starting the workers does not count, so a short run still gets a round
        while time.time() - begin < a.minutes * 60:
            t0 = time.time()
            params = state_dict_to_params(model.state_dict())
            base = a.seed * 1_000_000_000 + r * 10_000
            jobs = [(a.game, params, part, base + i * part, kw, a.frac) for i in range(2 * a.workers)]
            out = pool.map(play, jobs, chunksize=1)
            t1 = time.time()
            b = {k: torch.from_numpy(np.concatenate([x[k] for x in out])) for k in out[0]}
            buf = (buf + [b])[-a.buffer:]
            sizes = np.array([len(x["z"]) for x in buf])
            stats = []
            for _ in range(max(1, int(a.epochs * len(b["z"]) / a.minibatch))):
                parts = []
                for x, k in zip(buf, rng.multinomial(a.minibatch, sizes / sizes.sum())):
                    i = torch.from_numpy(rng.integers(0, len(x["z"]), k))
                    parts.append([x[f][i] for f in ("obs", "mask", "logp", "q", "done", "z")])
                o, m, old, q, d, z = (torch.cat(p) for p in zip(*parts))
                old = torch.log_softmax(old.float().masked_fill(~m, -1e9), -1)
                lg, v = model(o.float(), m)
                lp = torch.log_softmax(lg, -1)
                kl = torch.where(m, lp.exp() * (lp - old), torch.zeros_like(lp)).sum(-1)
                gain = (lp.exp() * q.float()).sum(-1)
                vl = 0.5 * ((v - z) ** 2).mean()
                opt.zero_grad(set_to_none=True)
                (kl.mean() - a.eta * gain.mean() + 0.5 * vl).backward()
                torch.nn.utils.clip_grad_norm_(model.parameters(), 0.5)
                opt.step()
                stats.append((kl[d].mean().item(), kl[~d].mean().item(), gain[d].mean().item(), vl.item()))
            r += 1
            ck.update(model=model.state_dict(), search_opt=opt.state_dict(), search_rounds=r)
            torch.save(ck, run / "latest.pt.tmp")
            (run / "latest.pt.tmp").replace(run / "latest.pt")
            save_npz(run / "latest.npz", state_dict_to_params(ck["model"]), ckpt_meta(ck))
            kl_, keep, gain_, vl_ = np.mean(stats, 0)
            searched = int(b["done"].sum())
            row = {"round": r, "rows": len(b["z"]), "searched": searched, "t_play": t1 - t0, "t_learn": time.time() - t1,
                   "kl_search": kl_, "kl_keep": keep, "gain": gain_, "value_loss": vl_}
            if a.eval_every and r % a.eval_every == 0:
                me = state_dict_to_params(ck["model"])
                for name, opp in against.items():
                    x = match(a.game, me, opp, a.eval_games, seed=900 + r, workers=a.workers)
                    row[f"first_vs_{name}"] = x["first"]
            row["minutes"] = (time.time() - begin) / 60
            with (run / "metrics.jsonl").open("a", encoding="utf-8") as fh:
                fh.write(json.dumps({k: float(x) for k, x in row.items()}) + "\n")
            print(" ".join(f"{k} {x:.4g}" for k, x in row.items()), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
