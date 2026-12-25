"""``GameEnv`` for Fairweather, over one game of ``fairweather_core.VecEnv``.

**Actions** (``rust/fairweather_core/src/state.rs``): build a house or lighthouse on each island and
a ferry on each lane, fill each order on show, swap each pair of goods with the mainland or in
one of three kinds of offer, name a good (a toll, or what to throw out), answer an offer, pick
who to trade with, and end the day.

**Observation** (float32, about 0 to 1): facts about the table, then five sets of like things
(islands, lanes, orders, pairs of goods, goods), each described by the same facts, which a
network can read with shared weights (``ITEMS``). ``rust/fairweather_core/src/obs.rs`` writes it.
All goods are open, so only the weather and orders to come are unknown, to everybody.

**Reward**, at the end: +1 to the winner and -1/2 to the others, so that a value is a chance to
win, plus ``margin_coef * clip(own - best other)``, at most 0.1.
"""

from __future__ import annotations

import random
from typing import Mapping, Sequence

import fairweather_core as _fc
import numpy as np

from tabletop_rl.rl.env import EnvSpec

N_PLAYERS = 3
CHART: dict = _fc.chart()
GOODS: list[str] = CHART["goods"]
SETTLE, LIGHT, FERRY, FILL, BANK, OFFER = _fc.SETTLE, _fc.LIGHT, _fc.FERRY, _fc.FILL, _fc.BANK, _fc.OFFER
GOOD, YES, NO, PICK, END, PAIRS = _fc.GOOD, _fc.YES, _fc.NO, _fc.PICK, _fc.END, _fc.PAIRS
DEALS = ((1, 1), (2, 1), (1, 2))         # what the three kinds of offer give and ask for
BOTS: tuple[str, ...] = tuple(_fc.BOT_NAMES)
OBS_DIM, N_ACTIONS = _fc.OBS_DIM, _fc.N_ACTIONS
# for ``policy.PolicyNet(items=...)``: where each set starts, how many things, numbers for each,
# and where the actions on them start
ITEMS = tuple(_fc.OBS_SETS)
OBS_LAYOUT = {"table": slice(0, _fc.OBS_REST),
              **{k: slice(at, at + n * w) for k, (at, n, w, _) in zip(("isles", "lanes", "orders", "pairs", "goods"), ITEMS)}}
MARGIN_COEF, MARGIN_CLIP = 0.01, 10.0
LOG_VERSION = 1


def pair(i: int) -> tuple[int, int]:
    """The good given and the good got of pair ``i``."""
    give, get = divmod(i, len(GOODS) - 1)
    return give, get + (get >= give)


def chance(value):
    """A chance to win, from a reward or the network's value."""
    return np.clip((np.asarray(value) + 0.5) / 1.5, 0.0, 1.0)


class FairweatherEnv:
    name = "fairweather"
    scripted_names = BOTS
    eval_opponents = ("merchant", "settler")
    obs_layout = OBS_LAYOUT

    def __init__(self, margin_coef: float = MARGIN_COEF, margin_clip: float = MARGIN_CLIP):
        self.spec = EnvSpec(self.name, OBS_DIM, N_ACTIONS, N_PLAYERS)
        self.game = _fc.VecEnv(1, 0, float(margin_coef), float(margin_clip), events=True)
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

        def policy(env: "FairweatherEnv", p: int, rng: random.Random) -> int:
            return int(env.game.bot_act([0], [p], name, rng.getrandbits(64))[0])
        policy.__name__ = f"scripted_{name}"
        return policy

    def export_log(self, annotations: Mapping | None = None, players: Sequence[str] | None = None) -> dict:
        return game_log(self.seed, self.history, annotations, players, self.score_breakdown() if self.done else None)


def game_log(seed: int, history: Sequence[tuple[int, int]], annotations: Mapping | None,
             players: Sequence[str] | None, final: list[dict[str, int]] | None) -> dict:
    """The game as JSON: the seed and the actions are all it takes to play it again."""
    d = {
        "game": FairweatherEnv.name, "version": LOG_VERSION, "seed": seed,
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


ENV_FACTORY = FairweatherEnv
