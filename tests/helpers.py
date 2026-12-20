"""Hand-built scenario states for rules tests."""

from __future__ import annotations

import random

from tabletop_rl.games.seven_wonders.engine.game import Action, legal_actions, new_game, step
from tabletop_rl.games.seven_wonders.engine.state import State

FILLER = ["lumber_yard", "stone_pit", "clay_pool", "ore_vein", "altar", "theater"]


def scenario(wonders=("gizah", "babylon", "rhodes"), sides=("day", "day", "day"),
             cities=None, coins=None, hands=None, stages=None, discard=None,
             age=1, turn=1) -> State:
    """A state with the given fields overwritten. Card conservation is *not*
    maintained (these states are for checking single rules)."""
    s = new_game(0, n_players=len(wonders), wonders=list(wonders), sides=list(sides))
    s.age, s.turn = age, turn
    if cities is not None:
        s.cities = [list(c) for c in cities]
    if coins is not None:
        s.coins = list(coins)
    if hands is not None:
        s.hands = [list(h) for h in hands]
    if stages is not None:
        s.wonder_cards = [FILLER[:k] for k in stages]
    if discard is not None:
        s.discard = list(discard)
    s._cache.clear()
    return s


def all_discard(s: State, players=None) -> dict:
    players = s.pending.players if players is None else players
    return {p: Action("discard", s.hands[p][0]) for p in players}


def _pick(rng, acts, prefer_build):
    if prefer_build:
        builds = [a for a in acts if a.kind != "discard"]
        if builds and rng.random() < 0.9:
            return rng.choice(builds)
    return rng.choice(acts)


def random_play(seed: int, record=None, prefer_build: bool = False) -> State:
    """Random legal play; ``prefer_build`` avoids discarding 90% of the time so
    cities grow large (better coverage of payment and scoring)."""
    rng = random.Random(seed)
    s = new_game(seed)
    while not s.is_terminal:
        acts = {p: _pick(rng, legal_actions(s, p), prefer_build) for p in s.pending.players}
        if record is not None:
            record.append((s, acts))
        s = step(s, acts)
    return s
