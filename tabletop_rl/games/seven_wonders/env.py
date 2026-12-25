"""``GameEnv`` adapter for 7 Wonders (3 to 7 players) over the rules engine.

Actions are the engine's flat indices (``ACTION_SIZE`` = 533: 4 kinds x 77
card names, then 225 ``pay`` splits). Every engine decision (``pick``,
``pay``, ``discard_build``, ``seventh``) is one ``step``; ``to_act()`` is the
engine's ``pending.players``.

Observation (float32, ``OBS_DIM`` = 1227; ``OBS_LAYOUT`` names every slice)
-----------------------------------------------------------------------
Seats are relative to the observer ``p``: ``self``, ``left`` (seat p+1),
``right`` (seat p-1), using the engine's seat convention.

Global (15): ``age`` one-hot (3), ``turn`` one-hot (6), ``decision`` one-hot
(pick, pay, discard_build, seventh; all zero when the game is over),
``progress`` ((age-1)*6+turn)/18, ``discard_count`` (pile size / 30; the pile
is face down but its size is public).

Per seat, ``self.*`` / ``left.*`` / ``right.*`` (148 each, all public):
``coins`` /20, ``shields`` /10, ``science`` (compass, gear, tablet) /5,
``science_wild`` /3, ``built`` (0/1 per card name, 77), ``colors`` (count per
colour /5), ``wonder`` one-hot (7), ``side`` one-hot (day, night), ``stages``
built /4, ``stages_left`` /4, ``prod_fixed`` / ``prod_flex`` (fixed units /4
and number of "one of" producers containing each resource /3, everything the
city can use), ``trade_fixed`` / ``trade_flex`` (same, the part neighbours may
buy), ``prices`` (price-1 for common/rare from left, common/rare from right),
``military`` (token points /18, defeat tokens /6), ``powers`` (built wonder
powers, ``POWERS`` order), ``score`` (current score per category /20 in
``CATEGORIES`` order, then total /80).

Private to ``p``:
- ``hand`` (77): own hand, count per card name.
- ``track_left`` / ``track_right`` (77 each): card tracking -- cards ``p`` has
  seen in the hand the left / right neighbour now holds (recorded when ``p``
  passed that hand on) that ``p`` has not since seen leave it into a city. A
  neighbour's face-down play (wonder stage or discard) removes an unknown card,
  so these are a superset of the cards actually there.
- ``gone`` (77): cards ``p`` saw that left the hands without appearing in a
  city (deduced when a tracked hand comes back, plus every tracked card at the
  end of an Age): each is in the discard pile *or* under some wonder -- ``p``
  cannot tell which, and neither can this vector.
- ``own_discards`` (77): cards ``p`` itself discarded (for coins, or its
  leftover seventh card), still in the pile.
- ``discard_options`` (77): only in ``p``'s own ``discard_build`` decision, the
  names it may build from the discard pile (what it sees when searching it).
- ``held_kind`` (4, ``KINDS`` order) / ``held_card`` (77): only in ``p``'s own
  ``pay`` decision, its held pick.
- ``pay_options`` (225): only in ``p``'s own ``pay`` decision, the legal
  splits (index ``left * 15 + right``, as in the action encoding).

With four or more players the vector goes on (``obs_layout(n)``, ``obs_dim(n)``)
with the seats that aren't neighbours, going left from the left neighbour's
neighbour:
- ``far2``, ``far3``, ... (71 each; the number is how many seats to the left):
  the per-seat features without ``built``.
- ``far_built`` (77): how many of those cities have each card.
- ``track_far`` (77): as ``track_left``, over the hands they all hold.

Nothing is read from other players' hands, held picks, the decks, ``removed``
or the cards under wonders, except through ``p``'s own history (the tracking
memory is updated on every ``step`` from what ``p`` saw).

Reward: terminal; placing +1 / 0 / -1 (engine placing: total, then coins;
seats tied on both share the average) plus ``margin_coef * clip(own total -
best opponent total, -margin_clip, margin_clip)``.
"""

from __future__ import annotations

import random
from collections import Counter
from functools import lru_cache
from typing import Any, Mapping, Sequence

import numpy as np

from tabletop_rl.games.seven_wonders.bots import BOTS, make_bot
from tabletop_rl.games.seven_wonders.engine.cards import COLORS, MAX_PLAYERS, MIN_PLAYERS, load_wonders
from tabletop_rl.games.seven_wonders.engine.game import (
    ACTION_SIZE, CARD_NAMES, KIND_INDEX, NAME_INDEX, N_NAMES, PAY_BASE, PAY_K, TURNS_PER_AGE,
    action_index, held_action, index_action, legal_actions, legal_mask, new_game, step,
)
from tabletop_rl.games.seven_wonders.engine.log import GameLog
from tabletop_rl.games.seven_wonders.engine.powers import has_power
from tabletop_rl.games.seven_wonders.engine.scoring import CATEGORIES, player_score, score
from tabletop_rl.games.seven_wonders.engine.state import CARDS, KINDS, State, _WONDER_ONLY
from tabletop_rl.rl.env import EnvSpec, margin_rewards, placement_rewards
from tabletop_rl.games.seven_wonders.sim import choose_wonders

N_PLAYERS = 3                       # unless another count is asked for
PLAYER_COUNTS = tuple(range(MIN_PLAYERS, MAX_PLAYERS + 1))
WONDER_IDS = tuple(w.id for w in load_wonders())
WONDER_INDEX = {w: i for i, w in enumerate(WONDER_IDS)}
POWERS = tuple(sorted(_WONDER_ONLY))
DECISIONS = ("pick", "pay", "discard_build", "seventh")
DECISION_INDEX = {k: i for i, k in enumerate(DECISIONS)}
N_RES = 7
N_PAY = PAY_K * PAY_K
TOTAL_TURNS = 3 * TURNS_PER_AGE
NI: dict[str, int] = {cid: NAME_INDEX[c.name] for cid, c in CARDS.items()}  # card id -> name index

GLOBAL_PARTS = (("age", 3), ("turn", TURNS_PER_AGE), ("decision", len(DECISIONS)),
                ("progress", 1), ("discard_count", 1))
SEAT_PARTS = (
    ("coins", 1), ("shields", 1), ("science", 3), ("science_wild", 1), ("built", N_NAMES),
    ("colors", len(COLORS)), ("wonder", len(WONDER_IDS)), ("side", 2), ("stages", 1),
    ("stages_left", 1), ("prod_fixed", N_RES), ("prod_flex", N_RES), ("trade_fixed", N_RES),
    ("trade_flex", N_RES), ("prices", 4), ("military", 2), ("powers", len(POWERS)),
    ("score", len(CATEGORIES) + 1),
)
PRIVATE_PARTS = (
    ("hand", N_NAMES), ("track_left", N_NAMES), ("track_right", N_NAMES), ("gone", N_NAMES),
    ("own_discards", N_NAMES), ("discard_options", N_NAMES), ("held_kind", len(KINDS)),
    ("held_card", N_NAMES), ("pay_options", N_PAY),
)
SEATS = ("self", "left", "right")


def _build_layout() -> tuple[dict[str, slice], dict[str, slice], int]:
    layout: dict[str, slice] = {}
    off = 0
    for name, n in GLOBAL_PARTS:
        layout[name] = slice(off, off + n)
        off += n
    seat_local: dict[str, slice] = {}
    o = 0
    for name, n in SEAT_PARTS:
        seat_local[name] = slice(o, o + n)
        o += n
    for rel in SEATS:
        layout[rel] = slice(off, off + o)
        for name, sl in seat_local.items():
            layout[f"{rel}.{name}"] = slice(off + sl.start, off + sl.stop)
        off += o
    for name, n in PRIVATE_PARTS:
        layout[name] = slice(off, off + n)
        off += n
    return layout, seat_local, off


OBS_LAYOUT, SEAT_LAYOUT, OBS_DIM = _build_layout()
SEAT_DIM = SEAT_LAYOUT["score"].stop
_L = {k: v.start for k, v in OBS_LAYOUT.items()}
_S = {k: v.start for k, v in SEAT_LAYOUT.items()}
FAR_DIM = SEAT_DIM - N_NAMES        # a seat that isn't a neighbour: no ``built``


@lru_cache(maxsize=None)
def obs_layout(n_players: int) -> dict[str, slice]:
    """``OBS_LAYOUT``, then the parts that are only there with more than three players."""
    layout, off = dict(OBS_LAYOUT), OBS_DIM
    for i in range(2, n_players - 1):
        layout[f"far{i}"] = slice(off, off + FAR_DIM)
        off += FAR_DIM
    if n_players > MIN_PLAYERS:
        for k in ("far_built", "track_far"):
            layout[k] = slice(off, off + N_NAMES)
            off += N_NAMES
    return layout


def obs_dim(n_players: int) -> int:
    return max(sl.stop for sl in obs_layout(n_players).values())


_SIDE_INDEX = {"day": 0, "night": 1}
_COLOR_INDEX = {c: i for i, c in enumerate(COLORS)}


def _seat_block(s: State, q: int) -> np.ndarray:
    """The public features of seat ``q`` (``SEAT_LAYOUT``)."""
    b = np.zeros(SEAT_DIM, dtype=np.float32)
    info = s.info(q)
    b[_S["coins"]] = s.coins[q] / 20.0
    b[_S["shields"]] = info.shields / 10.0
    o = _S["science"]
    b[o:o + 3] = np.asarray(info.science, dtype=np.float32) / 5.0
    b[_S["science_wild"]] = info.science_wild / 3.0
    o = _S["built"]
    for cid in s.cities[q]:
        b[o + NI[cid]] = 1.0
    o = _S["colors"]
    b[o:o + len(COLORS)] = np.asarray(info.colors, dtype=np.float32) / 5.0
    b[_S["wonder"] + WONDER_INDEX[s.wonders[q]]] = 1.0
    b[_S["side"] + _SIDE_INDEX[s.sides[q]]] = 1.0
    n_stages = len(s.wonder_side(q).stages)
    b[_S["stages"]] = info.stages / 4.0
    b[_S["stages_left"]] = (n_stages - info.stages) / 4.0
    o = _S["prod_fixed"]
    b[o:o + N_RES] = np.asarray(info.own_fixed, dtype=np.float32) / 4.0
    o = _S["prod_flex"]
    for opt in info.own_flex:
        for r in opt:
            b[o + r] += 1.0 / 3.0
    o = _S["trade_fixed"]
    b[o:o + N_RES] = np.asarray(info.trade_fixed, dtype=np.float32) / 4.0
    o = _S["trade_flex"]
    for opt in info.trade_flex:
        for r in opt:
            b[o + r] += 1.0 / 3.0
    o = _S["prices"]
    b[o] = info.price_left[0] - 1
    b[o + 1] = info.price_left[1] - 1
    b[o + 2] = info.price_right[0] - 1
    b[o + 3] = info.price_right[1] - 1
    o = _S["military"]
    b[o] = sum(s.military[q]) / 18.0
    b[o + 1] = sum(1 for t in s.military[q] if t < 0) / 6.0
    o = _S["powers"]
    for i, pw in enumerate(POWERS):
        if pw in info.powers:
            b[o + i] = 1.0
    o = _S["score"]
    sc = player_score(s, q)
    for i, c in enumerate(CATEGORIES):
        b[o + i] = getattr(sc, c) / 20.0
    b[o + len(CATEGORIES)] = sc.total / 80.0
    return b


def _take(cards: Counter[str], c: str) -> None:
    """One ``c`` fewer, if there is one."""
    if cards[c] > 1:
        cards[c] -= 1
    else:
        del cards[c]


class SevenWondersEnv:
    """7 Wonders for ``n_players`` as a ``tabletop_rl.rl.env.GameEnv``.

    ``wonders`` / ``sides``: fixed for every episode if given; otherwise drawn
    from the seed exactly like ``tabletop_rl.games.seven_wonders.sim`` games (``choose_wonders``).
    """

    name = "seven_wonders"
    scripted_names = tuple(BOTS)
    eval_opponents = ("military", "greedy")   # the trainer's quick in-training eval
    player_counts = PLAYER_COUNTS

    def __init__(self, margin_coef: float = 0.01, margin_clip: float = 20.0,
                 wonders: Sequence[str] | None = None, sides: Sequence[str] | None = None,
                 n_players: int = N_PLAYERS):
        if n_players not in PLAYER_COUNTS:
            raise ValueError(f"7 Wonders is for {MIN_PLAYERS} to {MAX_PLAYERS} players")
        self.n_players = int(n_players)
        self.obs_layout = obs_layout(self.n_players)
        self.spec = EnvSpec(self.name, obs_dim(self.n_players), ACTION_SIZE, self.n_players)
        self.margin_coef = float(margin_coef)
        self.margin_clip = float(margin_clip)
        self._fixed_wonders = list(wonders) if wonders is not None else None
        self._fixed_sides = list(sides) if sides is not None else None
        self.state: State | None = None
        self.seed: int | None = None

    # ------------------------------------------------------------ episode
    def reset(self, seed: int) -> None:
        n = self.n_players
        w, sd = choose_wonders(seed, n)
        w = self._fixed_wonders or w
        sd = self._fixed_sides or sd
        self.seed = seed
        self.state = new_game(seed, n_players=n, wonders=w, sides=sd)
        self._actions: list[dict[int, Any]] = []
        # _know[p][q]: the cards (by id, with how many) p believes are in the hand seat q holds now
        self._know: list[list[Counter[str]]] = [[Counter() for _ in range(n)] for _ in range(n)]
        self._gone: list[Counter[str]] = [Counter() for _ in range(n)]
        self._own_disc: list[Counter[str]] = [Counter() for _ in range(n)]
        self._seat_cache: dict[int, np.ndarray] = {}
        self._obs_cache: dict[int, np.ndarray] = {}
        self._mask_cache: dict[int, np.ndarray] = {}

    @property
    def done(self) -> bool:
        return self.state.is_terminal

    def to_act(self) -> list[int]:
        return list(self.state.pending.players)

    def legal_mask(self, p: int) -> np.ndarray:
        m = self._mask_cache.get(p)
        if m is None:
            m = legal_mask(self.state, p)
            self._mask_cache[p] = m
        return m

    def step(self, actions: Mapping[int, int]) -> None:
        prev = self.state
        acts = {int(p): index_action(int(i), prev, int(p)) for p, i in actions.items()}
        new = step(prev, acts)
        self._actions.append(acts)
        self._track(prev, new)
        self.state = new
        self._obs_cache = {}
        self._mask_cache = {}
        if new.last:  # something resolved: cities / coins may have changed
            self._seat_cache = {}

    def rewards(self) -> np.ndarray:
        s = self.state
        sc = score(s)
        totals = [sc[p].total for p in range(s.n_players)]
        keys = [(totals[p], s.coins[p]) for p in range(s.n_players)]
        return placement_rewards(keys) + margin_rewards(totals, self.margin_coef, self.margin_clip)

    def score_breakdown(self) -> list[dict[str, int]]:
        """Points per scoring category (``CATEGORIES``) plus ``total``, per seat."""
        sc = score(self.state)
        return [sc[p].to_dict() for p in range(self.n_players)]

    # ------------------------------------------------------------ tracking
    def _track(self, prev: State, new: State) -> None:
        """Update each player's card memory with what it saw in this step."""
        if not new.last:   # a pay decision was opened: nothing revealed yet
            return
        n = self.n_players
        know, gone, own = self._know, self._gone, self._own_disc
        resolved = prev.held_kind if prev.pending.kind == "pay" else prev.pending.kind
        for e in new.last:
            q, kind, c = e["player"], e["kind"], e["card"]
            if e.get("from_discard"):   # Halikarnassos: the card visibly leaves the pile
                for p in range(n):
                    # (its own first: those are surely in the pile)
                    _take(own[p] if own[p][c] else gone[p], c)
                continue
            if kind == "discard":
                own[q][c] += 1
            elif kind in ("build", "build_free"):   # public: everyone sees c enter q's city
                for p in range(n):
                    if p != q:
                        _take(know[p][q], c)
            # turn 6: the leftover card is discarded face down unless q plays it
            if (resolved == "pick" and prev.turn == TURNS_PER_AGE
                    and not has_power(new, q, "play_seventh_card")):
                own[q] += Counter(prev.hands[q]) - Counter([c])
        if new.is_terminal or new.age != prev.age:
            # end of the Age: every tracked card is now in the pile or under a wonder
            for p in range(n):
                for q in range(n):
                    if q != p:
                        gone[p] += know[p][q]
                        know[p][q] = Counter()
        elif new.turn != prev.turn:
            d = -1 if prev.age == 2 else 1   # hands pass to seat p + d
            for p in range(n):
                row = [Counter() for _ in range(n)]
                for q in range(n):
                    if q == p:
                        continue
                    dq = (q + d) % n
                    if dq == p:   # a tracked hand came back: what is missing left face down
                        gone[p] += know[p][q] - Counter(new.hands[p])
                    else:
                        row[dq] = know[p][q]
                # what p passed on (its own hand after its pick)
                row[(p + d) % n] = Counter(new.hands[(p + d) % n])
                know[p] = row

    # ------------------------------------------------------------ observation
    def _seat(self, q: int) -> np.ndarray:
        b = self._seat_cache.get(q)
        if b is None:
            b = _seat_block(self.state, q)
            self._seat_cache[q] = b
        return b

    def observe(self, p: int) -> np.ndarray:
        o = self._obs_cache.get(p)
        if o is not None:
            return o
        s = self.state
        o = np.zeros(self.spec.obs_dim, dtype=np.float32)
        o[_L["age"] + s.age - 1] = 1.0
        o[_L["turn"] + s.turn - 1] = 1.0
        kind = s.pending.kind
        if kind in DECISION_INDEX:
            o[_L["decision"] + DECISION_INDEX[kind]] = 1.0
        o[_L["progress"]] = ((s.age - 1) * TURNS_PER_AGE + s.turn) / TOTAL_TURNS
        o[_L["discard_count"]] = len(s.discard) / 30.0
        for rel, q in zip(SEATS, (p, s.left(p), s.right(p))):
            st = _L[rel]
            o[st:st + SEAT_DIM] = self._seat(q)
        st = _L["hand"]
        for cid in s.hands[p]:
            o[st + NI[cid]] += 1.0
        for part, cards in (("track_left", self._know[p][s.left(p)]),
                            ("track_right", self._know[p][s.right(p)]),
                            ("gone", self._gone[p]), ("own_discards", self._own_disc[p])):
            st = _L[part]
            for cid, k in cards.items():
                o[st + NI[cid]] += k
        cut = SEAT_LAYOUT["built"]
        for i in range(2, self.n_players - 1):
            q = (p + i) % self.n_players
            block = self._seat(q)
            o[self.obs_layout[f"far{i}"]] = np.delete(block, cut)
            o[self.obs_layout["far_built"]] += block[cut]
            for cid, k in self._know[p][q].items():
                o[self.obs_layout["track_far"].start + NI[cid]] += k
        if p in s.pending.players:
            if kind == "discard_build":
                st = _L["discard_options"]
                o[st:st + N_NAMES] = self.legal_mask(p)[:N_NAMES]   # 'build' actions
            elif kind == "pay":
                h = held_action(s, p)
                o[_L["held_kind"] + KIND_INDEX[h.kind]] = 1.0
                o[_L["held_card"] + NI[h.card_id]] = 1.0
                st = _L["pay_options"]
                o[st:st + N_PAY] = self.legal_mask(p)[PAY_BASE:]
        self._obs_cache[p] = o
        return o

    # ------------------------------------------------------------ opponents
    def scripted(self, name: str):
        """A built-in bot (``scripted_names``) as ``callable(env, p, rng) ->
        action index``; ``rng`` is a ``random.Random``."""
        bot = make_bot(name)

        def policy(env: "SevenWondersEnv", p: int, rng: random.Random) -> int:
            s = env.state
            return action_index(bot.act(s, p, legal_actions(s, p), rng))

        policy.__name__ = f"scripted_{name}"
        return policy

    # ------------------------------------------------------------ logging
    def export_log(self, annotations: Mapping | None = None,
                   players: Sequence[str] | None = None) -> dict:
        """The episode as a GameLog v2 dict (``"game": "seven_wonders"``), which
        the replay viewer opens. ``players``: who played each seat."""
        s = self.state
        log = GameLog(seed=self.seed, n_players=self.n_players, wonders=list(s.wonders),
                      sides=list(s.sides), bots=list(players) if players else ["?"] * self.n_players)
        for acts in self._actions:
            log.record(acts)
        if annotations:
            log.annotations = log_annotations(annotations)
        if s.is_terminal:
            log.finish(s)
        d = log.to_dict()
        d["game"] = self.name
        return d


def log_annotations(annotations: Mapping) -> dict:
    """Annotations in ``GameLog`` form (int keys, float probabilities)."""
    return {
        int(i): {int(p): {**a, "probs": {int(k): float(v) for k, v in a.get("probs", {}).items()}}
                 for p, a in per.items()}
        for i, per in annotations.items()
    }


ENV_FACTORY = SevenWondersEnv

__all__ = ["SevenWondersEnv", "ENV_FACTORY", "OBS_DIM", "OBS_LAYOUT", "PLAYER_COUNTS", "obs_dim", "obs_layout", "SEAT_LAYOUT", "CARD_NAMES"]
