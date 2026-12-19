"""Game logs: the seed + every decision, enough to rebuild every state.

Format (JSON, ``version`` 2)::

    {
      "version": 2,
      "seed": 7, "n_players": 3,
      "wonders": ["gizah", ...], "sides": ["day", ...],   # passed to new_game
      "bots": ["greedy", "random", "random"],             # per seat, free text
      "actions": [ {"0": ["build", "altar"], "1": [...], "2": [...]},  # one per decision
                   {"1": ["build", "baths"]},             # power decisions: acting player only
                   {"0": ["pay", [2, 1]]}, ... ],         # pay decisions: [coins left, coins right]
      "final_scores": [ {"military": 3, ..., "total": 41}, ... ],   # per seat
      "placing": [2, 0, 1],                                # seats best-first
      "annotations": {"12": {"0": {"probs": {"35": 0.7, ...}, "value": 0.2}}}  # optional
    }

Version 2 (2026-12-19) added ``pay`` decisions (players choose how to split
trade coins between neighbours); version-1 logs were made by the old
automatic-payment engine and cannot be replayed, so they are rejected.

Version 3 (2026-12-19) adds an ``initial`` block: the full deal, for games not
dealt by Python's ``new_game(seed)`` (the Rust engine has its own RNG)::

      "version": 3,
      "seed": 12345,          # informative only (e.g. the Rust VecEnv seed)
      "initial": {"n_players": 3, "wonders": [...], "sides": [...],
                  "decks": [[Age I ids in deal order], [Age II], [Age III]],
                  "hands": [[[...] per seat] per Age],     # optional, checked
                  "removed": [guild ids]},

``replay`` builds the initial state from ``initial`` (``new_game_from_deal``)
when it is present; v2 logs replay from the seed as before. ``to_dict`` writes
version 3 exactly when ``initial`` is set.

In memory, player / decision / action-index keys are ints and a pay action's
split is a tuple. ``new_game`` must be
called with the logged wonders and sides (``replay`` does this), because
choosing them inside ``new_game`` consumes the seed's randomness differently.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .game import new_game, new_game_from_deal, step
from .scoring import placing as _placing, score as _score
from .state import Action, State, norm_action

LOG_VERSION = 2          # seed-dealt games
LOG_VERSION_DEAL = 3     # games with an explicit ``initial`` deal
SUPPORTED_VERSIONS = (LOG_VERSION, LOG_VERSION_DEAL)


@dataclass
class GameLog:
    seed: int
    n_players: int
    wonders: list[str]
    sides: list[str]
    bots: list[str] = field(default_factory=list)
    actions: list[dict[int, Action]] = field(default_factory=list)
    final_scores: list[dict[str, int]] = field(default_factory=list)
    placing: list[int] = field(default_factory=list)
    annotations: dict[int, dict[int, dict[str, Any]]] = field(default_factory=dict)
    version: int = LOG_VERSION
    initial: dict[str, Any] | None = None   # v3: the explicit deal

    def __post_init__(self) -> None:
        if self.initial is not None:
            self.version = LOG_VERSION_DEAL

    @classmethod
    def start(cls, state: State, bots: list[str] | None = None) -> "GameLog":
        return cls(seed=state.seed, n_players=state.n_players, wonders=list(state.wonders),
                   sides=list(state.sides), bots=list(bots or []))

    def record(self, actions: dict[int, Action]) -> None:
        self.actions.append({int(p): norm_action(a) for p, a in actions.items()})

    def finish(self, final: State) -> None:
        self.final_scores = [b.to_dict() for _, b in sorted(_score(final).items())]
        self.placing = _placing(final)

    # ------------------------------------------------------------- JSON
    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {
            "version": self.version, "seed": self.seed, "n_players": self.n_players,
            "wonders": list(self.wonders), "sides": list(self.sides), "bots": list(self.bots),
            "actions": [{str(p): [a.kind, list(a.card_id) if isinstance(a.card_id, tuple) else a.card_id]
                         for p, a in sorted(dec.items())}
                        for dec in self.actions],
            "final_scores": [dict(b) for b in self.final_scores],
            "placing": list(self.placing),
        }
        if self.initial is not None:
            d["version"] = LOG_VERSION_DEAL
            d["initial"] = _plain(self.initial)
        if self.annotations:
            d["annotations"] = {
                str(i): {str(p): _ann_to_json(a) for p, a in per.items()}
                for i, per in sorted(self.annotations.items())
            }
        return d

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "GameLog":
        if d.get("version") not in SUPPORTED_VERSIONS:
            raise ValueError(f"unsupported log version {d.get('version')!r}")
        if d["version"] == LOG_VERSION_DEAL and not isinstance(d.get("initial"), dict):
            raise ValueError("log version 3 needs an 'initial' block")
        anns = {
            int(i): {int(p): _ann_from_json(a) for p, a in per.items()}
            for i, per in d.get("annotations", {}).items()
        }
        return cls(
            seed=d["seed"], n_players=d["n_players"], wonders=list(d["wonders"]),
            sides=list(d["sides"]), bots=list(d.get("bots", [])),
            actions=[{int(p): norm_action(a) for p, a in dec.items()} for dec in d["actions"]],
            final_scores=[dict(b) for b in d.get("final_scores", [])],
            placing=list(d.get("placing", [])), annotations=anns, version=d["version"],
            initial=_plain(d["initial"]) if d.get("initial") is not None else None,
        )


def _plain(x: Any) -> Any:
    """A JSON-shaped deep copy (tuples become lists)."""
    if isinstance(x, dict):
        return {str(k): _plain(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_plain(v) for v in x]
    return x


def _ann_to_json(a: dict[str, Any]) -> dict[str, Any]:
    out = dict(a)
    if "probs" in out:
        out["probs"] = {str(k): v for k, v in out["probs"].items()}
    return out


def _ann_from_json(a: dict[str, Any]) -> dict[str, Any]:
    out = dict(a)
    if "probs" in out:
        out["probs"] = {int(k): v for k, v in out["probs"].items()}
    return out


def save(log: GameLog, path: str | Path) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(log.to_dict(), separators=(",", ":")), encoding="utf-8")


def load(path: str | Path) -> GameLog:
    return GameLog.from_dict(json.loads(Path(path).read_text(encoding="utf-8")))


def initial_state(log: GameLog) -> State:
    if log.initial is not None:
        return new_game_from_deal(log.initial, seed=log.seed)
    return new_game(log.seed, n_players=log.n_players, wonders=log.wonders, sides=log.sides)


def replay(log: GameLog, check: bool = True) -> list[State]:
    """Every state of the game: ``[initial, after decision 1, ..., final]``.

    With ``check`` (default), asserts that the game ends exactly after the last
    logged decision and that the final scores/placing match the log.
    """
    s = initial_state(log)
    states = [s]
    for i, acts in enumerate(log.actions):
        if s.is_terminal:
            raise AssertionError(f"log has actions after the game ended (decision {i})")
        s = step(s, acts)
        states.append(s)
    if check:
        if not s.is_terminal:
            raise AssertionError("log ends before the game is over")
        if log.final_scores:
            got = [b.to_dict() for _, b in sorted(_score(s).items())]
            if got != log.final_scores:
                raise AssertionError(f"replayed scores {got} != logged {log.final_scores}")
        if log.placing and _placing(s) != log.placing:
            raise AssertionError(f"replayed placing {_placing(s)} != logged {log.placing}")
    return states
