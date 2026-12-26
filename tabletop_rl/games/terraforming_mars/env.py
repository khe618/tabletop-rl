"""``GameEnv`` for Terraforming Mars, over one game of ``terraforming_mars_core.VecEnv``.

**Actions**: four for every card (``PLAY`` it, ``USE`` it, ``TAKE`` it: buy it or choose it,
``SELL`` or discard it), one for every cell of the map (``PLACE``), then the five standard projects
(``ORDER``), ``PLANT`` a greenery, ``WARM`` Mars, the five milestones, the five awards, ``DONE`` (also:
pass), ``LESS``, ``MORE`` and ``ALL`` of what is being paid or changed, three for the ways that a card
offers (``OPTION``), and ``TARGET``: a player, counted from the one who acts.

**Observation** (float32, about 0 to 1): facts about the table, then the same facts about every
card and about every cell of the map, which a network can read with shared weights (``ITEMS``).
What the others hold isn't in it. It has room
for five seats, so a network works at a table of any size. ``rust/terraforming_mars_core/src/obs.rs`` writes it.

**Reward**, at the end: +1 to the winner and -1 shared by the others, plus ``margin_coef * clip(own -
best other)``, at most 0.2, so that the margin never outweighs winning. Alone: +1 for filling
the gauges in time, otherwise -1 and 0.1 less for each step that is missing.
"""

from __future__ import annotations

import random
from typing import Mapping, Sequence

import numpy as np
import terraforming_mars_core as _sc

from tabletop_rl.rl.env import EnvSpec

N_PLAYERS = 2              # unless asked for another
# on the site. The environment also plays the game for one (``n_players=1``), which Kenny chose to leave out for now
PLAYER_COUNTS = tuple(range(2, _sc.MAX_PLAYERS + 1))
CARDS: list[dict] = _sc.cards()
K = _sc.KINDS
PLAY, USE, TAKE, SELL, PLACE = _sc.PLAY, _sc.USE, _sc.TAKE, _sc.SELL, _sc.PLACE
ORDER, PLANT, WARM, MILESTONE, AWARD = _sc.ORDER, _sc.PLANT, _sc.WARM, _sc.MILESTONE, _sc.AWARD
DONE, LESS, MORE, ALL, OPTION, TARGET = _sc.DONE, _sc.LESS, _sc.MORE, _sc.ALL, _sc.OPTION, _sc.TARGET
KIND = {c["name"]: i for i, c in enumerate(CARDS)}
BOTS: tuple[str, ...] = tuple(_sc.BOT_NAMES)
OBS_DIM, N_ACTIONS = _sc.OBS_DIM, _sc.N_ACTIONS
_CELLS = _sc.OBS_REST + K * _sc.OBS_ITEM
OBS_LAYOUT = {"table": slice(0, _sc.OBS_REST), "cards": slice(_sc.OBS_REST, _CELLS), "cells": slice(_CELLS, OBS_DIM)}
# for ``policy.PolicyNet(items=...)``: where each set starts, how many things, numbers for
# each, and where the actions on them start
ITEMS = ((_sc.OBS_REST, K, _sc.OBS_ITEM, (PLAY, USE, TAKE, SELL)), (_CELLS, _sc.CELLS, _sc.OBS_CELL, (PLACE,)))
MARGIN_COEF, MARGIN_CLIP = 0.01, 20.0
# alone: 0.1 for each of the 42 steps the gauges are short of full. With less, training didn't
# get anywhere: hardly any game is won at first, and the steps got lost in the value's noise
ALONE_COEF, ALONE_CLIP = 0.1, 42.0
LOG_VERSION = 4


def margins(n_players: int, coef: float | None = None, clip: float | None = None) -> tuple[float, float]:
    """What a point ahead is worth, and up to how many points; the usual ones where None."""
    usual = (ALONE_COEF, ALONE_CLIP) if n_players == 1 else (MARGIN_COEF, MARGIN_CLIP)
    return float(usual[0] if coef is None else coef), float(usual[1] if clip is None else clip)


class TerraformingMarsEnv:
    name = "terraforming_mars"
    scripted_names = BOTS
    eval_opponents = ("planner", "digger")
    obs_layout = OBS_LAYOUT
    player_counts = PLAYER_COUNTS

    def __init__(self, margin_coef: float | None = None, margin_clip: float | None = None, n_players: int = N_PLAYERS,
                 beginners: bool = False):
        """``beginners``: everyone plays a beginner corporation."""
        margin_coef, margin_clip = margins(int(n_players), margin_coef, margin_clip)
        self.spec = EnvSpec(self.name, OBS_DIM, N_ACTIONS, int(n_players))
        self.game = _sc.VecEnv(1, 0, margin_coef, margin_clip, events=True, n_players=int(n_players), beginners=bool(beginners))
        self.beginners = bool(beginners)
        self.margin_coef, self.margin_clip = margin_coef, margin_clip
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

        def policy(env: "TerraformingMarsEnv", p: int, rng: random.Random) -> int:
            return int(env.game.bot_act([0], [p], name, rng.getrandbits(64))[0])
        policy.__name__ = f"scripted_{name}"
        return policy

    def export_log(self, annotations: Mapping | None = None, players: Sequence[str] | None = None) -> dict:
        final = (self.score_breakdown(), self.rewards()) if self.done else None
        return game_log(self.spec.n_players, self.seed, self.history, annotations, players, final, self.beginners)


def game_log(n_players: int, seed: int, history: Sequence[tuple[int, int]], annotations: Mapping | None,
             players: Sequence[str] | None, final: tuple[list[dict[str, int]], np.ndarray] | None, beginners: bool = False) -> dict:
    """The game as JSON: the seed and the actions are all it takes to play it again."""
    d = {
        "game": TerraformingMarsEnv.name, "version": LOG_VERSION, "n_players": n_players, "seed": seed,
        "players": list(players) if players else ["?"] * n_players,
        "actions": [[int(p), int(a)] for p, a in history],
    }
    if beginners:
        d["beginners"] = True
    if annotations:
        d["annotations"] = {
            str(i): {str(p): {**a, "probs": {str(k): float(v) for k, v in a.get("probs", {}).items()}}
                     for p, a in per.items()}
            for i, per in annotations.items()}
    if final:
        d["final"] = final[0]
        d["won"] = [bool(r > 0) for r in final[1]]      # alone, not every game is won
    return d


ENV_FACTORY = TerraformingMarsEnv
