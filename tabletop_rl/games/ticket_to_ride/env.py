"""``GameEnv`` for Ticket to Ride (rules: ``engine.py``).

**Actions** (``engine.N_ACTIONS``): take a card from the deck; take a face-up card, by
kind; draw tickets; pass; keep a subset of the offer (bit mask); claim a route with a color
and a number of locomotives.

**Observation** (float32, about 0 to 1; ``OBS_LAYOUT`` names the parts): the phase, the
seat's hand and tickets, what lies face up, who owns each route, and public facts of
all three seats, the observer first and then in turn order. ``*.seen`` are cards an
opponent took face up and hasn't spent, which everybody at the table could remember.
Hidden cards appear nowhere. Some parts save the network from learning shortest paths:

- ``route.useful``: how many of the seat's open tickets have a shortest way through
  that route; ``route.offered`` the same for tickets it is choosing from;
- ``route.missing``: cards short of building it now;
- ``wanted``: trains of each color on useful routes (open routes in the last number);
- ``ticket.left`` / ``offer.left``: trains still needed (1.5: can't be done any more).

**Reward**, at the end: +1 / 0 / -1 by place plus ``margin_coef * clip(own - best other)``.
``ticket_coef`` (0 in real play and evaluation) is a training aid for a first stage: it also
credits progress on tickets. Without it self-play settles on long routes and never learns
to finish one, because a ticket pays only once its whole way is built.
"""

from __future__ import annotations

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


def _layout() -> tuple[dict[str, slice], int]:
    out, off = {}, 0
    for name, n in _PARTS:
        out[name] = slice(off, off + n)
        off += n
    return out, off


OBS_LAYOUT, OBS_DIM = _layout()
_L = OBS_LAYOUT
_GREY = g.N_COLORS
_PHASES = (g.SETUP, g.TURN, g.SECOND, g.CHOOSE)
_T_COLORS = np.array([_GREY if t[3] is None else t[3] for t in g.ROUTES])
_COPIES = np.array(g.COPIES, dtype=np.float32)
_FULL_DIST = g.distances(np.full(g.N_ROUTES, -1), 0, g.N_PLAYERS)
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
    obs_layout = OBS_LAYOUT

    def __init__(self, margin_coef: float = MARGIN_COEF, margin_clip: float = MARGIN_CLIP,
                 ticket_coef: float = 0.0, n_players: int = g.N_PLAYERS):
        if n_players != g.N_PLAYERS:
            raise ValueError("this environment is for 3 players (the engine plays 2 to 5)")
        self.spec = EnvSpec(self.name, OBS_DIM, g.N_ACTIONS, g.N_PLAYERS)
        self.margin_coef, self.margin_clip = float(margin_coef), float(margin_clip)
        self.ticket_coef = float(ticket_coef)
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
        r = (placement_rewards(self.state.rank_keys())
             + margin_rewards([s["total"] for s in self.state.scores()], self.margin_coef, self.margin_clip))
        if self.ticket_coef:
            r = r + self.ticket_coef * np.array([self._ticket_progress(p) for p in range(g.N_PLAYERS)])
        return r

    def _ticket_progress(self, p: int) -> float:
        """The seat's ticket points if a ticket paid by the share of its way that is
        built: from -points (none) to +points (done)."""
        c = np.array(self.state.tickets[p], dtype=np.int64)
        a, b = g.C_A[c], g.C_B[c]
        built = 1 - np.clip(self.state.dist(p)[a, b] / _FULL_DIST[a, b], 0, 1)
        return float((g.C_PTS[c] * (2 * built - 1)).sum())

    def score_breakdown(self) -> list[dict[str, int]]:
        return self.state.scores()

    # ------------------------------------------------------------ observing
    def _public(self) -> tuple[list[int], list[int]]:
        """Longest paths and route points; they only change when a route is claimed."""
        s = self.state
        if self._net is None or self._net[0] != s.board:
            self._net = (s.board, [g.longest_path(s.owner, p) for p in range(g.N_PLAYERS)],
                         [s.route_points(p) for p in range(g.N_PLAYERS)])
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
        s = self.state
        o = np.zeros(OBS_DIM, dtype=np.float32)
        if not s.done:
            o[_L["phase"].start + _PHASES.index(s.phase)] = 1
        if s.final_turns is not None:
            o[_L["last_call"].start + s.final_turns] = 1
        hand = np.array(s.hands[p], dtype=np.float32)
        o[_L["hand"]] = hand / 8
        o[_L["hand.at_least"]] = (hand[:g.N_COLORS, None] >= np.arange(1, 7)).ravel()
        o[_L["market"]] = np.bincount(s.market, minlength=g.N_CARDS) / 3
        o[_L["deck"]] = len(s.deck) / sum(g.COPIES)
        o[_L["discard"]] = np.array(s.discard) / _COPIES
        o[_L["tickets_left"]] = len(s.ticket_deck) / g.N_TICKETS
        seats = [(p + i) % g.N_PLAYERS for i in range(g.N_PLAYERS)]
        for name, q in zip(("route.mine", "route.left", "route.right"), seats):
            o[_L[name]] = s.owner == q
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
        for who, q in zip(("me", "left", "right"), seats):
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


ENV_FACTORY = TicketToRideEnv
