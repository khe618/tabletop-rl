"""Batched 7 Wonders environment (``tabletop_rl.rl.vecenv.VecGameEnv``) over the
Rust engine's ``wonders_core.VecEnv``.

Same observations, masks, rewards and env kwargs as ``SevenWondersEnv``
(checked bit for bit by ``tests/test_rust_obs.py``). Deals come from the Rust
RNG: slot ``i`` starts from seed ``seed + i`` and ``reset(env_id, seed)``
deals a new game, but a seed gives a *different* deal than
``SevenWondersEnv.reset(seed)`` (same distribution). Logs are therefore log
v3, carrying the deal in an ``initial`` block (``tabletop_rl.games.seven_wonders.engine.log``).

Scripted opponents are the Rust ports of ``tabletop_rl.games.seven_wonders.bots`` (``bot_act``), one
call per bot name for any number of (slot, seat) rows.

Importing this module imports ``wonders_core``; the package exposes it as the
string ``VEC_ENV_FACTORY`` so a missing build only disables the batched path.
"""

from __future__ import annotations

from typing import Mapping, Sequence

import numpy as np
import wonders_core as _wc

from tabletop_rl.games.seven_wonders.bots import BOTS
from tabletop_rl.games.seven_wonders.engine.game import index_action, new_game_from_deal, step
from tabletop_rl.games.seven_wonders.engine.log import GameLog
from tabletop_rl.rl.env import EnvSpec

from .env import N_NAMES, N_PLAYERS, OBS_DIM, OBS_LAYOUT, SevenWondersEnv, log_annotations, obs_dim

try:
    _same = _wc.OBS_DIM == OBS_DIM and _wc.obs_layout(7)[-1][2] == obs_dim(7)
except TypeError:       # a build from when three was the only number of players
    _same = False
if not _same:           # stale build: the Rust encoder must match
    raise ImportError("wonders_core's observations differ from env.py's; rebuild wonders_core")


class SevenWondersVecEnv:
    """``n_envs`` games for ``n_players`` stepped in Rust (``VecGameEnv``)."""

    name = SevenWondersEnv.name
    scripted_names = tuple(n for n in BOTS if n in _wc.BOT_NAMES)
    eval_opponents = SevenWondersEnv.eval_opponents

    def __init__(self, n_envs: int, seed: int = 0, margin_coef: float = 0.01,
                 margin_clip: float = 20.0, wonders: Sequence[str] | None = None,
                 sides: Sequence[str] | None = None, n_players: int = N_PLAYERS):
        v = _wc.VecEnv(int(n_envs), seed=int(seed), n_players=int(n_players),
                       wonders=list(wonders) if wonders is not None else None,
                       sides=list(sides) if sides is not None else None,
                       margin_coef=float(margin_coef), margin_clip=float(margin_clip))
        self._v = v
        self.n_envs = int(n_envs)
        self.spec = EnvSpec(self.name, v.obs_dim, v.action_dim, v.n_players)
        self.outcome_dim = v.n_players * 8
        # the hot-loop calls go straight to the extension
        self.to_act = v.to_act
        self.observe_into = v.observe_into
        self.masks_into = v.masks_into
        self.step = v.step
        self.done = v.done
        self.rewards = v.rewards
        self.reset = v.reset

    def scripted_act(self, name: str, env_ids, seats, seed: int) -> np.ndarray:
        if name not in self.scripted_names:
            raise ValueError(f"unknown scripted bot {name!r}; have {self.scripted_names}")
        return self._v.bot_act(env_ids, seats, name, int(seed) & (2 ** 64 - 1))

    # for the training-only value network (rl/critic.py): the two neighbours' hands
    priv_dim = 2 * N_NAMES

    def privileged(self, env_ids: np.ndarray, seats: np.ndarray) -> np.ndarray:
        """What each seat can't see: the left, then the right neighbour's hand (uint8 counts)."""
        k = len(env_ids)
        buf = np.empty((k, self.spec.obs_dim), np.float32)
        out = np.empty((k, self.priv_dim), np.uint8)
        for i, step in enumerate((1, -1)):
            self.observe_into(buf, env_ids, (seats + step) % self.spec.n_players)
            out[:, i * N_NAMES:(i + 1) * N_NAMES] = buf[:, OBS_LAYOUT["hand"]]
        return out

    def outcome(self, env_id: int) -> np.ndarray:
        """Final points by category and in total, scaled, one row per seat."""
        return np.array([[v / (80 if k == "total" else 20) for k, v in d.items()]
                         for d in self._v.scores(int(env_id))], np.float32)

    def score_breakdown(self, env_id: int) -> list[dict[str, int]]:
        return self._v.scores(int(env_id))

    def seed(self, env_id: int) -> int:
        return self._v.seed(int(env_id))

    def export_log(self, env_id: int, annotations: Mapping | None = None,
                   players: Sequence[str] | None = None) -> dict:
        """Slot ``env_id``'s episode as a GameLog v3 dict (deal in ``initial``,
        actions replayed through the Python engine), which the viewer opens."""
        env_id = int(env_id)
        deal = self._v.initial_deal(env_id)
        seed = self._v.seed(env_id)
        s = new_game_from_deal(deal, seed=seed)
        log = GameLog(seed=seed, n_players=self.spec.n_players, wonders=list(s.wonders), sides=list(s.sides),
                      bots=list(players) if players else ["?"] * self.spec.n_players, initial=deal)
        for joint in self._v.action_history(env_id):
            acts = {int(p): index_action(int(a), s, int(p)) for p, a in joint.items()}
            log.record(acts)
            s = step(s, acts)
        if annotations:
            log.annotations = log_annotations(annotations)
        if s.is_terminal:
            log.finish(s)
        d = log.to_dict()
        d["game"] = self.name
        return d


VEC_ENV_FACTORY = SevenWondersVecEnv

__all__ = ["SevenWondersVecEnv", "VEC_ENV_FACTORY"]
