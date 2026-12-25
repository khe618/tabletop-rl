"""``GameEnv`` for Dominion, over one game of ``dominion_core.VecEnv``.

**Actions**, each a number for every kind of card (``CARDS``): play it, buy it, or choose it
when a card asks (``PLAY``, ``BUY``, ``CHOOSE``), and ``DONE``. The seat to act isn't always the
one whose turn it is: a Militia asks the other player what to discard.

**Observation** (float32, about 0 to 1): facts about the table, then the same facts about every
kind of card, which a network can read with shared weights (``ITEMS``). It says which cards
each player owns, as anyone could have kept count, but not what the other has in hand.
``rust/dominion_core/src/obs.rs`` writes it.

**Reward**, at the end: +1 to the winner and -1 to the loser (0 for a draw), plus ``margin_coef * clip(own -
other)``, at most 0.2, so that the margin never outweighs winning.
"""

from __future__ import annotations

import random
from typing import Mapping, Sequence

import numpy as np
import dominion_core as _sc

from tabletop_rl.rl.env import EnvSpec

N_PLAYERS = 2
CARDS: list[dict] = _sc.cards()
K = _sc.KINDS
PLAY, BUY, CHOOSE, DONE = 0, K, 2 * K, 3 * K
KIND = {c["name"]: i for i, c in enumerate(CARDS)}
BOTS: tuple[str, ...] = tuple(_sc.BOT_NAMES)
OBS_DIM, N_ACTIONS = _sc.OBS_DIM, _sc.N_ACTIONS
OBS_LAYOUT = {"table": slice(0, _sc.OBS_REST), "cards": slice(_sc.OBS_REST, OBS_DIM)}
# for ``policy.PolicyNet(items=...)``: where the set starts, how many things, numbers for each,
# and where the actions on them start
ITEMS = ((_sc.OBS_REST, K, _sc.OBS_ITEM, (PLAY, BUY, CHOOSE)),)
MARGIN_COEF, MARGIN_CLIP = 0.01, 20.0
LOG_VERSION = 1


class DominionEnv:
    name = "dominion"
    scripted_names = BOTS
    eval_opponents = ("steward", "bigmoney")
    obs_layout = OBS_LAYOUT

    def __init__(self, margin_coef: float = MARGIN_COEF, margin_clip: float = MARGIN_CLIP, varied: float = 0.0,
                 endless: bool = True):
        self.spec = EnvSpec(self.name, OBS_DIM, N_ACTIONS, N_PLAYERS)
        self.game = _sc.VecEnv(1, 0, float(margin_coef), float(margin_clip), events=True, varied=float(varied),
                               endless=bool(endless))
        self.margin_coef, self.margin_clip = float(margin_coef), float(margin_clip)
        self.seed: int | None = None

    @classmethod
    def of_log(cls, log: Mapping) -> "DominionEnv":
        """The game of a log, before its first move."""
        env = cls(varied=float(bool(log.get("varied"))), endless="turn_limit" not in log)
        env.reset(log["seed"])
        return env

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

        def policy(env: "DominionEnv", p: int, rng: random.Random) -> int:
            return int(env.game.bot_act([0], [p], name, rng.getrandbits(64))[0])
        policy.__name__ = f"scripted_{name}"
        return policy

    def export_log(self, annotations: Mapping | None = None, players: Sequence[str] | None = None) -> dict:
        return game_log(self.game, 0, annotations, players, self.score_breakdown() if self.done else None)


def game_log(game: "_sc.VecEnv", env_id: int, annotations: Mapping | None,
             players: Sequence[str] | None, final: list[dict[str, int]] | None) -> dict:
    """The game as JSON: how it was dealt and the actions are all it takes to play it again."""
    varied, endless = game.dealt(env_id)
    d = {
        "game": DominionEnv.name, "version": LOG_VERSION, "seed": game.seed(env_id),
        "players": list(players) if players else ["?"] * N_PLAYERS,
        "actions": [[int(p), int(a)] for p, a in game.history(env_id)],
    }
    # practice games only
    if varied:
        d["varied"] = True
    if not endless:
        d["turn_limit"] = _sc.TURNS
    if annotations:
        d["annotations"] = {
            str(i): {str(p): {**a, "probs": {str(k): float(v) for k, v in a.get("probs", {}).items()}}
                     for p, a in per.items()}
            for i, per in annotations.items()}
    if final:
        d["final"] = final
    return d


ENV_FACTORY = DominionEnv
