"""``GameEnv`` for Dominion, over one game of ``dominion_core.VecEnv``.

**Actions**, each a number for every kind of card (``CARDS``): play it, buy it, or choose it
when a card asks (``PLAY``, ``BUY``, ``CHOOSE``), and ``DONE``. The seat to act isn't always the
one whose turn it is: a Militia asks the other players what to discard.

**Observation** (float32, about 0 to 1): facts about the table, then the same facts about every
kind of card, which a network can read with shared weights (``ITEMS``). It says which cards
each player owns, as anyone could have kept count, but not what the others have in hand.
Its size depends on the number of players (``shape``).
``rust/dominion_core/src/obs.rs`` writes it.

**Reward**, at the end: +1 to the winner and as much less to the others that it adds up to 0 (-1
between two, -1/3 among four), or in between for a shared win; plus ``margin_coef * clip(own -
best other)``, at most 0.2, so that the margin never outweighs winning.
"""

from __future__ import annotations

import random
from typing import Mapping, Sequence

import numpy as np
import dominion_core as _sc

from tabletop_rl.rl.env import EnvSpec

N_PLAYERS = 2                                   # unless told otherwise
PLAYER_COUNTS = tuple(range(2, _sc.MOST_PLAYERS + 1))
CARDS: list[dict] = _sc.cards()
K = _sc.KINDS
PLAY, BUY, CHOOSE, DONE = 0, K, 2 * K, 3 * K
KIND = {c["name"]: i for i, c in enumerate(CARDS)}
BOTS: tuple[str, ...] = tuple(_sc.BOT_NAMES)
N_ACTIONS = _sc.N_ACTIONS


def shape(n_players: int = N_PLAYERS) -> tuple[int, int, int]:
    """(facts about the table, numbers for each kind of card, all): how long an observation is.

    ``policy.PolicyNet(items=...)`` takes them as ``items(n_players)``."""
    return _sc.obs_shape(n_players)


def items(n_players: int = N_PLAYERS) -> list[list]:
    """Where the set of cards starts, how many there are, numbers for each, and where the actions on them start."""
    rest, item, _ = shape(n_players)
    return [[rest, K, item, [PLAY, BUY, CHOOSE]]]


MARGIN_COEF, MARGIN_CLIP = 0.01, 20.0
LOG_VERSION = 1


class DominionEnv:
    name = "dominion"
    scripted_names = BOTS
    eval_opponents = ("steward", "bigmoney")
    player_counts = PLAYER_COUNTS

    def __init__(self, margin_coef: float = MARGIN_COEF, margin_clip: float = MARGIN_CLIP, varied: float = 0.0,
                 n_players: int = N_PLAYERS, endless: bool = True):
        self.game = _sc.VecEnv(1, 0, float(margin_coef), float(margin_clip), events=True, varied=float(varied),
                               n_players=int(n_players), endless=bool(endless))
        rest, _, dim = shape(n_players)
        self.spec = EnvSpec(self.name, dim, N_ACTIONS, int(n_players))
        self.obs_layout = {"table": slice(0, rest), "cards": slice(rest, dim)}
        self.margin_coef, self.margin_clip = float(margin_coef), float(margin_clip)
        self.seed: int | None = None

    @classmethod
    def of_log(cls, log: Mapping) -> "DominionEnv":
        """The game of a log, before its first move."""
        env = cls(varied=float(bool(log.get("varied"))), n_players=len(log["players"]), endless="turn_limit" not in log)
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
        out = np.empty((1, self.spec.obs_dim), dtype=np.float32)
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
        return game_log(self.game, 0, annotations, players or ["?"] * self.spec.n_players,
                        self.score_breakdown() if self.done else None)


def game_log(game: "_sc.VecEnv", env_id: int, annotations: Mapping | None,
             players: Sequence[str], final: list[dict[str, int]] | None) -> dict:
    """The game as JSON: how it was dealt and the actions are all it takes to play it again."""
    varied, endless = game.dealt(env_id)
    d = {
        "game": DominionEnv.name, "version": LOG_VERSION, "seed": game.seed(env_id),
        "players": list(players),               # as many as there are seats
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
