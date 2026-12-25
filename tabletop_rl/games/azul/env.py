"""``GameEnv`` for Azul, over one ``azul_core.Game``.

**Actions**: where the tiles come from (the center, then the factories), their color, and the
pattern line they go to or the floor: ``action_parts``. For two players that is 6 x 5 x 6 = 180.

**Observation** (float32, about 0 to 1; ``env.obs_layout`` names the parts): the tiles on offer
by color, the bag and the lid, and both boards, the observer's first. Nothing in Azul is secret
but the draw of later rounds. ``rust/azul_core/src/obs.rs`` writes it.

**Reward**, at the end: +1 to the winner and -1 to the last, plus ``margin_coef * clip(own -
best other)``, at most 0.2, so that the margin never outweighs winning.

With 3 or 4 (``n_players``) there are 7 or 9 factories, so more actions, and the reward goes from
+1 to -1 by place. Each number of players has a bot of its own.
"""

from __future__ import annotations

import random
from typing import Mapping, Sequence

import azul_core as _ac
import numpy as np

from tabletop_rl.rl.env import EnvSpec

COLORS = ("blue", "yellow", "red", "black", "white")
N_COLORS = N_ROWS = 5
PER_SOURCE = N_COLORS * (N_ROWS + 1)
CENTER, TO_FLOOR = 0, N_ROWS
BOTS: tuple[str, ...] = tuple(_ac.BOT_NAMES)
MARGIN_COEF, MARGIN_CLIP = _ac.MARGIN
N_PLAYERS = 2
LOG_VERSION = 1


def action_parts(a: int) -> tuple[int, int, int]:
    """(source, color, line): source 0 is the center, line 5 the floor."""
    return a // PER_SOURCE, a % PER_SOURCE // (N_ROWS + 1), a % (N_ROWS + 1)


class AzulEnv:
    name = "azul"
    scripted_names = BOTS
    player_counts = (2, 3, 4)
    eval_opponents = ("planner",)        # the trainer's quick in-training eval

    def __init__(self, margin_coef: float = MARGIN_COEF, margin_clip: float = MARGIN_CLIP,
                 n_players: int = N_PLAYERS):
        obs_dim, n_actions, layout = _ac.sizes(int(n_players))
        self.n_players = int(n_players)
        self.obs_layout = {k: slice(a, b) for k, (a, b) in layout.items()}
        self.spec = EnvSpec(self.name, obs_dim, n_actions, self.n_players)
        self.margin_coef, self.margin_clip = float(margin_coef), float(margin_clip)
        self.game: _ac.Game | None = None
        self.seed: int | None = None

    def reset(self, seed: int) -> None:
        self.seed = int(seed)
        self.game = _ac.Game(self.seed, self.n_players)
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

        def policy(env: "AzulEnv", p: int, rng: random.Random) -> int:
            return env.game.bot_act(name, rng.getrandbits(64))
        policy.__name__ = f"scripted_{name}"
        return policy

    def export_log(self, annotations: Mapping | None = None, players: Sequence[str] | None = None) -> dict:
        return game_log(self.n_players, self.seed, self.history, annotations, players,
                        self.game.scores() if self.done else None)


def game_log(n_players: int, seed: int, history: Sequence[tuple[int, int]], annotations: Mapping | None,
             players: Sequence[str] | None, final: list[dict[str, int]] | None) -> dict:
    """A game as JSON: the seed and the actions are all it takes to play it again."""
    d = {
        "game": AzulEnv.name, "version": LOG_VERSION, "seed": int(seed),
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


ENV_FACTORY = AzulEnv
