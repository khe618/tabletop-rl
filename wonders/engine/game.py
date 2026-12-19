"""7 Wonders (2nd edition) rules engine: setup, legal actions, turn resolution.

API
---
``new_game(seed, n_players=3, wonders=None, sides=None) -> State``
``legal_actions(state, p) -> list[Action]``  (empty if ``p`` is not to act)
``step(state, {player: Action}) -> State``   pure: the input is not modified
``action_index(a)`` / ``index_action(i, state=None, p=None)`` / ``legal_mask``

Decision model (``state.pending``)
----------------------------------
``pick``          all players choose simultaneously (turns 1-6 of each Age).
``discard_build`` Halikarnassos chooses a discard-pile card to build for free.
``seventh``       Babylon (night) plays its leftover turn-6 card.
``done``          game over.

Order of resolution of a ``pick`` (or ``seventh``) step
------------------------------------------------------
1. Every action is validated and its payment computed against the
   start-of-turn state (start-of-turn coins and cities).
2. All acting players pay (bank and neighbours' shares are deducted) and place
   their card: city, under the wonder, or the discard pile.
3. Coins are credited: trade income to neighbours, +3 per discard, then the
   "immediately take coins" effects of cards/stages built this turn, counted on
   the cities *after* all builds of the turn (so ``coins_per`` over neighbours
   counts cards they built this same turn, per the effects sheet).
4. Turn 6 only: each player's leftover card is discarded (no coins), unless
   the player has the seventh-card power (see powers.py).
5. Queued power decisions: Halikarnassos ``discard_build`` (for each stage with
   that power built this turn), then Babylon's ``seventh``.
6. Hands pass (left in Ages I and III, right in Age II; see state.py for the
   seat convention), or after turn 6 military is resolved (+1/+3/+5 per win
   by Age, -1 per loss, against each neighbour) and the next Age is dealt.

Action encoding
---------------
Flat index = ``kind_index * N_NAMES + name_index`` with kinds in ``KINDS`` order
(build, build_free, wonder, discard) and ``CARD_NAMES`` = all distinct card
names sorted alphabetically (77 names in the base game, so ``ACTION_SIZE`` =
308). Cards with the same name (Age I/II Glassworks, Press, Loom) share an
index; they have identical effects, and the only place both can be offered at
once is the discard pile, where ``discard_build_options`` keeps one per name.
"""

from __future__ import annotations

import random
from collections import Counter
from typing import Mapping, Sequence

import numpy as np

from .cards import AGES, Card, build_decks, load_cards, load_wonders
from .payment import FREE, Payment, build_cost, stage_cost
from .powers import discard_build_options, free_build_applies, has_power
from .scoring import placing, ranks, score  # re-exported
from .state import (
    CARDS, KINDS, MILITARY_LOSS, MILITARY_WIN, Action, Pending, State,
)

__all__ = [
    "Action", "State", "Pending", "new_game", "legal_actions", "step",
    "action_index", "index_action", "legal_mask", "ACTION_SIZE", "CARD_NAMES",
    "score", "placing", "ranks", "all_game_cards", "production", "shields",
    "science_counts", "stages_built",
]

START_COINS = 3
HAND_SIZE = 7
TURNS_PER_AGE = 6
DISCARD_COINS = 3

CARD_NAMES: tuple[str, ...] = tuple(sorted({c.name for c in load_cards()}))
NAME_INDEX = {n: i for i, n in enumerate(CARD_NAMES)}
N_NAMES = len(CARD_NAMES)
ACTION_SIZE = len(KINDS) * N_NAMES
KIND_INDEX = {k: i for i, k in enumerate(KINDS)}
_CANONICAL_ID = {}
for _c in load_cards():
    _CANONICAL_ID.setdefault(_c.name, _c.id)


# --------------------------------------------------------------------------- #
# Setup
# --------------------------------------------------------------------------- #
def all_game_cards(n_players: int) -> Counter:
    """Multiset of every card copy that takes part in setup for ``n_players``
    (all copies with tag <= n, plus every guild)."""
    cnt: Counter = Counter()
    for c in load_cards():
        cnt[c.id] += c.copies(n_players) if c.color != "purple" else len(c.min_players)
    return cnt


def new_game(seed: int | None = None, n_players: int = 3,
             wonders: Sequence[str] | None = None,
             sides: Sequence[str] | None = None) -> State:
    rng = random.Random(seed)
    all_w = [w.id for w in load_wonders()]
    if wonders is None:
        wonders = rng.sample(all_w, n_players)
    else:
        wonders = list(wonders)
        if len(wonders) != n_players or len(set(wonders)) != n_players or any(w not in all_w for w in wonders):
            raise ValueError(f"wonders must be {n_players} distinct ids from {all_w}")
    if sides is None:
        sides = [rng.choice(("day", "night")) for _ in range(n_players)]
    else:
        sides = list(sides)
        if len(sides) != n_players or any(s not in ("day", "night") for s in sides):
            raise ValueError("sides must be 'day'/'night' per player")
    decks = build_decks(n_players, rng)
    deck_ids = [[c.id for c in decks[a]] for a in AGES]
    removed = all_game_cards(n_players)
    for d in deck_ids:
        removed.subtract(d)
    removed_list = sorted(removed.elements())
    state = State(
        n_players=n_players, seed=seed, wonders=list(wonders), sides=list(sides),
        age=1, turn=1, coins=[START_COINS] * n_players,
        hands=[[] for _ in range(n_players)],
        cities=[[] for _ in range(n_players)],
        wonder_cards=[[] for _ in range(n_players)],
        military=[[] for _ in range(n_players)],
        discard=[], decks=deck_ids, removed=removed_list,
        pending=Pending("pick", list(range(n_players))),
    )
    _deal(state)
    return state


def _deal(state: State) -> None:
    deck = state.decks[state.age - 1]
    for p in range(state.n_players):
        state.hands[p] = deck[p * HAND_SIZE:(p + 1) * HAND_SIZE]
    state.decks[state.age - 1] = deck[state.n_players * HAND_SIZE:]


# --------------------------------------------------------------------------- #
# Legality
# --------------------------------------------------------------------------- #
def _payment(state: State, p: int, a: Action) -> Payment | None:
    """Payment for action ``a`` by seat ``p`` if it is legal now, else None."""
    kind = state.pending.kind
    if p not in state.pending.players:
        return None
    card = CARDS.get(a.card_id)
    if card is None:
        return None
    if kind == "discard_build":
        if a.kind != "build" or a.card_id not in discard_build_options(state, p):
            return None
        return FREE
    if kind not in ("pick", "seventh") or a.card_id not in state.hands[p]:
        return None
    if a.kind == "discard":
        return FREE
    if a.kind == "build":
        return build_cost(state, p, card)
    if a.kind == "wonder":
        return stage_cost(state, p)
    if a.kind == "build_free":
        if card.name in state.info(p).names or not free_build_applies(state, p, card, kind):
            return None
        normal = build_cost(state, p, card)
        if normal is not None and normal.total == 0:
            return None  # identical to a normal build; not offered
        return FREE
    return None


def legal_actions(state: State, p: int) -> list[Action]:
    kind = state.pending.kind
    if p not in state.pending.players:
        return []
    if kind == "discard_build":
        return [Action("build", cid) for cid in discard_build_options(state, p)]
    out: list[Action] = []
    seen: set[str] = set()
    stage_ok = stage_cost(state, p) is not None
    names = state.info(p).names
    for cid in state.hands[p]:
        card = CARDS[cid]
        if card.name in seen:
            continue
        seen.add(card.name)
        bc = None if card.name in names else build_cost(state, p, card)
        if bc is not None:
            out.append(Action("build", cid))
        if (card.name not in names and (bc is None or bc.total > 0)
                and free_build_applies(state, p, card, kind)):
            out.append(Action("build_free", cid))
        if stage_ok:
            out.append(Action("wonder", cid))
        out.append(Action("discard", cid))
    return out


# --------------------------------------------------------------------------- #
# Action encoding
# --------------------------------------------------------------------------- #
def action_index(a: Action) -> int:
    return KIND_INDEX[a.kind] * N_NAMES + NAME_INDEX[CARDS[a.card_id].name]


def index_action(i: int, state: State | None = None, p: int | None = None) -> Action:
    """Decode a flat index. Without a state, the card id is the canonical id
    for the name; with ``state`` and ``p``, it is the concrete legal action
    with that index (ValueError if none)."""
    if not 0 <= i < ACTION_SIZE:
        raise ValueError(f"action index {i} out of range 0..{ACTION_SIZE - 1}")
    kind = KINDS[i // N_NAMES]
    name = CARD_NAMES[i % N_NAMES]
    if state is None:
        return Action(kind, _CANONICAL_ID[name])
    for a in legal_actions(state, p):
        if a.kind == kind and CARDS[a.card_id].name == name:
            return a
    raise ValueError(f"index {i} ({kind} {name}) is not legal for player {p}")


def legal_mask(state: State, p: int) -> np.ndarray:
    m = np.zeros(ACTION_SIZE, dtype=bool)
    for a in legal_actions(state, p):
        m[action_index(a)] = True
    return m


# --------------------------------------------------------------------------- #
# Step
# --------------------------------------------------------------------------- #
def step(state: State, actions: Mapping[int, Action]) -> State:
    """Apply the pending decision's joint action and return the next state."""
    pend = state.pending
    if pend.kind == "done":
        raise ValueError("game is over")
    if set(actions) != set(pend.players):
        raise ValueError(f"expected actions for players {pend.players}, got {sorted(actions)}")
    pays: dict[int, Payment] = {}
    for p in pend.players:
        a = actions[p]
        if not isinstance(a, Action):
            a = Action(*a)
        pay = _payment(state, p, a)
        if pay is None:
            raise ValueError(f"illegal action {a} for player {p} ({pend.kind}, age {state.age} turn {state.turn})")
        pays[p] = pay

    s = state.copy()
    s.decisions += 1
    s.last = []
    acts = {p: (actions[p] if isinstance(actions[p], Action) else Action(*actions[p])) for p in pend.players}
    if pend.kind == "discard_build":
        _resolve_discard_build(s, acts)
    else:
        _resolve_turn(s, acts, pays)
    _advance(s)
    return s


def _resolve_turn(s: State, acts: dict[int, Action], pays: dict[int, Payment]) -> None:
    n = s.n_players
    gain = [0] * n
    built: list[tuple[int, list]] = []   # (player, effects) for immediate effects
    for p, a in acts.items():
        pay = pays[p]
        s.hands[p].remove(a.card_id)
        s.coins[p] -= pay.total
        gain[s.left(p)] += pay.left
        gain[s.right(p)] += pay.right
        entry = {"player": p, "kind": a.kind, "card": a.card_id,
                 "pay": [pay.left, pay.right, pay.bank]}
        if a.kind in ("build", "build_free"):
            s.cities[p].append(a.card_id)
            built.append((p, CARDS[a.card_id].effects))
        elif a.kind == "wonder":
            idx = len(s.wonder_cards[p])
            s.wonder_cards[p].append(a.card_id)
            effs = s.wonder_side(p).stages[idx].effects
            built.append((p, effs))
            entry["stage"] = idx
            if any(e.type == "build_from_discard" for e in effs):
                s.hal_queue.append(p)
        else:
            s.discard.append(a.card_id)
            gain[p] += DISCARD_COINS
        s.last.append(entry)
    s._cache.clear()
    for p, effs in built:
        gain[p] += _immediate_coins(s, p, effs)
    for p in range(n):
        s.coins[p] += gain[p]
    for e in s.last:
        e["gain"] = gain[e["player"]]

    if s.pending.kind == "pick" and s.turn == TURNS_PER_AGE:
        for p in range(n):
            if not s.hands[p]:
                continue
            if has_power(s, p, "play_seventh_card"):
                s.seventh_queue.append(p)
            else:
                s.discard.extend(s.hands[p])
                s.hands[p] = []


def _immediate_coins(s: State, p: int, effects) -> int:
    g = 0
    for e in effects:
        if e.type == "coins":
            g += e.n
        elif e.type == "coins_per":
            cnt = 0
            if e.scope in ("self", "self_and_neighbors"):
                cnt += _count_of(s, p, e.of)
            if e.scope in ("neighbors", "self_and_neighbors"):
                cnt += _count_of(s, s.left(p), e.of) + _count_of(s, s.right(p), e.of)
            g += e.n * cnt
    return g


def _count_of(s: State, p: int, of: str) -> int:
    info = s.info(p)
    return info.stages if of == "wonder_stages" else info.color_count(of)


def _resolve_discard_build(s: State, acts: dict[int, Action]) -> None:
    for p, a in acts.items():
        s.discard.remove(a.card_id)
        s.cities[p].append(a.card_id)
        s._cache.clear()
        g = _immediate_coins(s, p, CARDS[a.card_id].effects)
        s.coins[p] += g
        s.last.append({"player": p, "kind": "build", "card": a.card_id,
                       "pay": [0, 0, 0], "gain": g, "from_discard": True})


def _advance(s: State) -> None:
    """Set ``s.pending`` to the next decision, moving through turns/ages."""
    while s.hal_queue:
        p = s.hal_queue.pop(0)
        if discard_build_options(s, p):
            s.pending = Pending("discard_build", [p])
            return
    if s.seventh_queue:
        s.pending = Pending("seventh", list(s.seventh_queue))
        s.seventh_queue = []
        return
    if s.turn < TURNS_PER_AGE:
        _pass_hands(s)
        s.turn += 1
        s.pending = Pending("pick", list(range(s.n_players)))
        return
    # end of the Age
    for p in range(s.n_players):  # safety: nothing should be left in hand
        if s.hands[p]:
            s.discard.extend(s.hands[p])
            s.hands[p] = []
    _resolve_military(s)
    if s.age < 3:
        s.age += 1
        s.turn = 1
        _deal(s)
        s.pending = Pending("pick", list(range(s.n_players)))
    else:
        s.pending = Pending("done", [])


def _pass_hands(s: State) -> None:
    n = s.n_players
    old = s.hands
    if s.age == 2:   # right: p -> p-1
        s.hands = [old[(p + 1) % n] for p in range(n)]
    else:            # left: p -> p+1
        s.hands = [old[(p - 1) % n] for p in range(n)]


def _resolve_military(s: State) -> None:
    sh = [s.info(p).shields for p in range(s.n_players)]
    win = MILITARY_WIN[s.age]
    for p in range(s.n_players):
        for q in (s.left(p), s.right(p)):
            if sh[p] > sh[q]:
                s.military[p].append(win)
            elif sh[p] < sh[q]:
                s.military[p].append(MILITARY_LOSS)


# --------------------------------------------------------------------------- #
# Derived info for bots / UI
# --------------------------------------------------------------------------- #
def production(state: State, p: int) -> dict:
    """Seat ``p``'s production: fixed counts and one-of producers (resource
    names), all and tradable-only, plus trade prices per direction."""
    from .cards import RESOURCES
    i = state.info(p)
    def names(fixed):
        return {RESOURCES[k]: v for k, v in enumerate(fixed) if v}
    def flex(fl):
        return [[RESOURCES[k] for k in o] for o in fl]
    return {
        "fixed": names(i.own_fixed), "choice": flex(i.own_flex),
        "tradable_fixed": names(i.trade_fixed), "tradable_choice": flex(i.trade_flex),
        "price_left": {"common": i.price_left[0], "rare": i.price_left[1]},
        "price_right": {"common": i.price_right[0], "rare": i.price_right[1]},
    }


def shields(state: State, p: int) -> int:
    return state.info(p).shields


def science_counts(state: State, p: int) -> dict:
    i = state.info(p)
    return {"compass": i.science[0], "gear": i.science[1], "tablet": i.science[2],
            "wild": i.science_wild}


def stages_built(state: State, p: int) -> int:
    return len(state.wonder_cards[p])


def card(card_id: str) -> Card:
    return CARDS[card_id]
