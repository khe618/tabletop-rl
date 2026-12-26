"""Carcassonne on the site: replays, play mode and the bot's odds (contracts:
``tabletop_rl/ui/plugins.py``; renderer: ``ui/static/games/carcassonne.js``).

A log is the seed and the actions, so everything shown is worked out by playing it again.
Nothing on the table is secret, so every seat and spectator gets the same view; the order
of the tiles still to come is never part of it.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import carcassonne_core as tc

from .env import KINDS, LOG_VERSION, PLAYER_COUNTS, CarcassonneEnv

TURNED = ("", ", turned right", ", upside down", ", turned left")
SIDES = ("north", "east", "south", "west")
WHERE = {"city": "in the city", "road": "on the road", "monastery": "at the monastery", "field": "in the field"}
CATEGORIES = tuple(tc.CATEGORIES)


def seat_label(p: int) -> str:
    return f"P{p + 1}"


def _count(n: int, what: str) -> str:
    return f"{n} {what}{'' if n == 1 else 's'}"


def spot(x: int, y: int) -> str:
    """A place by its distance from the first tile: "2 east, 1 north"."""
    parts = [f"{abs(v)} {names[v > 0]}" for v, names in ((x, ("west", "east")), (y, ("north", "south"))) if v]
    return ", ".join(parts)


def part_label(kind: int, turn: int, part: int) -> str:
    """A part of a turned tile, told apart from the others: "in the field (north-east)"."""
    g = KINDS[kind]["parts"][part]
    if sum(q["kind"] == g["kind"] for q in KINDS[kind]["parts"]) == 1:
        return WHERE[g["kind"]]
    if g["sides"]:
        sides = "-".join(SIDES[(s + turn) % 4] for s in g["sides"])
    else:                       # half side h starts at a corner: 0 and 7 are the north-west one
        corners = {((h + 1) // 2 % 4 + turn) % 4 for h in g["halves"]}
        names = ("north-west", "north-east", "south-east", "south-west")
        if len(corners) == 1:
            sides = names[min(corners)]
        elif len(corners) == 3:
            sides = f"all but the {names[({0, 1, 2, 3} - corners).pop()]}"
        elif len(corners) == 2:
            along = [SIDES[s] for s in range(4) if {s, (s + 1) % 4} == corners]
            sides = along[0] if along else "middle"
        else:
            sides = "all round"
    return f"{WHERE[g['kind']]} ({sides})"


class CarcassonnePlugin:
    name = "carcassonne"
    title = "Carcassonne"
    renderer = "games/carcassonne.js"
    stylesheet = "games/carcassonne.css"
    rules_page = "games/carcassonne_rules.html"
    about: dict[str, Any] = {
        "tagline": "Lay a tile, grow cities, roads and fields, and place your meeples where they will score.",
        "players": "3 players",
        "length": "72 tiles",
        "image": "/static/games/carcassonne.jpg",
        "tile": "/static/games/carcassonne_tile.jpg",
        "sample": "@samples/carcassonne/carcassonne-v1-agent-selfplay_seed14.json",     # scripts/make_play_sample.py
        "learned": ("It first copied a simple scripted player, then played about 100,000 games against itself "
                    "with three players. From there a bot for each other number of players played about 35,000 more. Before "
                    "it lays a tile, it follows its likeliest moves a round further a few times, guessing which tiles "
                    "come next."),
        "bot": {
            "name": "carcassonne-v1",
            "trained_games": 108600,
            "wins": [                   # without thinking ahead, one seat against two, 3 players
                {"vs": "planner bots", "rate": 0.863},
                {"vs": "greedy bots", "rate": 0.947},
                {"vs": "random bots", "rate": 1.0},
            ],
            "avg_score": 85.5,          # against planner bots
            "opp_avg_score": 66.2,
        },
        "credit": ("Carcassonne is a game by Klaus-Jürgen Wrede, published by Hans im Glück. This is an unofficial fan project "
                   "with its own artwork; the name and the game belong to their owners."),
    }

    # ------------------------------------------------------------- logs
    def matches(self, raw: dict) -> bool:
        return raw.get("game") == self.name

    def load_log(self, path: str | Path) -> dict:
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
        if not self.matches(raw) or raw.get("version") != LOG_VERSION:
            raise ValueError("not a Carcassonne log of this version")
        return raw

    def rename(self, raw: dict, names: list[str]) -> None:
        raw["players"] = list(names)

    @staticmethod
    def _names(log: dict) -> list[str]:
        return [f"{seat_label(p)} {n}" for p, n in enumerate(log["players"])]

    @staticmethod
    def _replay(log: dict):
        """The game before every step, then finished. Always the same env object."""
        env = CarcassonneEnv(n_players=len(log["players"]))
        env.reset(log["seed"])
        yield env
        for p, a in log["actions"]:
            env.step({int(p): int(a)})
            yield env

    @staticmethod
    def _placing(scores: list[dict]) -> list[int]:
        return sorted(range(len(scores)), key=lambda p: -scores[p]["total"])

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
        scores = env.score_breakdown()
        rows = [{"label": k.capitalize(), "values": [x[k] for x in scores]} for k in ("cities", "roads", "monasteries", "fields")]
        rows.append({"label": "Total", "values": [x["total"] for x in scores], "total": True})
        return {"players": self._names(log), "placing": self._placing(scores), "rows": rows}

    def context(self, log: dict) -> dict[str, Any]:
        return self._context(log["players"])

    @staticmethod
    def _context(names: list[str]) -> dict[str, Any]:
        return {"kinds": KINDS, "seats": [{"label": seat_label(p), "name": n} for p, n in enumerate(names)]}

    def reference(self) -> dict[str, Any]:
        return self._context(["?"] * max(PLAYER_COUNTS))

    # ------------------------------------------------------------- moves in words
    @staticmethod
    def _move(v: dict, a: int) -> dict[str, Any]:
        """An action in the renderer's terms."""
        if v["phase"] == "lay":
            return {"index": a, "kind": "lay", **v["places"][a]}
        return {"index": a, "kind": "settle", "part": a - 1 if a else None}

    @staticmethod
    def action_label(v: dict, a: int) -> str:
        if v["phase"] == "lay":
            q = v["places"][a]
            return f"Tile {spot(q['x'], q['y'])}{TURNED[q['turn']]}"
        if a == 0:
            return "Place no meeple"
        _, _, kind, turn = v["tiles"][-1]
        return f"Place a meeple {part_label(kind, turn, a - 1)}"

    @staticmethod
    def event_text(e: dict, v: dict, where: bool = False) -> str:
        """``where``: with the place, for the game log, which has no board."""
        if e["what"] == "aside":
            return "A tile that fits nowhere was set aside"
        x, y, kind, turn = v["tiles"][e["tile"]]
        if e["what"] == "laid":
            return "laid a tile" + (f" {spot(x, y)}" if where else "")
        if e["what"] == "settled":
            return f"placed a meeple {part_label(kind, turn, e['part'])}"
        what = {"city": "a city", "road": "a road", "monastery": "a monastery", "field": "a field"}[e["kind"]]
        return f"scored {_count(e['points'], 'point')} for {what}{' at the end' if e['end'] else ''}"

    # ------------------------------------------------------------- views
    def views(self, log: dict) -> list[dict[str, Any]]:
        out, marks = [], {48: "48 tiles left", 24: "24 tiles left", 8: "8 tiles left"}
        for i, env in enumerate(self._replay(log)):
            v = self._view(env, i)
            if i == 0:
                v["marker"] = "Start"
            elif env.done:
                v["marker"] = "End"
            else:
                for at in [m for m in marks if v["left"] <= m]:
                    v["marker"] = marks.pop(at)
            if i < len(log["actions"]):
                p, a = log["actions"][i]
                v["next"] = {str(p): self._move(env.view(), int(a))}
            out.append(v)
        return out

    def _view(self, env: CarcassonneEnv, step: int) -> dict[str, Any]:
        s = env.view()
        v = {k: x for k, x in s.items() if k not in ("places", "parts", "events")}
        who = seat_label(s["turn"])
        v |= {
            "step": step, "to_act": env.to_act(), "events": self._events(env),
            "happened": env.events[-1] if env.events else [],
            "title": "Game over" if env.done else f"{who} {'lays a tile' if s['phase'] == 'lay' else 'may place a meeple'}",
        }
        for p, q in enumerate(v["players"]):
            did = env.recent(p)
            # the laid tile is marked on the map: told only if there's nothing else
            told = [e for e in did if not e.get("end")]
            q["recent"] = [self.event_text(e, s) for e in [e for e in told if e["what"] != "laid"] or told]
            if env.done and (late := sum(e["points"] for e in did if e.get("end"))):
                q["recent"].append(f"scored {_count(late, 'point')} at the end")
        return v

    def _events(self, env: CarcassonneEnv, where: bool = False) -> list[str]:
        if not env.events:
            return ["The first tile is on the table"]
        v = env.view()
        out = [f"{seat_label(e['seat'])} {self.event_text(e, v, where)}" if "seat" in e else self.event_text(e, v, where)
               for e in env.events[-1] if not (e.get("end") and e["points"] == 0)]
        if not env.events[-1]:
            out = [f"{seat_label(env.history[-1][0])} placed no meeple"]
        return out + (["Game over"] if env.done else [])

    # ------------------------------------------------------------- the bot's odds
    def annotations(self, log: dict) -> dict[int, list[dict[str, Any]]]:
        notes = log.get("annotations") or {}
        out: dict[int, list[dict[str, Any]]] = {}
        if not notes:
            return out
        for i, env in enumerate(self._replay(log)):
            per = notes.get(str(i))
            if not per or i >= len(log["actions"]):
                continue
            v, (seat, chosen) = env.view(), log["actions"][i]
            rows = []
            for p, ann in sorted((int(p), a) for p, a in per.items()):
                moves = [{**self._move(v, int(k)), "label": self.action_label(v, int(k)), "action": int(k), "p": float(q),
                          "chosen": p == seat and int(k) == chosen} for k, q in ann.get("probs", {}).items()]
                moves.sort(key=lambda m: -m["p"])
                row: dict[str, Any] = {"player": seat_label(p), "seat": p, "moves": moves}
                if ann.get("value") is not None:
                    row["value"] = float(ann["value"])
                rows.append(row)
            out[i] = rows
        return out

    # ------------------------------------------------------------- play mode
    def play_snapshot(self, env: CarcassonneEnv) -> dict[str, Any]:
        return self._view(env, len(env.history))         # nothing is hidden: everybody's view

    def play_context(self, env: CarcassonneEnv, names: list[str]) -> dict[str, Any]:
        return self._context(names)

    def play_events(self, prev: dict | None, env: CarcassonneEnv, seat: int | None) -> list[str]:
        return self._events(env, where=True)

    def play_view(self, env: CarcassonneEnv, seat: int | None, prev: dict | None, step: int) -> dict[str, Any]:
        v = self._view(env, step)
        v["you"] = seat
        if seat is not None and seat in env.to_act():
            v["legal"] = [self._move(env.view(), a) for a in env.game.legal()]
        return v

    def play_past_view(self, snap: dict, seat: int | None, prev: dict | None, step: int) -> dict[str, Any]:
        return {**snap, "step": step, "you": seat}


PLUGIN = CarcassonnePlugin()
