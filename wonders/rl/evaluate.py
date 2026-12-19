"""Evaluation tables, TrueSkill ladder and annotated logs (game-agnostic, torch-free).

    python -m wonders.rl.evaluate --agent runs/X/ckpt_0100.npz \\
        [--game <name>] [--vs <bot>,<bot>,ckpt:<path>] [--games 600] \\
        [--workers 3] [--greedy | --sample [--temperature 1]] \\
        [--save-logs logs/eval/X --n-logs 10] [--ladder runs/X --ladder-games 600]

Tables: for every opponent name ``o`` the agent plays one seat against
``(n_players - 1) x o``; plus a ``mixed`` table (the agent against different
opponents, cycling through the combinations of the ``--vs`` names). ``--vs``
takes scripted bot names (``env.scripted_names``) and ``ckpt:<path>`` for an
earlier checkpoint. Every table plays the same seeded deals, and each deal is
played once per distinct seating permutation (so the agent sits in every seat
equally often; 3 games per deal for ``2 x o``, 6 for a mixed table), so the
game count is rounded up to a multiple of that.

Reported per table: first-place rate (ties share: a k-way tie for first counts
1/k) with a 95% Wilson interval, the opponents' first-place rate, mean placing
(ties share the average place), mean reward, and -- for games whose env has
``score_breakdown() -> [{category: points, ..., "total": t}]`` -- the mean
breakdown of the agent vs the opponents' average.

The JSON summary goes to ``<agent dir>/eval/<agent label>.json``. With
``--save-logs DIR`` the first ``--n-logs`` games (spread over the tables) are
saved via ``env.export_log`` with the agent's seat annotated (probabilities over
legal actions + value), for the replay viewer.

``--ladder RUN_DIR``: TrueSkill ratings over every ``ckpt_*`` checkpoint in the
run, the ``--agent`` (if given) and the scripted bots. Random ``n``-player
tables, each deal played once per cyclic seat rotation; ratings persist in
``RUN_DIR/ladder.json`` and each call adds ``--ladder-games`` more games
(``--ladder-reset`` starts over).

Workers are spawned processes running numpy only (power throttling disabled).
"""

from __future__ import annotations

import argparse
import itertools
import json
import math
import multiprocessing as mp
import os
import random
import re
import sys
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Sequence

import numpy as np

from .agents import PolicyAgent, label_of, load_params, npz_path
from .env import make_env

NET, SCRIPTED = "net", "scripted"
AGENT = "agent"
SUBJECT = (NET, AGENT)
EPS = 1e-6
THREAD_VARS = ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS")


# --------------------------------------------------------------------------- #
# Playing games
# --------------------------------------------------------------------------- #
def win_shares(r: np.ndarray) -> np.ndarray:
    top = r >= r.max() - EPS
    return top / top.sum()


def placings(r: np.ndarray) -> np.ndarray:
    """1-based place per seat from rewards (higher is better); tied seats share
    the average of the places they occupy."""
    r = np.asarray(r, dtype=np.float64)
    out = np.zeros(len(r))
    for p in range(len(r)):
        better = int(np.sum(r > r[p] + EPS))
        tied = int(np.sum(np.abs(r - r[p]) <= EPS)) - 1
        out[p] = 1 + better + tied / 2
    return out


def ranks(r: np.ndarray) -> list[int]:
    """0-based competition ranks (TrueSkill ``ranks``): equal rewards share a rank."""
    r = np.asarray(r, dtype=np.float64)
    return [int(np.sum(r > x + EPS)) for x in r]


class Runner:
    """Plays evaluation jobs in one process. ``nets``: ``{label: params}``.

    A job is a dict: ``id``, ``seed`` (the deal), ``rng`` (bots' / sampling
    randomness), ``seats`` (``[kind, arg]`` per seat: ``["net", label]`` or
    ``["scripted", name]``), ``annotate`` (seats whose decisions are annotated;
    the game log is exported when non-empty) and ``labels`` (player names for
    the log). A result echoes ``id``/``seed``/``seats`` and adds ``rewards``,
    ``breakdown`` (or None), ``decisions`` and ``log`` (or None)."""

    def __init__(self, env, nets: dict[str, dict], greedy: bool = True, temperature: float = 1.0):
        self.env = env
        self.agents = {k: PolicyAgent(v, greedy, temperature, k) for k, v in nets.items()}
        self._bots: dict[str, Callable] = {}

    def bot(self, name: str):
        f = self._bots.get(name)
        if f is None:
            f = self._bots[name] = self.env.scripted(name)
        return f

    def play(self, job: dict) -> dict:
        env = self.env
        seats = [tuple(s) for s in job["seats"]]
        annotate = set(job.get("annotate") or ())
        env.reset(int(job["seed"]))
        rng = random.Random(int(job["rng"]))
        ann: dict[int, dict[int, dict]] = {}
        i = 0
        while not env.done:
            acts = {}
            for p in env.to_act():
                kind, arg = seats[p]
                if kind == SCRIPTED:
                    a = self.bot(arg)(env, p, rng)
                elif p in annotate:
                    a, info = self.agents[arg].act_annotated(env, p, rng)
                    ann.setdefault(i, {})[p] = info
                else:
                    a = self.agents[arg].act(env, p, rng)
                acts[p] = int(a)
            env.step(acts)
            i += 1
        r = np.asarray(env.rewards(), dtype=np.float64)
        sb = getattr(env, "score_breakdown", None)
        out = {"id": job["id"], "seed": job["seed"], "seats": [list(s) for s in seats],
               "rewards": [float(x) for x in r], "breakdown": sb() if callable(sb) else None,
               "decisions": i, "log": None}
        if annotate:
            out["log"] = env.export_log(ann, job.get("labels"))
        return out

    def run(self, jobs: Sequence[dict]) -> list[dict]:
        return [self.play(j) for j in jobs]


_RUNNER: Runner | None = None


def _watch_parent() -> None:
    parent = mp.parent_process()
    if parent is None:
        return

    def loop():
        while parent.is_alive():
            time.sleep(2.0)
        os._exit(0)
    threading.Thread(target=loop, daemon=True).start()


def _pool_init(game, env_kwargs, nets, greedy, temperature) -> None:
    from .rollout import disable_power_throttling
    disable_power_throttling()
    _watch_parent()
    global _RUNNER
    _RUNNER = Runner(make_env(game, **(env_kwargs or {})), nets, greedy, temperature)


def _pool_run(jobs: list[dict]) -> tuple[list[dict], dict]:
    return _RUNNER.run(jobs), {"pid": os.getpid(), "torch_loaded": "torch" in sys.modules}


def run_jobs(game: str, env_kwargs: dict | None, nets: dict[str, dict], jobs: list[dict],
             workers: int = 3, greedy: bool = True, temperature: float = 1.0,
             chunk: int = 12, progress: Callable[[int, int], None] | None = None,
             info: dict | None = None) -> list[dict]:
    """Play ``jobs`` (in ``workers`` spawned processes; in-process when 0);
    results in ``id`` order. ``info`` (optional dict) receives worker facts."""
    if not jobs:
        return []
    if workers <= 0:
        runner = Runner(make_env(game, **(env_kwargs or {})), nets, greedy, temperature)
        out = []
        for k in range(0, len(jobs), chunk):
            out += runner.run(jobs[k:k + chunk])
            if progress:
                progress(len(out), len(jobs))
        return sorted(out, key=lambda r: r["id"])
    ctx = mp.get_context("spawn")
    chunks = [jobs[k:k + chunk] for k in range(0, len(jobs), chunk)]
    saved = {k: os.environ.get(k) for k in THREAD_VARS}
    out: list[dict] = []
    pids, torch_seen = set(), False
    try:
        for k in THREAD_VARS:
            os.environ[k] = "1"
        pool = ctx.Pool(min(workers, len(chunks)), initializer=_pool_init,
                        initargs=(game, env_kwargs, nets, greedy, temperature))
    finally:
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
    try:
        if info is not None:
            info["pids"] = [p.pid for p in pool._pool]    # noqa: SLF001 - for memory reporting
        peak = 0.0
        for res, wi in pool.imap_unordered(_pool_run, chunks):
            out += res
            pids.add(wi["pid"])
            torch_seen |= wi["torch_loaded"]
            if info is not None and len(out) // chunk % 10 == 1:
                peak = max(peak, _rss_mb(info["pids"]) or 0.0)
                info["rss_workers_mb_peak"] = peak
            if progress:
                progress(len(out), len(jobs))
        pool.close()
        pool.join()
    finally:
        pool.terminate()
    if info is not None:
        info["torch_loaded"] = torch_seen
    return sorted(out, key=lambda r: r["id"])


# --------------------------------------------------------------------------- #
# Tables
# --------------------------------------------------------------------------- #
@dataclass
class Table:
    name: str
    opponents: list[list[tuple[str, str]]]     # per deal (cycled): the other seats' specs


def distinct_perms(items: Sequence) -> list[tuple]:
    seen, out = set(), []
    for perm in itertools.permutations(items):
        if perm not in seen:
            seen.add(perm)
            out.append(perm)
    return out


def deal_seeds(seed: int, n: int) -> list[int]:
    return [int(x) for x in np.random.default_rng([seed, 1]).integers(0, 2 ** 31 - 1, n)]


def make_tables(opponents: Sequence[tuple[str, tuple[str, str]]], n_players: int,
                mixed: bool = True) -> list[Table]:
    """``opponents``: ``[(name, spec)]``. One table per opponent (all other
    seats that opponent) plus, with at least two opponents, ``mixed``."""
    k = n_players - 1
    tables = [Table(name, [[spec] * k]) for name, spec in opponents]
    if mixed and len(opponents) >= 2 and k >= 2:
        specs = [s for _, s in opponents]
        combos = [list(c) for c in itertools.combinations(specs, k)]
        tables.append(Table("mixed", combos))
    return tables


def make_jobs(tables: Sequence[Table], games: int, seed: int = 0) -> list[dict]:
    """Seeded jobs: deal ``d`` of every table uses the same deal seed; each deal
    is played once per distinct permutation of ``[agent, *opponents]``."""
    jobs = []
    for ti, t in enumerate(tables):
        n_perm = len(distinct_perms([SUBJECT, *t.opponents[0]]))
        n_deals = max(1, math.ceil(games / n_perm))
        seeds = deal_seeds(seed, n_deals)
        for d in range(n_deals):
            opps = [tuple(s) for s in t.opponents[d % len(t.opponents)]]
            for k, perm in enumerate(distinct_perms([SUBJECT, *opps])):
                rs = int(np.random.default_rng([seed, 2, ti, d, k]).integers(0, 2 ** 62))
                jobs.append({"id": len(jobs), "table": t.name, "deal": d, "seed": seeds[d],
                             "rng": rs, "seats": [list(s) for s in perm],
                             "subject": perm.index(SUBJECT)})
    return jobs


def pick_log_jobs(jobs: list[dict], n_logs: int) -> list[dict]:
    """``n_logs`` jobs spread over the tables (round robin), each from a
    different deal with the agent in a different seat."""
    by_table: dict[str, list[dict]] = {}
    for j in jobs:
        by_table.setdefault(j["table"], []).append(j)
    names = list(by_table)
    out = []
    for k in range(n_logs if names else 0):
        tj = by_table[names[k % len(names)]]
        r = k // len(names)
        per_deal = sum(1 for j in tj if j["deal"] == 0)
        idx = r * per_deal + (r % per_deal)
        if idx < len(tj):
            out.append(tj[idx])
    return out


def wilson(k: float, n: int, z: float = 1.96) -> tuple[float, float]:
    if n <= 0:
        return (0.0, 1.0)
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(max(p * (1 - p) / n + z * z / (4 * n * n), 0.0)) / d
    return (max(0.0, c - h), min(1.0, c + h))


def summarize_table(results: Sequence[dict], n_players: int) -> dict:
    n = len(results)
    first = opp_first = place = reward = 0.0
    by_seat = np.zeros(n_players)
    seat_n = np.zeros(n_players)
    bd_agent: dict[str, float] = {}
    bd_opp: dict[str, float] = {}
    n_bd = 0
    for res in results:
        r = np.asarray(res["rewards"])
        s = res["subject"]
        others = [q for q in range(len(r)) if q != s]
        w = win_shares(r)
        first += w[s]
        opp_first += w[others].mean()
        place += placings(r)[s]
        reward += r[s]
        by_seat[s] += w[s]
        seat_n[s] += 1
        bd = res.get("breakdown")
        if bd:
            n_bd += 1
            for cat, v in bd[s].items():
                bd_agent[cat] = bd_agent.get(cat, 0.0) + v
            for cat in bd[s]:
                bd_opp[cat] = bd_opp.get(cat, 0.0) + float(np.mean([bd[q][cat] for q in others]))
    lo, hi = wilson(first, n)
    out = {
        "games": n, "first": first / n, "first_ci95": [lo, hi], "opp_first": opp_first / n,
        "placing": place / n, "reward": reward / n,
        "first_by_seat": [float(by_seat[q] / seat_n[q]) if seat_n[q] else None
                          for q in range(n_players)],
    }
    if n_bd:
        out["breakdown"] = {"agent": {k: v / n_bd for k, v in bd_agent.items()},
                            "opponents": {k: v / n_bd for k, v in bd_opp.items()}}
    return out


def evaluate(game: str, env_kwargs: dict | None, agent_params: dict,
             opponents: Sequence[str], games: int = 600, workers: int = 3,
             greedy: bool = True, temperature: float = 1.0, seed: int = 0,
             n_logs: int = 0, agent_label: str = AGENT, mixed: bool = True,
             progress: Callable | None = None, runner_fn: Callable | None = None) -> dict:
    """Play the tables; returns ``{"tables": {name: summary}, "logs": [(name,
    log dict)], ...}``. ``opponents``: scripted names or ``ckpt:<path>``.
    ``runner_fn(jobs, nets, greedy, temperature) -> results`` overrides how jobs
    are played (the trainer uses its rollout workers)."""
    env = make_env(game, **(env_kwargs or {}))
    n_players = env.spec.n_players
    nets = {AGENT: agent_params}
    opp: list[tuple[str, tuple[str, str]]] = []
    for o in opponents:
        if o.startswith("ckpt:"):
            path = o[5:]
            lab = label_of(path)
            if lab == agent_label or lab == AGENT:
                lab = f"opp_{lab}"
            nets[lab] = load_params(path)[0]
            opp.append((lab, (NET, lab)))
        else:
            env.scripted(o)   # validate the name
            opp.append((o, (SCRIPTED, o)))
    tables = make_tables(opp, n_players, mixed)
    jobs = make_jobs(tables, games, seed)
    log_ids = {j["id"] for j in pick_log_jobs(jobs, n_logs)}
    for j in jobs:
        if j["id"] in log_ids:
            j["annotate"] = [j["subject"]]
            j["labels"] = [agent_label if tuple(s) == SUBJECT else s[1] for s in j["seats"]]
    t0 = time.perf_counter()
    info: dict = {}
    if runner_fn is not None:
        results = runner_fn(jobs, nets, greedy, temperature)
    else:
        results = run_jobs(game, env_kwargs, nets, jobs, workers, greedy, temperature,
                           progress=progress, info=info)
    dt = time.perf_counter() - t0
    for j, r in zip(jobs, results):
        assert j["id"] == r["id"]
        r["subject"], r["table"], r["deal"] = j["subject"], j["table"], j["deal"]
    out_tables = {}
    for t in tables:
        rs = [r for r in results if r["table"] == t.name]
        out_tables[t.name] = summarize_table(rs, n_players)
    logs = []
    for r in results:
        if r.get("log") is not None:
            name = f"{agent_label}_vs_{r['table']}_deal{r['deal']}_seat{r['subject']}"
            logs.append((re.sub(r"[^\w.-]+", "_", name), r["log"]))
    return {"tables": out_tables, "logs": logs, "time_s": dt, "games_total": len(results),
            "decisions_total": int(sum(r["decisions"] for r in results)),
            "n_players": n_players, "worker_info": info}


# --------------------------------------------------------------------------- #
# Ladder
# --------------------------------------------------------------------------- #
@dataclass
class LadderResult:
    ratings: dict[str, dict] = field(default_factory=dict)
    total_games: int = 0
    new_games: int = 0
    time_s: float = 0.0


def find_checkpoints(run_dir: str | Path) -> list[Path]:
    """Every ``ckpt_*`` in the run (``.npz``, or ``.pt`` without an ``.npz``)."""
    run_dir = Path(run_dir)
    found = {p.stem: p for p in sorted(run_dir.glob("ckpt_*.pt"))}
    for p in sorted(run_dir.glob("ckpt_*.npz")):
        found[p.stem] = p
    return [found[k] for k in sorted(found)]


def ladder(run_dir: str | Path, game: str | None = None, env_kwargs: dict | None = None,
           extra: dict[str, dict] | None = None, bots: Sequence[str] | None = None,
           games: int = 600, workers: int = 3, greedy: bool = True, temperature: float = 1.0,
           seed: int = 0, reset: bool = False, progress: Callable | None = None,
           draw_probability: float = 0.02) -> LadderResult:
    """Add ``games`` games to the TrueSkill ladder of ``run_dir``
    (``ladder.json``). ``extra``: more ``{label: params}`` players."""
    import trueskill
    run_dir = Path(run_dir)
    nets: dict[str, dict] = {}
    paths: dict[str, str] = {}
    for p in find_checkpoints(run_dir):
        params, meta = load_params(p)
        nets[p.stem] = params
        paths[p.stem] = str(npz_path(p))
        game = game or meta.get("game")
        if env_kwargs is None and meta.get("env_kwargs"):
            env_kwargs = meta["env_kwargs"]
    for k, v in (extra or {}).items():
        nets.setdefault(k, v)
    if not game:
        cfg = run_dir / "config.json"
        game = json.loads(cfg.read_text())["game"] if cfg.exists() else None
    if not game:
        raise ValueError("cannot tell the game; pass --game")
    env = make_env(game, **(env_kwargs or {}))
    n = env.spec.n_players
    bots = list(env.scripted_names if bots is None else bots)
    for b in bots:
        env.scripted(b)
    players: dict[str, tuple[str, str]] = {k: (NET, k) for k in nets}
    for b in bots:
        if b in players:
            raise ValueError(f"name clash between a checkpoint and bot {b!r}")
        players[b] = (SCRIPTED, b)
    if len(players) < n:
        raise ValueError(f"the ladder needs at least {n} players, has {sorted(players)}")

    ts = trueskill.TrueSkill(draw_probability=draw_probability)
    path = run_dir / "ladder.json"
    prev = json.loads(path.read_text()) if path.exists() and not reset else {}
    total = int(prev.get("total_games", 0))
    ratings = {k: ts.create_rating(v["mu"], v["sigma"]) for k, v in prev.get("ratings", {}).items()}
    counts = {k: int(v.get("games", 0)) for k, v in prev.get("ratings", {}).items()}
    for k in players:
        ratings.setdefault(k, ts.create_rating())
        counts.setdefault(k, 0)

    names = sorted(players)
    rng = np.random.default_rng([seed, 3, total])
    n_tables = max(1, math.ceil(games / n))
    jobs = []
    for t in range(n_tables):
        who = [names[int(i)] for i in rng.choice(len(names), size=n, replace=False)]
        deal = int(rng.integers(0, 2 ** 31 - 1))
        for k in range(n):
            seat_names = who[k:] + who[:k]
            jobs.append({"id": len(jobs), "seed": deal, "rng": int(rng.integers(0, 2 ** 62)),
                         "seats": [list(players[x]) for x in seat_names], "names": seat_names})
    t0 = time.perf_counter()
    results = run_jobs(game, env_kwargs, nets, jobs, workers, greedy, temperature, progress=progress)
    dt = time.perf_counter() - t0
    for j, r in zip(jobs, results):
        groups = [(ratings[x],) for x in j["names"]]
        new = ts.rate(groups, ranks=ranks(np.asarray(r["rewards"])))
        for x, (rt,) in zip(j["names"], new):
            ratings[x] = rt
            counts[x] += 1
    total += len(results)
    out = {}
    for k, rt in ratings.items():
        kind = players[k][0] if k in players else prev["ratings"][k].get("kind", "?")
        out[k] = {"mu": rt.mu, "sigma": rt.sigma, "conservative": rt.mu - 3 * rt.sigma,
                  "games": counts.get(k, 0), "kind": kind,
                  **({"path": paths[k]} if k in paths else {})}
    doc = {"game": game, "updated": time.strftime("%Y-%m-%d %H:%M:%S"), "total_games": total,
           "policy": "greedy" if greedy else f"sample T={temperature}",
           "trueskill": {"mu": ts.mu, "sigma": ts.sigma, "beta": ts.beta, "tau": ts.tau,
                         "draw_probability": draw_probability},
           "ratings": dict(sorted(out.items(), key=lambda kv: -kv[1]["conservative"]))}
    tmp = path.with_name("ladder.json.tmp")
    tmp.write_text(json.dumps(doc, indent=2))
    os.replace(tmp, path)
    return LadderResult(doc["ratings"], total, len(results), dt)


# --------------------------------------------------------------------------- #
# Printing
# --------------------------------------------------------------------------- #
def format_tables(tables: dict[str, dict]) -> str:
    head = (f"{'table':<14}{'games':>6}  {'1st%':>5}  {'95% CI':<13}{'opp1st%':>8}"
            f"{'place':>7}{'reward':>8}{'pts':>13}")
    lines = [head, "-" * len(head)]
    for name, t in tables.items():
        lo, hi = t["first_ci95"]
        pts = ""
        if "breakdown" in t:
            a, o = t["breakdown"]["agent"], t["breakdown"]["opponents"]
            if "total" in a:
                pts = f"{a['total']:5.1f}/{o['total']:5.1f}"
        lines.append(f"{name:<14}{t['games']:>6}  {100 * t['first']:5.1f}  "
                     f"[{100 * lo:4.1f},{100 * hi:5.1f}] {100 * t['opp_first']:7.1f}"
                     f"{t['placing']:7.2f}{t['reward']:+8.3f}{pts:>13}")
    cats = None
    for t in tables.values():
        if "breakdown" in t:
            cats = [c for c in t["breakdown"]["agent"] if c != "total"]
            break
    if cats:
        lines.append("")
        lines.append("mean points, agent/opponents")
        lines.append(f"{'table':<14}" + "".join(f"{c[:10]:>12}" for c in cats))
        for name, t in tables.items():
            if "breakdown" not in t:
                continue
            a, o = t["breakdown"]["agent"], t["breakdown"]["opponents"]
            lines.append(f"{name:<14}" + "".join(f"{a[c]:>6.1f}/{o[c]:<5.1f}" for c in cats))
    return "\n".join(lines)


def format_ladder(ratings: dict[str, dict]) -> str:
    head = f"{'player':<16}{'kind':<10}{'mu':>7}{'sigma':>7}{'mu-3s':>8}{'games':>7}"
    lines = [head, "-" * len(head)]
    for k, v in sorted(ratings.items(), key=lambda kv: -kv[1]["conservative"]):
        lines.append(f"{k:<16}{v['kind']:<10}{v['mu']:7.2f}{v['sigma']:7.2f}"
                     f"{v['conservative']:8.2f}{v['games']:7d}")
    return "\n".join(lines)


def _progress(prefix: str):
    state = {"t": 0.0}

    def f(done: int, total: int):
        now = time.monotonic()
        if done == total or now - state["t"] > 5:
            state["t"] = now
            print(f"  {prefix}: {done}/{total} games", file=sys.stderr, flush=True)
    return f


def _rss_mb(pids) -> float | None:
    try:
        import psutil
    except ImportError:
        return None
    tot = 0.0
    for pid in pids:
        try:
            tot += psutil.Process(pid).memory_info().rss / 2 ** 20
        except Exception:
            pass
    return tot


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #
def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m wonders.rl.evaluate", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--agent", help="checkpoint (.npz, or .pt) to evaluate")
    ap.add_argument("--game", help="game name (default: from the checkpoint)")
    ap.add_argument("--vs", help="comma list of scripted bots and/or ckpt:<path> "
                                 "(default: every scripted bot of the game)")
    ap.add_argument("--games", type=int, default=600, help="games per table")
    ap.add_argument("--workers", type=int, default=3)
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--greedy", dest="greedy", action="store_true", default=True)
    g.add_argument("--sample", dest="greedy", action="store_false")
    ap.add_argument("--temperature", type=float, default=1.0)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--no-mixed", action="store_true", help="skip the mixed table")
    ap.add_argument("--save-logs", metavar="DIR", help="save annotated game logs here")
    ap.add_argument("--n-logs", type=int, default=10)
    ap.add_argument("--out", help="JSON summary path (default <agent dir>/eval/<label>.json)")
    ap.add_argument("--ladder", metavar="RUN_DIR", help="also update RUN_DIR/ladder.json")
    ap.add_argument("--ladder-games", type=int, default=600)
    ap.add_argument("--ladder-bots", help="comma list (default: every scripted bot)")
    ap.add_argument("--ladder-reset", action="store_true")
    a = ap.parse_args(argv)
    if not a.agent and not a.ladder:
        ap.error("--agent and/or --ladder is required")

    from .rollout import disable_power_throttling
    disable_power_throttling()
    params = meta = None
    label = AGENT
    game, env_kwargs = a.game, None
    if a.agent:
        params, meta = load_params(a.agent)
        label = label_of(a.agent)
        game = game or meta.get("game")
        env_kwargs = meta.get("env_kwargs") or {}
    policy = "greedy" if a.greedy else f"sample T={a.temperature}"

    if a.agent:
        if not game:
            ap.error("cannot tell the game from the checkpoint; pass --game")
        env = make_env(game, **(env_kwargs or {}))
        vs = [s.strip() for s in a.vs.split(",") if s.strip()] if a.vs else list(env.scripted_names)
        n_logs = a.n_logs if a.save_logs else 0
        print(f"{game}: {label} (iteration {meta.get('iteration')}) vs {vs} | {a.games} games/table "
              f"| {policy} | {a.workers} workers", flush=True)
        res = evaluate(game, env_kwargs, params, vs, a.games, a.workers, a.greedy, a.temperature,
                       a.seed, n_logs, label, not a.no_mixed, progress=_progress("eval"))
        print(format_tables(res["tables"]))
        gps = res["games_total"] / res["time_s"] if res["time_s"] else 0
        rss = res["worker_info"].get("rss_workers_mb_peak")
        main_rss = _rss_mb([os.getpid()])
        print(f"{res['games_total']} games in {res['time_s']:.1f}s ({gps:.1f} games/s, "
              f"{res['decisions_total'] / max(res['time_s'], 1e-9):.0f} env steps/s)"
              + (f" | rss main {main_rss:.0f} MB, workers {rss:.0f} MB total" if rss else ""))
        saved = []
        if a.save_logs:
            d = Path(a.save_logs)
            d.mkdir(parents=True, exist_ok=True)
            for name, log in res["logs"]:
                p = d / f"{name}.json"
                p.write_text(json.dumps(log))
                saved.append(str(p))
            print(f"saved {len(saved)} annotated logs to {d}")
        out = Path(a.out) if a.out else Path(a.agent).parent / "eval" / f"{label}.json"
        out.parent.mkdir(parents=True, exist_ok=True)
        doc = {"agent": str(a.agent), "label": label, "game": game, "iteration": meta.get("iteration"),
               "total_games_trained": meta.get("total_games"), "policy": policy,
               "opponents": vs, "games_per_table": a.games, "seed": a.seed, "workers": a.workers,
               "time_s": res["time_s"], "games_total": res["games_total"],
               "torch_in_workers": res["worker_info"].get("torch_loaded"),
               "tables": res["tables"], "logs": saved,
               "evaluated": time.strftime("%Y-%m-%d %H:%M:%S")}
        out.write_text(json.dumps(doc, indent=2))
        print(f"summary: {out}")

    if a.ladder:
        bots = [s.strip() for s in a.ladder_bots.split(",") if s.strip()] if a.ladder_bots else None
        extra = ({label: params} if params is not None and label != "latest"
                 and not label.startswith("ckpt_") else {})
        lr = ladder(a.ladder, game, env_kwargs, extra, bots, a.ladder_games, a.workers, a.greedy,
                    a.temperature, a.seed, a.ladder_reset, progress=_progress("ladder"))
        print(f"\nladder: +{lr.new_games} games ({lr.total_games} total) in {lr.time_s:.1f}s "
              f"-> {Path(a.ladder) / 'ladder.json'}")
        print(format_ladder(lr.ratings))
    return 0


if __name__ == "__main__":
    sys.exit(main())
