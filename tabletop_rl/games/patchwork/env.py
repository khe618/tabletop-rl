"""``GameEnv`` for Patchwork, over one ``patchwork_core.Game``.

**Actions**: 0 advances, 1 to 3 buy that patch of the circle. A bought patch (or a leather
one) is then placed with a second action, ``FIRST_PLACE + i`` for the ``i``-th of ``PLACES[piece]``.

**Observation** (float32, about 0 to 1; ``env.obs_layout`` names the parts): the piece at hand,
the next patches and what they'd bring, both seats and their quilts, the observer's first, and
the whole circle. Nothing in Patchwork is secret. ``rust/patchwork_core/src/obs.rs`` writes it.

**Reward**, at the end: +1 to the winner and -1 to the loser, plus ``margin_coef * clip(own -
other)``, at most 0.2, so that the margin never outweighs winning.
"""

from __future__ import annotations

import random
from typing import Mapping, Sequence

import patchwork_core as _lc
import numpy as np

from tabletop_rl.rl.env import EnvSpec

N_PLAYERS = 2
ADVANCE, FIRST_PLACE, LEATHER = 0, _lc.FIRST_PLACE, _lc.LEATHER
PIECES: list[dict] = _lc.pieces()
PLACES: list[list[list[int]]] = [_lc.places(i) for i in range(len(PIECES))]
BOTS: tuple[str, ...] = tuple(_lc.BOT_NAMES)
MARGIN_COEF, MARGIN_CLIP = _lc.MARGIN
LOG_VERSION = 1


class PatchworkEnv:
    name = "patchwork"
    scripted_names = BOTS
    eval_opponents = ("planner",)
    obs_layout = {k: slice(a, b) for k, a, b in _lc.OBS_LAYOUT}

    def __init__(self, margin_coef: float = MARGIN_COEF, margin_clip: float = MARGIN_CLIP):
        self.spec = EnvSpec(self.name, _lc.OBS_DIM, _lc.N_ACTIONS, N_PLAYERS)
        self.margin_coef, self.margin_clip = float(margin_coef), float(margin_clip)
        self.game: _lc.Game | None = None
        self.seed: int | None = None

    def reset(self, seed: int) -> None:
        self.seed = int(seed)
        self.game = _lc.Game(self.seed)
        self.history: list[tuple[int, int]] = []
        self.events: list[list[dict]] = []       # what each step did

    @property
    def done(self) -> bool:
        return self.game.done

    def to_act(self) -> list[int]:
        return [] if self.game.done else [self.game.turn]

    def observe(self, p: int) -> np.ndarray:
        return self.game.observe(p)

    def legal_mask(self, p: int) -> np.ndarray:
        out = np.zeros(self.spec.action_dim, dtype=bool)
        if p in self.to_act():
            out[self.game.legal()] = True
        return out

    def step(self, actions: Mapping[int, int]) -> None:
        if sorted(actions) != self.to_act():
            raise ValueError(f"expected an action for each of {self.to_act()}, got {sorted(actions)}")
        (p, a), = actions.items()
        self.events.append(self.game.step(int(p), int(a)))
        self.history.append((int(p), int(a)))

    def rewards(self) -> np.ndarray:
        return self.game.rewards(self.margin_coef, self.margin_clip)

    def score_breakdown(self) -> list[dict[str, int]]:
        return self.game.scores()

    def scripted(self, name: str):
        """A built-in bot as ``policy(env, p, rng) -> action``; ``rng`` is a ``random.Random``."""
        if name not in BOTS:
            raise ValueError(f"unknown scripted policy {name!r}; choose from {BOTS}")

        def policy(env: "PatchworkEnv", p: int, rng: random.Random) -> int:
            return env.game.bot_act(name, rng.getrandbits(64))
        policy.__name__ = f"scripted_{name}"
        return policy

    def export_log(self, annotations: Mapping | None = None, players: Sequence[str] | None = None) -> dict:
        """The game as JSON: the seed and the actions are all it takes to play it again."""
        d = {
            "game": self.name, "version": LOG_VERSION, "seed": self.seed,
            "players": list(players) if players else ["?"] * N_PLAYERS,
            "actions": [[p, a] for p, a in self.history],
        }
        if annotations:
            d["annotations"] = {
                str(i): {str(p): {**a, "probs": {str(k): float(v) for k, v in a.get("probs", {}).items()}}
                         for p, a in per.items()}
                for i, per in annotations.items()}
        if self.done:
            d["final"] = self.game.scores()
        return d


ENV_FACTORY = PatchworkEnv
