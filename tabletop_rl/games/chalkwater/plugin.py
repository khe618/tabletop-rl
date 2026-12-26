"""Chalkwater on the site: replays, play mode and the bot's odds (contracts:
``tabletop_rl/ui/plugins.py``; renderer: ``ui/static/games/chalkwater.js``).

A log is the seed and the actions, so everything shown is worked out by playing it again.
While a game is on, a seat isn't shown the other's hand, what the other looks at, or which
cards the other bought, sold or drew. A finished game shows both hands.
"""

from __future__ import annotations

import json
from itertools import groupby
from pathlib import Path
from typing import Any, Iterable

import chalkwater_core as _sc

from .env import CARDS, CONTEST, DONE, HONOUR, LESS, LOG_VERSION, MORE, ORDER, PLACE, PLANT, PLAY, SELL, TAKE, TARGET, USE, WARM, ChalkwaterEnv

NAMES = [c["name"] for c in CARDS]
GOODS, PRICES = _sc.GOODS, _sc.PRICES
GAUGES = ("warmth", "cover", "pools")
TILES = ("pool", "grove", "village")
ORDERS = ("Wind turbine", "Mulching", "Dig a pool", "Plant a grove", "Build a village")
ORDER_DOES = ("1 power more every year", "a step of warmth", "place a pool", "place a grove", "place a village, 1 coin more every year")
HONOURS = [n for n, _ in _sc.HONOURS]
HONOUR_NEEDS = [f"{n} {what}" for (_, n), what in zip(_sc.HONOURS, ("standing", "villages", "groves", "Works tags", "cards in hand"))]
CONTESTS = _sc.CONTESTS
CONTEST_FOR = ("groves and villages", "coins every year, standing aside", "Study tags", "heat", "stone and iron")
MARKED = (3, 5, 7, 9, 11, 13)     # years a replay can jump to
KINDS = {PLAY: "play", USE: "use", TAKE: "take", SELL: "sell"}


def seat_label(p: int) -> str:
    return f"P{p + 1}"


def listed(parts: Iterable[str]) -> str:
    parts = list(parts)
    return " and ".join([", ".join(parts[:-1]), parts[-1]] if len(parts) > 1 else parts)


def event_texts(events: list[tuple], seat: int | None, everything: bool = False) -> list[str]:
    """What the events of a step look like to a seat (None: to a spectator)."""
    out = []
    for (what, p, *_), same in groupby(events, key=lambda e: (e[0], e[1], e[2] if e[0] == "mark" else None)):
        same = list(same)
        x, n = same[0][3], sum(e[4] for e in same)
        names = [NAMES[e[2]] for e in same if e[2] is not None]
        shown = everything or p == seat or not any(e[5] for e in same)
        goods = lambda: listed(f"{sum(e[4] for e in same if e[3] == g)} {GOODS[g]}" for g in sorted({e[3] for e in same}))   # noqa: E731
        cards = lambda: listed(names) if shown else "a card" if len(names) == 1 else f"{len(names)} cards"   # noqa: E731
        text = {
            "year": lambda: f"starts year {n}",
            "founder": lambda: f"starts as {names[0]}",
            "buy": lambda: f"bought {cards()}",
            "play": lambda: f"played {names[0]}" + (f" for {n} coins" if n else ""),
            "use": lambda: f"used {names[0]}",
            "sell": lambda: f"sold {cards()}",
            "order": lambda: f"paid {n} coins: {ORDERS[x].lower()}",
            "plant": lambda: f"planted {n} seedlings",
            "warmup": lambda: f"spent {n} heat",
            "honour": lambda: f"claimed the honour of {HONOURS[x]}",
            "contest": lambda: f"opened the contest for {CONTESTS[x]} for {n} coins",
            "get": lambda: f"got {goods()}",
            "lose": lambda: f"lost {goods()}",
            "yield": lambda: f"gets {goods()} more every year",
            "less": lambda: f"gets {goods()} less every year",
            "draw": lambda: f"drew {cards()}",
            "mark": lambda: f"added {n} to {names[0]}",
            "warmth": lambda: f"raised the warmth to {same[-1][4]}°".replace("-", "−"),
            "cover": lambda: f"raised the cover to {same[-1][4]}%",
            "tile": lambda: f"placed a {TILES[n]}",
            "standing": lambda: f"now has a standing of {same[-1][4]}",
            "pass": lambda: "passed for the year",
        }.get(what)
        if what == "shuffle":
            out.append("The discards are shuffled into a new deck")
        elif text:
            out.append(f"{seat_label(p)} {text()}")
    return out


class ChalkwaterPlugin:
    name = "chalkwater"
    title = "Chalkwater"
    renderer = "games/chalkwater.js"
    stylesheet = "games/chalkwater.css"
    rules_page = "games/chalkwater_rules.html"
    about: dict[str, Any] = {
        "tagline": "Bring an abandoned chalk valley back to life: warm it, plant it, fill its pools, and build an engine that pays for it all.",
        "length": "14 to 20 years",
        "image": "/static/games/chalkwater.jpg",
        "tile": "/static/games/chalkwater_tile.jpg",
        "sample": "@samples/chalkwater/chalkwater-v1-agent-selfplay_seed14.json",      # scripts/make_play_sample.py
        "learned": ("It began knowing only the rules and learned by playing against itself. A quick first bot was used to set "
                    "fair prices for the 144 cards. The bots for three, four and five players each started from the bot for "
                    "one player fewer. Before a move it plays a few of its "
                    "likeliest ideas a year or two further, guessing which cards will turn up."),
        "bot": {
            "name": "chalkwater-v1",
            "trained_games": 161280,
            "wins": [                   # 960 and 480 games of two players, without thinking ahead
                {"vs": "planner bots", "rate": 0.977},
                {"vs": "digger bots", "rate": 1.0},
                {"vs": "random bots", "rate": 1.0},
            ],
            "avg_score": 169.0,         # against planner bots
            "opp_avg_score": 141.8,
        },
        "credit": "Chalkwater plays by the rules of Terraforming Mars. The cards, the map, the name and the "
                  "artwork are its own, made for this site. It isn't made or endorsed by the publisher of Terraforming Mars.",
    }

    # ------------------------------------------------------------- logs
    def matches(self, raw: dict) -> bool:
        return raw.get("game") == self.name

    def load_log(self, path: str | Path) -> dict:
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
        if not self.matches(raw) or raw.get("version") != LOG_VERSION:
            raise ValueError("not a Chalkwater log of this version")
        return raw

    def rename(self, raw: dict, names: list[str]) -> None:
        raw["players"] = list(names)

    @staticmethod
    def _names(log: dict) -> list[str]:
        return [f"{seat_label(p)} {n}" for p, n in enumerate(log["players"])]

    @staticmethod
    def _replay(log: dict):
        """The game before every step, then finished. Always the same env object."""
        env = ChalkwaterEnv(n_players=log["n_players"])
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
        return sorted(range(len(scores)), key=lambda p: (-scores[p]["total"], -scores[p]["coins"], -p))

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
        alone = len(x) == 1         # then there are no honours, contests or ties
        return {"players": self._names(log), "placing": self._placing(x, [bool(r > 0) for r in env.rewards()]), "rows": [
            row("Standing", "standing"), *([] if alone else [row("Honours", "honours"), row("Contests", "contests")]), row("Groves", "groves"),
            row("Villages", "villages"), row("Cards", "cards"), {**row("Total", "total"), "total": True},
            *([] if alone else [row("Coins (more wins a tie)", "coins")]),
        ]}

    def context(self, log: dict) -> dict[str, Any]:
        return self._context(log["players"])

    @staticmethod
    def _context(names: list[str]) -> dict[str, Any]:
        return {"cards": CARDS, "goods": GOODS, "tags": _sc.TAGS, "tops": _sc.TOPS, "projects": _sc.PROJECTS,
                "cells": [{"row": r, "at": q, "hollow": h, "bonus": b} for r, q, h, b in _sc.cells()],
                "orders": [{"name": n, "price": c, "text": t} for n, c, t in zip(ORDERS, PRICES, ORDER_DOES)],
                "honours": [{"name": n, "text": t, "needs": k} for n, t, (_, k) in zip(HONOURS, HONOUR_NEEDS, _sc.HONOURS)],
                "contests": [{"name": n, "text": t} for n, t in zip(CONTESTS, CONTEST_FOR)],
                "seats": [{"label": seat_label(p), "name": n} for p, n in enumerate(names)]}

    def reference(self) -> dict[str, Any]:
        return self._context([])

    # ------------------------------------------------------------- views
    def views(self, log: dict) -> list[dict[str, Any]]:
        out, marks = [], list(MARKED)
        for i, env in enumerate(self._replay(log)):
            v = self._view(env, i, None, everything=True)
            if i == 0:
                v["marker"] = "Start"
            elif env.done:
                v["marker"] = "End"
            elif marks and v["year"] >= marks[0]:
                v["marker"] = f"Year {marks.pop(0)}"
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
        for start, kind in ((TARGET, "target"), (MORE, "more"), (LESS, "less"), (DONE, "done"), (CONTEST, "contest"), (HONOUR, "honour"), (WARM, "warm"), (PLANT, "plant"),
                            (ORDER, "order"), (PLACE, "place")):
            if a >= start:
                return {"index": a, "kind": kind, "n": a - start}
        raise ValueError(a)

    @staticmethod
    def _view(env: ChalkwaterEnv, step: int, seat: int | None, everything: bool = False) -> dict[str, Any]:
        g = env.game.view(0)
        who, seats = env.to_act(), []
        for p, q in enumerate(g["seats"]):
            known = everything or p == seat
            seats.append({
                **{k: q[k] for k in ("goods", "yields", "standing", "passed", "points", "tags", "built", "done", "used", "markers", "contests", "worth")},
                # how many cards are in hand is known, so all of this is
                "reached": q["reached"],
                "hand": q["hand"] if known else None, "hand_size": len(q["hand"]),
                "look": q["look"] if known else [], "look_size": len(q["look"]),
                "costs": q["costs"] if known else {},
            })
        doing = {"founder": "chooses a founder", "research": "does research", "work": "to move", "sale": "sells cards",
                 "last": "plants the last groves", "feed": "adds markers", "target": "chooses who loses goods", "pay": "pays for a card"}
        title = "Game over" if env.done else f"Year {g['year']} · {seat_label(who[0])} " + doing.get(g["phase"], f"places a {g['phase']}")
        return {
            "step": step, "over": env.done, "to_act": who, "title": title,
            **{k: g[k] for k in ("year", "first", "phase", "pay", "target", "acted", "gauges", "tiles", "honours", "contests", "contest_price", "deck", "leader")},
            "seats": seats,
            "events": ChalkwaterPlugin._events(env, seat, everything),
        }

    @staticmethod
    def _events(env: ChalkwaterEnv, seat: int | None, everything: bool = False) -> list[str]:
        if not env.events:
            n = env.spec.n_players
            return [f"{('One founder comes', 'Two founders come', 'Three founders come', 'Four founders come', 'Five founders come')[n - 1]} to the valley"]
        return event_texts(env.events[-1], seat, everything) + (["Game over"] if env.done else [])

    # ------------------------------------------------------------- the bot's odds
    @staticmethod
    def action_label(a: int) -> str:
        m = ChalkwaterPlugin._move(a)
        kind = m["kind"]
        if kind == "done":
            return "Done, or pass"
        if kind in ("less", "more"):
            return f"Pay with one {kind} stone or iron"
        if kind == "place":
            c = _sc.cells()[m["n"]]
            return f"Place it at {'ABCDEFGHI'[c[0]]}{c[1] + 1}"
        if kind == "target":
            return f"Take from the {('next player', 'second player on', 'third player on', 'fourth player on')[m['n']]}"
        if "n" in m:
            i = m["n"]
            return {"order": lambda: f"Order: {ORDERS[i].lower()}", "plant": lambda: "Turn seedlings into a grove",
                    "warm": lambda: "Turn heat into warmth", "honour": lambda: f"Claim the honour of {HONOURS[i]}",
                    "contest": lambda: f"Open the contest for {CONTESTS[i]}"}[kind]()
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
    def play_snapshot(self, env: ChalkwaterEnv) -> int:
        return len(env.history)                  # what a step did is in ``env.events``

    def play_context(self, env: ChalkwaterEnv, names: list[str]) -> dict[str, Any]:
        return self._context(names)

    def play_events(self, prev: int | None, env: ChalkwaterEnv, seat: int | None) -> list[str]:
        return self._events(env, seat)

    def play_view(self, env: ChalkwaterEnv, seat: int | None, prev: int | None, step: int) -> dict[str, Any]:
        v = self._view(env, step, seat, everything=env.done)
        v["you"] = seat
        if seat is not None and seat in env.to_act():
            v["legal"] = [self._move(a) for a in env.game.legal(0)]
        return v


PLUGIN = ChalkwaterPlugin()
