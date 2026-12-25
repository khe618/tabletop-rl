"""``GameEnv`` for Splendor (rules: ``engine.py``).

**Actions** (``engine.N_ACTIONS``): a set of gems to take, a card to reserve or buy by its
place on the table, and the follow-up decisions (give back a gem, choose a noble, pay with
more gold).

**Observation** (float32, about 0 to 1; ``Layout`` names the parts, and its length
depends on the number of players): the phase, the bank,
the nobles, and what every seat has, the observer first and then in turn order. Every
card the seat can name (the board, its hand, and the cards others reserved from the board) is
a block of the same features: what it is, and how far each seat is from paying for it. Of a
card another seat drew from a deck only its level is shown.

**Reward**, at the end: +1 / 0 / -1 by place plus ``margin_coef * clip(own - best other)``.
"""

from __future__ import annotations

import random
from typing import Mapping, Sequence

import numpy as np

from tabletop_rl.rl.env import EnvSpec, margin_rewards, placement_rewards

from . import engine as g
from .bots import BOTS

NC, N = g.N_COLORS, g.N_PLAYERS
# here, level, color, points | still to pay after own cards, and after own gems | gold needed, can buy
_CARD = 1 + 3 + NC + 1 + NC + NC + 2
_OTHER = _CARD + 1                           # reserved by another seat: that, and how far they are
_SEAT = (("gems", NC + 1), ("total", 1), ("bonus", NC), ("points", 1), ("goal", 1), ("bought", 1), ("hand", 1))
# the observer first, then in turn order, by the number of players
SEATS = {2: ("me", "other"), 3: ("me", "left", "right"), 4: ("me", "left", "across", "right")}


class Layout:
    """How an observation is laid out with ``n`` players: ``at`` (the slice of each part), ``dim``
    (its length), and ``items``, the sets of like things in it for ``policy.PolicyNet(items=...)``:
    where the set starts, how many things, numbers for each, and where the actions on them start."""

    def __init__(self, n: int):
        self.seats = SEATS[n]
        far = n - 1                          # of a card others could take too: how far each of them is
        self.at: dict[str, slice] = {}
        self.dim = 0
        for name, size in (
            ("phase", 4), ("bank", NC + 1), ("bank.some", NC), ("bank.pair", NC), ("bank.gold", 1),
            ("decks", g.N_LEVELS), ("round", 1), ("last_round", 1), ("place", n), ("paying", NC + 1),
            ("nobles", (n + 1) * (1 + NC + n)),      # there, cards the observer still needs, how many each seat needs
            *((f"{who}.{k}", size) for who in self.seats for k, size in _SEAT),
            ("board", g.N_BOARD * (_CARD + far)), ("hand", g.HAND * _CARD),
            *((f"{who}.hand", g.HAND * _OTHER) for who in self.seats[1:]),
        ):
            self.at[name] = slice(self.dim, self.dim + size)
            self.dim += size
        self.items = (
            (self.at["board"].start, g.N_BOARD, _CARD + far, (g.RESERVE, g.BUY, g.BUY_CHOOSE)),
            (self.at["hand"].start, g.HAND, _CARD, (g.BUY + g.N_BOARD, g.BUY_CHOOSE + g.N_BOARD)),
            *((self.at[f"{who}.hand"].start, g.HAND, _OTHER, ()) for who in self.seats[1:]),
            (self.at["nobles"].start, n + 1, 1 + NC + n, (g.VISIT,)),
        )


LAYOUTS = {n: Layout(n) for n in SEATS}
OBS_LAYOUT, OBS_DIM, ITEMS = LAYOUTS[N].at, LAYOUTS[N].dim, LAYOUTS[N].items      # with three players
_PHASES = (g.TURN, g.RETURN, g.NOBLE, g.PAY)
MARGIN_COEF, MARGIN_CLIP = 0.01, 15.0
LOG_VERSION = 1

COST = np.array([c.cost for c in g.CARDS] + [(0,) * NC], dtype=np.float32)       # the last row: no card
NOBLE_COST = np.array(g.NOBLES, dtype=np.float32)
_NONE = g.N_CARDS
_FACTS = np.zeros((g.N_CARDS + 1, 1 + 3 + NC + 1), dtype=np.float32)
for _i, _c in enumerate(g.CARDS):
    _FACTS[_i, 0] = _FACTS[_i, 1 + _c.level] = _FACTS[_i, 4 + _c.color] = 1
    _FACTS[_i, 4 + NC] = _c.points / 5
_HERE = _FACTS[:, 0]


class SplendorEnv:
    name = "splendor"
    scripted_names = tuple(BOTS)
    player_counts = tuple(LAYOUTS)
    eval_opponents = ("planner", "shopper")      # the trainer's quick in-training eval

    def __init__(self, margin_coef: float = MARGIN_COEF, margin_clip: float = MARGIN_CLIP, n_players: int = N):
        if n_players not in LAYOUTS:
            raise ValueError("Splendor is for 2 to 4 players")
        self.n, self.layout = n_players, LAYOUTS[n_players]
        self.obs_layout = self.layout.at
        self.spec = EnvSpec(self.name, self.layout.dim, g.N_ACTIONS, n_players)
        self.margin_coef, self.margin_clip = float(margin_coef), float(margin_clip)
        self.state: g.State | None = None
        self.seed: int | None = None

    def reset(self, seed: int) -> None:
        self.seed = int(seed)
        self.state = g.State(self.seed, self.n)
        self.history: list[tuple[int, int]] = []
        self.events: list[list[dict]] = []       # what each step did (``State.last``)

    @property
    def done(self) -> bool:
        return self.state.done

    def to_act(self) -> list[int]:
        return self.state.to_act()

    def legal_mask(self, p: int) -> np.ndarray:
        return self.state.legal_mask(p)

    def step(self, actions: Mapping[int, int]) -> None:
        self.state.step(actions)
        self.history += [(int(p), int(a)) for p, a in actions.items()]
        self.events.append(self.state.last)

    def recent(self, p: int) -> list[dict]:
        """What seat ``p`` did in its latest turn (so far), oldest first."""
        out: list[dict] = []
        for step in reversed(self.events):
            if step and step[0]["p"] == p:
                out[:0] = step
            elif step and out:
                break
        return out

    def rewards(self) -> np.ndarray:
        return (placement_rewards(self.state.rank_keys())
                + margin_rewards(self.state.points, self.margin_coef, self.margin_clip))

    def score_breakdown(self) -> list[dict[str, int]]:
        return self.state.scores()

    # ------------------------------------------------------------ observing
    @staticmethod
    def _cards(cards: list[int], gems: np.ndarray, bonus: np.ndarray, gold: int) -> np.ndarray:
        """One block of features per card, for a seat with these gems and cards."""
        out = np.empty((len(cards), _CARD), dtype=np.float32)
        k = _FACTS.shape[1]
        out[:, :k] = _FACTS[cards]
        out[:, k:k + NC] = owed = np.maximum(COST[cards] - bonus, 0)
        out[:, k + NC:k + 2 * NC] = short = np.maximum(owed - gems, 0)
        out[:, k:k + 2 * NC] /= 5
        need = short.sum(1)
        out[:, -2] = need / 8
        out[:, -1] = (need <= gold) * _HERE[cards]
        return out

    @staticmethod
    def _need(cards: list[int], gems: np.ndarray, bonus: np.ndarray, gold: int) -> np.ndarray:
        """Tokens short of each card / 8."""
        return np.maximum(np.maximum(COST[cards] - bonus - gems, 0).sum(1) - gold, 0) * _HERE[cards] / 8

    def observe(self, p: int) -> np.ndarray:
        s, n, part = self.state, self.n, self.obs_layout
        o = np.zeros(self.layout.dim, dtype=np.float32)
        if not s.done:
            o[part["phase"].start + _PHASES.index(s.phase)] = 1
        bank = np.array(s.bank, dtype=np.float32)
        o[part["bank"]] = bank / 5
        o[part["bank.some"]] = bank[:NC] > 0
        o[part["bank.pair"]] = bank[:NC] >= g.PAIR_NEEDS
        o[part["bank.gold"]] = bank[NC] > 0
        o[part["decks"]] = [len(d) / n for d, n in zip(s.decks, (36, 26, 16))]
        o[part["round"]] = min(s.rounds, 40) / 30
        o[part["last_round"]] = s.last_round
        o[part["place"].start + p] = 1
        if s.paying:
            o[part["paying"]] = np.array(s.paying[1]) / 5
        seats = [(p + i) % n for i in range(n)]
        tokens = np.array([s.tokens[q] for q in seats], dtype=np.float32)
        gems, gold = tokens[:, :NC], tokens[:, NC]
        bonus = np.array([s.bonus[q] for q in seats], dtype=np.float32)

        nobles = o[part["nobles"]].reshape(n + 1, -1)
        for i, k in enumerate(s.nobles):
            if k is not None:
                need = np.maximum(NOBLE_COST[k] - bonus, 0)
                nobles[i, 0] = 1
                nobles[i, 1:1 + NC] = need[0] / 4
                nobles[i, 1 + NC:] = need.sum(1) / 9
        for i, (who, q) in enumerate(zip(self.layout.seats, seats)):
            at = part[f"{who}.gems"].start
            o[at:at + NC + 1] = tokens[i] / 5
            at += NC + 1
            o[at] = tokens[i].sum() / g.TOKEN_LIMIT
            o[at + 1:at + 1 + NC] = bonus[i] / 5
            at += 1 + NC
            o[at:at + 4] = (s.points[q] / g.GOAL, max(0, g.GOAL - s.points[q]) <= 5, len(s.bought[q]) / 15,
                            len(s.hand[q]) / g.HAND)

        board = [_NONE if c is None else c for c in s.board]
        mine = [c for c, _ in s.hand[p]] + [_NONE] * (g.HAND - len(s.hand[p]))
        blocks = self._cards(board + mine, gems[0], bonus[0], gold[0])
        table = o[part["board"]].reshape(g.N_BOARD, -1)
        table[:, :_CARD] = blocks[:g.N_BOARD]
        for i in range(1, n):
            table[:, _CARD + i - 1] = self._need(board, gems[i], bonus[i], gold[i])
        o[part["hand"]] = blocks[g.N_BOARD:].ravel()
        for i, who in enumerate(self.layout.seats[1:], 1):
            hand = s.hand[seats[i]]
            if hand:
                held = o[part[f"{who}.hand"]].reshape(g.HAND, -1)
                seen = [c if open_ else _NONE for c, open_ in hand]
                held[:len(hand), :_CARD] = self._cards(seen, gems[0], bonus[0], gold[0])
                held[:len(hand), _CARD] = self._need(seen, gems[i], bonus[i], gold[i])
                for j, (c, _) in enumerate(hand):
                    held[j, 1 + g.CARDS[c].level] = 1
        return o

    # ------------------------------------------------------------ opponents, logs
    def scripted(self, name: str):
        if name not in BOTS:
            raise ValueError(f"unknown scripted policy {name!r}; choose from {self.scripted_names}")
        bot = BOTS[name]

        def policy(env: "SplendorEnv", p: int, rng: random.Random) -> int:
            return bot(env.state, p, rng)
        policy.__name__ = f"scripted_{name}"
        return policy

    def export_log(self, annotations: Mapping | None = None, players: Sequence[str] | None = None) -> dict:
        return game_log(self.n, self.seed, self.history, annotations, players, self.state.scores() if self.done else None)


def game_log(n: int, seed: int, history: Sequence[tuple[int, int]], annotations: Mapping | None,
             players: Sequence[str] | None, final: list[dict[str, int]] | None) -> dict:
    d = {
        "game": SplendorEnv.name, "version": LOG_VERSION, "seed": seed, "n_players": n,
        "players": list(players) if players else ["?"] * n,
        "actions": [[p, a] for p, a in history],
    }
    if annotations:
        d["annotations"] = {
            str(i): {str(p): {**a, "probs": {str(k): float(v) for k, v in a.get("probs", {}).items()}}
                     for p, a in per.items()}
            for i, per in annotations.items()}
    if final:
        d["final"] = final
    return d


ENV_FACTORY = SplendorEnv
