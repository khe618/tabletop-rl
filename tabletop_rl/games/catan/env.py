"""``GameEnv`` for Catan, over one game of ``catan_core.VecEnv``.

**Actions** (``rust/catan_core/src/state.rs``): a settlement or city on each corner, a road on each
side, the robber to each hex, who to steal from, a resource (to discard, take or name), roll, buy or
play a development card, swap each pair of resources with the bank, put an offer together card by
card and propose it, answer one, pick who to trade with, end the turn, and the simplest offers in one go.
Bots make only those last ones, and no more in a turn once everybody has said no (``bot_mask``).

**Observation** (float32, about 0 to 1): facts about the table, then six sets of like things
(corners, sides, hexes, pairs of resources, resources, the other players), each described by the
same facts, which a network can read with shared weights (``ITEMS``). ``rust/catan_core/src/obs.rs``
writes it. The cards of others are hidden: only their number, those the seat can be sure of, and
what the rest is on average.

**Reward**, at the end: 70% for winning (+1, and -1/3 for the others) and 30% for the place (+1 to
-1), plus ``margin_coef * clip(own - best other)``, at most 0.1.
"""

from __future__ import annotations

import random
from typing import Mapping, Sequence

import catan_core as _cc
import numpy as np

from tabletop_rl.rl.env import EnvSpec

N_PLAYERS = 4                            # as a rule; 3 can play too
ISLAND: dict = _cc.island()
RESOURCES: list[str] = ISLAND["resources"]
DEVS: list[str] = ISLAND["devs"]
HOUSE, CITY, ROAD, ROBBER, STEAL, RES = _cc.HOUSE, _cc.CITY, _cc.ROAD, _cc.ROBBER, _cc.STEAL, _cc.RES
ROLL, BUY, PLAY, BANK, GIVE, GET = _cc.ROLL, _cc.BUY, _cc.PLAY, _cc.BANK, _cc.GIVE, _cc.GET
PROPOSE, CANCEL, YES, NO, PICK, END = _cc.PROPOSE, _cc.CANCEL, _cc.YES, _cc.NO, _cc.PICK, _cc.END
QUICK, DEALS = _cc.QUICK, _cc.DEALS      # offers in one go: pairs of resources, for each of these amounts
BOTS: tuple[str, ...] = tuple(_cc.BOT_NAMES)
OBS_DIM, N_ACTIONS = _cc.OBS_DIM, _cc.N_ACTIONS
# for ``policy.PolicyNet(items=...)``: where each set starts, how many things, numbers for each,
# and where the actions on them start
ITEMS = tuple(_cc.OBS_SETS)
OBS_LAYOUT = {"table": slice(0, _cc.OBS_REST),
              **{k: slice(at, at + n * w)
                 for k, (at, n, w, _) in zip(("corners", "sides", "hexes", "pairs", "resources", "others"), ITEMS)}}
MARGIN_COEF, MARGIN_CLIP = 0.01, 10.0
LOG_VERSION = 1


def pair(i: int) -> tuple[int, int]:
    """The resource given and the one got of pair ``i``."""
    give, get = divmod(i, len(RESOURCES) - 1)
    return give, get + (get >= give)


class CatanEnv:
    name = "catan"
    scripted_names = BOTS
    eval_opponents = ("trader", "builder")
    obs_layout = OBS_LAYOUT
    player_counts = (3, 4)

    def __init__(self, margin_coef: float = MARGIN_COEF, margin_clip: float = MARGIN_CLIP,
                 n_players: int = N_PLAYERS):
        self.spec = EnvSpec(self.name, OBS_DIM, N_ACTIONS, int(n_players))
        self.game = _cc.VecEnv(1, 0, float(margin_coef), float(margin_clip), events=True,
                               n_players=int(n_players))
        self.margin_coef, self.margin_clip = float(margin_coef), float(margin_clip)
        self.seed: int | None = None

    def reset(self, seed: int) -> None:
        self.seed = int(seed)
        self.game.reset(0, self.seed)
        self.history: list[tuple[int, int]] = []
        self.events: list[list[tuple]] = []      # what each step did (``VecEnv.events``)
        self.offers: list[dict] = []             # what each offer gave and asked for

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
        out = np.zeros(N_ACTIONS, dtype=bool)
        if p in self.to_act():
            out[self.game.legal(0)] = True
        return out

    @staticmethod
    def wordy(a: int) -> bool:
        """Whether the action only helps to put an offer together."""
        return GIVE <= a < YES

    def bot_mask(self, p: int) -> np.ndarray:
        """The legal moves without the long way to an offer."""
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
        if any(e[0] == "offer" for e in self.events[-1]):
            g = self.game.view(0)
            self.offers.append({"give": g["give"], "get": g["get"]})
        self.history.append((int(p), int(a)))

    def rewards(self) -> np.ndarray:
        return self.game.rewards(0)

    def score_breakdown(self) -> list[dict[str, int]]:
        return self.game.scores(0)

    def scripted(self, name: str):
        """A built-in bot as ``policy(env, p, rng) -> action``; ``rng`` is a ``random.Random``."""
        if name not in BOTS:
            raise ValueError(f"unknown scripted policy {name!r}; choose from {BOTS}")

        def policy(env: "CatanEnv", p: int, rng: random.Random) -> int:
            return int(env.game.bot_act([0], [p], name, rng.getrandbits(64))[0])
        policy.__name__ = f"scripted_{name}"
        return policy

    def export_log(self, annotations: Mapping | None = None, players: Sequence[str] | None = None) -> dict:
        return game_log(self.seed, self.history, annotations, players, self.score_breakdown() if self.done else None,
                        self.spec.n_players)


def game_log(seed: int, history: Sequence[tuple[int, int]], annotations: Mapping | None,
             players: Sequence[str] | None, final: list[dict[str, int]] | None,
             n_players: int = N_PLAYERS) -> dict:
    """The game as JSON: the seed and the actions are all it takes to play it again."""
    d = {
        "game": CatanEnv.name, "version": LOG_VERSION, "seed": seed, "n_players": n_players,
        "players": list(players) if players else ["?"] * n_players,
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


ENV_FACTORY = CatanEnv
