"""Rollout collection: worker processes play games with the numpy policy.

Must stay torch-free (see ``npolicy``): a spawned worker imports this module,
``wonders.rl.env`` (and through ``make_env`` the game), numpy -- nothing else.

Each worker steps ``envs_per_worker`` games in lockstep. Every lockstep it
gathers the observations/masks of every seat that must act, across all its
games, runs one batched forward per policy (current policy, each frozen
snapshot), samples, and steps every game. Scripted seats call the game's bot.

Only *learner* seats (the current policy) record data. Each learner seat's
decisions form one trajectory; the terminal reward is attached to its last
decision and GAE(gamma, lambda) is computed here in the worker, so the learner
receives flat arrays ``obs, mask, act, logp, val, adv, ret``.

Determinism: a collect call is fully determined by (params, pool, the game
seeds, the rng seed) -- workers keep no RNG state between iterations.
"""

from __future__ import annotations

import multiprocessing as mp
import os
import random
import sys
import time
import traceback
from collections import defaultdict
from typing import Any, Sequence

import numpy as np

from .env import make_env
from .npolicy import forward, sample
from .opponents import CURRENT, FROZEN, SCRIPTED, Mix, game_kind, sample_seating

THREAD_VARS = ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS")
ALIVE_CHECK_S = 2.0
FIELDS = ("obs", "mask", "act", "logp", "val", "adv", "ret")


def disable_power_throttling() -> bool:
    """Opt this process out of Windows EcoQoS power throttling.

    Windows moves background, non-foreground processes onto efficiency cores
    after a few seconds; on a hybrid CPU (e.g. i7-12700) that made rollouts ~3x
    slower (both env stepping and numpy inference). No-op elsewhere."""
    if sys.platform != "win32":
        return False
    try:
        import ctypes
        from ctypes import wintypes

        class _State(ctypes.Structure):
            _fields_ = [("Version", wintypes.ULONG), ("ControlMask", wintypes.ULONG),
                        ("StateMask", wintypes.ULONG)]

        # PROCESS_POWER_THROTTLING_CURRENT_VERSION=1, ..._EXECUTION_SPEED=1, state 0 = off
        st = _State(1, 1, 0)
        k32 = ctypes.windll.kernel32
        k32.GetCurrentProcess.restype = wintypes.HANDLE
        ok = k32.SetProcessInformation(wintypes.HANDLE(k32.GetCurrentProcess()),
                                       4,   # ProcessPowerThrottling
                                       ctypes.byref(st), ctypes.sizeof(st))
        return bool(ok)
    except Exception:
        return False


def gae(values: np.ndarray, final_reward: float, gamma: float, lam: float):
    """Advantages and returns of one trajectory whose only reward is
    ``final_reward`` on its last step."""
    T = len(values)
    adv = np.zeros(T, dtype=np.float32)
    last = 0.0
    for t in range(T - 1, -1, -1):
        next_v = values[t + 1] if t + 1 < T else 0.0
        r = final_reward if t == T - 1 else 0.0
        delta = r + gamma * next_v - values[t]
        last = delta + gamma * lam * last
        adv[t] = last
    return adv, (adv + values).astype(np.float32)


def win_shares(r: np.ndarray) -> np.ndarray:
    """First-place share per seat: 1 for the sole best reward, 1/k for a k-way tie."""
    top = r >= r.max() - 1e-6
    return top / top.sum()


class _Game:
    __slots__ = ("env", "seed", "seating", "traj")

    def __init__(self, env, seed, seating):
        self.env, self.seed, self.seating = env, seed, seating
        self.traj = {p: [] for p, (k, _) in enumerate(seating) if k == CURRENT}


class Collector:
    """Plays games for one worker (or in-process when ``workers == 0``)."""

    def __init__(self, game: str, env_kwargs: dict | None, n_envs: int):
        self.envs = [make_env(game, **(env_kwargs or {})) for _ in range(max(1, n_envs))]
        self.n_players = self.envs[0].spec.n_players
        self.params: dict | None = None
        self.pool: dict[int, dict] = {}
        self._bots: dict[str, Any] = {}
        self.alive = lambda: True

    def _bot(self, name: str):
        f = self._bots.get(name)
        if f is None:
            f = self._bots[name] = self.envs[0].scripted(name)
        return f

    def collect(self, seeds: Sequence[int], rng_seed, mix: Mix,
                gamma: float = 1.0, lam: float = 0.95) -> tuple[dict, dict]:
        if self.params is None:
            raise RuntimeError("collect before set_params")
        rng = np.random.default_rng(rng_seed)
        prng = random.Random(int(rng.integers(2 ** 62)))
        pool_ids = sorted(self.pool)
        pending = [int(s) for s in reversed(list(seeds))]
        slots: list[_Game] = []

        def start(env) -> _Game:
            seed = pending.pop()
            env.reset(seed)
            return _Game(env, seed, sample_seating(rng, self.n_players, mix, pool_ids))

        for env in self.envs:
            if not pending:
                break
            slots.append(start(env))
        out: dict[str, list] = {k: [] for k in FIELDS}
        st: dict[str, float] = defaultdict(float)
        t_env = t_inf = 0.0
        last_check = time.perf_counter()
        while slots:
            t0 = time.perf_counter()
            groups: dict[Any, list] = {}
            joint: list[dict[int, int]] = [{} for _ in slots]
            for gi, g in enumerate(slots):
                for p in g.env.to_act():
                    kind, arg = g.seating[p]
                    if kind == SCRIPTED:
                        joint[gi][p] = int(self._bot(arg)(g.env, p, prng))
                    else:
                        groups.setdefault(arg if kind == FROZEN else None, []).append((gi, p))
            batches = []
            for key, rows in groups.items():
                obs = np.stack([slots[gi].env.observe(p) for gi, p in rows])
                mask = np.stack([slots[gi].env.legal_mask(p) for gi, p in rows])
                batches.append((key, rows, obs, mask))
            t1 = time.perf_counter()
            t_env += t1 - t0
            for key, rows, obs, mask in batches:
                params = self.params if key is None else self.pool[key]
                logits, value = forward(params, obs, mask)
                act, logp = sample(logits, rng)
                for i, (gi, p) in enumerate(rows):
                    joint[gi][p] = int(act[i])
                    if key is None:
                        slots[gi].traj[p].append((obs[i], mask[i], act[i], logp[i], value[i]))
            t2 = time.perf_counter()
            t_inf += t2 - t1
            nxt = []
            for gi, g in enumerate(slots):
                g.env.step(joint[gi])
                st["steps"] += 1
                if g.env.done:
                    self._finish(g, out, st, gamma, lam)
                    if pending:
                        nxt.append(start(g.env))
                else:
                    nxt.append(g)
            slots = nxt
            now = time.perf_counter()
            t_env += now - t2
            if now - last_check > ALIVE_CHECK_S:
                last_check = now
                if not self.alive():
                    raise SystemExit("parent process is gone")
        st["t_env"] += t_env
        st["t_infer"] += t_inf
        if out["obs"]:
            batch = {k: np.concatenate(v) for k, v in out.items()}
        else:
            spec = self.envs[0].spec
            batch = {"obs": np.zeros((0, spec.obs_dim), np.float32),
                     "mask": np.zeros((0, spec.action_dim), bool),
                     **{k: np.zeros(0, np.int64 if k == "act" else np.float32)
                        for k in FIELDS[2:]}}
        return batch, dict(st)

    def _finish(self, g: _Game, out: dict, st: dict, gamma: float, lam: float) -> None:
        r = np.asarray(g.env.rewards(), dtype=np.float32)
        kind = game_kind(g.seating)
        wins = win_shares(r)
        st["games"] += 1
        st[f"games/{kind}"] += 1
        learner = [p for p, (k, _) in enumerate(g.seating) if k == CURRENT]
        others = [p for p in range(len(r)) if p not in learner]
        for p in learner:
            st[f"lrew/{kind}"] += float(r[p])
            st[f"lseat/{kind}"] += 1
        if others:
            st["lwin/mixed"] += float(wins[learner].sum())
            st["lseat/mixed"] += len(learner)
            st["owin/mixed"] += float(wins[others].sum())
            st["oseat/mixed"] += len(others)
            for name in {a for k, a in g.seating if k == SCRIPTED}:
                st[f"lwin/s:{name}"] += float(wins[learner].sum())
                st[f"lrew/s:{name}"] += float(r[learner].sum())
                st[f"lseat/s:{name}"] += len(learner)
        for p, steps in g.traj.items():
            if not steps:
                continue
            obs, mask, act, logp, val = zip(*steps)
            val = np.asarray(val, dtype=np.float32)
            adv, ret = gae(val, float(r[p]), gamma, lam)
            out["obs"].append(np.stack(obs))
            out["mask"].append(np.stack(mask))
            out["act"].append(np.asarray(act, dtype=np.int64))
            out["logp"].append(np.asarray(logp, dtype=np.float32))
            out["val"].append(val)
            out["adv"].append(adv)
            out["ret"].append(ret)
            st["decisions"] += len(steps)
        g.traj = {}


# --------------------------------------------------------------------------- #
# Worker processes
# --------------------------------------------------------------------------- #
def _worker_main(conn, game: str, env_kwargs: dict | None, n_envs: int) -> None:
    disable_power_throttling()
    try:
        col = Collector(game, env_kwargs, n_envs)
        parent = mp.parent_process()
        col.alive = (lambda: parent.is_alive()) if parent is not None else (lambda: True)
        while True:
            while not conn.poll(1.0):
                if not col.alive():
                    return
            msg = conn.recv()
            cmd = msg[0]
            if cmd == "close":
                return
            try:
                if cmd == "params":
                    col.params = msg[1]
                    if msg[2] is not None:
                        col.pool = msg[2]
                    conn.send(("ok", None))
                elif cmd == "collect":
                    batch, st = col.collect(*msg[1:])
                    st["torch_loaded"] = float("torch" in sys.modules)
                    conn.send(("ok", (batch, st)))
                elif cmd == "eval":
                    from .evaluate import Runner
                    jobs, nets, greedy, temperature = msg[1:]
                    conn.send(("ok", Runner(col.envs[0], nets, greedy, temperature).run(jobs)))
                elif cmd == "info":
                    conn.send(("ok", {"pid": os.getpid(),
                                      "torch_loaded": "torch" in sys.modules}))
                else:
                    conn.send(("err", f"unknown command {cmd!r}"))
            except SystemExit:
                return
            except Exception:
                conn.send(("err", traceback.format_exc()))
    except (EOFError, BrokenPipeError, ConnectionResetError, KeyboardInterrupt):
        return


def merge_stats(parts: list[dict]) -> dict:
    out: dict[str, float] = defaultdict(float)
    for st in parts:
        for k, v in st.items():
            if k in ("t_env", "t_infer", "torch_loaded"):
                out[k] = max(out[k], v)       # wall-clock-ish: workers run in parallel
                out[k + "_sum"] += v
            else:
                out[k] += v
    return dict(out)


class RolloutPool:
    """``workers`` spawned processes (or in-process collection when 0)."""

    def __init__(self, game: str, env_kwargs: dict | None = None, workers: int = 3,
                 envs_per_worker: int = 32, threads: int = 1):
        self.workers = int(workers)
        self._local: Collector | None = None
        self._procs: list = []
        self._conns: list = []
        if self.workers <= 0:
            self._local = Collector(game, env_kwargs, envs_per_worker)
            return
        ctx = mp.get_context("spawn")
        saved = {k: os.environ.get(k) for k in THREAD_VARS}
        try:
            for k in THREAD_VARS:   # inherited by the children: one BLAS thread each
                os.environ[k] = str(threads)
            for _ in range(self.workers):
                parent_conn, child_conn = ctx.Pipe()
                p = ctx.Process(target=_worker_main, daemon=True,
                                args=(child_conn, game, env_kwargs, envs_per_worker))
                p.start()
                child_conn.close()
                self._procs.append(p)
                self._conns.append(parent_conn)
        except BaseException:
            self.close()
            raise
        finally:
            for k, v in saved.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v

    # ------------------------------------------------------------------ rpc
    def _call_all(self, msgs: list[tuple]) -> list:
        for c, m in zip(self._conns, msgs):
            c.send(m)
        out = []
        for i, c in enumerate(self._conns):
            try:
                status, payload = c.recv()
            except (EOFError, ConnectionResetError, BrokenPipeError) as e:
                raise RuntimeError(f"rollout worker {i} died (exit code "
                                   f"{self._procs[i].exitcode})") from e
            if status != "ok":
                raise RuntimeError(f"rollout worker {i} failed:\n{payload}")
            out.append(payload)
        return out

    def set_params(self, params: dict, pool: dict[int, dict] | None = None) -> None:
        """Broadcast the current weights (and the frozen pool, when given)."""
        if self._local is not None:
            self._local.params = params
            if pool is not None:
                self._local.pool = pool
            return
        self._call_all([("params", params, pool)] * self.workers)

    def collect(self, seeds: Sequence[int], rng_seed: Sequence[int], mix: Mix,
                gamma: float = 1.0, lam: float = 0.95) -> tuple[dict, dict]:
        """Play one game per seed; returns the concatenated learner batch and
        merged stats. ``rng_seed``: a list of ints; worker ``w`` uses
        ``[*rng_seed, w]``."""
        seeds = list(seeds)
        if self._local is not None:
            batch, st = self._local.collect(seeds, [*rng_seed, 0], mix, gamma, lam)
            return batch, merge_stats([st])
        chunks = [list(c) for c in np.array_split(np.asarray(seeds, dtype=np.int64), self.workers)]
        res = self._call_all([("collect", [int(s) for s in ch], [*rng_seed, w], mix, gamma, lam)
                              for w, ch in enumerate(chunks)])
        batch = {k: np.concatenate([b[k] for b, _ in res]) for k in FIELDS}
        return batch, merge_stats([s for _, s in res])

    def run_eval(self, jobs: list[dict], nets: dict[str, dict], greedy: bool = True,
                 temperature: float = 1.0) -> list[dict]:
        """Play evaluation jobs (``evaluate.Runner`` format) on the rollout
        workers; results in ``id`` order."""
        if self._local is not None:
            from .evaluate import Runner
            return Runner(self._local.envs[0], nets, greedy, temperature).run(jobs)
        parts = [jobs[w::self.workers] for w in range(self.workers)]
        res = self._call_all([("eval", part, nets, greedy, temperature) for part in parts])
        return sorted((r for rs in res for r in rs), key=lambda r: r["id"])

    def info(self) -> list[dict]:
        if self._local is not None:
            return [{"pid": os.getpid(), "torch_loaded": "torch" in sys.modules}]
        return self._call_all([("info",)] * self.workers)

    def pids(self) -> list[int]:
        return [p.pid for p in self._procs]

    def close(self, timeout: float = 5.0) -> None:
        for c in self._conns:
            try:
                c.send(("close",))
            except Exception:
                pass
        deadline = time.monotonic() + timeout
        for p in self._procs:
            p.join(max(0.0, deadline - time.monotonic()))
            if p.is_alive():
                p.terminate()
                p.join(1.0)
        for c in self._conns:
            try:
                c.close()
            except Exception:
                pass
        self._procs, self._conns = [], []

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
