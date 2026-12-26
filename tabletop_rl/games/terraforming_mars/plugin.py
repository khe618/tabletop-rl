"""Terraforming Mars on the site: replays, play mode and the bot's odds (contracts:
``tabletop_rl/ui/plugins.py``; renderer: ``ui/static/games/terraforming_mars.js``).

A log is the seed and the actions, so everything shown is worked out by playing it again.
While a game is on, a seat isn't shown the other's hand, what the other looks at, or which
cards the other bought, sold or drew. A finished game shows both hands.
"""

from __future__ import annotations

import json
from itertools import groupby
from pathlib import Path
from typing import Any, Iterable

import terraforming_mars_core as _sc

from .env import (
    ALL, AWARD, CARDS, DONE, LESS, LOG_VERSION, MILESTONE, MORE, OPTION, ORDER, PLACE, PLANT, PLAY, SELL, TAKE, TARGET, USE, WARM, TerraformingMarsEnv)

NAMES = [c["name"] for c in CARDS]
GOODS, PRICES = _sc.GOODS, _sc.PRICES
TILES = {"ocean": "an ocean", "greenery": "a greenery", "city": "a city", "special": "a special tile"}
OFF_MAP = ("Phobos Space Haven", "Ganymede Colony")      # cities that aren't on Mars
ORDERS = ("Power plant", "Asteroid", "Aquifer", "Greenery", "City")
ORDER_DOES = ("+1 energy production", "raise the temperature a step", "place an ocean", "place a greenery", "place a city, +1 M€ production")
MILESTONES = [n for n, _ in _sc.MILESTONES]
MILESTONE_NEEDS = [what.format(n) for (_, n), what in zip(_sc.MILESTONES, ("terraform rating of {}", "{} cities", "{} greeneries", "{} Building tags", "{} cards in hand"))]
AWARDS = _sc.AWARDS
AWARD_FOR = ("tiles on Mars", "M€ production", "Science tags", "heat", "steel and titanium")
MARKED = (2, 4, 6, 8, 10, 12, 14)     # generations a replay can jump to
# what the player to act does in each phase that isn't about a tile
DOING = {
    "corporation": "chooses a corporation", "research": "does research", "work": "to move", "pay": "chooses how to pay", "sale": "sells cards",
    "last": "plants the last greeneries", "which": "chooses an action", "choice": "chooses an effect", "gift": "adds resources to a card",
    "favorite": "adds a resource to a card", "prey": "chooses a card to take from", "cut": "chooses whose production goes down",
    "hit": "chooses who loses goods", "rob": "chooses what is lost", "virus": "chooses what the virus hits", "inspect": "looks at the top card",
    "pick": "chooses a card to keep", "claim": "reserves a spot", "copy": "chooses a card to copy", "insulate": "turns heat production into M€ production",
    "sellpower": "sells energy", "flood": "chooses who is flooded", "swap": "may exchange a card", "enhance": "chooses an effect", "confer": "chooses an effect"}
KINDS = {PLAY: "play", USE: "use", TAKE: "take", SELL: "sell"}


def seat_label(p: int) -> str:
    return f"P{p + 1}"


def spot(cell: int) -> str:
    row, at, *_ = _sc.cells()[cell]
    return f"{'ABCDEFGHI'[row]}{at + 1}"


def listed(parts: Iterable[str]) -> str:
    parts = list(parts)
    return " and ".join([", ".join(parts[:-1]), parts[-1]] if len(parts) > 1 else parts)


def event_texts(events: list[tuple], seat: int | None, everything: bool = False) -> list[str]:
    """What the events of a step look like to a seat (None: to a spectator)."""
    out = []
    for (what, p, *_), same in groupby(events, key=lambda e: (e[0], e[1], e[2] if e[0] in ("mark", "unmark") else e[3] if e[0] == "reject" else None)):
        same = list(same)
        x, n = same[0][3], sum(e[4] for e in same)
        names = [NAMES[e[2]] for e in same if e[2] is not None]
        shown = everything or p == seat or not any(e[5] for e in same)
        sums = {g: sum(e[4] for e in same if e[3] == g) for g in sorted({e[3] for e in same})}
        one = lambda g: GOODS[g].removesuffix("s")   # noqa: E731
        goods = lambda: listed(f"{k} {one(g) if k == 1 else GOODS[g]}" for g, k in sums.items())   # noqa: E731
        made = lambda: listed(f"{k} {one(g)}" for g, k in sums.items())   # noqa: E731
        cards = lambda: listed(names) if shown else "a card" if len(names) == 1 else f"{len(names)} cards"   # noqa: E731
        text = {
            "generation": lambda: f"starts generation {n}",
            "corporation": lambda: f"starts as {names[0]}",
            "buy": lambda: f"bought {cards()}",
            "play": lambda: f"played {names[0]}" + (f" for {n} M€" if n else ""),
            "use": lambda: f"used {names[0]}",
            "sell": lambda: f"sold {cards()}",
            "order": lambda: f"paid {n} M€ for the standard project {ORDERS[x]}",
            "plant": lambda: f"spent {n} plants",
            "warmup": lambda: f"spent {n} heat",
            "milestone": lambda: f"claimed the milestone {MILESTONES[x]}",
            "award": lambda: f"funded the award {AWARDS[x]} for {n} M€",
            "get": lambda: f"got {goods()}",
            "lose": lambda: f"lost {goods()}",
            "production": lambda: f"gained {made()} production",
            "less": lambda: f"lost {made()} production",
            "draw": lambda: f"drew {cards()}",
            "mark": lambda: f"added {n} to {names[0]}",
            "unmark": lambda: f"lost {n} from {names[0]}",
            "reveal": lambda: f"turned over {names[0]}",
            "claim": lambda: f"reserved {spot(x)}",
            "reject": lambda: f"discarded {cards() if names else 'the card' if n == 1 else f'{n} cards'}",
            "temperature": lambda: f"raised the temperature to {same[-1][4]} °C".replace("-", "−"),
            "oxygen": lambda: f"raised the oxygen to {same[-1][4]}%",
            "tile": lambda: f"placed {list(TILES.values())[n]}" + (f" at {spot(x)}" if x < _sc.CELLS else f", {OFF_MAP[x - _sc.CELLS]}"),
            "rating": lambda: f"now has a terraform rating of {same[-1][4]}",
            "pass": lambda: "passed for this generation",
        }.get(what)
        if what == "shuffle":
            out.append("The discards are shuffled into a new deck")
        elif text:
            out.append(f"{seat_label(p)} {text()}")
    return out


class TerraformingMarsPlugin:
    name = "terraforming_mars"
    title = "Terraforming Mars"
    renderer = "games/terraforming_mars.js"
    stylesheet = "games/terraforming_mars.css"
    rules_page = "games/terraforming_mars_rules.html"
    about: dict[str, Any] = {
        "tagline": "Run a corporation that makes Mars livable: raise the temperature and the oxygen, fill the oceans, and build an engine of cards that pays for it all.",
        "length": "9 to 16 generations",
        "image": "/static/games/terraforming_mars.jpg",
        "tile": "/static/games/terraforming_mars_tile.jpg",
        "sample": "@samples/terraforming_mars/terraforming-mars-v1-agent-selfplay_seed14.json",      # scripts/make_play_sample.py
        "learned": ("It began knowing only the rules and learned by playing against itself. The bots for three, four and five "
                    "players each started from the bot for one player fewer. Before a move it plays a few of its "
                    "likeliest ideas a generation or two further, guessing which cards will turn up."),
        "bot": {
            "name": "terraforming-mars-v1",
            "trained_games": 161280,
            "wins": [                   # 960 and 480 games of two players, without thinking ahead
                {"vs": "planner bots", "rate": 0.977},
                {"vs": "digger bots", "rate": 1.0},
                {"vs": "random bots", "rate": 1.0},
            ],
            "avg_score": 169.0,         # against planner bots
            "opp_avg_score": 141.8,
        },
        "credit": "Terraforming Mars is a game by Jacob Fryxelius, published by FryxGames. This is an unofficial fan project "
                  "with its own artwork and wording; the name and the game belong to their owners.",
    }

    # ------------------------------------------------------------- logs
    def matches(self, raw: dict) -> bool:
        return raw.get("game") == self.name

    def load_log(self, path: str | Path) -> dict:
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
        if not self.matches(raw) or raw.get("version") != LOG_VERSION:
            raise ValueError("not a Terraforming Mars log of this version")
        return raw

    def rename(self, raw: dict, names: list[str]) -> None:
        raw["players"] = list(names)

    @staticmethod
    def _names(log: dict) -> list[str]:
        return [f"{seat_label(p)} {n}" for p, n in enumerate(log["players"])]

    @staticmethod
    def _replay(log: dict):
        """The game before every step, then finished. Always the same env object."""
        env = TerraformingMarsEnv(n_players=log["n_players"], beginners=log.get("beginners", False))
        env.reset(log["seed"])
        yield env
        for p, a in log["actions"]:
            env.step({int(p): int(a)})
            yield env

    @staticmethod
    def _placing(scores: list[dict], won: list[bool]) -> list[int]:
        """The seats from first to last; nobody if a game alone was lost."""
        if won == [False]:
            return []
        return sorted(range(len(scores)), key=lambda p: (-scores[p]["total"], -scores[p]["megacredits"], -p))

    def meta(self, log: dict) -> dict[str, Any]:
        names, winner = self._names(log), None
        if log.get("final"):
            for best in self._placing(log["final"], log["won"])[:1]:
                winner = f"{names[best]} ({log['final'][best]['total']})"
        return {"title": " vs ".join(log["players"]), "seed": log["seed"], "players": names, "winner": winner,
                "decisions": len(log["actions"]), "annotated": bool(log.get("annotations"))}

    def final(self, log: dict) -> dict[str, Any]:
        for env in self._replay(log):
            pass
        if not env.done:
            return {"players": self._names(log), "rows": [], "placing": []}
        x = env.score_breakdown()
        row = lambda label, k: {"label": label, "values": [int(s[k]) for s in x]}   # noqa: E731
        alone = len(x) == 1         # then there are no milestones, awards or ties
        return {"players": self._names(log), "placing": self._placing(x, [bool(r > 0) for r in env.rewards()]), "rows": [
            row("Terraform rating", "rating"), *([] if alone else [row("Milestones", "milestones"), row("Awards", "awards")]), row("Greeneries", "greeneries"),
            row("Cities", "cities"), row("Cards", "cards"), {**row("Total", "total"), "total": True},
            *([] if alone else [row("M€ (more wins a tie)", "megacredits")]),
        ]}

    def context(self, log: dict) -> dict[str, Any]:
        return self._context(log["players"])

    @staticmethod
    def _context(names: list[str]) -> dict[str, Any]:
        return {"cards": CARDS, "goods": GOODS, "tags": _sc.TAGS, "tops": _sc.TOPS, "projects": _sc.PROJECTS,
                "cells": [{"row": r, "at": q, "reserved": h, "volcano": v, "noctis": i == _sc.NOCTIS, "bonus": b} for i, (r, q, h, v, b) in enumerate(_sc.cells())],
                "orders": [{"name": n, "price": c, "text": t} for n, c, t in zip(ORDERS, PRICES, ORDER_DOES)],
                "milestones": [{"name": n, "text": t, "needs": k} for n, t, (_, k) in zip(MILESTONES, MILESTONE_NEEDS, _sc.MILESTONES)],
                "awards": [{"name": n, "text": t} for n, t in zip(AWARDS, AWARD_FOR)],
                "seats": [{"label": seat_label(p), "name": n} for p, n in enumerate(names)]}

    def reference(self) -> dict[str, Any]:
        return self._context([])

    # ------------------------------------------------------------- views
    def views(self, log: dict) -> list[dict[str, Any]]:
        out, marks = [], list(MARKED)
        for i, env in enumerate(self._replay(log)):
            v = self._view(self.play_snapshot(env), i, None, everything=True)
            if i == 0:
                v["marker"] = "Start"
            elif env.done:
                v["marker"] = "End"
            elif marks and v["generation"] >= marks[0]:
                v["marker"] = f"Generation {marks.pop(0)}"
            if i < len(log["actions"]):
                p, a = log["actions"][i]
                v["next"] = {str(p): self._move(int(a))}
            out.append(v)
        return out

    @staticmethod
    def _move(a: int) -> dict[str, Any]:
        """An action in the renderer's terms."""
        if a < PLACE:
            card = a % len(CARDS)
            return {"index": a, "kind": KINDS[a - card], "card": card}
        for start, kind in ((TARGET, "target"), (OPTION, "option"), (ALL, "all"), (MORE, "more"), (LESS, "less"), (DONE, "done"), (AWARD, "award"), (MILESTONE, "milestone"), (WARM, "warm"), (PLANT, "plant"),
                            (ORDER, "order"), (PLACE, "place")):
            if a >= start:
                return {"index": a, "kind": kind, "n": a - start}
        raise ValueError(a)

    @staticmethod
    def _view(at: dict, step: int, seat: int | None, everything: bool = False) -> dict[str, Any]:
        """A position (``play_snapshot``) as ``seat`` sees it (None: a spectator)."""
        g, over = at["game"], at["over"]
        who, seats = at["to_act"], []
        for p, q in enumerate(g["seats"]):
            known = everything or p == seat
            seats.append({
                **{k: q[k] for k in ("goods", "production", "rating", "passed", "points", "tags", "built", "done", "used", "markers", "awards", "worth", "flex", "planting", "prices")},
                # how many cards are in hand is known, so all of this is
                "reached": q["reached"],
                "hand": q["hand"] if known else None, "hand_size": len(q["hand"]),
                "look": q["look"] if known else [], "look_size": len(q["look"]),
                "costs": q["costs"] if known else {},
            })
        title = "Game over" if over else f"Generation {g['generation']} · {seat_label(who[0])} " + (DOING.get(g["phase"]) or f"places {TILES[g['phase']]}")
        return {
            "step": step, "over": over, "to_act": who, "title": title,
            **{k: g[k] for k in ("generation", "first", "phase", "by", "pay", "target", "options", "acted", "gauges", "tiles", "claims", "off", "milestones", "awards", "award_price", "deck", "leader")},
            "seats": seats,
            "events": TerraformingMarsPlugin._events(at["events"], over, len(seats), seat, everything),
            # the last step's events for the table to show; a card that the seat doesn't know is None
            "happened": [[what, p, None if secret and not everything and p != seat else card, x, n] for what, p, card, x, n, secret in at["events"] or []],
        }

    @staticmethod
    def _events(events: list[tuple] | None, over: bool, n: int, seat: int | None, everything: bool = False) -> list[str]:
        if events is None:
            return [f"{('One corporation sets', 'Two corporations set', 'Three corporations set', 'Four corporations set', 'Five corporations set')[n - 1]} out for Mars"]
        return event_texts(events, seat, everything) + (["Game over"] if over else [])

    # ------------------------------------------------------------- the bot's odds
    @staticmethod
    def action_label(a: int) -> str:
        m = TerraformingMarsPlugin._move(a)
        kind = m["kind"]
        if kind == "done":
            return "Done, or pass"
        if kind in ("less", "more", "all"):
            return {"less": "One less", "more": "One more", "all": "As much as possible"}[kind]
        if kind == "option":
            return f"The {('first', 'second', 'third')[m['n']]} choice"
        if kind == "place":
            return f"Place it at {spot(m['n'])}"
        if kind == "target":
            return ("Choose yourself", "Choose the next player", "Choose the second player on", "Choose the third player on", "Choose the fourth player on")[m["n"]]
        if "n" in m:
            i = m["n"]
            return {"order": lambda: f"Standard project: {ORDERS[i]}", "plant": lambda: "Turn plants into a greenery",
                    "warm": lambda: "Turn heat into temperature", "milestone": lambda: f"Claim the milestone {MILESTONES[i]}",
                    "award": lambda: f"Fund the award {AWARDS[i]}"}[kind]()
        return f"{'Choose' if kind == 'take' and m['card'] >= _sc.PROJECTS else kind.capitalize()} {NAMES[m['card']]}"

    def annotations(self, log: dict) -> dict[int, list[dict[str, Any]]]:
        notes, out = log.get("annotations") or {}, {}
        for i, (seat, played) in enumerate(log["actions"]):
            rows = []
            for p, ann in sorted((int(p), a) for p, a in (notes.get(str(i)) or {}).items()):
                moves = [{**self._move(int(a)), "label": self.action_label(int(a)), "action": int(a), "p": float(q),
                          "chosen": p == seat and int(a) == played} for a, q in ann.get("probs", {}).items()]
                moves.sort(key=lambda m: -m["p"])
                row: dict[str, Any] = {"player": seat_label(p), "seat": p, "moves": moves}
                if ann.get("value") is not None:
                    row["value"] = float(ann["value"])
                rows.append(row)
            if rows:
                out[i] = rows
        return out

    # ------------------------------------------------------------- play mode
    play_choices = [{"option": "beginners", "label": "Beginner corporations", "on": "Everyone plays a beginner corporation",
                     "hint": "Good for a first game: everyone starts with 42 M€ and keeps all ten first cards for free."}]

    def play_snapshot(self, env: TerraformingMarsEnv) -> dict[str, Any]:
        """All that a view shows; ``events`` is None before the first step."""
        return {"game": env.game.view(0), "over": env.done, "to_act": env.to_act(), "events": env.events[-1] if env.events else None}

    def play_context(self, env: TerraformingMarsEnv, names: list[str]) -> dict[str, Any]:
        return self._context(names)

    def play_events(self, prev: dict | None, env: TerraformingMarsEnv, seat: int | None) -> list[str]:
        return self._events(env.events[-1] if env.events else None, env.done, env.spec.n_players, seat)

    def play_view(self, env: TerraformingMarsEnv, seat: int | None, prev: dict | None, step: int) -> dict[str, Any]:
        v = self._view(self.play_snapshot(env), step, seat, everything=env.done)
        v["you"] = seat
        if seat is not None and seat in env.to_act():
            v["legal"] = [self._move(a) for a in env.game.legal(0)]
        return v

    def play_past_view(self, snap: dict, seat: int | None, prev: dict | None, step: int) -> dict[str, Any]:
        return {**self._view(snap, step, seat, everything=snap["over"]), "you": seat}


PLUGIN = TerraformingMarsPlugin()
