"""Heuristic bots: GreedyBot and its weighted variants.

Every legal action gets a value in "victory point equivalents":

``value = vp * (points if the game ended now, without treasury/science/military)
        + science * projected science gain
        + military * expected military-token gain vs both neighbours
        + coin value of (coins gained - coins paid)
        + resource * value of new production / trade discounts
        + chain * value of chain symbols enabling later free builds
        + stage * wonder-progress bonus and wonder-power value``

The heuristic terms fade out as the game progresses (``rem`` = fraction of the
game's turns still to come), so on the very last turn the bot maximises its
real end-game score. Building for free (chain, Olympia) is preferred
automatically because the payment is subtracted.

Wonder stages and discards consume a card without using it; the bot first
decides *what kind* of action to take, then tucks/discards the card worth the
most to the player who receives its hand next (denial).

Builds are valued at their cheapest payment. In the follow-up ``pay``
decision (when a build can be paid in several ways) the bot pays the minimum
total, and among equally cheap splits sends more coins to the neighbour whose
public score estimate is *lower* (it avoids funding the leader); on equal
estimates it pays the left neighbour, like ``cheapest_payment``.

Visibility: only the bot's own hand, public city information, and (via
``legal_actions``) the discard pile during a Halikarnassos decision are used.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass, replace
from typing import Sequence

from tabletop_rl.games.seven_wonders.engine.cards import SCIENCE_SYMBOLS, Card, Effect, load_cards
from tabletop_rl.games.seven_wonders.engine.game import priced_actions
from tabletop_rl.games.seven_wonders.engine.payment import build_cost, stage_cost
from tabletop_rl.games.seven_wonders.engine.scoring import player_score, science_points
from tabletop_rl.games.seven_wonders.engine.state import CARDS, MILITARY_WIN, PAY, RES_INDEX, Action, State

RARE = (4, 5, 6)  # glass, loom, papyrus indices in RESOURCES
TOTAL_TURNS = 18


@dataclass(frozen=True)
class Weights:
    """Multipliers on each value term. Defaults were tuned briefly by playing
    variants against 2x the previous default (docs/perf.md has the numbers)."""
    vp: float = 1.0            # points visible on the score pad right now
    science: float = 1.2       # multiplier on (projected) science gain
    science_proj: float = 2.5  # future symbols assumed at the start of the game
    military: float = 2.0      # multiplier on expected military-token gain
    resource: float = 1.8      # production / trade discounts
    coin: float = 0.8          # multiplier on coin value
    chain: float = 1.2         # chain symbols for later free builds
    stage: float = 1.0         # wonder progress + powers
    noise: float = 0.0         # uniform noise added to every value (variety)


# chain symbol -> cards that can be built for free with it
_CHAIN_TARGETS: dict[str, list[Card]] = {}
for _c in load_cards():
    for _sym in _c.chain_in:
        _CHAIN_TARGETS.setdefault(_sym, []).append(_c)


def _sig(x: float) -> float:
    return 1.0 / (1.0 + math.exp(-x))


class GreedyBot:
    """One-ply heuristic bot (see module docstring)."""

    name = "greedy"

    def __init__(self, weights: Weights | None = None, name: str | None = None):
        self.w = weights or Weights()
        if name:
            self.name = name

    # ------------------------------------------------------------------ API
    def act(self, state: State, player: int, legal_actions: Sequence[Action],
            rng: random.Random) -> Action:
        if len(legal_actions) == 1:
            return legal_actions[0]
        if state.pending.kind == PAY:
            return choose_payment(state, player, legal_actions)
        # cheapest payment of each legal action, as priced by the engine
        price = {a: pay.total for a, pay in priced_actions(state, player)}
        ev = _Evaluator(state, player, self.w)
        best_v = -1e18
        best: list[Action] = []
        cache: dict[str, float] = {}   # wonder / discard value doesn't depend on the card
        for a in legal_actions:
            if a.kind in ("wonder", "discard"):
                v = cache.get(a.kind)
                if v is None:
                    v = ev.stage_value(price[a]) if a.kind == "wonder" else ev.discard_value()
                    if self.w.noise:
                        v += rng.random() * self.w.noise
                    cache[a.kind] = v
            else:
                v = ev.build_value(CARDS[a.card_id], price[a])
                if self.w.noise:
                    v += rng.random() * self.w.noise
            if v > best_v + 1e-9:
                best_v, best = v, [a]
            elif v > best_v - 1e-9:
                best.append(a)
        kinds = {a.kind for a in best}
        if kinds <= {"wonder", "discard"}:
            return self._choose_sacrifice(state, player, best, rng)
        builds = [a for a in best if a.kind not in ("wonder", "discard")]
        return builds[rng.randrange(len(builds))] if len(builds) > 1 else builds[0]

    def _choose_sacrifice(self, state: State, player: int, cands: list[Action],
                          rng: random.Random) -> Action:
        """Among equal-valued wonder/discard actions, use the card worth the
        most to the player who gets this hand next (denial)."""
        if len(cands) == 1:
            return cands[0]
        if state.pending.kind != "pick" or state.turn == 6:
            return cands[rng.randrange(len(cands))]
        n = state.n_players
        recv = (player - 1) % n if state.age == 2 else (player + 1) % n
        ev = _Evaluator(state, recv, self.w)
        names = state.info(recv).names
        best_v, best = -1e18, cands[0]
        for a in cands:
            c = CARDS[a.card_id]
            if c.name in names:
                v = -1e9
            else:
                pay = build_cost(state, recv, c)
                v = ev.build_value(c, pay.total) if pay is not None else -1.0
            if v > best_v:
                best_v, best = v, a
        return best


def public_score_estimate(state: State, p: int) -> int:
    """Seat ``p``'s score if the game ended now, from public information
    (cities, built stage count, coins, military tokens)."""
    return player_score(state, p).total


def choose_payment(state: State, player: int, legal_actions: Sequence[Action]) -> Action:
    """``pay`` decision: minimum total; among those, fund the neighbour with
    the lower public score estimate (ties: pay the left neighbour)."""
    low = min(sum(a.split) for a in legal_actions)
    cands = [a for a in legal_actions if sum(a.split) == low]
    if len(cands) == 1:
        return cands[0]
    sl = public_score_estimate(state, state.left(player))
    sr = public_score_estimate(state, state.right(player))
    if sr < sl:   # right neighbour is behind: pay it as much as possible
        return max(cands, key=lambda a: a.split[1])
    return min(cands, key=lambda a: a.split[1])


class _Evaluator:
    """Values actions for seat ``p`` in ``state`` (one per decision)."""

    __slots__ = ("s", "p", "w", "info", "rem", "coin_w", "nb_info", "nb_shields",
                 "turns_left_age", "produced", "stage_need", "self_per", "has_decorators",
                 "n_stages_total", "base_sci", "base_mil")

    def __init__(self, s: State, p: int, w: Weights):
        self.s, self.p, self.w = s, p, w
        info = self.info = s.info(p)
        left = (s.age - 1) * 6 + s.turn          # turns used incl. this one
        self.rem = max(0.0, (TOTAL_TURNS - left) / (TOTAL_TURNS - 1))
        self.turns_left_age = 6 - s.turn
        self.coin_w = w.coin * (1 / 3 + 0.25 * self.rem)
        self.nb_info = (s.info(s.left(p)), s.info(s.right(p)))
        self.nb_shields = (self.nb_info[0].shields, self.nb_info[1].shields)
        self.base_sci = self._sci(info.science, info.science_wild)
        self.base_mil = self._mil(info.shields)
        prod = list(info.own_fixed)
        for opts in info.own_flex:
            for r in opts:
                prod[r] += 1
        self.produced = prod
        side = s.wonder_side(p)
        self.n_stages_total = len(side.stages)
        # resources still needed for the remaining wonder stages
        need = [0] * len(prod)
        for st in side.stages[info.stages:]:
            for r, k in st.cost.resources().items():
                i = RES_INDEX[r]
                need[i] = max(need[i], k)
        self.stage_need = need
        # own end-game scorers that count one more of something we add:
        # "of" -> VP per extra unit (vp_per with a self scope), plus Decorators
        per: dict[str, int] = {}
        deco = False
        effs = [e for cid in s.cities[p] for e in CARDS[cid].effects]
        for st in side.stages[:info.stages]:
            effs.extend(st.effects)
        for e in effs:
            if e.type == "vp_per" and e.scope != "neighbors":
                per[e.of] = per.get(e.of, 0) + e.n
            elif e.type == "decorators":
                deco = True
        self.self_per = per
        self.has_decorators = deco

    # ------------------------------------------------------------ components
    def _sci(self, counts, wild) -> float:
        f = self.w.science_proj * self.rem / 3
        c = [counts[0] + f, counts[1] + f, counts[2] + f]
        return float(science_points(c, wild))

    def _mil(self, my: int) -> float:
        s = self.s
        v = 0.0
        for q in self.nb_shields:
            d = my - q
            for a in range(s.age, 4):
                weight = 1.0 if a == s.age else 0.5
                u = 0.5 + 0.35 * self.turns_left_age + 1.5 * (a - s.age)
                v += weight * (_sig((d - 0.5) / u) * MILITARY_WIN[a] - _sig((-d - 0.5) / u))
        return v

    def _hyp(self, city=None, wonder=None) -> State:
        """A shallow hypothetical state with seat p's city or wonder changed
        (used only by ``slow_points_delta`` to cross-check the fast path)."""
        s, p = self.s, self.p
        cities, wc = s.cities, s.wonder_cards
        if city is not None:
            cities = list(cities); cities[p] = city
        if wonder is not None:
            wc = list(wc); wc[p] = wonder
        h = State(n_players=s.n_players, seed=s.seed, wonders=s.wonders, sides=s.sides,
                  age=s.age, turn=s.turn, coins=s.coins, hands=s.hands, cities=cities,
                  wonder_cards=wc, military=s.military, discard=s.discard, decks=s.decks,
                  removed=s.removed, pending=s.pending)
        for q in range(s.n_players):
            if q != p:
                h._cache[q] = s.info(q)
        return h

    def slow_points_delta(self, card: Card | None) -> int:
        """Score-pad points gained (excluding treasury, science, military) by
        building ``card``, or the next wonder stage if ``card`` is None, via
        the engine's scoring on a hypothetical state."""
        s, p = self.s, self.p
        b0 = player_score(s, p)
        if card is None:
            h = self._hyp(wonder=s.wonder_cards[p] + ["?"])
        else:
            h = self._hyp(city=s.cities[p] + [card.id])
        b1 = player_score(h, p)
        f = lambda b: b.wonder + b.civilian + b.commercial + b.guilds  # noqa: E731
        return f(b1) - f(b0)

    def _scope_count(self, of: str, scope: str, add_of: str) -> int:
        n = 0
        if scope != "neighbors":
            i = self.info
            n += (i.stages if of == "wonder_stages" else i.color_count(of)) + (of == add_of)
        if scope != "self":
            for i in self.nb_info:
                n += i.stages if of == "wonder_stages" else i.color_count(of)
        return n

    def _value(self, effects, add_of: str, is_stage: bool) -> float:
        """Value of adding a card of colour ``add_of`` (or a wonder stage,
        ``add_of='wonder_stages'``) with ``effects`` to the city."""
        w, rem, info = self.w, self.rem, self.info
        pts = self.self_per.get(add_of, 0)
        if is_stage and self.has_decorators and info.stages + 1 == self.n_stages_total:
            pts += 7
        v = 0.0
        coins = 0
        prod = None
        sci = None
        wild = info.science_wild
        shields = info.shields
        for e in effects:
            t = e.type
            if t == "vp":
                pts += e.n
            elif t == "vp_per":
                pts += e.n * self._scope_count(e.of, e.scope, add_of)
            elif t == "decorators":
                if info.stages == self.n_stages_total:
                    pts += 7
            elif t == "produce":
                if prod is None:
                    prod = list(self.produced)
                v += w.resource * rem * self._res_value(e, prod)
            elif t == "shields":
                shields += e.n
            elif t == "science":
                if sci is None:
                    sci = list(info.science)
                sci[SCIENCE_SYMBOLS.index(e.symbol)] += 1
            elif t == "science_choice":
                wild += 1
            elif t == "trade_discount":
                v += w.resource * rem * (0.8 if e.kinds == "common" else 0.7) * len(e.directions)
            elif t == "coins":
                coins += e.n
            elif t == "coins_per":
                coins += e.n * self._scope_count(e.of, e.scope, add_of)
            elif t == "play_seventh_card":
                v += w.stage * 2.0 * (4 - self.s.age)
            elif t == "build_from_discard":
                v += w.stage * (3.0 + self.s.age)
            elif t == "free_first_of_each_color":
                missing = sum(1 for k in info.colors if k == 0)
                v += w.stage * 1.0 * missing * rem
            elif t == "free_first_of_age":
                v += w.stage * 2.5 * (3 - self.s.age)
            elif t == "free_last_of_age":
                v += w.stage * 2.5 * ((3 - self.s.age) + (1 if self.s.turn < 6 else 0))
        v += w.vp * pts + coins * self.coin_w
        if sci is not None or wild != info.science_wild:
            v += w.science * (self._sci(sci or info.science, wild) - self.base_sci)
        if shields != info.shields:
            v += w.military * (self._mil(shields) - self.base_mil)
        return v

    def _res_value(self, e: Effect, prod: list[int]) -> float:
        idx = [RES_INDEX[r] for r in e.resources]
        best = 0.0
        for i in idx:
            have = prod[i]
            val = 2.6 if have == 0 else (1.2 if have == 1 else 0.4)
            if self.stage_need[i] > have:
                val += 0.4 * self.w.stage
            best = max(best, val)
        if len(idx) > 1:
            best *= 1.1
            for i in idx:
                prod[i] += 1
        else:
            prod[idx[0]] += 1
        return best

    def _chain_value(self, card: Card) -> float:
        if not card.chain_out:
            return 0.0
        names = self.info.names
        v = 0.0
        for sym in card.chain_out:
            for t in _CHAIN_TARGETS.get(sym, ()):
                if t.name in names or t.age <= self.s.age:
                    continue
                gap = t.age - self.s.age
                m = 0.9 if gap == 1 else 0.6
                if t.color == "green":
                    m *= self.w.science
                elif t.color == "red":
                    m *= self.w.military
                v += m
        return self.w.chain * v

    # ---------------------------------------------------------------- values
    def build_value(self, card: Card, paid: int) -> float:
        v = self._value(card.effects, card.color, False) + self._chain_value(card)
        return v - paid * (self.coin_w + 0.1)   # paying neighbours also helps them

    def stage_value(self, paid: int | None = None) -> float:
        s, p = self.s, self.p
        if paid is None:
            pay = stage_cost(s, p)
            paid = pay.total if pay else 0
        stage = s.wonder_side(p).stages[self.info.stages]
        v = self._value(stage.effects, "wonder_stages", True) + self.w.stage * 0.6
        return v - paid * (self.coin_w + 0.1)

    def discard_value(self) -> float:
        return 3 * self.coin_w


# ----------------------------------------------------------- strategy bots
GREEDY_WEIGHTS = Weights()
SCIENCE_WEIGHTS = replace(GREEDY_WEIGHTS, science=2.0, science_proj=5.0, military=1.0, chain=1.5)
MILITARY_WEIGHTS = replace(GREEDY_WEIGHTS, military=3.5, science=0.6, science_proj=0.5)
MIXED_WEIGHTS = replace(GREEDY_WEIGHTS, science=1.5, science_proj=3.5, military=2.5,
                        stage=1.3, noise=0.8)


def ScienceBot() -> GreedyBot:
    return GreedyBot(SCIENCE_WEIGHTS, name="science")


def MilitaryBot() -> GreedyBot:
    return GreedyBot(MILITARY_WEIGHTS, name="military")


def MixedBot() -> GreedyBot:
    """Leans a little into both science and military, with noise so its games vary."""
    return GreedyBot(MIXED_WEIGHTS, name="mixed")
