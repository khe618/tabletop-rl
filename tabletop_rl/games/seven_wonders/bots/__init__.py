"""Baseline bots. See ``base.py`` for the Bot protocol and visibility rules."""

from __future__ import annotations

from .base import Bot, RandomBot
from .greedy import GreedyBot, MilitaryBot, MixedBot, ScienceBot, Weights

BOTS = {
    "random": RandomBot,
    "greedy": GreedyBot,
    "science": ScienceBot,
    "military": MilitaryBot,
    "mixed": MixedBot,
}


def make_bot(name: str) -> Bot:
    try:
        return BOTS[name]()
    except KeyError:
        raise ValueError(f"unknown bot {name!r}; choose from {sorted(BOTS)}") from None


__all__ = ["Bot", "RandomBot", "GreedyBot", "ScienceBot", "MilitaryBot", "MixedBot",
           "Weights", "BOTS", "make_bot"]
