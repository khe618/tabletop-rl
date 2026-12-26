"""PPO self-play trainer CLI (game-agnostic).

    python -m tabletop_rl.rl.train --game <name> --run-dir runs/<name> --minutes 8
    python -m tabletop_rl.rl.train --run-dir runs/<name> --minutes 8 --resume

Runs in resumable chunks: after every iteration it appends ``metrics.jsonl``
and rewrites ``latest.pt`` (model, optimiser, iteration, RNG states, config,
opponent pool); ``ckpt_XXXX.pt`` (model + config) every ``ckpt_every``
iterations. Each ``.pt`` gets a torch-free numpy twin (``latest.npz``,
``ckpt_XXXX.npz``; ``tabletop_rl.rl.agents``) for evaluation. With ``eval_every``
> 0 a quick greedy eval vs scripted bots runs on the rollout workers and lands
in the metrics as ``eval_vs_<bot>_first``. ``--minutes`` stops cleanly after
the iteration in progress when the time is up; ``--resume`` continues exactly
where ``latest.pt`` left off.

Torch is imported lazily (inside ``Trainer``): spawned rollout workers
re-import the ``__main__`` module, and they must stay torch-free.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

import numpy as np

from .agents import ckpt_meta, save_npz
from .env import make_env
from .opponents import Mix, OpponentPool


@dataclass
class TrainConfig:
    game: str = ""
    seed: int = 0
    env_kwargs: dict = field(default_factory=dict)
    # rollout
    workers: int = 3
    envs_per_worker: int = 32
    worker_threads: int = 1
    # batched env (tabletop_rl.rl.vecenv): "auto" uses the game's VecGameEnv when it
    # has one that loads, "on" requires it, "off" keeps the per-env path
    vec_env: str = "auto"
    games_per_iter: int = 512
    gamma: float = 1.0
    lam: float = 0.95
    # opponent mix
    p_self: float = 0.85
    p_frozen: float = 0.10
    p_scripted: float = 0.05
    scripted: list | None = None       # None: every name in env.scripted_names
    min_opp_seats: int = 1
    max_opp_seats: int = 2
    pool_size: int = 5
    pool_every: int = 10
    # network / optimiser
    hidden: list = field(default_factory=lambda: [512, 512])
    blocks: int = 0               # residual blocks after them (policy.py)
    items: list | None = None     # sets of like things that share weights (policy.py), as in the game's env.ITEMS
    item_width: int = 64
    item_ids: bool = False       # every thing also has weights of its own (policy.py)
    lr: float = 3e-4
    device: str = "auto"
    # PPO
    clip: float = 0.2
    epochs: int = 4
    minibatch: int = 4096
    vf_coef: float = 0.5
    vf_clip: float = 0.0
    max_grad_norm: float = 0.5
    target_kl: float = 0.0
    ent_coef: float = 0.01
    ent_coef_final: float | None = None   # anneal linearly to this over ent_anneal_iters
    ent_anneal_iters: int = 0
    half_obs: bool = True         # keep a batch's observations in half precision (memory)
    collect_parts: int = 1        # collect a batch in this many parts, moving each to the device (memory)
    # a value network, used only in training, that also sees the other hands (critic.py)
    critic: bool = False
    critic_width: int = 768
    critic_blocks: int = 2
    critic_lr: float = 3e-4
    critic_warmup: int = 0        # first train it alone for this many iterations
    init_from: str | None = None  # a new run: start from this checkpoint's policy
    # bookkeeping
    ckpt_every: int = 50
    # quick evaluation during training (0 = off): every eval_every iterations,
    # eval_games greedy games vs (n_players-1) x each eval_vs bot, logged as
    # eval_vs_<name>_first / _place in metrics.jsonl. eval_vs None: the env's
    # ``eval_opponents`` if it has one, else every scripted bot.
    eval_every: int = 0
    eval_games: int = 150
    eval_vs: list | None = None

    @classmethod
    def from_dict(cls, d: dict) -> "TrainConfig":
        names = {f.name for f in fields(cls)}
        unknown = set(d) - names
        if unknown:
            raise ValueError(f"unknown config keys: {sorted(unknown)}")
        return cls(**d)

    def ent_at(self, it: int) -> float:
        if self.ent_coef_final is None or self.ent_anneal_iters <= 0:
            return self.ent_coef
        f = min(1.0, it / self.ent_anneal_iters)
        return self.ent_coef + f * (self.ent_coef_final - self.ent_coef)


def _rss_mb(pids) -> list[float]:
    try:
        import psutil
    except ImportError:
        return []
    out = []
    for pid in pids:
        try:
            out.append(psutil.Process(pid).memory_info().rss / 2 ** 20)
        except Exception:
            out.append(float("nan"))
    return out


def summarize(st: dict) -> dict:
    """Rates from summed rollout stats."""
    def ratio(a, b):
        return st.get(a, 0.0) / st[b] if st.get(b) else None
    out = {}
    for kind in ("self", "frozen", "scripted"):
        out[f"games_{kind}"] = int(st.get(f"games/{kind}", 0))
        out[f"reward_{kind}"] = ratio(f"lrew/{kind}", f"lseat/{kind}")
    out["win_learner_mixed"] = ratio("lwin/mixed", "lseat/mixed")
    out["win_opp_mixed"] = ratio("owin/mixed", "oseat/mixed")
    bots = sorted({k.split(":", 1)[1] for k in st if k.startswith("lseat/s:")})
    out["vs_scripted"] = {b: {"win": ratio(f"lwin/s:{b}", f"lseat/s:{b}"),
                              "reward": ratio(f"lrew/s:{b}", f"lseat/s:{b}"),
                              "seats": int(st[f"lseat/s:{b}"])} for b in bots}
    return out


class Trainer:
    def __init__(self, cfg: TrainConfig | None, run_dir: str | Path, resume: bool = False,
                 overrides: dict | None = None):
        import torch
        from .policy import make_net
        from .ppo import PPOConfig
        from .rollout import disable_power_throttling
        self.torch = torch
        disable_power_throttling()
        self.run_dir = Path(run_dir)
        latest = self.run_dir / "latest.pt"
        ck = None
        if resume:
            if not latest.exists():
                raise FileNotFoundError(f"--resume: no {latest}")
            ck = torch.load(latest, map_location="cpu", weights_only=False)
            d = dict(ck["config"])
            d.update(overrides or {})
            cfg = TrainConfig.from_dict(d)
        else:
            if latest.exists():
                raise FileExistsError(f"{latest} exists; pass --resume or use a new --run-dir")
            if cfg is None or not cfg.game:
                raise ValueError("a game is required")
        self.cfg = cfg
        self.run_dir.mkdir(parents=True, exist_ok=True)
        (self.run_dir / "config.json").write_text(json.dumps(asdict(cfg), indent=2))

        env = make_env(cfg.game, **cfg.env_kwargs)
        self.spec = env.spec
        scripted = tuple(cfg.scripted) if cfg.scripted is not None else tuple(env.scripted_names)
        for name in scripted:
            env.scripted(name)   # validate early
        if cfg.eval_vs is not None:
            self.eval_vs = list(cfg.eval_vs)
        else:
            self.eval_vs = list(getattr(env, "eval_opponents", None) or env.scripted_names)
        for name in self.eval_vs:
            env.scripted(name)
        self.mix = Mix(cfg.p_self, cfg.p_frozen, cfg.p_scripted, scripted,
                       cfg.min_opp_seats, cfg.max_opp_seats)
        del env
        from .vecenv import resolve_vec
        self.vec = resolve_vec(cfg.game, cfg.vec_env)   # warns once if "auto" falls back

        if cfg.device == "auto":
            self.device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
        else:
            self.device = torch.device(cfg.device)
        torch.manual_seed(cfg.seed)
        self.model = make_net(self._net_info()).to(self.device)
        self.opt = torch.optim.Adam(self.model.parameters(), lr=cfg.lr, eps=1e-5)
        self.critic = self.critic_opt = None
        self.critic_iters = 0
        if cfg.critic:
            from .critic import Critic
            from .vecenv import make_vec_env
            if not self.vec:
                raise ValueError("critic needs the game's batched env")
            v = make_vec_env(cfg.game, 1, **cfg.env_kwargs)
            self.critic = Critic(self.spec.obs_dim + v.priv_dim, v.outcome_dim,
                                 cfg.critic_width, cfg.critic_blocks).to(self.device)
            self.critic_opt = torch.optim.Adam(self.critic.parameters(), lr=cfg.critic_lr, eps=1e-5)
        if ck is None and cfg.init_from:
            src = torch.load(cfg.init_from, map_location="cpu", weights_only=False)
            self.model.load_state_dict(src["model"])
            if self.critic is not None and src.get("critic"):
                self.critic.load_state_dict(src["critic"])
        self.gen = torch.Generator().manual_seed(cfg.seed + 1)
        self.ppo_cfg = PPOConfig(clip=cfg.clip, epochs=cfg.epochs, minibatch=cfg.minibatch,
                                 vf_coef=cfg.vf_coef, vf_clip=cfg.vf_clip,
                                 max_grad_norm=cfg.max_grad_norm, target_kl=cfg.target_kl)
        self.pool = OpponentPool(cfg.pool_size, cfg.pool_every)
        self.iteration = 0
        self.total_games = 0
        self.total_decisions = 0
        self.elapsed = 0.0
        if ck is not None:
            self.model.load_state_dict(ck["model"])
            if "optimizer" in ck:      # a search_train run started from bare weights has none of these
                self.opt.load_state_dict(ck["optimizer"])
                for g in self.opt.param_groups:      # the saved state holds the old rate
                    g["lr"] = cfg.lr
                self.gen.set_state(ck["rng"]["gen"])
                torch.set_rng_state(ck["rng"]["torch"])
                if torch.cuda.is_available() and ck["rng"].get("cuda") is not None:
                    torch.cuda.set_rng_state_all(ck["rng"]["cuda"])
                self.pool = OpponentPool.from_state(ck["pool"])
            self.iteration = ck["iteration"] or 0
            self.total_games = ck.get("total_games") or 0
            self.total_decisions = ck.get("total_decisions", 0)
            self.elapsed = ck.get("elapsed", 0.0)
            if self.critic is not None and ck.get("critic"):
                self.critic.load_state_dict(ck["critic"])
                self.critic_opt.load_state_dict(ck["critic_opt"])
                self.critic_iters = ck["critic_iters"]
                for g in self.critic_opt.param_groups:
                    g["lr"] = cfg.critic_lr
        self.rollout = None
        self._sent_pool = -1

    # ------------------------------------------------------------ checkpoint
    def _net_info(self) -> dict:
        return {"obs_dim": self.spec.obs_dim, "action_dim": self.spec.action_dim,
                "hidden": list(self.cfg.hidden), "blocks": self.cfg.blocks,
                **({"items": self.cfg.items, "item_width": self.cfg.item_width,
                    "item_ids": self.cfg.item_ids} if self.cfg.items else {})}

    def save(self) -> None:
        torch = self.torch
        ck = {
            "model": self.model.state_dict(), "optimizer": self.opt.state_dict(),
            "net": self._net_info(), "config": asdict(self.cfg), "iteration": self.iteration,
            "total_games": self.total_games, "total_decisions": self.total_decisions,
            "elapsed": self.elapsed, "pool": self.pool.state(),
            "rng": {"gen": self.gen.get_state(), "torch": torch.get_rng_state(),
                    "cuda": torch.cuda.get_rng_state_all() if torch.cuda.is_available() else None},
        }
        if self.critic is not None:
            ck.update(critic=self.critic.state_dict(), critic_opt=self.critic_opt.state_dict(),
                      critic_iters=self.critic_iters)
        tmp = self.run_dir / "latest.pt.tmp"
        torch.save(ck, tmp)
        os.replace(tmp, self.run_dir / "latest.pt")
        # torch-free numpy exports for evaluation workers (tabletop_rl.rl.agents)
        params, meta = self.model.numpy_params(), ckpt_meta(ck)
        save_npz(self.run_dir / "latest.npz", params, meta)
        if self.cfg.ckpt_every > 0 and self.iteration % self.cfg.ckpt_every == 0:
            light = {k: ck[k] for k in ("model", "net", "config", "iteration", "total_games")}
            torch.save(light, self.run_dir / f"ckpt_{self.iteration:04d}.pt")
            save_npz(self.run_dir / f"ckpt_{self.iteration:04d}.npz", params, meta)

    # ------------------------------------------------------------ eval
    def quick_eval(self) -> dict:
        """Greedy games of the current policy vs (n-1) x each ``eval_vs`` bot on
        the rollout workers. Fixed deals (comparable across iterations); touches
        no training RNG, so resume stays exact."""
        from .evaluate import AGENT, SCRIPTED, make_jobs, make_tables, summarize_table
        c = self.cfg
        t = time.perf_counter()
        tables = make_tables([(n, (SCRIPTED, n)) for n in self.eval_vs], self.spec.n_players,
                             mixed=False)
        jobs = make_jobs(tables, c.eval_games, seed=c.seed + 7_000_003)
        res = self.rollout.run_eval(jobs, {AGENT: self.model.numpy_params()}, greedy=True)
        out = {}
        for tb in tables:
            rs = []
            for j, r in zip(jobs, res):
                if j["table"] == tb.name:
                    rs.append({**r, "subject": j["subject"]})
            sm = summarize_table(rs, self.spec.n_players)
            out[f"eval_vs_{tb.name}_first"] = sm["first"]
            out[f"eval_vs_{tb.name}_place"] = sm["placing"]
        out["t_eval"] = time.perf_counter() - t
        return out

    # ------------------------------------------------------------ loop
    def _start_workers(self):
        from .rollout import RolloutPool
        c = self.cfg
        self.rollout = RolloutPool(c.game, c.env_kwargs, c.workers, c.envs_per_worker,
                                   c.worker_threads, "on" if self.vec else "off", c.half_obs)
        self._sent_pool = -1

    def close(self) -> None:
        if self.rollout is not None:
            self.rollout.close()
            self.rollout = None

    def step(self) -> dict:
        from .ppo import ppo_update
        c, it = self.cfg, self.iteration
        if self.rollout is None:
            self._start_workers()
        t0 = time.perf_counter()
        params = self.model.numpy_params()
        pool = None
        if self._sent_pool != self.pool.version:
            pool = self.pool.params()
        self.rollout.set_params(params, pool)
        self._sent_pool = self.pool.version
        seeds = np.random.default_rng([c.seed, it, 1]).integers(0, 2 ** 31 - 1, c.games_per_iter)
        if c.collect_parts > 1:
            batch, st = self._collect_parts(seeds, it)
        else:
            batch, st = self.rollout.collect(seeds, [c.seed, it], self.mix, c.gamma, c.lam,
                                             self.critic is not None)
        actor = True
        if self.critic is not None:
            from .rollout import gae_segments
            v = self.critic.values(batch["obs"], batch["priv"], self.device)
            batch["adv"], batch["ret"] = gae_segments(v, batch["tid"], batch["final"], c.gamma, c.lam)
            z = batch["final"][batch["tid"]]
            own = float(np.mean((batch["val"] - z) ** 2))
            seen = float(np.mean((v - z) ** 2))
            actor = self.critic_iters >= c.critic_warmup
            self.critic_iters += 1
        t1 = time.perf_counter()
        ent_coef = c.ent_at(it)
        ps = ppo_update(self.model, self.opt, batch, self.ppo_cfg, ent_coef, self.gen, self.device,
                        self.critic, self.critic_opt, actor)
        if self.critic is not None:       # error in predicting the final reward, without and with the hands
            ps["mse_policy_value"], ps["mse_critic"] = own, seen
        t2 = time.perf_counter()
        self.iteration += 1
        self.pool.maybe_add(self.iteration, self.model.numpy_params())
        games, dec = int(st.get("games", 0)), int(st.get("decisions", 0))
        self.total_games += games
        self.total_decisions += dec
        t_sim, t_learn = t1 - t0, t2 - t1
        m = {
            "iteration": self.iteration, "time": time.time(),
            "games": games, "decisions": dec, "steps": int(st.get("steps", 0)),
            "total_games": self.total_games, "total_decisions": self.total_decisions,
            "t_sim": t_sim, "t_learn": t_learn,
            "games_per_s": games / t_sim if t_sim else None,
            "decisions_per_s": dec / t_sim if t_sim else None,
            "worker_t_env": st.get("t_env_sum"), "worker_t_infer": st.get("t_infer_sum"),
            "worker_t_bot": st.get("t_bot_sum"), "worker_t_collect": st.get("t_collect_sum"),
            "vec_env": bool(self.vec),
            "ent_coef": ent_coef, "pool": self.pool.ids(),
            **summarize(st), **ps,
        }
        if st.get("torch_loaded"):
            m["warning"] = "torch imported in a rollout worker"
        self._last_batch_n = len(batch["act"])
        del batch
        if c.eval_every > 0 and self.iteration % c.eval_every == 0:
            m.update(self.quick_eval())
        return m

    def _collect_parts(self, seeds, it: int) -> tuple[dict, dict]:
        """Like one ``collect``, but the workers and the host only ever hold one
        part of the batch: observations and masks go straight to the device."""
        torch, c = self.torch, self.cfg
        if self.critic is not None:
            raise ValueError("collect_parts does not support the critic")
        parts, st = [], {}
        for i, sub in enumerate(np.array_split(seeds, c.collect_parts)):
            b, s = self.rollout.collect(sub, [c.seed, it, i], self.mix, c.gamma, c.lam)
            for k in ("obs", "mask"):
                b[k] = torch.from_numpy(b[k]).to(self.device)
            parts.append(b)
            for k, v in s.items():
                st[k] = max(st.get(k, 0.0), v) if k == "torch_loaded" else st.get(k, 0.0) + v
        batch = {}
        for k in list(parts[0]):
            xs = [b.pop(k) for b in parts]
            batch[k] = torch.cat(xs) if torch.is_tensor(xs[0]) else np.concatenate(xs)
        return batch, st

    def run(self, minutes: float | None = None, iters: int | None = None,
            log=print) -> list[dict]:
        start = time.monotonic()
        out = []
        mpath = self.run_dir / "metrics.jsonl"
        try:
            while True:
                if iters is not None and len(out) >= iters:
                    break
                if minutes is not None and time.monotonic() - start >= minutes * 60:
                    break
                t = time.monotonic()
                m = self.step()
                self.elapsed += time.monotonic() - t
                m["elapsed"] = self.elapsed
                if self.rollout is not None:
                    rss = _rss_mb([os.getpid()])
                    wrss = _rss_mb(self.rollout.pids())
                    if rss:
                        m["rss_learner_mb"] = rss[0]
                        m["rss_workers_mb"] = wrss
                with mpath.open("a", encoding="utf-8") as f:
                    f.write(json.dumps(m) + "\n")
                self.save()
                out.append(m)
                if log:
                    log(format_line(m))
        finally:
            self.close()
        return out


def _f(x, fmt="+.3f"):
    return "-" if x is None else format(x, fmt)


def format_line(m: dict) -> str:
    tot = (m["t_sim"] + m["t_learn"]) or 1.0
    parts = [
        f"it {m['iteration']:4d}",
        f"{m['games_per_s']:6.1f} g/s {m['decisions_per_s']:7.0f} dec/s",
        f"sim {100 * m['t_sim'] / tot:3.0f}% learn {100 * m['t_learn'] / tot:3.0f}%",
        f"rew self {_f(m['reward_self'])} frozen {_f(m['reward_frozen'])} "
        f"scr {_f(m['reward_scripted'])}",
    ]
    if m.get("win_learner_mixed") is not None:
        parts.append(f"1st mixed {m['win_learner_mixed']:.2f}/{m['win_opp_mixed']:.2f}")
    parts.append(f"ent {_f(m.get('entropy'), '.3f')} kl {_f(m.get('approx_kl'), '.4f')} "
                 f"vl {_f(m.get('value_loss'), '.3f')}")
    if "mse_critic" in m:
        parts.append(f"outcome error {m['mse_policy_value']:.3f}, seeing hands {m['mse_critic']:.3f}")
    vs = m.get("vs_scripted") or {}
    if vs:
        parts.append("vs " + " ".join(f"{b}:{_f(v['win'], '.2f')}" for b, v in vs.items()))
    ev = {k[8:-6]: v for k, v in m.items() if k.startswith("eval_vs_") and k.endswith("_first")}
    if ev:
        parts.append("eval 1st " + " ".join(f"{b}:{v:.2f}" for b, v in ev.items()))
    if "rss_learner_mb" in m:
        parts.append(f"rss {m['rss_learner_mb']:.0f}+{sum(m['rss_workers_mb']):.0f}MB")
    return " | ".join(parts)


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #
def _parse_set(items) -> dict:
    out = {}
    for it in items or []:
        k, _, v = it.partition("=")
        try:
            out[k.strip()] = json.loads(v)
        except json.JSONDecodeError:
            out[k.strip()] = v
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m tabletop_rl.rl.train", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--game", help="game name (tabletop_rl.rl.env.make_env); required for a new run")
    ap.add_argument("--run-dir", required=True)
    ap.add_argument("--resume", action="store_true")
    ap.add_argument("--minutes", type=float, help="stop after the iteration in progress at this time")
    ap.add_argument("--iters", type=int, help="run at most this many iterations in this chunk")
    ap.add_argument("--config", help="JSON file with TrainConfig fields")
    ap.add_argument("--workers", type=int)
    ap.add_argument("--envs-per-worker", type=int)
    ap.add_argument("--games-per-iter", type=int)
    ap.add_argument("--seed", type=int)
    ap.add_argument("--device")
    ap.add_argument("--set", action="append", metavar="KEY=JSON",
                    help="override any TrainConfig field, e.g. --set ent_coef=0.02")
    a = ap.parse_args(argv)
    over = {}
    if a.config:
        over.update(json.loads(Path(a.config).read_text()))
    for k in ("game", "workers", "envs_per_worker", "games_per_iter", "seed", "device"):
        v = getattr(a, k)
        if v is not None:
            over[k] = v
    over.update(_parse_set(a.set))
    if a.resume:
        if over:
            print(f"resume: overriding saved config with {over}", file=sys.stderr)
        tr = Trainer(None, a.run_dir, resume=True, overrides=over)
    else:
        tr = Trainer(TrainConfig.from_dict(over), a.run_dir)
    c = tr.cfg
    print(f"{c.game}: obs {tr.spec.obs_dim} actions {tr.spec.action_dim} | device {tr.device} | "
          f"workers {c.workers}x{c.envs_per_worker} ({'batched' if tr.vec else 'per-env'}) | "
          f"{c.games_per_iter} games/iter | "
          f"start at iteration {tr.iteration}", flush=True)
    try:
        tr.run(minutes=a.minutes, iters=a.iters, log=lambda s: print(s, flush=True))
    except KeyboardInterrupt:
        print("interrupted; latest.pt holds the last completed iteration", file=sys.stderr)
        return 130
    print(f"stopped at iteration {tr.iteration}; {tr.run_dir / 'latest.pt'}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
