"""Opponent mix: who sits in each seat of a training game (torch-free).

A seat is one of
- ``("current", None)``  -- the policy being trained (a *learner* seat: its
  decisions become training data),
- ``("frozen", snap_id)`` -- a frozen snapshot from the opponent pool,
- ``("scripted", name)``  -- a built-in bot of the game (``env.scripted(name)``).

Per game: with ``p_self`` every seat is current; with ``p_frozen`` 1..2 seats
are frozen snapshots; with ``p_scripted`` 1..2 seats are scripted bots. When
the pool is empty (or no scripted names are configured) that share falls back
to self-play.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

CURRENT, FROZEN, SCRIPTED = "current", "frozen", "scripted"


@dataclass(frozen=True)
class Mix:
    p_self: float = 0.85
    p_frozen: float = 0.10
    p_scripted: float = 0.05
    scripted: tuple[str, ...] = ()
    min_seats: int = 1          # opponent (non-learner) seats in a mixed game
    max_seats: int = 2


def game_kind(seating: list[tuple]) -> str:
    kinds = {k for k, _ in seating}
    if kinds == {CURRENT}:
        return "self"
    return SCRIPTED if SCRIPTED in kinds else FROZEN


def sample_seating(rng: np.random.Generator, n_players: int, mix: Mix,
                   pool_ids: list[int]) -> list[tuple]:
    seating = [(CURRENT, None)] * n_players
    total = mix.p_self + mix.p_frozen + mix.p_scripted
    u = rng.random() * total
    if u < mix.p_self:
        return seating
    use = FROZEN if u < mix.p_self + mix.p_frozen else SCRIPTED
    if (use == FROZEN and not pool_ids) or (use == SCRIPTED and not mix.scripted):
        return seating
    hi = min(mix.max_seats, n_players - 1)
    lo = min(mix.min_seats, hi)
    k = int(rng.integers(lo, hi + 1))
    seats = rng.choice(n_players, size=k, replace=False)
    seating = list(seating)
    for s in seats:
        if use == FROZEN:
            seating[int(s)] = (FROZEN, int(pool_ids[int(rng.integers(len(pool_ids)))]))
        else:
            seating[int(s)] = (SCRIPTED, mix.scripted[int(rng.integers(len(mix.scripted)))])
    return seating


@dataclass
class OpponentPool:
    """Last ``size`` frozen snapshots of the policy (numpy params), one added
    every ``every`` iterations. ``version`` changes whenever the pool does, so
    the learner only re-broadcasts it then."""
    size: int = 5
    every: int = 10
    snaps: list[tuple[int, dict]] = field(default_factory=list)
    version: int = 0

    def maybe_add(self, iteration: int, params: dict) -> bool:
        if self.size <= 0 or self.every <= 0 or iteration % self.every:
            return False
        self.snaps.append((iteration, params))
        del self.snaps[:-self.size]
        self.version += 1
        return True

    def ids(self) -> list[int]:
        return [i for i, _ in self.snaps]

    def params(self) -> dict[int, dict]:
        return dict(self.snaps)

    def state(self) -> dict:
        return {"size": self.size, "every": self.every, "snaps": list(self.snaps),
                "version": self.version}

    @classmethod
    def from_state(cls, d: dict) -> "OpponentPool":
        return cls(size=d["size"], every=d["every"], snaps=list(d["snaps"]), version=d["version"])
