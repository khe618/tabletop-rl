"""What a person's browser does with the bots' Python code (``browser.py`` has the server's side,
``static/python_worker.js`` calls this). It imports what the site itself uses, so a review made
here is the one the server would make, and a bot plays here as it does there.

Everything goes in and out as JSON text."""

from __future__ import annotations

import json
import random
import time
from typing import Any, Generator, Iterator

from tabletop_rl.rl import npolicy
from tabletop_rl.rl.agents import load_agent, thinking_ahead
from tabletop_rl.rl.env import game_attr, make_env

from .review import add_worth, review_of

RUN = 8         # steps in a row for the same worker: some games copy the step before
SHARES = 64     # of a decision's likeliest actions, for the replay (the server takes no more)
LONG = 2.5      # seconds after which ``play_on`` hands over what it has (python.js has it too)


class Bot:
    def __init__(self, game: str, network: bytes):
        self.game = game
        self.agent, self.meta = load_agent(bytes(network), game)
        self.player: Any = None         # the agent, thinking ahead
        self.look: Any = None
        self.env: Any = None            # the game being played, ``moves`` into it
        self.at: tuple | None = None
        self.moves: list = []

    # ------------------------------------------------------------- playing
    def ahead(self, samples: int, seconds: float) -> None:
        """How much ``play_on`` thinks: as ``PlayManager`` has it, or more in games where that helps."""
        self.player, self.look = thinking_ahead(self.agent, self.game, samples, seconds)
        if hasattr(self.look, "in_page"):
            self.look.in_page()

    def shares(self) -> bool:
        """Would several workers play better or faster than one?"""
        return getattr(self.look, "shares", False)

    def _go_to(self, table: dict) -> None:
        """``env`` as the server has it. Mostly that is a few moves on from the last time."""
        at, moves = (table["seed"], json.dumps(table["options"])), table["moves"]
        if at != self.at or self.moves != moves[:len(self.moves)]:
            self.env = make_env(self.game, **table["options"])
            self.env.reset(table["seed"])
            self.at, self.moves = at, []
        for picks in moves[len(self.moves):]:
            self._step(picks)

    def _step(self, picks: list) -> None:
        self.env.step({p: a for p, a in picks})
        self.moves.append(picks)

    def play_on(self, raw: str) -> str:
        """The bots' moves up to the next decision that isn't theirs, or the first few if they
        take ``LONG``, as ``PlayManager.bot_move`` takes them."""
        until, moves = time.perf_counter() + LONG, "[]"
        for step in self.play(raw):
            moves = json.dumps(json.loads(step)["moves"])
            if time.perf_counter() > until:
                break
        return moves

    def play(self, raw: str, worker: int = 0, workers: int = 1) -> Generator[str, str, None]:
        """The same step by step: ``{"moves": those so far}`` after each. As one of several
        ``workers`` who are told the same table, it says ``{"moves", "found"}`` before each move instead,
        and is sent the list of what all of them found, in the same order for each: so they all
        play the same moves."""
        table = json.loads(raw)
        self._go_to(table)
        if hasattr(self.look, "in_page"):
            self.look.in_page(worker, workers)
            self.look.given = None
        bots, chosen, out = set(table["bots"]), {int(p): a for p, a in table["chosen"].items()}, []

        def move(p: int) -> tuple[int, dict]:
            return self.player.act_annotated(self.env, p, random.Random(f"{table['seed']} {p} {len(self.moves)}"))

        while not self.env.done:
            pending = self.env.to_act()
            for p in pending:
                if p not in bots or p in chosen:
                    continue
                if workers > 1:
                    self.look.given = self.look.found = None
                    move(p)
                    found = json.loads((yield json.dumps({"moves": out, "found": self.look.found})))
                    self.look.given = [x for x in found if x]
                a, note = move(p)
                if workers > 1:
                    self.look.given = None
                chosen[p] = int(a)
                top = sorted(note["probs"].items(), key=lambda x: -x[1])[:SHARES]
                out.append({"seat": p, "action": int(a), "value": note["value"], "probs": {k: round(q, 5) for k, q in top}})
                if workers == 1:
                    yield json.dumps({"moves": out})
            if any(p not in chosen for p in pending):
                break
            self._step([[p, chosen[p]] for p in pending])
            chosen = {}
        if workers > 1:
            yield json.dumps({"moves": out, "over": True})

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


def fast() -> bool:
    """Whether networks run on ``dense_core`` here, not on numpy's slow product (for the tests)."""
    return npolicy.product.__module__ == "dense_core"


def shown(raw: str, rows: str, names: str, block: str) -> str:
    """The parts of a replay page that a block changes, as ``LogStore.analysed`` has them."""
    notes, found = {int(i): r for i, r in json.loads(rows).items()}, json.loads(block)
    add_worth(notes, found)
    review = review_of(json.loads(raw), notes, json.loads(names))
    return json.dumps({"wins": found["wins"], "annotations": {str(i): r for i, r in notes.items()}, "review": review})
