"""Bot interface and the random baseline.

Bot protocol
------------
``act(state, player, legal_actions, rng) -> Action``

* ``state`` is the full engine ``State``. Bots receive it for speed (no
  observation encoding), but **must only use what ``player`` can see**:

  - their own hand (``state.hands[player]``);
  - every city, coin count, wonder (id, side, stages built) and military
    token, which are public;
  - age / turn / ``state.pending``;
  - the discard pile **only** through ``legal_actions`` of a Halikarnassos
    ``discard_build`` decision (the pile is face down otherwise).

  Bots must not read other players' hands, the undealt decks, ``removed``,
  the cards tucked under wonders (``wonder_cards`` contents; their *count* is
  public as stages built) or other players' entries in ``state.held`` (picks
  waiting for a ``pay`` decision; a bot may read its own via
  ``engine.game.held_action``).
* ``legal_actions`` is ``engine.game.legal_actions(state, player)`` (never
  empty when the bot is asked to act). It covers every decision kind
  (``pick``, ``seventh``, ``discard_build``, ``pay``), so a bot that only
  chooses from it is always legal. In a ``pay`` decision the actions are
  ``Action("pay", (coins_to_left, coins_to_right))``.
  ``engine.game.priced_actions(state, player)`` gives the same actions with
  their cheapest payment (cached on the state, so it costs nothing extra).
* ``rng`` is a ``random.Random`` owned by the harness; bots must take all their
  randomness from it so games are reproducible from the seed.

A bot may also implement ``act_annotated(...) -> (Action, annotation)`` where
``annotation`` is ``{"probs": {action_index: p}, "value": float}``; the
simulation harness stores it in the game log for the replay viewer.
"""

from __future__ import annotations

import random
from typing import Protocol, Sequence, runtime_checkable

from tabletop_rl.games.seven_wonders.engine.state import Action, State


@runtime_checkable
class Bot(Protocol):
    name: str

    def act(self, state: State, player: int, legal_actions: Sequence[Action],
            rng: random.Random) -> Action: ...


class RandomBot:
    """Uniformly random legal action."""

    name = "random"

    def act(self, state: State, player: int, legal_actions: Sequence[Action],
            rng: random.Random) -> Action:
        return legal_actions[rng.randrange(len(legal_actions))]
