"""What a person's browser does with the bots' Python code (``browser.py`` has the server's side,
``static/python_worker.js`` calls this). It imports what the site itself uses, so a review made
here is the one the server would make.

Everything goes in and out as JSON text."""

from __future__ import annotations

import json
from typing import Any, Iterator

from tabletop_rl.rl.agents import load_agent
from tabletop_rl.rl.env import game_attr

from .review import add_worth, review_of

RUN = 8         # steps in a row for the same worker: some games copy the step before


class Bot:
    def __init__(self, game: str, network: bytes):
        self.game = game
        self.agent, self.meta = load_agent(bytes(network), game)

    # ------------------------------------------------------------- reviews
    def review(self, raw: str, worker: int = 0, workers: int = 1, known: str = "null", seed: int = 0) -> Iterator[str]:
        """What each move of a finished game was worth (``analysis.py``): the part of ``worker``,
        one of ``workers`` that share the steps. ``known`` is a block with what is there already.
        Yields ``[share done, block]``, the block with this worker's numbers only."""
        log, before = json.loads(raw), json.loads(known) or {}
        last = len(log["actions"])

        def mine(step: Any) -> bool:
            return int(step) // RUN % workers == worker

        wins, moves = dict(before.get("wins") or {}), {i: dict(m) for i, m in (before.get("moves") or {}).items()}
        # an analyst leaves out what it is told already: so the others' steps look known to it
        for i in range(last + 1):
            if not mine(i):
                wins.setdefault(str(i), None)
        steps = (log.get("review") or {}).get("steps") or {}
        log["review"] = {"steps": {p: [i for i in at if mine(i)] for p, at in steps.items()}}
        had = {i: set(m) for i, m in moves.items()}
        analyst = game_attr(self.game, "ANALYSIS_FACTORY")(self.agent.params, None, seed)
        for share, block in analyst.run(log, {"wins": wins, "moves": moves}):
            new = {i: {p: m for p, m in seats.items() if p not in had.get(i, ())} for i, seats in block["moves"].items()}
            yield json.dumps([share, {"wins": {i: w for i, w in block["wins"].items() if mine(i) and w is not None},
                                      "moves": {i: m for i, m in new.items() if m}}])


def shown(raw: str, rows: str, names: str, block: str) -> str:
    """The parts of a replay page that a block changes, as ``LogStore.analysed`` has them."""
    notes, found = {int(i): r for i, r in json.loads(rows).items()}, json.loads(block)
    add_worth(notes, found)
    review = review_of(json.loads(raw), notes, json.loads(names))
    return json.dumps({"wins": found["wins"], "annotations": {str(i): r for i, r in notes.items()}, "review": review})
