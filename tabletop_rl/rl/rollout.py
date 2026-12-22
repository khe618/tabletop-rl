"""Rollout collection: worker processes play games with the numpy policy.

Must stay torch-free (see ``npolicy``): a spawned worker imports this module,
``tabletop_rl.rl.env`` (and through ``make_env`` the game), numpy -- nothing else.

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

Batched path: when the game offers a ``VecGameEnv`` (``tabletop_rl.rl.vecenv``)
and ``vec`` is on, a worker holds one batched env with ``envs_per_worker``
slots instead of ``envs_per_worker`` ``GameEnv`` objects. Each lockstep is a
handful of calls: ``to_act`` over every slot, one ``observe_into`` /
``masks_into`` for all policy rows (learner rows land directly in the
trajectory store), one forward per policy, one ``scripted_act`` per bot name
(seeded from the worker rng), and one ``step``. Seating is sampled exactly as
on the per-env path; GAE runs vectorised over all trajectories at the end.
The learner batch has the same fields (rows in decision order, not grouped by
trajectory -- the learner shuffles anyway).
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
from .vecenv import make_vec_env, resolve_vec

THREAD_VARS = ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS")
ALIVE_CHECK_S = 2.0
FIELDS = ("obs", "mask", "act", "logp", "val", "adv", "ret")
EXTRAS = ("tid", "priv")          # rows, with ``extras``; plus ``final`` / ``outcome`` by ``tid``
TIMERS = ("t_env", "t_infer", "t_bot", "t_collect")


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


def gae_segments(values: np.ndarray, tid: np.ndarray, final: dict, gamma: float,
                 lam: float) -> tuple[np.ndarray, np.ndarray]:
    """``gae`` for many trajectories at once. ``values[i]`` belongs to
    trajectory ``tid[i]`` (rows of one trajectory in time order, interleaved
    with others); ``final[tid]`` is its terminal reward. Returns ``(adv, ret)``
    aligned with ``values``."""
    n = len(values)
    if n == 0:
        z = np.zeros(0, np.float32)
        return z, z.copy()
    order = np.argsort(tid, kind="stable")
    st = tid[order]
    starts = np.flatnonzero(np.r_[True, st[1:] != st[:-1]])
    lengths = np.diff(np.r_[starts, n])
    seg = np.repeat(np.arange(len(starts)), lengths)
    pos = np.arange(n) - starts[seg]
    T = int(lengths.max())
    V = np.zeros((len(starts), T + 1))
    V[seg, pos] = values[order]
    R = np.zeros((len(starts), T))
    R[np.arange(len(starts)), lengths - 1] = [final[int(k)] for k in st[starts]]
    delta = R + gamma * V[:, 1:] - V[:, :-1]      # zero past each trajectory's end
    A = np.zeros_like(delta)
    last = np.zeros(len(starts))
    for t in range(T - 1, -1, -1):
        last = delta[:, t] + gamma * lam * last
        A[:, t] = last
    adv = np.empty(n, np.float32)
    adv[order] = A[seg, pos]
    return adv, (adv + values).astype(np.float32)


def game_stats(seating: list[tuple], r: np.ndarray, st: dict) -> None:
    """Add one finished game's results to the rollout stats."""
    kind = game_kind(seating)
    wins = win_shares(r)
    st["games"] += 1
    st[f"games/{kind}"] += 1
    learner = [p for p, (k, _) in enumerate(seating) if k == CURRENT]
    others = [p for p in range(len(r)) if p not in learner]
    for p in learner:
        st[f"lrew/{kind}"] += float(r[p])
        st[f"lseat/{kind}"] += 1
    if others:
        st["lwin/mixed"] += float(wins[learner].sum())
        st["lseat/mixed"] += len(learner)
        st["owin/mixed"] += float(wins[others].sum())
        st["oseat/mixed"] += len(others)
        for name in {a for k, a in seating if k == SCRIPTED}:
            st[f"lwin/s:{name}"] += float(wins[learner].sum())
            st[f"lrew/s:{name}"] += float(r[learner].sum())
            st[f"lseat/s:{name}"] += len(learner)


class _Store:
    """Growable learner-row store for the batched path."""

    def __init__(self, cap: int, obs_dim: int, action_dim: int, priv_dim: int = 0, half: bool = False):
        self.n = 0
        self.a = {"obs": np.empty((cap, obs_dim), np.float16 if half else np.float32),
                  "mask": np.empty((cap, action_dim), bool),
                  "act": np.empty(cap, np.int64), "logp": np.empty(cap, np.float32),
                  "val": np.empty(cap, np.float32), "tid": np.empty(cap, np.int64)}
        if priv_dim:
            self.a["priv"] = np.empty((cap, priv_dim), np.uint8)

    def reserve(self, k: int) -> slice:
        need = self.n + k
        cap = len(self.a["act"])
        if need > cap:
            cap = max(need, 2 * cap)
            for key, v in self.a.items():
                w = np.empty((cap, *v.shape[1:]), v.dtype)
                w[:self.n] = v[:self.n]
                self.a[key] = w
        sl = slice(self.n, need)
        self.n = need
        return sl


class _Game:
    __slots__ = ("env", "seed", "seating", "traj")

    def __init__(self, env, seed, seating):
        self.env, self.seed, self.seating = env, seed, seating
        self.traj = {p: [] for p, (k, _) in enumerate(seating) if k == CURRENT}


class Collector:
    """Plays games for one worker (or in-process when ``workers == 0``).
    ``vec``: use the game's batched env (``VecGameEnv``) with ``n_envs`` slots."""

    def __init__(self, game: str, env_kwargs: dict | None, n_envs: int, vec: bool = False,
                 half: bool = False):
        self.half = half      # hand observations back in half precision (batched path)
        n_envs = max(1, n_envs)
        self.vec = make_vec_env(game, n_envs, **(env_kwargs or {})) if vec else None
        self.envs = [] if vec else [make_env(game, **(env_kwargs or {})) for _ in range(n_envs)]
        self.spec = self.vec.spec if vec else self.envs[0].spec
        self.n_players = self.spec.n_players
        self.params: dict | None = None
        self.pool: dict[int, dict] = {}
        self._bots: dict[str, Any] = {}
        self._buf: tuple[np.ndarray, np.ndarray] | None = None
        self.alive = lambda: True

    def _bot(self, name: str):
        f = self._bots.get(name)
        if f is None:
            f = self._bots[name] = self.envs[0].scripted(name)
        return f

    def eval_runner(self, nets: dict, greedy: bool = True, temperature: float = 1.0):
        """An ``evaluate`` runner over this collector's env(s)."""
        from .evaluate import Runner, VecRunner
        if self.vec is not None:
            return VecRunner(self.vec, nets, greedy, temperature)
        return Runner(self.envs[0], nets, greedy, temperature)

    def collect(self, seeds: Sequence[int], rng_seed, mix: Mix,
                gamma: float = 1.0, lam: float = 0.95, extras: bool = False) -> tuple[dict, dict]:
        if self.params is None:
            raise RuntimeError("collect before set_params")
        if self.vec is not None:
            return self._collect_vec(seeds, rng_seed, mix, gamma, lam, extras)
        if extras:
            raise RuntimeError("extras need the game's batched env")
        tc = time.perf_counter()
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
        st["t_bot"] += 0.0
        if out["obs"]:
            batch = {k: np.concatenate(v) for k, v in out.items()}
        else:
            batch = self._empty_batch()
        st["t_collect"] += time.perf_counter() - tc
        return batch, dict(st)

    def _empty_batch(self) -> dict:
        spec = self.spec
        return {"obs": np.zeros((0, spec.obs_dim), np.float32),
                "mask": np.zeros((0, spec.action_dim), bool),
                **{k: np.zeros(0, np.int64 if k == "act" else np.float32) for k in FIELDS[2:]}}

    # ------------------------------------------------------------ batched path
    def _collect_vec(self, seeds: Sequence[int], rng_seed, mix: Mix,
                     gamma: float, lam: float, extras: bool = False) -> tuple[dict, dict]:
        tc = time.perf_counter()
        venv, n, E = self.vec, self.n_players, self.vec.n_envs
        rng = np.random.default_rng(rng_seed)
        brng = np.random.default_rng(int(rng.integers(2 ** 62)))   # scripted bots
        pool_ids = sorted(self.pool)
        pool_code = {k: i + 1 for i, k in enumerate(pool_ids)}
        bot_names = list(dict.fromkeys(mix.scripted))
        bot_code = {b: -1 - i for i, b in enumerate(bot_names)}
        pending = [int(s) for s in reversed(list(seeds))]
        role = np.zeros((E, n), np.int64)      # 0 learner, k>0 frozen pool_ids[k-1], <0 bot
        serial = np.zeros(E, np.int64)         # game number of the slot's episode
        active = np.zeros(E, bool)
        seating: list[list | None] = [None] * E
        n_games = 0
        store = _Store(max(256, len(pending) * n * 8), self.spec.obs_dim, self.spec.action_dim,
                       venv.priv_dim if extras else 0, self.half)
        cbuf = np.empty((E * n, self.spec.obs_dim), np.float32) if self.half else None
        outcome: dict[int, np.ndarray] = {}
        if self._buf is None:
            self._buf = (np.empty((E * n, self.spec.obs_dim), np.float32),
                         np.empty((E * n, self.spec.action_dim), bool))
        obuf, mbuf = self._buf
        final: dict[int, float] = {}
        st: dict[str, float] = defaultdict(float)
        t_env = t_inf = t_bot = 0.0
        last_check = time.perf_counter()

        def start(e: int) -> None:
            nonlocal n_games
            venv.reset(e, pending.pop())
            seat = sample_seating(rng, n, mix, pool_ids)
            seating[e] = seat
            for p, (k, a) in enumerate(seat):
                role[e, p] = 0 if k == CURRENT else (pool_code[a] if k == FROZEN else bot_code[a])
            serial[e] = n_games
            n_games += 1
            active[e] = True

        t0 = time.perf_counter()
        for e in range(min(E, len(pending))):
            start(e)
        t_env += time.perf_counter() - t0
        while active.any():
            t0 = time.perf_counter()
            ids, seats = venv.to_act()
            if not active.all():
                keep = active[ids]
                ids, seats = ids[keep], seats[keep]
            if len(ids) == 0:
                raise RuntimeError("unfinished games but nobody to act")
            r = role[ids, seats]
            acts = np.empty(len(ids), np.int64)
            pol = np.flatnonzero(r >= 0)
            order = pol[np.argsort(r[pol], kind="stable")] if len(pol) else pol
            rs = r[order]
            k_cur = int(np.searchsorted(rs, 1))
            cur, oth = order[:k_cur], order[k_cur:]
            if k_cur:
                sl = store.reserve(k_cur)
                a = store.a
                cur_obs = a["obs"][sl] if cbuf is None else cbuf[:k_cur]
                venv.observe_into(cur_obs, ids[cur], seats[cur])
                if cbuf is not None:
                    a["obs"][sl] = cur_obs
                if extras:
                    a["priv"][sl] = venv.privileged(ids[cur], seats[cur])
                venv.masks_into(a["mask"][sl], ids[cur], seats[cur])
                a["tid"][sl] = serial[ids[cur]] * n + seats[cur]
            k_oth = len(oth)
            if k_oth:
                venv.observe_into(obuf[:k_oth], ids[oth], seats[oth])
                venv.masks_into(mbuf[:k_oth], ids[oth], seats[oth])
            t1 = time.perf_counter()
            if k_cur:
                a = store.a
                logits, value = forward(self.params, cur_obs, a["mask"][sl])
                act, logp = sample(logits, rng)
                a["act"][sl], a["logp"][sl], a["val"][sl] = act, logp, value
                acts[cur] = act
            if k_oth:
                rk = rs[k_cur:]
                bounds = np.flatnonzero(np.r_[True, rk[1:] != rk[:-1], True])
                for i0, i1 in zip(bounds[:-1], bounds[1:]):
                    params = self.pool[pool_ids[int(rk[i0]) - 1]]
                    logits, _ = forward(params, obuf[i0:i1], mbuf[i0:i1])
                    acts[oth[i0:i1]] = sample(logits, rng)[0]
            t2 = time.perf_counter()
            if len(pol) < len(ids):
                scr = np.flatnonzero(r < 0)
                rb = r[scr]
                for code in np.unique(rb):
                    rows = scr[rb == code]
                    acts[rows] = venv.scripted_act(bot_names[-1 - int(code)], ids[rows],
                                                   seats[rows], int(brng.integers(2 ** 63)))
            t3 = time.perf_counter()
            st["steps"] += int(active.sum())
            finished = venv.step(ids, seats, acts)
            for e in finished.tolist():
                rew = np.asarray(venv.rewards(e), dtype=np.float32)
                game_stats(seating[e], rew, st)
                pts = venv.outcome(e) if extras else None
                for p in range(n):
                    if role[e, p] == 0:
                        final[int(serial[e]) * n + p] = float(rew[p])
                        if extras:
                            outcome[int(serial[e]) * n + p] = np.roll(pts, -p, axis=0).ravel()
                if pending:
                    start(e)
                else:
                    active[e] = False
            now = time.perf_counter()
            t_env += (t1 - t0) + (now - t3)
            t_inf += t2 - t1
            t_bot += t3 - t2
            if now - last_check > ALIVE_CHECK_S:
                last_check = now
                if not self.alive():
                    raise SystemExit("parent process is gone")
        m = store.n
        a = store.a
        if m:
            adv, ret = gae_segments(a["val"][:m], a["tid"][:m], final, gamma, lam)
            batch = {"obs": a["obs"][:m], "mask": a["mask"][:m], "act": a["act"][:m],
                     "logp": a["logp"][:m], "val": a["val"][:m], "adv": adv, "ret": ret}
            if extras:
                keys = np.array(sorted(final))
                batch["priv"] = a["priv"][:m]
                batch["tid"] = np.searchsorted(keys, a["tid"][:m])
                batch["final"] = np.array([final[k] for k in keys.tolist()], np.float32)
                batch["outcome"] = np.stack([outcome[k] for k in keys.tolist()])
        else:
            batch = self._empty_batch()
        st["decisions"] += m
        st["t_env"] += t_env
        st["t_infer"] += t_inf
        st["t_bot"] += t_bot
        st["t_collect"] += time.perf_counter() - tc
        return batch, dict(st)

    def _finish(self, g: _Game, out: dict, st: dict, gamma: float, lam: float) -> None:
        r = np.asarray(g.env.rewards(), dtype=np.float32)
        game_stats(g.seating, r, st)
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
def _worker_main(conn, game: str, env_kwargs: dict | None, n_envs: int,
                 vec: bool = False, half: bool = False) -> None:
    disable_power_throttling()
    try:
        col = Collector(game, env_kwargs, n_envs, vec, half)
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
                    del batch        # don't hold it while the trainer learns
                elif cmd == "eval":
                    jobs, nets, greedy, temperature = msg[1:]
                    conn.send(("ok", col.eval_runner(nets, greedy, temperature).run(jobs)))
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
            if k in TIMERS or k == "torch_loaded":
                out[k] = max(out[k], v)       # wall-clock-ish: workers run in parallel
                out[k + "_sum"] += v
            else:
                out[k] += v
    return dict(out)


class RolloutPool:
    """``workers`` spawned processes (or in-process collection when 0).
    ``vec_env``: ``auto`` (the game's batched env when it has one that loads),
    ``on`` (required) or ``off`` (per-env path); ``self.vec`` is the outcome."""

    def __init__(self, game: str, env_kwargs: dict | None = None, workers: int = 3,
                 envs_per_worker: int = 32, threads: int = 1, vec_env: str = "auto",
                 half: bool = False):
        self.workers = int(workers)
        self.vec = resolve_vec(game, vec_env)
        self._local: Collector | None = None
        self._procs: list = []
        self._conns: list = []
        if self.workers <= 0:
            self._local = Collector(game, env_kwargs, envs_per_worker, self.vec, half)
            return
        ctx = mp.get_context("spawn")
        saved = {k: os.environ.get(k) for k in THREAD_VARS}
        try:
            for k in THREAD_VARS:   # inherited by the children: one BLAS thread each
                os.environ[k] = str(threads)
            for _ in range(self.workers):
                parent_conn, child_conn = ctx.Pipe()
                p = ctx.Process(target=_worker_main, daemon=True,
                                args=(child_conn, game, env_kwargs, envs_per_worker, self.vec, half))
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
                gamma: float = 1.0, lam: float = 0.95, extras: bool = False) -> tuple[dict, dict]:
        """Play one game per seed; returns the concatenated learner batch and
        merged stats. ``extras``: also what the training-only value network
        needs (``priv``, ``tid``, and by ``tid`` ``final`` and ``outcome``). ``rng_seed``: a list of ints; worker ``w`` uses
        ``[*rng_seed, w]``."""
        seeds = list(seeds)
        if self._local is not None:
            batch, st = self._local.collect(seeds, [*rng_seed, 0], mix, gamma, lam, extras)
            return batch, merge_stats([st])
        chunks = [list(c) for c in np.array_split(np.asarray(seeds, dtype=np.int64), self.workers)]
        res = self._call_all([("collect", [int(s) for s in ch], [*rng_seed, w], mix, gamma, lam, extras)
                              for w, ch in enumerate(chunks)])
        stats = merge_stats([s for _, s in res])
        res = [r for r in res if len(r[0]["act"])] or res[:1]      # fewer games than workers
        off = 0
        if extras:
            for b, _ in res:
                b["tid"] += off
                off += len(b["final"])
        keys = FIELDS + (EXTRAS + ("final", "outcome") if extras else ())
        batch = {}
        for k in keys:            # one field at a time, freeing the parts: batches can be large
            batch[k] = np.concatenate([b.pop(k) for b, _ in res])
        return batch, stats

    def run_eval(self, jobs: list[dict], nets: dict[str, dict], greedy: bool = True,
                 temperature: float = 1.0) -> list[dict]:
        """Play evaluation jobs (``evaluate.Runner`` format) on the rollout
        workers; results in ``id`` order."""
        if self._local is not None:
            return self._local.eval_runner(nets, greedy, temperature).run(jobs)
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
