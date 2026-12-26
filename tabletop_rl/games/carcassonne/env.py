"""``GameEnv`` for Carcassonne with 2 to 5 players (3 unless told otherwise), over one ``carcassonne_core.Game``.

**Actions.** A turn is one or two decisions. First where the drawn tile goes: action ``i``
is the ``i``-th place in ``view()["places"]`` (reading order, then quarter turns
clockwise). Then, if any part of the tile is free and the seat has meeples left, where one goes:
0 for nowhere, ``1 + part`` for that part of the tile. ``N_ACTIONS`` is more places than 72
tiles can ever offer, so no legal move is left out.

**Observation** (float32). The drawn tile and which decision it is, the numbers about the
whole game, and up to ``ROWS`` features of the map and as many empty places beside tiles, a row of numbers each
(``rust/carcassonne_core/src/obs.rs``). It is for trainers that want a fixed vector; the
site's bot values the positions it could move to instead (``agent.py``).

**Reward**, at the end: +1 / 0 / -1 by place (level players share) plus
``margin_coef * clip(own - best other)``.
"""

from __future__ import annotations

import json
import random
from typing import Any, Mapping, Sequence

import numpy as np
import carcassonne_core as tc

from tabletop_rl.rl.env import EnvSpec, margin_rewards

N_PLAYERS = 3                    # unless told otherwise
PLAYER_COUNTS = tuple(range(2, tc.MAX_PLAYERS + 1))
ROWS = 64
KINDS: list[dict] = json.loads(tc.kinds())
OBS_LAYOUT = {"decision": slice(0, 2), "tile": slice(2, 26), "game": slice(26, 26 + tc.GLOBAL_DIM),
              "features": slice(26 + tc.GLOBAL_DIM, 26 + tc.GLOBAL_DIM + ROWS * tc.TOKEN_DIM)}
OBS_LAYOUT["places"] = slice(OBS_LAYOUT["features"].stop, OBS_LAYOUT["features"].stop + ROWS * tc.PLACE_DIM)
OBS_DIM = OBS_LAYOUT["places"].stop
MARGIN_COEF, MARGIN_CLIP = 0.005, 40.0
LOG_VERSION = 1


class CarcassonneEnv:
    name = "carcassonne"
    player_counts = PLAYER_COUNTS
    scripted_names = tuple(tc.BOT_NAMES)
    eval_opponents = ("planner", "greedy")
    obs_layout = OBS_LAYOUT

    def __init__(self, margin_coef: float = MARGIN_COEF, margin_clip: float = MARGIN_CLIP,
                 n_players: int = N_PLAYERS):
        if n_players not in PLAYER_COUNTS:
            raise ValueError(f"Carcassonne is for 2 to {tc.MAX_PLAYERS} players")
        self.spec = EnvSpec(self.name, OBS_DIM, tc.N_ACTIONS, n_players)
        self.margin_coef, self.margin_clip = float(margin_coef), float(margin_clip)
        self.game: tc.Game | None = None
        self.seed: int | None = None

    def reset(self, seed: int) -> None:
        self.seed = int(seed)
        self.game = tc.Game(self.seed, self.spec.n_players)
        self.history: list[tuple[int, int]] = []
        self.events: list[list[dict]] = []       # what each step did
        self._view: dict[str, Any] | None = None

    @property
    def done(self) -> bool:
        return self.game.done

    def to_act(self) -> list[int]:
        return [] if self.done else [self.game.turn]

    def view(self) -> dict[str, Any]:
        """The game as it stands, with the choices of the seat to move (``view.rs``). Don't change it."""
        if self._view is None:
            self._view = json.loads(self.game.view(True))
        return self._view

    def legal_mask(self, p: int) -> np.ndarray:
        m = np.zeros(tc.N_ACTIONS, dtype=bool)
        if p in self.to_act():
            m[self.game.legal()] = True
        return m

    def observe(self, p: int) -> np.ndarray:
        o = np.zeros(OBS_DIM, dtype=np.float32)
        v = self.view()
        if v["phase"] != "over":
            o[0 if v["phase"] == "lay" else 1] = 1
        if v["now"] is not None:
            o[2 + v["now"]] = 1
        o[OBS_LAYOUT["game"]], features, places = self.game.features(p)
        for name, rows in (("features", features), ("places", places)):
            rows = rows[:ROWS].ravel()
            o[OBS_LAYOUT[name].start:][:len(rows)] = rows
        return o

    def step(self, actions: Mapping[int, int]) -> None:
        if list(actions) != self.to_act():
            raise ValueError(f"seat {self.to_act()} is to act, not {list(actions)}")
        (p, a), = actions.items()
        self.game.step(int(a))
        self._view = None
        self.history.append((int(p), int(a)))
        self.events.append(self.view()["events"])

    def recent(self, p: int) -> list[dict]:
        """What seat ``p`` did and scored since its latest turn began, oldest first."""
        out: list[dict] = []
        for (q, _), step in zip(reversed(self.history), reversed(self.events)):
            out[:0] = [e for e in step if e.get("seat") == p]
            if q == p and any(e["what"] == "laid" for e in step):
                break
        return out

    def rewards(self) -> np.ndarray:
        placing = np.array(self.game.placing(), dtype=np.float32)
        return placing + margin_rewards([s["total"] for s in self.game.scores()], self.margin_coef, self.margin_clip)

    def score_breakdown(self) -> list[dict[str, int]]:
        return self.game.scores()

    def scripted(self, name: str):
        if name not in self.scripted_names:
            raise ValueError(f"unknown scripted policy {name!r}; choose from {self.scripted_names}")

        def policy(env: "CarcassonneEnv", p: int, rng: random.Random) -> int:
            return env.game.bot_act(name, rng.getrandbits(64))
        policy.__name__ = f"scripted_{name}"
        return policy

    def export_log(self, annotations: Mapping | None = None, players: Sequence[str] | None = None) -> dict:
        d: dict[str, Any] = {
            "game": self.name, "version": LOG_VERSION, "seed": self.seed, "n_players": self.spec.n_players,
            "players": list(players) if players else ["?"] * self.spec.n_players,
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


ENV_FACTORY = CarcassonneEnv
