"""Toy game: 3-player sealed-bid Goofspiel ("Bid for It").

Proves the trainer is game-agnostic: it plugs in through ``ENV_FACTORY`` like
7 Wonders and has no replay plugin.

Rules
-----
- Prize cards worth 1..5 are shuffled face down. Each player holds bid cards
  1..5.
- 5 rounds. Each round the next prize is turned up and added to the pot (the
  pot also holds any prizes carried over). Everyone plays one bid card face
  down, simultaneously.
- The single highest bid wins the whole pot. If the highest bid is tied, no
  one wins and the pot carries over to the next round (a pot left after round
  5 is lost).
- Only the highest bid value and who played it are revealed; the other bid
  cards stay hidden (their owners know them). Played bid cards are spent.
- Score = prize value won. Reward: placing +1 / 0 / -1 by score (ties share
  the average) + ``margin_coef * clip(own - best opponent, -20, 20)``.

Hidden information: the order of the remaining prizes, and opponents' unrevealed
bids (so their remaining hands are only partly known).

Actions: index ``b - 1`` for bid ``b`` (action_dim 5).

Observation (``OBS_LAYOUT``, 34 floats): ``round`` one-hot (5), ``prize``
(current prize value one-hot, 5), ``pot`` (carried-over value /15),
``prizes_left`` (prize values not yet turned up, 0/1, 5), ``hand`` (own bid
cards, 0/1, 5), ``score`` (/15), then for ``left`` / ``right`` (seat p+1 /
p-1): ``score`` (/15) and ``spent`` (their bid cards p has seen revealed, 0/1, 5).

Scripted opponents: ``random`` and ``heuristic`` (rank matching: bid the card
whose rank in your hand matches the current prize's rank among the prizes still
to come, one rank higher when the pot carries a bonus).
"""

from __future__ import annotations

import random
from typing import Mapping, Sequence

import numpy as np

from tabletop_rl.rl.env import EnvSpec, margin_rewards, placement_rewards

N_PLAYERS = 3
K = 5   # prizes / bid cards 1..K

_PARTS = (("round", K), ("prize", K), ("pot", 1), ("prizes_left", K), ("hand", K), ("score", 1),
          ("left.score", 1), ("left.spent", K), ("right.score", 1), ("right.spent", K))


def _layout():
    out, off = {}, 0
    for name, n in _PARTS:
        out[name] = slice(off, off + n)
        off += n
    return out, off


OBS_LAYOUT, OBS_DIM = _layout()
_L = {k: v.start for k, v in OBS_LAYOUT.items()}
MAX_SCORE = K * (K + 1) // 2


class ToyEnv:
    name = "toy"
    scripted_names = ("random", "heuristic")
    obs_layout = OBS_LAYOUT

    def __init__(self, margin_coef: float = 0.01, margin_clip: float = 20.0,
                 n_players: int = N_PLAYERS):
        if n_players != N_PLAYERS:
            raise ValueError("ToyEnv supports 3 players only")
        self.spec = EnvSpec(self.name, OBS_DIM, K, N_PLAYERS)
        self.margin_coef = float(margin_coef)
        self.margin_clip = float(margin_clip)
        self.seed: int | None = None

    def reset(self, seed: int) -> None:
        rng = random.Random(f"toy:{seed}")
        self.seed = seed
        self.prizes = list(range(1, K + 1))
        rng.shuffle(self.prizes)
        self.round = 0
        self.pot = 0                         # carried over from tied rounds
        self.hands = [set(range(1, K + 1)) for _ in range(N_PLAYERS)]
        self.scores = [0] * N_PLAYERS
        self.revealed = [set() for _ in range(N_PLAYERS)]   # public spent bids per seat
        self.history: list[dict[int, int]] = []

    @property
    def done(self) -> bool:
        return self.round >= K

    def to_act(self) -> list[int]:
        return [] if self.done else list(range(N_PLAYERS))

    def legal_mask(self, p: int) -> np.ndarray:
        m = np.zeros(K, dtype=bool)
        if not self.done:
            for b in self.hands[p]:
                m[b - 1] = True
        return m

    def step(self, actions: Mapping[int, int]) -> None:
        if self.done:
            raise ValueError("game is over")
        if set(actions) != set(range(N_PLAYERS)):
            raise ValueError(f"expected actions for {list(range(N_PLAYERS))}, got {sorted(actions)}")
        bids = {}
        for p, a in actions.items():
            b = int(a) + 1
            if b not in self.hands[p]:
                raise ValueError(f"illegal bid {b} for player {p}")
            bids[int(p)] = b
        for p, b in bids.items():
            self.hands[p].discard(b)
        pot = self.pot + self.prizes[self.round]
        top = max(bids.values())
        winners = [p for p, b in bids.items() if b == top]
        for p in winners:
            self.revealed[p].add(top)
        if len(winners) == 1:
            self.scores[winners[0]] += pot
            self.pot = 0
        else:
            self.pot = pot
        self.history.append(bids)
        self.round += 1

    def rewards(self) -> np.ndarray:
        return (placement_rewards(self.scores)
                + margin_rewards(self.scores, self.margin_coef, self.margin_clip))

    def observe(self, p: int) -> np.ndarray:
        o = np.zeros(OBS_DIM, dtype=np.float32)
        if not self.done:
            o[_L["round"] + self.round] = 1.0
            o[_L["prize"] + self.prizes[self.round] - 1] = 1.0
            future = self.prizes[self.round + 1:]
        else:
            future = []
        o[_L["pot"]] = self.pot / MAX_SCORE
        for v in future:
            o[_L["prizes_left"] + v - 1] = 1.0
        for b in self.hands[p]:
            o[_L["hand"] + b - 1] = 1.0
        o[_L["score"]] = self.scores[p] / MAX_SCORE
        for rel, q in (("left", (p + 1) % N_PLAYERS), ("right", (p - 1) % N_PLAYERS)):
            o[_L[f"{rel}.score"]] = self.scores[q] / MAX_SCORE
            for b in self.revealed[q]:
                o[_L[f"{rel}.spent"] + b - 1] = 1.0
        return o

    # ------------------------------------------------------------ opponents
    def scripted(self, name: str):
        if name == "random":
            def policy(env: "ToyEnv", p: int, rng: random.Random) -> int:
                return rng.choice(sorted(env.hands[p])) - 1
        elif name == "heuristic":
            def policy(env: "ToyEnv", p: int, rng: random.Random) -> int:
                prize = env.prizes[env.round]
                left = sorted(env.prizes[env.round:])     # current + still to come (public set)
                hand = sorted(env.hands[p])
                rank = left.index(prize) + (1 if env.pot else 0)
                return hand[min(rank, len(hand) - 1)] - 1
        else:
            raise ValueError(f"unknown scripted policy {name!r}; choose from {self.scripted_names}")
        policy.__name__ = f"scripted_{name}"
        return policy

    def export_log(self, annotations: Mapping | None = None,
                   players: Sequence[str] | None = None) -> dict:
        d = {
            "game": self.name, "version": 1, "seed": self.seed, "n_players": N_PLAYERS,
            "players": list(players) if players else ["?"] * N_PLAYERS,
            "prizes": list(self.prizes),
            "actions": [{str(p): b - 1 for p, b in sorted(h.items())} for h in self.history],
            "scores": list(self.scores),
        }
        if annotations:
            d["annotations"] = {
                str(i): {str(p): {**a, "probs": {str(k): float(v) for k, v in a.get("probs", {}).items()}}
                         for p, a in per.items()}
                for i, per in annotations.items()
            }
        return d


ENV_FACTORY = ToyEnv
