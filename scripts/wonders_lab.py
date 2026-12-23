"""Experiments behind the blog's 7 Wonders article: the shipped bot in all three
seats, many games at a time, with one thing changed in some of them.

``Lab.play(jobs, ...)`` plays one game per job on the graphics card if there is
one. The bot always takes its likeliest move (as in ``rl.evaluate``), so games
from the same seed are identical until something is changed: differences between
them are caused by the change, not by the cards.

Run through ``scripts/wonders_study.py``.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import torch
import wonders_core as wc

from tabletop_rl.games.seven_wonders.analysis import firsts
from tabletop_rl.games.seven_wonders.engine.game import CARD_NAMES, KIND_INDEX, PAY_BASE
from tabletop_rl.games.seven_wonders.engine.state import CARDS
from tabletop_rl.games.seven_wonders.env import N_NAMES, OBS_DIM, OBS_LAYOUT as L
from tabletop_rl.rl.agents import load_params

ROOT = Path(__file__).resolve().parents[1]
AGENT = ROOT / "models" / "v2" / "latest.npz"
N_ACT = wc.ACTION_SIZE
COLOR = {c.name: c.color for c in CARDS.values()}
AGE = {c.name: c.age for c in CARDS.values()}
BUILD, WONDER, DISCARD = (KIND_INDEX[k] * N_NAMES for k in ("build", "wonder", "discard"))
PICK = L["decision"].start


class Net:
    """The network in torch (same sums as ``rl.npolicy.forward``)."""

    def __init__(self, params: dict):
        self.dev = "cuda" if torch.cuda.is_available() else "cpu"
        t = lambda x: torch.as_tensor(np.asarray(x), device=self.dev)  # noqa: E731
        self.trunk = [(t(w), t(b)) for w, b in params["trunk"]]
        self.blocks = [tuple((t(w), t(b)) for w, b in blk) for blk in params["blocks"]]
        self.norm, self.pi, self.v = (tuple(map(t, params[k])) for k in ("norm", "pi", "v"))

    @staticmethod
    def _norm(h, gb):
        x = h - h.mean(1, keepdim=True)
        return x / (x.pow(2).mean(1, keepdim=True) + 1e-5).sqrt() * gb[0] + gb[1]

    @torch.inference_mode()
    def __call__(self, obs: np.ndarray, mask: np.ndarray, inside=None):
        """Logits and values. ``inside(h, layer)`` may change the 512 numbers that run
        through the network: layer 0 after the input, then after each block."""
        h = torch.from_numpy(obs).to(self.dev)
        m = torch.from_numpy(mask).to(self.dev)
        for w, b in self.trunk:
            h = h @ w + b
        if inside is not None:
            h = inside(h, 0)
        for k, (gb, (wa, ba), (wb, bb)) in enumerate(self.blocks, 1):
            h = h + torch.relu(self._norm(h, gb) @ wa + ba) @ wb + bb
            if inside is not None:
                h = inside(h, k)
        h = torch.relu(self._norm(h, self.norm))
        z = (h @ self.pi[0] + self.pi[1]).masked_fill(~m, -1e9)
        return z, (h @ self.v[0] + self.v[1])[:, 0]


class Lab:
    def __init__(self, agent: Path = AGENT, size: int = 3072):
        self.net = Net(load_params(agent)[0])
        self.size = size
        self.obs = np.empty((3 * size, OBS_DIM), np.float32)
        self.mask = np.empty((3 * size, N_ACT), bool)

    def play(self, seeds, change=None, watch=None, start=None, see=None, inside=None, **env) -> dict[str, np.ndarray]:
        """One game per seed. ``change(job, seat, obs, mask, action, logits)`` may edit
        ``action`` in place (rows are the decisions of this ply; ``job`` indexes
        ``seeds``); ``watch(...)``, same arguments plus the values, looks on.
        ``start(v, slot, job)`` may set a game up instead of dealing it from its seed. ``see(job, seat, obs)`` may edit what the
        network is shown, and ``inside(job, seat, obs, h, layer)`` what goes on in it."""
        n = len(seeds)
        out = {"won": np.zeros((n, 3), np.float32), "points": np.zeros((n, 3, 8), np.int16),
               "city": np.zeros((n, 3, N_NAMES), bool)}      # cards built, however they came
        for at in range(0, n, self.size):
            k = min(self.size, n - at)
            v = wc.VecEnv(k, seed=0, **env)
            for i in range(k):
                if start is None:
                    v.reset(i, int(seeds[at + i]))
                else:
                    start(v, i, at + i)
            while True:
                e, s = v.to_act()
                if not len(e):
                    break
                o, m = self.obs[:len(e)], self.mask[:len(e)]
                v.observe_into(o, e, s)
                v.masks_into(m, e, s)
                if see is not None:
                    see(at + e, s, o)
                z, val = self.net(o, m, None if inside is None else lambda h, k: inside(at + e, s, o, h, k))
                a = z.argmax(1).cpu().numpy()
                if change is not None:
                    change(at + e, s, o, m, a, z)
                if watch is not None:
                    watch(at + e, s, o, m, a, z, val.cpu().numpy())
                for d in v.step(e, s, a).tolist():
                    out["won"][at + d] = firsts(v.rewards(d))
                    out["points"][at + d] = [list(x.values()) for x in v.scores(d)]
                    for p, city in enumerate(v.game(d).to_state_dict()["cities"]):
                        out["city"][at + d, p, [NAME_OF[c] for c in city]] = True
        return out


NAME_OF = {i: CARD_NAMES.index(c.name) for i, c in CARDS.items()}


def share(won: np.ndarray) -> tuple[float, float]:
    """Mean and standard error."""
    return float(won.mean()), float(won.std() / len(won) ** .5)


__all__ = ["Lab", "Net", "share", "COLOR", "AGE", "CARD_NAMES", "BUILD", "WONDER", "DISCARD", "PAY_BASE", "PICK", "L", "N_NAMES"]
