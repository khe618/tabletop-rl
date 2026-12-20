"""Wonder powers (2nd edition): Babylon, Halikarnassos and Olympia.

Interpretations (rulebook + Description of Effects sheet; ambiguities resolved
here and covered by tests/test_powers.py):

- **Babylon night, "play the seventh card"** (``play_seventh_card``). On turn 6,
  a player who has the power (including a stage built *on* turn 6 itself, so
  the card held back is the one that would otherwise be discarded) keeps their
  leftover card. After every other player's last card (and after any
  Halikarnassos discard-build that turn), they get a ``seventh`` decision:
  build / wonder stage / discard-for-3 under the normal rules, paying from the
  coins they hold at the start of that extra turn, with trade coins going to
  neighbours as usual.
- **Halikarnassos, "build from the discard"** (``build_from_discard``). At the
  end of the turn the stage is built, the player gets a ``discard_build``
  decision over every Age card in the discard pile, including cards discarded
  that same turn. The build is free; duplicates by name are illegal. If the
  pile holds no legal card the decision is skipped. Choosing is mandatory when
  one exists. When the stage is built on turn 6, the turn-6 leftovers of the
  other players have already been discarded (the rulebook discards them when
  the last card is chosen), so they are in the pile; a Babylon player's held
  seventh card is not.
- **Olympia** powers are applied only through the ``build_free`` action:
  - ``free_first_of_each_color``: build a card for free if the player has no
    card of that colour yet (so once per colour).
  - ``free_first_of_age``: build for free on turn 1 of each Age (the first card
    of the Age).
  - ``free_last_of_age``: build for free on turn 6 of each Age (the last card).
  A power acquired during a turn only applies from the next decision on, since
  legality is judged on the start-of-turn state. ``build_free`` is offered only
  when a normal build would cost something (otherwise it is the same move) and
  still forbids duplicate names.
"""

from __future__ import annotations

from .cards import Card
from .state import CARDS, State


def has_power(state: State, p: int, power: str) -> bool:
    return power in state.info(p).powers


def free_build_applies(state: State, p: int, card: Card, decision_kind: str) -> bool:
    """Whether an Olympia power lets seat ``p`` build ``card`` for free now."""
    powers = state.info(p).powers
    if not powers:
        return False
    if "free_first_of_each_color" in powers and state.info(p).color_count(card.color) == 0:
        return True
    if decision_kind == "pick":
        if "free_first_of_age" in powers and state.turn == 1:
            return True
        if "free_last_of_age" in powers and state.turn == 6:
            return True
    return False


def discard_build_options(state: State, p: int) -> list[str]:
    """Card ids in the discard pile seat ``p`` may build for free (one id per name)."""
    names = state.info(p).names
    seen: set[str] = set()
    out: list[str] = []
    for cid in state.discard:
        name = CARDS[cid].name
        if name in names or name in seen:
            continue
        seen.add(name)
        out.append(cid)
    return out


def stage_effect_types(state: State, p: int, stage_index: int) -> set[str]:
    side = state.wonder_side(p)
    return {e.type for e in side.stages[stage_index].effects}
