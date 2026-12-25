"""``GameEnv`` for Chalkwater, over one game of ``chalkwater_core.VecEnv``.

**Actions**: four for every card (``PLAY`` it, ``USE`` it, ``TAKE`` it, ``SELL`` it), one for
every cell of the map (``PLACE``), then the five standing orders (``ORDER``), ``PLANT`` a grove,
``WARM`` the valley, the five honours, the five contests, ``DONE`` (also: pass), and ``LESS`` and
``MORE`` stone or iron while paying.

**Observation** (float32, about 0 to 1): facts about the table, then the same facts about every
card and about every cell of the map, which a network can read with shared weights (``ITEMS``).
What the other player holds isn't in it. ``rust/chalkwater_core/src/obs.rs`` writes it.

**Reward**, at the end: +1 to the winner and -1 to the loser, plus ``margin_coef * clip(own -
other)``, at most 0.2, so that the margin never outweighs winning.
"""

from __future__ import annotations

import random
from typing import Mapping, Sequence

import numpy as np
import chalkwater_core as _sc

from tabletop_rl.rl.env import EnvSpec

N_PLAYERS = 2
CARDS: list[dict] = _sc.cards()
K = _sc.KINDS
PLAY, USE, TAKE, SELL, PLACE = _sc.PLAY, _sc.USE, _sc.TAKE, _sc.SELL, _sc.PLACE
ORDER, PLANT, WARM, HONOUR, CONTEST = _sc.ORDER, _sc.PLANT, _sc.WARM, _sc.HONOUR, _sc.CONTEST
DONE, LESS, MORE = _sc.DONE, _sc.LESS, _sc.MORE
KIND = {c["name"]: i for i, c in enumerate(CARDS)}
BOTS: tuple[str, ...] = tuple(_sc.BOT_NAMES)
OBS_DIM, N_ACTIONS = _sc.OBS_DIM, _sc.N_ACTIONS
_CELLS = _sc.OBS_REST + K * _sc.OBS_ITEM
OBS_LAYOUT = {"table": slice(0, _sc.OBS_REST), "cards": slice(_sc.OBS_REST, _CELLS), "cells": slice(_CELLS, OBS_DIM)}
# for ``policy.PolicyNet(items=...)``: where each set starts, how many things, numbers for
# each, and where the actions on them start
ITEMS = ((_sc.OBS_REST, K, _sc.OBS_ITEM, (PLAY, USE, TAKE, SELL)), (_CELLS, _sc.CELLS, _sc.OBS_CELL, (PLACE,)))
MARGIN_COEF, MARGIN_CLIP = 0.01, 20.0
LOG_VERSION = 2


class ChalkwaterEnv:
    name = "chalkwater"
    scripted_names = BOTS
    eval_opponents = ("planner", "digger")
    obs_layout = OBS_LAYOUT

    def __init__(self, margin_coef: float = MARGIN_COEF, margin_clip: float = MARGIN_CLIP):
        self.spec = EnvSpec(self.name, OBS_DIM, N_ACTIONS, N_PLAYERS)
        self.game = _sc.VecEnv(1, 0, float(margin_coef), float(margin_clip), events=True)
        self.margin_coef, self.margin_clip = float(margin_coef), float(margin_clip)
        self.seed: int | None = None

    def reset(self, seed: int) -> None:
        self.seed = int(seed)
        self.game.reset(0, self.seed)
        self.history: list[tuple[int, int]] = []
        self.events: list[list[tuple]] = []      # what each step did (``VecEnv.events``)

    @property
    def done(self) -> bool:
        return bool(self.game.done()[0])

    def to_act(self) -> list[int]:
        return self.game.to_act()[1].tolist()

    def observe(self, p: int) -> np.ndarray:
        out = np.empty((1, OBS_DIM), dtype=np.float32)
        self.game.observe_into(out, [0], [p])
        return out[0]

    def legal_mask(self, p: int) -> np.ndarray:
        out = np.zeros((1, N_ACTIONS), dtype=bool)
        if p in self.to_act():
            self.game.masks_into(out, [0], [p])
        return out[0]

    def step(self, actions: Mapping[int, int]) -> None:
        if sorted(actions) != self.to_act():
            raise ValueError(f"expected an action for each of {self.to_act()}, got {sorted(actions)}")
        (p, a), = actions.items()
        self.game.step([0], [int(p)], [int(a)])
        self.events.append(self.game.events(0))
        self.history.append((int(p), int(a)))

    def rewards(self) -> np.ndarray:
        return self.game.rewards(0)

    def score_breakdown(self) -> list[dict[str, int]]:
        return self.game.scores(0)

    def scripted(self, name: str):
        """A built-in bot as ``policy(env, p, rng) -> action``; ``rng`` is a ``random.Random``."""
        if name not in BOTS:
            raise ValueError(f"unknown scripted policy {name!r}; choose from {BOTS}")

        def policy(env: "ChalkwaterEnv", p: int, rng: random.Random) -> int:
            return int(env.game.bot_act([0], [p], name, rng.getrandbits(64))[0])
        policy.__name__ = f"scripted_{name}"
        return policy

    def export_log(self, annotations: Mapping | None = None, players: Sequence[str] | None = None) -> dict:
        return game_log(self.seed, self.history, annotations, players, self.score_breakdown() if self.done else None)


def game_log(seed: int, history: Sequence[tuple[int, int]], annotations: Mapping | None,
             players: Sequence[str] | None, final: list[dict[str, int]] | None) -> dict:
    """The game as JSON: the seed and the actions are all it takes to play it again."""
    d = {
        "game": ChalkwaterEnv.name, "version": LOG_VERSION, "seed": seed,
        "players": list(players) if players else ["?"] * N_PLAYERS,
        "actions": [[int(p), int(a)] for p, a in history],
    }
    if annotations:
        d["annotations"] = {
            str(i): {str(p): {**a, "probs": {str(k): float(v) for k, v in a.get("probs", {}).items()}}
                     for p, a in per.items()}
            for i, per in annotations.items()}
    if final:
        d["final"] = final
    return d


ENV_FACTORY = ChalkwaterEnv
