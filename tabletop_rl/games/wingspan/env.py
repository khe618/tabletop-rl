"""``GameEnv`` for two-player Wingspan, over one ``wingspan_core.Game``.

**Actions** are the engine's 249 fixed answers (``ACTIONS`` has their names, the
layout is at the top of ``rust/wingspan_core/src/answer.rs``). Every question is
one step; the engine never asks one with a single legal answer. One seat is asked
at a time, except in setup, where both choose at once and unseen.

**Observation** (float32, ``OBS_DIM`` numbers, about 0 to 1). ``OBS_LAYOUT`` names
every part, ``OBS_FACTS`` what the numbers in the repeated parts are. In order:

- the question: ``decision``, ``choices_left``, ``food_due``, whose power it is
  (``power_place``, ``power_is_mine``) and the ``card`` in question by its facts;
- the turn, round, birdfeeder and the four goals with both players' counts;
- per player, ``my_*`` and ``opp_*``: food, totals, habitats, points so far
  (without the opponent's bonus cards, which are secret) and ``mat``, 18 facts for
  each of the 15 places;
- cards by name, 180 numbers each: ``hand``, ``open`` (laid out to choose from; the
  tray at a half), ``playable`` and ``bonus_fit`` for both of those, ``my_birds``,
  ``opp_birds``, ``opp_known`` (seen going to the opponent's hand) and ``gone``;
- the ``tray``'s three places by facts, and the seat's own bonus cards.

``rust/wingspan_core/src/obs.rs`` writes it, with the reason for each choice.

**Reward**, at the end: +1 to the winner and -1 to the loser (more points, then
more unused food; 0 each if that ties too), plus ``margin_coef * clip(own - other,
-margin_clip, margin_clip)``. The margin tells a close game from a rout, but may
never outweigh winning. As in 7 Wonders it is worth at most 0.2. Wingspan's
margins are about twice as wide, so a point counts half as much and the clip is at
40: few games between equals reach it.

``strong_birds``: whether the four birds that turn eggs into two food or cards are
in the deck: True, False, or "mix", which lets the seed decide, half and half. The
observation says which.
"""

from __future__ import annotations

import json
import random
from typing import Mapping, Sequence

import numpy as np
import wingspan_core as _wc

from tabletop_rl.rl.env import EnvSpec

if not hasattr(_wc, "VecEnv"):
    raise ImportError("wingspan_core is older than its environment; rebuild it (rust/wingspan_core/README.md)")

N_PLAYERS = 2
OBS_DIM: int = _wc.OBS_DIM
OBS_LAYOUT: dict[str, slice] = {k: slice(a, b) for k, (a, b) in _wc.OBS_LAYOUT.items()}
OBS_FACTS: dict[str, list[str]] = _wc.OBS_FACTS
ACTIONS: tuple[str, ...] = tuple(_wc.ANSWERS)
DECISIONS: tuple[str, ...] = tuple(_wc.DECISIONS)
CATEGORIES: tuple[str, ...] = tuple(_wc.CATEGORIES)
BOTS: tuple[str, ...] = tuple(_wc.BOT_NAMES)
MARGIN_COEF, MARGIN_CLIP = 0.005, 40.0
LOG_VERSION = 1


class WingspanEnv:
    """One game (``tabletop_rl.rl.env.GameEnv``)."""

    name = "wingspan"
    scripted_names = BOTS
    eval_opponents = ("greedy", "eggs")     # the trainer's quick in-training eval
    obs_layout = OBS_LAYOUT

    def __init__(self, strong_birds: bool | str = "mix", margin_coef: float = MARGIN_COEF,
                 margin_clip: float = MARGIN_CLIP, n_players: int = N_PLAYERS):
        if n_players != N_PLAYERS:
            raise ValueError("Wingspan supports 2 players only")
        _wc.Game(0, strong_birds)       # an unknown option fails here, not at the first game
        self.spec = EnvSpec(self.name, OBS_DIM, len(ACTIONS), N_PLAYERS)
        self.strong_birds = strong_birds
        self.margin_coef, self.margin_clip = float(margin_coef), float(margin_clip)
        self.game: _wc.Game | None = None
        self.seed: int | None = None

    def reset(self, seed: int) -> None:
        self.seed = int(seed)
        self.game = _wc.Game(self.seed, self.strong_birds)
        self._actions: list[dict[int, int]] = []

    @property
    def done(self) -> bool:
        return self.game.done

    def to_act(self) -> list[int]:
        return self.game.to_act()

    def observe(self, p: int) -> np.ndarray:
        return self.game.observe(p)

    def legal_mask(self, p: int) -> np.ndarray:
        return self.game.legal_mask(p)

    def step(self, actions: Mapping[int, int]) -> None:
        acts = {int(p): int(a) for p, a in actions.items()}
        self.game.step(acts)
        self._actions.append(acts)

    @property
    def last(self) -> dict[int, int]:
        """Who answered what in the last step."""
        return dict(self._actions[-1]) if self._actions else {}

    def undo_point(self, seat: int) -> tuple:
        """Where ``seat`` could come back to (``can_undo``, ``undo``)."""
        return seat, len(self._actions), self.game.copy(), self._reveals()

    def can_undo(self, point: tuple) -> bool:
        """Whether only ``point``'s seat has answered since, it is to answer again,
        and nothing hidden or random has been revealed."""
        seat, n, _, reveals = point
        return (n < len(self._actions) and self.to_act() == [seat]
                and all(list(s) == [seat] for s in self._actions[n:]) and self._reveals() == reveals)

    def undo(self, point: tuple) -> None:
        _, n, game, _ = point
        self.game = game.copy()
        del self._actions[n:]

    def _reveals(self) -> int:
        return json.loads(self.game.state())["reveals"]

    def rewards(self) -> np.ndarray:
        return self.game.rewards(self.margin_coef, self.margin_clip)

    def score_breakdown(self) -> list[dict[str, int]]:
        """Points by ``CATEGORIES`` and in ``total``, per seat."""
        return self.game.scores()

    def scripted(self, name: str):
        """A built-in bot as ``policy(env, p, rng) -> action``; ``rng`` is a ``random.Random``."""
        if name not in BOTS:
            raise ValueError(f"unknown scripted bot {name!r}; have {BOTS}")

        def policy(env: "WingspanEnv", p: int, rng: random.Random) -> int:
            return env.game.bot_act(name, p, rng.getrandbits(64))

        policy.__name__ = f"scripted_{name}"
        return policy

    def export_log(self, annotations: Mapping | None = None, players: Sequence[str] | None = None) -> dict:
        return game_log(self.seed, self.game.strong_birds, self._actions, annotations, players,
                        self.game.scores() if self.done else None, self.game.winners() if self.done else None)


def game_log(seed: int, strong_birds: bool, steps: Sequence[Mapping[int, int]], annotations: Mapping | None = None,
             players: Sequence[str] | None = None, scores: list[dict] | None = None,
             winners: list[int] | None = None) -> dict:
    """A game as JSON: seed, option and actions are all ``replay`` needs. Each step
    is a list of ``[seat, action]``, one pair except in setup."""
    log = {
        "game": WingspanEnv.name, "version": LOG_VERSION, "seed": int(seed), "strong_birds": bool(strong_birds),
        "players": list(players) if players else ["?"] * N_PLAYERS,
        "actions": [[[int(p), int(a)] for p, a in sorted(s.items())] for s in steps],
    }
    if annotations:
        log["annotations"] = {
            str(i): {str(p): {**a, "probs": {str(k): float(v) for k, v in a.get("probs", {}).items()}}
                     for p, a in per.items()}
            for i, per in annotations.items()
        }
    if scores is not None:
        log["final"] = {"scores": scores, "winners": winners}
    return log


def replay(log: Mapping, steps: int | None = None) -> WingspanEnv:
    """The game of a log, after its first ``steps`` steps (default: all of them)."""
    if log.get("game") != WingspanEnv.name or log.get("version") != LOG_VERSION:
        raise ValueError("not a Wingspan log of this version")
    env = WingspanEnv(strong_birds=bool(log["strong_birds"]))
    env.reset(log["seed"])
    for step in log["actions"][:steps]:
        env.step({p: a for p, a in step})
    return env


ENV_FACTORY = WingspanEnv

__all__ = ["ACTIONS", "BOTS", "CATEGORIES", "DECISIONS", "ENV_FACTORY", "OBS_DIM", "OBS_FACTS", "OBS_LAYOUT",
           "WingspanEnv", "game_log", "replay"]
