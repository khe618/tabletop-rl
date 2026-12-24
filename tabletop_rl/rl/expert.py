"""Expert iteration: the network learns the moves its own search prefers.

    python -m tabletop_rl.rl.expert --start runs/v2/latest.pt --run-dir runs/x --minutes 30

The game is the checkpoint's; ``search.py`` says what it needs from one.
Self-play with the network in every seat. Many decisions are searched
(``search.Searcher``, on the graphics card). On those the network maximises
``sum(pi * measured result) - KL(pi || pi_old) / eta``, whose best answer is the
search's own ``pi_old * exp(eta * result)``; because the noisy measurements enter
linearly, their errors average out over positions. Elsewhere only the KL counts
(so nothing drifts), and the value learns the results. ``latest.pt`` can go on in the ordinary
trainer (``--resume``).
"""

from __future__ import annotations

import argparse
import copy
import json
import threading
import time
from pathlib import Path

import numpy as np
import torch

from .agents import ckpt_meta, save_npz, state_dict_to_params
from .npolicy import log_softmax
from .policy import PolicyNet
from .rollout import disable_power_throttling
from .search import Searcher, thinks_about
from .vecenv import make_vec_env

FIELDS = ("obs", "mask", "logp", "q", "done", "z")      # of a training row
DEALS = 1 << 40      # training deals start here, clear of the ones evaluation uses (below 2 ** 31)


class GpuNet:
    """A frozen copy of the network that samples moves on the graphics card."""

    def __init__(self, model: PolicyNet, device):
        self.model, self.device = copy.deepcopy(model).eval(), device

    @torch.inference_mode()
    def logits(self, o, m):
        lg, v = self.model(torch.from_numpy(o).to(self.device), torch.from_numpy(m).to(self.device))
        return lg.cpu().numpy(), v.cpu().numpy()

    @torch.inference_mode()
    def __call__(self, o, m):
        mt = torch.from_numpy(m).to(self.device)
        lg, v = self.model(torch.from_numpy(o).to(self.device), mt)
        u = torch.rand_like(lg).clamp_(1e-20, 1 - 1e-7)
        out = torch.stack([(lg - torch.log(-torch.log(u))).argmax(1).float(), v]).cpu().numpy()
        return out[0].astype(np.int64), out[1]


def play(game: str, net: GpuNet, games: int, seed: int, kw: dict, frac: float, plain: float, env_kw: dict) -> dict:
    """Self-play; rows: obs, mask, log-probs then, measured results of the searched moves
    (minus their average, 0 elsewhere), searched?, final reward. They stay on
    the network's device: in main memory a round can take over 1 GB. Of the unsearched
    rows only about as many are stored as ``thin`` will want."""
    rng = np.random.default_rng([seed, 5])
    env = make_vec_env(game, games, seed=DEALS + seed, **env_kw)
    v, n = env._v, env.spec.n_players
    s_ = Searcher(game, net, seed=seed, env_kw=env_kw, **kw)
    rows, final = [], np.zeros((games, n), np.float32)
    n_all = 0
    while True:
        e, s = v.to_act()
        if not len(e):
            break
        o, m = np.empty((len(e), env.spec.obs_dim), np.float32), np.empty((len(e), env.spec.action_dim), bool)
        v.observe_into(o, e, s)
        v.masks_into(m, e, s)
        lg, _ = net.logits(o, m)
        logp = log_softmax(lg)
        pick = np.flatnonzero(thinks_about(env, o) & (rng.random(len(e)) < frac))
        done, q = np.zeros(len(e), bool), np.zeros(logp.shape, np.float16)
        if len(pick):
            info = s_.improve(v, e[pick], s[pick], o[pick], lg[pick])[1]
            for i, x in zip(pick.tolist(), info):
                if x is not None:
                    c, r = np.array(list(x)), np.array(list(x.values()))
                    w = np.exp(logp[i, c])
                    q[i, c] = r - (w * r).sum() / w.sum()
                    done[i] = True
        g = -np.log(-np.log(rng.random(logp.shape).clip(1e-20, 1 - 1e-12)))
        a = np.where(m, logp + g, -np.inf).argmax(1)
        k = done | (rng.random(len(e)) < plain * frac)
        rows.append([torch.from_numpy(x).to(net.device) for x in (
            o[k].astype(np.float16), m[k], logp[k].clip(-1e4).astype(np.float16), q[k], done[k], (e * n + s)[k])])
        n_all += len(e)
        for d in v.step(e, s, a).tolist():
            final[d] = v.rewards(d)
    obs, mask, logp, q, done, who = (torch.cat(x) for x in zip(*rows))
    return {"obs": obs, "mask": mask, "logp": logp, "q": q, "done": done,
            "z": torch.from_numpy(final.ravel()).to(net.device)[who], "decisions": torch.tensor([n_all])}


def collect(game, net, games, seed, kw, frac, plain, threads, env_kw):
    out, err = [None] * threads, []

    def run(i):
        try:
            out[i] = play(game, net, games // threads, seed + i * 100_000, kw, frac, plain, env_kw)
        except BaseException as ex:            # noqa: BLE001  (re-raised below)
            err.append(ex)
    ts = [threading.Thread(target=run, args=(i,)) for i in range(threads)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    if err:
        raise err[0]
    return {k: torch.cat([b.pop(k) for b in out]) for k in list(out[0])}


def thin(b: dict, plain: float) -> dict:
    """The rows worth keeping: every searched one and
    ``plain`` unsearched ones per searched one (they only hold the network in place)."""
    d = b["done"]
    keep = d | (torch.rand(len(d), device=d.device) < plain * d.sum() / (~d).sum().clamp(min=1))
    return {k: b[k][keep] for k in FIELDS}


def save_buffer(buf: list[dict], path: Path, rows: int = 8192) -> None:
    """In small pieces: the whole thing is several GB, on the graphics card."""
    with path.with_suffix(".tmp").open("wb") as fh:
        for b in buf:
            np.save(fh, np.array([len(b["z"])]))
            for k in FIELDS:
                for x in b[k].split(rows):
                    np.save(fh, x.cpu().numpy())
    path.with_suffix(".tmp").replace(path)


def load_buffer(path: Path, dev) -> list[dict]:
    buf, end = [], path.stat().st_size
    with path.open("rb") as fh:
        while fh.tell() < end:
            n, b = int(np.load(fh)[0]), {}
            for k in FIELDS:
                parts, got = [], 0
                while got < n:
                    parts.append(torch.from_numpy(np.load(fh)).to(dev))
                    got += len(parts[-1])
                b[k] = torch.cat(parts)
            buf.append(b)
    return buf


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--start", required=True, help="a trainer checkpoint (.pt)")
    ap.add_argument("--run-dir", required=True)
    ap.add_argument("--minutes", type=float, default=30)
    ap.add_argument("--games", type=int, default=1024, help="per round")
    ap.add_argument("--buffer", type=int, default=4, help="rounds of games kept for training")
    ap.add_argument("--epochs", type=float, default=2, help="passes over a round's worth of new rows")
    ap.add_argument("--sims", type=int, default=16)
    ap.add_argument("--horizon", type=int, default=-1, help="-1: to the end of the game")
    ap.add_argument("--plain", type=float, default=1.0, help="unsearched rows kept per searched row")
    ap.add_argument("--top", type=int, default=5)
    ap.add_argument("--eta", type=float, default=8.0)
    ap.add_argument("--frac", type=float, default=1.0, help="share of decisions searched")
    ap.add_argument("--lr", type=float, default=1e-4)
    ap.add_argument("--keep-buffer", action="store_true", help="save those games at the end, to go on with")
    ap.add_argument("--minibatch", type=int, default=4096)
    ap.add_argument("--threads", type=int, default=4)
    ap.add_argument("--seed", type=int, default=1)
    a = ap.parse_args(argv)
    disable_power_throttling()      # else Windows may move this process to efficiency cores
    dev = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    run = Path(a.run_dir)
    run.mkdir(parents=True, exist_ok=True)
    cont = (run / "latest.pt").exists()
    ck = torch.load(run / "latest.pt" if cont else a.start, map_location="cpu", weights_only=False)
    n = ck["net"]
    model = PolicyNet(n["obs_dim"], n["action_dim"], n["hidden"], n.get("blocks", 0)).to(dev)
    model.load_state_dict(ck["model"])
    opt = torch.optim.Adam(model.parameters(), lr=a.lr, eps=1e-5)
    if cont and "expert_opt" in ck:
        opt.load_state_dict(ck["expert_opt"])
        for g in opt.param_groups:
            g["lr"] = a.lr
    r0 = ck.get("expert_rounds", 0)
    kw = dict(sims=a.sims, top=a.top, horizon=None if a.horizon < 0 else a.horizon, eta=a.eta)
    rng = np.random.default_rng([a.seed, r0])
    game, env_kw = ck["config"]["game"], ck["config"].get("env_kwargs") or {}
    # the games kept for training, when --keep-buffer saved them: going on is then like never having stopped
    kept = run / "buffer.npy"
    buf = load_buffer(kept, dev) if cont and kept.exists() else []
    start, r = time.time(), r0
    while time.time() - start < a.minutes * 60:
        t0 = time.time()
        if dev.type == "cuda":
            torch.cuda.empty_cache()     # unused blocks could push the card's memory into the computer's
        b = collect(game, GpuNet(model, dev), a.games, (a.seed * 1_000_000 + r) * 10_000_000, kw,
                    a.frac, a.plain, a.threads, env_kw)
        t1 = time.time()
        n_rows, n_search = int(b["decisions"].sum()), int(b["done"].sum())
        b = thin(b, a.plain)
        buf = (buf + [b])[-a.buffer:]
        sizes = np.array([len(x["z"]) for x in buf])
        stats = {"kl": [], "gain": [], "keep": [], "v": []}
        for _ in range(max(1, int(a.epochs * len(b["z"]) / a.minibatch))):
            parts = []
            for x, k in zip(buf, rng.multinomial(a.minibatch, sizes / sizes.sum())):
                i = torch.from_numpy(rng.integers(0, len(x["z"]), k)).to(dev)
                parts.append([x[f][i] for f in ("obs", "mask", "logp", "q", "done", "z")])
            o, m, lt, q, d, z = (torch.cat(p) for p in zip(*parts))
            lt = torch.log_softmax(lt.float().masked_fill(~m, -1e9), -1)
            lg, v = model(o.float(), m)
            ls = torch.log_softmax(lg, -1)
            kl = torch.where(m, ls.exp() * (ls - lt), torch.zeros_like(ls)).sum(-1)
            gain = (ls.exp() * q.float()).sum(-1)
            vl = 0.5 * ((v - z) ** 2).mean()
            opt.zero_grad(set_to_none=True)
            (kl.mean() - a.eta * gain.mean() + 0.5 * vl).backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), 0.5)
            opt.step()
            stats["kl"].append(kl[d].mean().item())
            stats["gain"].append(gain[d].mean().item())
            stats["keep"].append(kl[~d].mean().item())
            stats["v"].append(vl.item())
        r += 1
        ck.update(model=model.state_dict(), expert_opt=opt.state_dict(), expert_rounds=r)
        torch.save(ck, run / "latest.pt.tmp")
        (run / "latest.pt.tmp").replace(run / "latest.pt")
        meta = ckpt_meta(ck)
        save_npz(run / "latest.npz", state_dict_to_params(ck["model"]), meta)
        if r % 10 == 0:
            save_npz(run / f"ckpt_{r:04d}.npz", state_dict_to_params(ck["model"]), meta)
        m_ = {"round": r, "rows": n_rows, "searched": n_search, "t_play": t1 - t0,
              "t_learn": time.time() - t1, "searched_per_s": n_search / (t1 - t0),
              "kl_search": float(np.mean(stats["kl"])), "gain": float(np.mean(stats["gain"])), "kl_keep": float(np.mean(stats["keep"])),
              "value_loss": float(np.mean(stats["v"])), "minutes": (time.time() - start) / 60,
              "gpu_mb_peak": torch.cuda.max_memory_reserved() / 2 ** 20 if dev.type == "cuda" else 0}
        with (run / "metrics.jsonl").open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(m_) + "\n")
        print(" ".join(f"{k} {v:.4g}" for k, v in m_.items()), flush=True)
    if a.keep_buffer:
        save_buffer(buf, kept)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
