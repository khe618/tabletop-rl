"""The trained Carcassonne bot as a player, and how strong it is.

The network values positions (``rust/carcassonne_core/src/net.rs``), so an action's
probability here is a softmax of what the actions are worth. ``Agent`` has what play mode
asks of ``tabletop_rl.rl.agents.PolicyAgent``: ``act`` and ``act_annotated``.

    python -m tabletop_rl.games.carcassonne.agent models/carcassonne-v1/latest.npz --games 3000
"""

from __future__ import annotations

import argparse
import json
import os
import time
from pathlib import Path
from typing import Any

import numpy as np
import carcassonne_core as tc

TEMPERATURE = 0.03     # of the odds shown: values this far apart are played 1 : e


def save(path: Path, layers: list[tuple[np.ndarray, np.ndarray]], games: int, players: int = 3) -> None:
    meta = {"game": "carcassonne", "env_kwargs": {"n_players": players}, "total_games": games, "net": {}}
    tmp = Path(path).with_suffix(".tmp")
    with open(tmp, "wb") as f:
        np.savez(f, meta=np.array(json.dumps(meta)), **{f"W{i}": w for i, (w, _) in enumerate(layers)},
                 **{f"b{i}": b for i, (_, b) in enumerate(layers)})
    os.replace(tmp, path)


def net_of(arrays: Any) -> tc.Net:
    """The network from the arrays of an ``.npz`` file."""
    n = sum(k.startswith("W") for k in arrays.keys())
    return tc.Net([(np.asarray(arrays[f"W{i}"], np.float32), np.asarray(arrays[f"b{i}"], np.float32)) for i in range(n)])


def load(path: str | Path) -> tc.Net:
    with np.load(path, allow_pickle=False) as z:
        return net_of(z)


class Agent:
    """``sims`` futures are followed for each of the likeliest moves (0: none), for up to
    ``seconds`` a move. Several of these, each in a worker of its own, can share a decision as
    those of ``rl/lookahead.py`` do; each follows ``sims`` futures, so they find more in the same time."""

    shares = True
    given: list | None = None
    found: list | None = None

    def __init__(self, net: tc.Net, name: str = "carcassonne", sims: int = 0, seconds: float = 1.5):
        self.net = self.params = net        # ``params``: what the game's ``Analyst`` gets
        self.name, self.sims, self.seconds = name, int(sims), float(seconds)
        self.moves, self.total, self.longest = 0, 0.0, 0.0
        self.worker = 0

    def ahead(self, samples: int, seconds: float) -> "Agent":
        """This player, thinking ahead in live games (``play.py``)."""
        return Agent(self.net, self.name, samples, seconds)

    def in_page(self, worker: int = 0, workers: int = 1) -> None:
        self.worker = worker

    def _think(self, env, rng: Any) -> list[tuple[int, float, float]]:
        """``[(action, value, placing)]``, or the averages of what is ``given``."""
        if self.given:
            parts = np.array(self.given)                    # the same actions in the same order in each
            return [(int(a), float(v), float(x)) for a, v, x in parts.mean(0)]
        seed = [rng.getrandbits(63) for _ in range(self.worker + 1)][-1]
        self.found = self.net.think(env.game, sims=self.sims, seconds=self.seconds, seed=seed)
        return self.found

    def stats(self) -> dict:
        """How long its moves took, for ``/api/thinking``."""
        return {"samples": self.sims, "limit_ms": round(1000 * self.seconds), "moves": self.moves,
                "mean_ms": round(1000 * self.total / self.moves) if self.moves else None,
                "longest_ms": round(1000 * self.longest)}

    def act_annotated(self, env, p: int, rng: Any) -> tuple[int, dict]:
        """``(action, {"probs": {action: share}, "value": expected placing, +1 to -1})``"""
        if p not in env.to_act():
            raise RuntimeError(f"player {p} must act but has no legal action")
        start = time.perf_counter()
        found = self._think(env, rng)
        took = time.perf_counter() - start
        self.moves, self.total, self.longest = self.moves + 1, self.total + took, max(self.longest, took)
        best = max(found, key=lambda x: x[1])
        w = np.exp((np.array([x[1] for x in found]) - best[1]) / TEMPERATURE)
        return best[0], {"probs": {a: float(q) for (a, _, _), q in zip(found, w / w.sum())}, "value": float(best[2])}

    def act(self, env, p: int, rng: Any) -> int:
        return self.act_annotated(env, p, rng)[0]

    __call__ = act


def from_file(arrays: Any, name: str, sims: int = 0, seconds: float = 1.5) -> Agent:
    """What play mode calls for this game's ``.npz`` files (``AGENT_FACTORY``)."""
    return Agent(net_of(arrays), name, sims, seconds)


def strength(a, b, games: int = 3000, seed: int = 900_000, players: int = 3, **kw) -> dict:
    """One seat of ``a`` against ``b`` in the others (networks, or scripted bots' names).
    ``first``: a's share of first places in %, ties split; equal players get 100 / players."""
    res = tc.arena(a, b, games, seed, players, **kw)
    s = np.array([x[1] for x in res])
    me = np.array([x[0] for x in res])
    top = s == s.max(1, keepdims=True)
    own = np.arange(len(s))
    first = 100 * top[own, me] / top.sum(1)
    return {"first": float(first.mean()), "margin": float(1.96 * first.std() / len(s) ** 0.5),
            "score": float(s[own, me].mean()), "others": float((s.sum(1) - s[own, me]).mean() / (players - 1))}


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("agent")
    ap.add_argument("--vs", nargs="*", default=list(tc.BOT_NAMES), help="bots' names or .npz files")
    ap.add_argument("--players", type=int, default=3)
    ap.add_argument("--games", type=int, default=3000)
    ap.add_argument("--sims", type=int, default=0, help="futures per move for the agent")
    ap.add_argument("--vs-sims", type=int, default=0)
    ap.add_argument("--top", type=int, default=6)
    ap.add_argument("--rounds", type=int, default=1)
    a = ap.parse_args(argv)
    for name in a.vs:
        r = strength(load(a.agent), load(name) if name.endswith(".npz") else name, a.games, players=a.players,
                     a_sims=a.sims, b_sims=a.vs_sims, top=a.top, rounds=a.rounds)
        print(f"{a.players} players, vs {name}: first {r['first']:.1f}% +/- {r['margin']:.1f}, "
              f"{r['score']:.1f} points against {r['others']:.1f}", flush=True)


if __name__ == "__main__":
    main()
