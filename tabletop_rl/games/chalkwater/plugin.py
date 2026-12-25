"""Chalkwater on the site: replays, play mode and the bot's odds (contracts:
``tabletop_rl/ui/plugins.py``; renderer: ``ui/static/games/chalkwater.js``).

A log is the seed and the actions, so everything shown is worked out by playing it again.
While a game is on, a seat isn't shown the other's hand, what the other looks at, or which
cards the other kept or drew. A finished game shows both hands.
"""

from __future__ import annotations

import json
from itertools import groupby
from pathlib import Path
from typing import Any, Iterable

import chalkwater_core as _sc

from .env import CARDS, KEEP, LOG_VERSION, N_PLAYERS, PASS, SELL, SWAPS, TRADE, USE, WORK, ChalkwaterEnv

NAMES = [c["name"] for c in CARDS]
GOODS, TRACKS, SEASONS = _sc.GOODS, _sc.TRACKS, _sc.SEASONS
MARKED = (3, 5, 7, 9)     # seasons a replay can jump to


def seat_label(p: int) -> str:
    return f"P{p + 1}"


def listed(parts: Iterable[str]) -> str:
    parts = list(parts)
    return " and ".join([", ".join(parts[:-1]), parts[-1]] if len(parts) > 1 else parts)


def event_texts(events: list[tuple], seat: int | None, everything: bool = False) -> list[str]:
    """What the events of a step look like to a seat (None: to a spectator)."""
    out = []
    for (what, p), same in groupby(events, key=lambda e: e[:2]):
        same = list(same)
        x, n = same[0][3], sum(e[4] for e in same)
        names = [NAMES[e[2]] for e in same if e[2] is not None]
        shown = everything or p == seat or not any(e[5] for e in same)
        goods = lambda: listed(f"{sum(e[4] for e in same if e[3] == g)} {GOODS[g]}" for g in sorted({e[3] for e in same}))   # noqa: E731
        text = {
            "season": lambda: f"starts season {n}",
            "keep": lambda: f"kept {listed(names) if shown else 'a card'}",
            "reject": lambda: f"discarded {listed(names)}",
            "build": lambda: f"built {names[0]}",
            "hire": lambda: f"built {names[0]} from the board",
            "use": lambda: f"used {names[0]}",
            "sell": lambda: f"sold {names[0]} for {n} stone",
            "work": lambda: f"paid {n} {GOODS[x]}",
            "raise": lambda: "raised " + listed(f"the {TRACKS[e[3]]} to {e[4]}" for e in same),
            "get": lambda: f"got {goods()}",
            "yield": lambda: f"gets {goods()} more every season",
            "points": lambda: f"finished the {TRACKS[x]}: {n} points",
            "draw": lambda: f"drew {listed(names) if shown else ('a card' if len(names) == 1 else f'{len(names)} cards')}",
            "mark": lambda: f"added a {CARDS[same[0][2]]['marker'][0]}",
            "swap": lambda: f"swapped 2 {GOODS[SWAPS[x][0]]} for 1 {GOODS[SWAPS[x][1]]}",
            "pass": lambda: "passed for the season",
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
        "tagline": "Bring an abandoned chalk quarry back to life: build the machinery, fill the pond, and get the otters to move in.",
        "players": "2 players",
        "length": "about 9 seasons",
        "credit": "Chalkwater is an original engine-building card game, with its own cards, rules, name and artwork, made for this site.",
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
        env = ChalkwaterEnv()
        env.reset(log["seed"])
        yield env
        for p, a in log["actions"]:
            env.step({int(p): int(a)})
            yield env

    @staticmethod
    def _placing(scores: list[dict]) -> list[int]:
        return sorted(range(N_PLAYERS), key=lambda p: (-scores[p]["total"], -scores[p]["built"], -p))

    def meta(self, log: dict) -> dict[str, Any]:
        names, winner = self._names(log), None
        if log.get("final"):
            best = self._placing(log["final"])[0]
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
        return {"players": self._names(log), "placing": self._placing(x), "rows": [
            row("Steps raised", "steps"), row("Tracks finished", "tops"), row("Points on cards", "cards"),
            row("Markers on cards", "markers"), row("Sets of cards", "sets"), {**row("Total", "total"), "total": True},
            row("Cards built (more wins a tie)", "built"),
        ]}

    def context(self, log: dict) -> dict[str, Any]:
        return self._context(log["players"])

    @staticmethod
    def _context(names: list[str]) -> dict[str, Any]:
        return {"cards": CARDS, "seasons": SEASONS, "top": _sc.TOP, "extra": _sc.EXTRA, "work": _sc.WORK_COST,
                "goods": GOODS, "tracks": TRACKS, "tags": _sc.TAGS,
                "seats": [{"label": seat_label(p), "name": n} for p, n in enumerate(names)]}

    def reference(self) -> dict[str, Any]:
        return self._context(["?"] * N_PLAYERS)

    # ------------------------------------------------------------- views
    def views(self, log: dict) -> list[dict[str, Any]]:
        out, marks = [], list(MARKED)
        for i, env in enumerate(self._replay(log)):
            v = self._view(env, i, None, everything=True)
            if i == 0:
                v["marker"] = "Start"
            elif env.done:
                v["marker"] = "End"
            elif marks and v["season"] >= marks[0]:
                v["marker"] = f"Season {marks.pop(0)}"
            if i < len(log["actions"]):
                p, a = log["actions"][i]
                v["next"] = {str(p): self._move(int(a))}
            out.append(v)
        return out

    @staticmethod
    def _move(a: int) -> dict[str, Any]:
        """An action in the renderer's terms."""
        if a == PASS:
            return {"index": a, "kind": "pass"}
        if a >= TRADE:
            return {"index": a, "kind": "swap", "goods": list(SWAPS[a - TRADE])}
        if a >= WORK:
            return {"index": a, "kind": "work", "track": a - WORK}
        kind = "build" if a < USE else "use" if a < SELL else "sell" if a < KEEP else "keep"
        return {"index": a, "kind": kind, "card": a % len(CARDS)}

    @staticmethod
    def _view(env: ChalkwaterEnv, step: int, seat: int | None, everything: bool = False) -> dict[str, Any]:
        g = env.game.view(0)
        who, seats = env.to_act(), []
        for p, q in enumerate(g["seats"]):
            known = everything or p == seat
            board = set(g["board"])
            seats.append({
                **{k: q[k] for k in ("goods", "yields", "steps", "passed", "points", "tags", "built", "used", "markers")},
                "hand": q["hand"] if known else None, "hand_size": len(q["hand"]),
                "look": q["look"] if known else [], "look_size": len(q["look"]),
                # another seat's prices are known only for the board
                "costs": {k: c for k, c in q["costs"].items() if known or k in board},
            })
        title = "Game over" if env.done else (f"Season {g['season']} · {seat_label(who[0])} "
                                              + ("makes plans" if g["keep"] else "to move"))
        return {
            "step": step, "over": env.done, "to_act": who, "title": title,
            **{k: g[k] for k in ("season", "first", "keep", "tracks", "board", "deck", "discard", "leader")},
            "seats": seats,
            "events": ChalkwaterPlugin._events(env, seat, everything),
        }

    @staticmethod
    def _events(env: ChalkwaterEnv, seat: int | None, everything: bool = False) -> list[str]:
        if not env.events:
            return ["The quarry gates open"]
        return event_texts(env.events[-1], seat, everything) + (["Game over"] if env.done else [])

    # ------------------------------------------------------------- the bot's odds
    @staticmethod
    def action_label(a: int) -> str:
        m = ChalkwaterPlugin._move(a)
        kind = m["kind"]
        if kind == "pass":
            return "Pass for the season"
        if kind == "swap":
            return f"Swap 2 {GOODS[m['goods'][0]]} for 1 {GOODS[m['goods'][1]]}"
        if kind == "work":
            return f"Raise the {TRACKS[m['track']]}"
        return f"{kind.capitalize()} {NAMES[m['card']]}"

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
