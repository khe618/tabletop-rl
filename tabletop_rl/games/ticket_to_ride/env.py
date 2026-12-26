"""``GameEnv`` for Ticket to Ride (rules: ``engine.py``).

**Actions** (``engine.N_ACTIONS``): take a card from the deck; take a face-up card, by
kind; draw tickets; pass; keep a subset of the offer (bit mask); claim a route with a color
and a number of locomotives.

**Observation** (float32, about 0 to 1; ``OBS_LAYOUT`` names the parts): the phase, the
seat's hand and tickets, what lies face up, who owns each route, and public facts of
every seat: ``me``, ``left`` (plays next) and ``right`` (played before). ``*.seen`` are cards an
opponent took face up and hasn't spent, which everybody at the table could remember.
Hidden cards appear nowhere. Some parts save the network from learning shortest paths:

- ``route.useful``: how many of the seat's open tickets have a shortest way through
  that route; ``route.offered`` the same for tickets it is choosing from;
- ``route.missing``: cards short of building it now;
- ``wanted``: trains of each color on useful routes (open routes in the last number);
- ``ticket.left`` / ``offer.left``: trains still needed (1.5: can't be done any more).

The length depends on the number of players (``obs_layout(n)``). ``OBS_LAYOUT`` is the one
for three. With two, ``left`` is the only opponent and the parts about ``right`` are left out.
With more, the vector goes on after the same start: ``far0`` and ``far1`` are the seats
between ``left`` and ``right`` in turn order, and ``last_call.more`` counts beyond 3 turns.
So a network for one count can be the start for another (``convert.py``).

**Reward**, at the end: +1 / 0 / -1 by place plus ``margin_coef * clip(own - best other)``.
"""

from __future__ import annotations

import functools
import random
from typing import Mapping, Sequence

import numpy as np

from tabletop_rl.rl.env import EnvSpec, margin_rewards, placement_rewards

from . import engine as g
from .bots import BOTS

_SEAT = (("trains", 1), ("points", 1), ("cards", 1), ("tickets", 1), ("path", 1))
_PARTS = (
    ("phase", 4), ("last_call", 4), ("hand", g.N_CARDS), ("hand.at_least", 6 * g.N_COLORS), ("market", g.N_CARDS),
    ("deck", 1), ("discard", g.N_CARDS), ("tickets_left", 1),
    ("route.mine", g.N_ROUTES), ("route.left", g.N_ROUTES), ("route.right", g.N_ROUTES), ("route.open", g.N_ROUTES),
    ("route.missing", g.N_ROUTES), ("route.useful", g.N_ROUTES), ("route.offered", g.N_ROUTES), ("wanted", g.N_CARDS),
    ("ticket.open", g.N_TICKETS), ("ticket.done", g.N_TICKETS), ("ticket.left", g.N_TICKETS),
    ("offer", g.N_TICKETS), ("offer.left", 3), ("offer.points", 3),
    ("slack", 1),
    *((f"{who}.{k}", n) for who in ("me", "left", "right") for k, n in _SEAT),
    ("left.seen", g.N_CARDS), ("right.seen", g.N_CARDS),
)


PLAYER_COUNTS = (2, 3, 4, 5)


@functools.lru_cache(maxsize=None)
def obs_layout(n_players: int) -> dict[str, slice]:
    """Where each part of the observation is, at a table of ``n_players``."""
    parts = [(k, n) for k, n in _PARTS if n_players > 2 or "right" not in k]
    for i in range(n_players - 3):
        parts += [(f"route.far{i}", g.N_ROUTES), *((f"far{i}.{k}", n) for k, n in _SEAT), (f"far{i}.seen", g.N_CARDS)]
    if n_players > 3:
        parts.append(("last_call.more", n_players - 3))
    out, off = {}, 0
    for name, n in parts:
        out[name] = slice(off, off + n)
        off += n
    return out


def obs_dim(n_players: int) -> int:
    return max(x.stop for x in obs_layout(n_players).values())


def seat_names(n_players: int) -> tuple[str, ...]:
    """What the layout calls the observer and those after it, in turn order."""
    far = tuple(f"far{i}" for i in range(n_players - 3))
    return ("me", "left", *far, *(("right",) if n_players > 2 else ()))


OBS_LAYOUT, OBS_DIM = obs_layout(g.N_PLAYERS), obs_dim(g.N_PLAYERS)
_GREY = g.N_COLORS
_PHASES = (g.SETUP, g.TURN, g.SECOND, g.CHOOSE)
_T_COLORS = np.array([_GREY if t[3] is None else t[3] for t in g.ROUTES])
_COPIES = np.array(g.COPIES, dtype=np.float32)
MARGIN_COEF, MARGIN_CLIP = 0.004, 50.0
LOG_VERSION = 1


def useful_routes(s: g.State, p: int, tickets: Sequence[int]) -> np.ndarray:
    """Per route, how many of ``tickets`` have a shortest way for seat ``p`` through
    it (free routes only; tickets that can't be done count for nothing)."""
    if not tickets:
        return np.zeros(g.N_ROUTES, dtype=np.float32)
    d = s.dist(p)
    c = np.asarray(tickets)
    a, b = g.C_A[c], g.C_B[c]
    best = d[a, b][:, None]
    via = np.minimum(d[a][:, g.T_A] + d[b][:, g.T_B], d[a][:, g.T_B] + d[b][:, g.T_A]) + g.T_LEN
    on = (via == best) & (best > 0) & (best <= s.trains[p]) & g.open_routes(s.owner, p, s.n)
    return on.sum(0).astype(np.float32)


class TicketToRideEnv:
    name = "ticket_to_ride"
    scripted_names = tuple(BOTS)
    eval_opponents = ("builder", "sprinter")     # the trainer's quick in-training eval
    player_counts = PLAYER_COUNTS

    def __init__(self, margin_coef: float = MARGIN_COEF, margin_clip: float = MARGIN_CLIP,
                 n_players: int = g.N_PLAYERS):
        if n_players not in PLAYER_COUNTS:
            raise ValueError("Ticket to Ride is for 2 to 5 players")
        self.n_players = int(n_players)
        self.obs_layout = obs_layout(self.n_players)
        self.spec = EnvSpec(self.name, obs_dim(self.n_players), g.N_ACTIONS, self.n_players)
        self.margin_coef, self.margin_clip = float(margin_coef), float(margin_clip)
        self.state: g.State | None = None
        self.seed: int | None = None

    def reset(self, seed: int) -> None:
        self.seed = int(seed)
        self.state = g.State(self.seed, self.n_players)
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
        """Longest paths and route points; they only change when a route is claimed."""
        s = self.state
        if self._net is None or self._net[0] != s.board:
            self._net = (s.board, [g.longest_path(s.owner, p) for p in range(s.n)],
                         [s.route_points(p) for p in range(s.n)])
        return self._net[1], self._net[2]

    def _paths(self, p: int):
        """What the observation needs of the seat's tickets, until a route is built
        or it takes a ticket."""
        s = self.state
        key = (s.board, tuple(s.tickets[p]))
        hit = self._useful.get(p)
        if hit is None or hit[0] != key:
            c = np.array(s.tickets[p], dtype=np.int64)
            left = s.dist(p)[g.C_A[c], g.C_B[c]]
            useful = useful_routes(s, p, s.tickets[p])
            wanted = np.bincount(_T_COLORS, weights=g.T_LEN * (useful > 0), minlength=g.N_CARDS)
            hit = self._useful[p] = (key, c, left, useful, wanted)
        return hit[1:]

    def observe(self, p: int) -> np.ndarray:
        s, _L = self.state, self.obs_layout
        o = np.zeros(self.spec.obs_dim, dtype=np.float32)
        if not s.done:
            o[_L["phase"].start + _PHASES.index(s.phase)] = 1
        if s.final_turns is not None:
            at, more = _L["last_call"], s.final_turns - 4
            o[at.start + s.final_turns if more < 0 else _L["last_call.more"].start + more] = 1
        hand = np.array(s.hands[p], dtype=np.float32)
        o[_L["hand"]] = hand / 8
        o[_L["hand.at_least"]] = (hand[:g.N_COLORS, None] >= np.arange(1, 7)).ravel()
        o[_L["market"]] = np.bincount(s.market, minlength=g.N_CARDS) / 3
        o[_L["deck"]] = len(s.deck) / sum(g.COPIES)
        o[_L["discard"]] = np.array(s.discard) / _COPIES
        o[_L["tickets_left"]] = len(s.ticket_deck) / g.N_TICKETS
        seats = [(who, (p + i) % s.n) for i, who in enumerate(seat_names(s.n))]
        for who, q in seats:
            o[_L["route.mine" if q == p else f"route.{who}"]] = s.owner == q
        free = g.open_routes(s.owner, p, s.n)
        o[_L["route.open"]] = free
        have = np.where(_T_COLORS == _GREY, hand[:_GREY].max(), hand[np.minimum(_T_COLORS, _GREY - 1)])
        o[_L["route.missing"]] = np.where(free, np.maximum(0, g.T_LEN - have - hand[g.LOCO]) / 6, 1)
        c, left, useful, wanted = self._paths(p)
        o[_L["route.useful"]] = useful / 2
        o[_L["wanted"]] = wanted / 12
        close = lambda x: np.where(x <= s.trains[p], x / 20, 1.5)      # noqa: E731
        o[_L["ticket.done"].start + c[left == 0]] = 1
        o[_L["ticket.open"].start + c[left > 0]] = 1
        o[_L["ticket.left"].start + c] = close(left)
        if s.offers[p]:
            f = np.array(s.offers[p])
            n = len(f)
            o[_L["offer"].start + f] = 1
            o[_L["route.offered"]] = useful_routes(s, p, s.offers[p]) / 2
            at = _L["offer.left"].start
            o[at:at + n] = close(s.dist(p)[g.C_A[f], g.C_B[f]])
            at = _L["offer.points"].start
            o[at:at + n] = g.C_PTS[f] / 20
        o[_L["slack"]] = (s.trains[p] - float((useful > 0) @ g.T_LEN)) / g.TRAINS
        paths, points = self._public()
        for who, q in seats:
            o[_L[f"{who}.trains"]] = s.trains[q] / g.TRAINS
            o[_L[f"{who}.points"]] = points[q] / 100
            o[_L[f"{who}.cards"]] = sum(s.hands[q]) / 25
            o[_L[f"{who}.tickets"]] = len(s.tickets[q]) / 6
            o[_L[f"{who}.path"]] = paths[q] / g.TRAINS
            if q != p:
                o[_L[f"{who}.seen"]] = np.array(s.seen[q]) / 6
        return o

    # ------------------------------------------------------------ opponents, logs
    def scripted(self, name: str):
        if name not in BOTS:
            raise ValueError(f"unknown scripted policy {name!r}; choose from {self.scripted_names}")
        bot = BOTS[name]

        def policy(env: "TicketToRideEnv", p: int, rng: random.Random) -> int:
            return bot(env.state, p, rng)
        policy.__name__ = f"scripted_{name}"
        return policy

    def export_log(self, annotations: Mapping | None = None, players: Sequence[str] | None = None) -> dict:
        return game_log(self.seed, self.n_players, [sorted(h.items()) for h in self.history], annotations, players,
                        self.state.scores() if self.done else None)


def game_log(seed: int, n_players: int, history, annotations: Mapping | None, players: Sequence[str] | None,
             final: list[dict] | None) -> dict:
    """A game as JSON: ``history`` has the (seat, action) pairs of each step."""
    d = {
        "game": TicketToRideEnv.name, "version": LOG_VERSION, "seed": seed,
        "players": list(players) if players else ["?"] * n_players,
        "actions": [[[p, a] for p, a in step] for step in history],
    }
    if annotations:
        d["annotations"] = {
            str(i): {str(p): {**a, "probs": {str(k): float(v) for k, v in a.get("probs", {}).items()}}
                     for p, a in per.items()}
            for i, per in annotations.items()}
    if final is not None:
        d["final"] = final
    return d


ENV_FACTORY = TicketToRideEnv
