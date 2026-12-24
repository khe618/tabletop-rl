"""``GameEnv`` for Lantern Lines (rules: ``engine.py``).

**Actions** (``engine.N_ACTIONS``): take a card from the deck; take a face-up card, by
kind; look at contracts; pass; keep a subset of the offer (bit mask); build a track with
a cargo.

**Observation** (float32, about 0 to 1; ``OBS_LAYOUT`` names the parts): the phase, the
seat's hand and contracts, what lies face up, who owns each track, and public facts of
all three seats, the observer first and then in turn order. ``*.seen`` are cards an
opponent took face up and hasn't spent, which everybody at the table could remember.
Hidden cards appear nowhere. Some parts save the network from learning shortest paths:

- ``track.useful``: how many of the seat's open contracts have a shortest way through
  that track; ``track.offered`` the same for contracts it is choosing from;
- ``track.missing``: cards short of building it now;
- ``wanted``: pieces of each cargo on useful tracks (open tracks in the last number);
- ``contract.left`` / ``offer.left``: pieces still needed (1.5: can't be done any more).

**Reward**, at the end: +1 / 0 / -1 by place plus ``margin_coef * clip(own - best other)``.
"""

from __future__ import annotations

import random
from typing import Mapping, Sequence

import numpy as np

from tabletop_rl.rl.env import EnvSpec, margin_rewards, placement_rewards

from . import engine as g
from .bots import BOTS

_SEAT = (("pieces", 1), ("points", 1), ("cards", 1), ("contracts", 1), ("network", 1))
_PARTS = (
    ("phase", 4), ("last_call", 4), ("hand", g.N_CARDS), ("hand.at_least", 30), ("market", g.N_CARDS),
    ("deck", 1), ("discard", g.N_CARDS), ("contracts_left", 1),
    ("track.mine", g.N_TRACKS), ("track.left", g.N_TRACKS), ("track.right", g.N_TRACKS),
    ("track.missing", g.N_TRACKS), ("track.useful", g.N_TRACKS), ("track.offered", g.N_TRACKS), ("wanted", 7),
    ("contract.open", g.N_CONTRACTS), ("contract.done", g.N_CONTRACTS), ("contract.left", g.N_CONTRACTS),
    ("offer", g.N_CONTRACTS), ("offer.left", 3), ("offer.points", 3),
    ("slack", 1),
    *((f"{who}.{k}", n) for who in ("me", "left", "right") for k, n in _SEAT),
    ("left.seen", g.N_CARDS), ("right.seen", g.N_CARDS),
)


def _layout() -> tuple[dict[str, slice], int]:
    out, off = {}, 0
    for name, n in _PARTS:
        out[name] = slice(off, off + n)
        off += n
    return out, off


OBS_LAYOUT, OBS_DIM = _layout()
_L = OBS_LAYOUT
_PHASES = (g.SETUP, g.TURN, g.SECOND, g.CHOOSE)
_T_CARGO = np.array([6 if t[3] is None else t[3] for t in g.TRACKS])
_COPIES = np.array(g.COPIES, dtype=np.float32)
MARGIN_COEF, MARGIN_CLIP = 0.005, 40.0
LOG_VERSION = 1


def useful_tracks(s: g.State, p: int, contracts: Sequence[int]) -> np.ndarray:
    """Per track, how many of ``contracts`` have a shortest way for seat ``p`` through
    it (free tracks only; contracts that can't be done count for nothing)."""
    if not contracts:
        return np.zeros(g.N_TRACKS, dtype=np.float32)
    d = s.dist(p)
    c = np.asarray(contracts)
    a, b = g.C_A[c], g.C_B[c]
    best = d[a, b][:, None]
    via = np.minimum(d[a][:, g.T_A] + d[b][:, g.T_B], d[a][:, g.T_B] + d[b][:, g.T_A]) + g.T_LEN
    on = (via == best) & (best > 0) & (best <= s.pieces[p]) & (s.owner < 0)
    return on.sum(0).astype(np.float32)


class LanternLinesEnv:
    name = "lantern_lines"
    scripted_names = tuple(BOTS)
    eval_opponents = ("builder", "sprinter")     # the trainer's quick in-training eval
    obs_layout = OBS_LAYOUT

    def __init__(self, margin_coef: float = MARGIN_COEF, margin_clip: float = MARGIN_CLIP,
                 n_players: int = g.N_PLAYERS):
        if n_players != g.N_PLAYERS:
            raise ValueError("Lantern Lines supports 3 players only")
        self.spec = EnvSpec(self.name, OBS_DIM, g.N_ACTIONS, g.N_PLAYERS)
        self.margin_coef, self.margin_clip = float(margin_coef), float(margin_clip)
        self.state: g.State | None = None
        self.seed: int | None = None

    def reset(self, seed: int) -> None:
        self.seed = int(seed)
        self.state = g.State(self.seed)
        self.history: list[dict[int, int]] = []
        self.events: list[list[dict]] = []           # what each step did (``State.last``)
        self.turns = 0                               # turns finished
        self._net: tuple[int, list[int], list[int]] | None = None
        self._useful: dict[int, tuple] = {}

    @property
    def done(self) -> bool:
        return self.state.done

    def to_act(self) -> list[int]:
        return self.state.to_act()

    def legal_mask(self, p: int) -> np.ndarray:
        return self.state.legal_mask(p)

    def step(self, actions: Mapping[int, int]) -> None:
        acts = {int(p): int(a) for p, a in actions.items()}
        s = self.state
        before = s.turn, s.phase
        s.step(acts)
        self.history.append(acts)
        self.events.append(s.last)
        self.turns += before[1] != g.SETUP and (s.turn != before[0] or s.done)

    def recent(self, p: int) -> list[dict]:
        """What seat ``p`` did in its latest turn (so far), oldest first."""
        out: list[dict] = []
        for step in reversed(self.events):
            mine = [e for e in step if e["p"] == p]
            if mine:
                out[:0] = mine
            elif out:
                break
        return out

    def rewards(self) -> np.ndarray:
        return (placement_rewards(self.state.rank_keys())
                + margin_rewards([s["total"] for s in self.state.scores()], self.margin_coef, self.margin_clip))

    def score_breakdown(self) -> list[dict[str, int]]:
        return self.state.scores()

    # ------------------------------------------------------------ observing
    def _public(self) -> tuple[list[int], list[int]]:
        """Network sizes and track points; they only change when a track is built."""
        s = self.state
        if self._net is None or self._net[0] != s.board:
            self._net = (s.board, [g.largest_network(s.owner, p) for p in range(g.N_PLAYERS)],
                         [s.track_points(p) for p in range(g.N_PLAYERS)])
        return self._net[1], self._net[2]

    def _paths(self, p: int):
        """What the observation needs of the seat's contracts, until a track is built
        or it takes a contract."""
        s = self.state
        key = (s.board, tuple(s.contracts[p]))
        hit = self._useful.get(p)
        if hit is None or hit[0] != key:
            c = np.array(s.contracts[p], dtype=np.int64)
            left = s.dist(p)[g.C_A[c], g.C_B[c]]
            useful = useful_tracks(s, p, s.contracts[p])
            wanted = np.bincount(_T_CARGO, weights=g.T_LEN * (useful > 0), minlength=7)
            hit = self._useful[p] = (key, c, left, useful, wanted)
        return hit[1:]

    def observe(self, p: int) -> np.ndarray:
        s = self.state
        o = np.zeros(OBS_DIM, dtype=np.float32)
        if not s.done:
            o[_L["phase"].start + _PHASES.index(s.phase)] = 1
        if s.final_turns is not None:
            o[_L["last_call"].start + s.final_turns] = 1
        hand = np.array(s.hands[p], dtype=np.float32)
        o[_L["hand"]] = hand / 8
        o[_L["hand.at_least"]] = (hand[:6, None] >= np.arange(1, 6)).ravel()
        o[_L["market"]] = np.bincount(s.market, minlength=g.N_CARDS) / 3
        o[_L["deck"]] = len(s.deck) / 82
        o[_L["discard"]] = np.array(s.discard) / _COPIES
        o[_L["contracts_left"]] = len(s.contract_deck) / g.N_CONTRACTS
        seats = [(p + i) % g.N_PLAYERS for i in range(g.N_PLAYERS)]
        for name, q in zip(("track.mine", "track.left", "track.right"), seats):
            o[_L[name]] = s.owner == q
        have = np.where(_T_CARGO == 6, hand[:6].max(), hand[np.minimum(_T_CARGO, 5)])
        o[_L["track.missing"]] = np.where(s.owner < 0, np.maximum(0, g.T_LEN - have - hand[g.LANTERN]) / 5, 1)
        c, left, useful, wanted = self._paths(p)
        o[_L["track.useful"]] = useful / 2
        o[_L["wanted"]] = wanted / 10
        close = lambda x: np.where(x <= s.pieces[p], x / 20, 1.5)      # noqa: E731
        o[_L["contract.done"].start + c[left == 0]] = 1
        o[_L["contract.open"].start + c[left > 0]] = 1
        o[_L["contract.left"].start + c] = close(left)
        if s.offers[p]:
            f = np.array(s.offers[p])
            n = len(f)
            o[_L["offer"].start + f] = 1
            o[_L["track.offered"]] = useful_tracks(s, p, s.offers[p]) / 2
            at = _L["offer.left"].start
            o[at:at + n] = close(s.dist(p)[g.C_A[f], g.C_B[f]])
            at = _L["offer.points"].start
            o[at:at + n] = g.C_PTS[f] / 15
        o[_L["slack"]] = (s.pieces[p] - float((useful > 0) @ g.T_LEN)) / g.PIECES
        nets, points = self._public()
        for who, q in zip(("me", "left", "right"), seats):
            o[_L[f"{who}.pieces"]] = s.pieces[q] / g.PIECES
            o[_L[f"{who}.points"]] = points[q] / 60
            o[_L[f"{who}.cards"]] = sum(s.hands[q]) / 20
            o[_L[f"{who}.contracts"]] = len(s.contracts[q]) / 6
            o[_L[f"{who}.network"]] = nets[q] / 15
            if q != p:
                o[_L[f"{who}.seen"]] = np.array(s.seen[q]) / 6
        return o

    # ------------------------------------------------------------ opponents, logs
    def scripted(self, name: str):
        if name not in BOTS:
            raise ValueError(f"unknown scripted policy {name!r}; choose from {self.scripted_names}")
        bot = BOTS[name]

        def policy(env: "LanternLinesEnv", p: int, rng: random.Random) -> int:
            return bot(env.state, p, rng)
        policy.__name__ = f"scripted_{name}"
        return policy

    def export_log(self, annotations: Mapping | None = None, players: Sequence[str] | None = None) -> dict:
        d = {
            "game": self.name, "version": LOG_VERSION, "seed": self.seed,
            "players": list(players) if players else ["?"] * g.N_PLAYERS,
            "actions": [[[p, a] for p, a in sorted(h.items())] for h in self.history],
        }
        if annotations:
            d["annotations"] = {
                str(i): {str(p): {**a, "probs": {str(k): float(v) for k, v in a.get("probs", {}).items()}}
                         for p, a in per.items()}
                for i, per in annotations.items()}
        if self.done:
            d["final"] = self.state.scores()
        return d


ENV_FACTORY = LanternLinesEnv
