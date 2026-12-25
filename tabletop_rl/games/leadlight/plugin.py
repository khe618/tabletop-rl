"""Leadlight on the site: replays, play mode and the bot's odds (contracts:
``tabletop_rl/ui/plugins.py``; renderer: ``ui/static/games/leadlight.js``).

A log is the seed and the actions, so everything shown is worked out by playing it again.
Nothing on the table is secret, so everyone gets the same view; only the legal moves are a
seat's own.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import leadlight_core as _lc

from .env import FIRST_PLACE, JEWEL, LOG_VERSION, N_PLAYERS, PIECES, PLACES, WAIT, LeadlightEnv

NAMES = ("pair", "short bar", "small corner", "small corner", "bar of four", "square", "small tee", "hook", "hook",
         "zigzag", "zigzag", "bar of five", "boot", "cup", "tee", "cross", "long hook", "branch", "long zigzag",
         "stairs", "bench", "hat", "raft", "swan", "trough", "goblet", "tall tee", "dagger", "ribbon", "wings",
         "tall cross", "ladder", "lantern", "jewel")
SQUARE, SQUARE_POINTS = _lc.SQUARE
COLUMNS = "ABCDEFGHI"
HOURS = (13, 26, 40)      # a replay's marks, by the marker that is further back


def seat_label(p: int) -> str:
    return f"P{p + 1}"


def many(n: int, what: str) -> str:
    return f"{n} {what}{'' if n == 1 else 's'}"


def runs(cells: list[int]) -> str:
    """The cells in words, "C4-E4, D5": along rows or columns, whichever is shorter."""
    def of(key, other):
        out: list[list[tuple[int, int]]] = []
        for x in sorted((divmod(c, _lc.SIDE) for c in cells), key=lambda x: (x[key], x[other])):
            last = out[-1][-1] if out else None
            if last and last[key] == x[key] and last[other] + 1 == x[other]:
                out[-1].append(x)
            else:
                out.append([x])
        name = lambda x: f"{COLUMNS[x[1]]}{x[0] + 1}"  # noqa: E731
        return [name(r[0]) if len(r) == 1 else f"{name(r[0])}-{name(r[-1])}" for r in out]
    return ", ".join(min(of(0, 1), of(1, 0), key=len))


def event_text(e: dict) -> str:
    k = e["kind"]
    if k == "wait":
        return f"waited {many(e['hours'], 'hour')} for {many(e['hours'], 'coin')}"
    if k == "buy":
        g = PIECES[e["pane"]]
        return f"bought the {NAMES[e['pane']]} for {many(g['cost'], 'coin')}"
    if k == "place":
        return f"placed the {NAMES[e['piece']]} on {runs(e['cells'])}"
    if k == "bell":
        return f"got {many(e['coins'], 'coin')} at a bell"
    if k == "jewel":
        return "won a jewel" + (", with no room for it" if e["lost"] else "")
    if k == "square":
        return f"filled a {SQUARE} by {SQUARE} square (+{SQUARE_POINTS})"
    if k == "end":
        return "finished the day"
    raise ValueError(k)


class LeadlightPlugin:
    name = "leadlight"
    title = "Leadlight"
    renderer = "games/leadlight.js"
    stylesheet = "games/leadlight.css"
    rules_page = "games/leadlight_rules.html"
    about: dict[str, Any] = {
        "tagline": "Buy odd-shaped panes of colored glass and fill your window before the day is over.",
        "players": "2 players",
        "length": "about 20 turns each",
        "image": "/static/games/leadlight.jpg",
        "sample": "@samples/leadlight/leadlight-v1-agent-selfplay_seed8.json",      # scripts/make_play_sample.py
        "learned": ("It started from random moves and learned only by playing against itself. Before each move it "
                    "thinks ahead, following the likeliest moves of both players."),
        "bot": {
            "name": "leadlight-v1",
            "trained_games": 431100,
            "wins": [                   # without thinking ahead
                {"vs": "planner bots", "rate": 0.976},
                {"vs": "simple bots", "rate": 0.995},
                {"vs": "random bots", "rate": 1.0},
            ],
            "avg_score": 33.0,          # against planner bots
            "opp_avg_score": 5.1,
        },
        "credit": ("Leadlight is an original game with its own name, theme, artwork and wording, built on the rules of "
                   "Patchwork by Uwe Rosenberg. It is not connected with that game's publishers."),
    }

    # ------------------------------------------------------------- logs
    def matches(self, raw: dict) -> bool:
        return raw.get("game") == self.name

    def load_log(self, path: str | Path) -> dict:
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
        if not self.matches(raw) or raw.get("version") != LOG_VERSION:
            raise ValueError("not a Leadlight log of this version")
        return raw

    def rename(self, raw: dict, names: list[str]) -> None:
        raw["players"] = list(names)

    @staticmethod
    def _names(log: dict) -> list[str]:
        return [f"{seat_label(p)} {n}" for p, n in enumerate(log["players"])]

    @staticmethod
    def _replay(log: dict):
        """The game before every step, then finished. Always the same env object."""
        env = LeadlightEnv()
        env.reset(log["seed"])
        yield env
        for p, a in log["actions"]:
            env.step({int(p): int(a)})
            yield env

    @staticmethod
    def _placing(scores: list[dict]) -> list[int]:
        return sorted(range(N_PLAYERS), key=lambda p: (-scores[p]["total"], not scores[p]["first"]))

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
            row("Coins", "coins"), row(f"{SQUARE} by {SQUARE} square", "square"), row("Open cells", "open"),
            {**row("Total", "total"), "total": True},
            row("Finished the day first (wins a tie)", "first"),
        ]}

    def context(self, log: dict) -> dict[str, Any]:
        return self._context(log["players"])

    @staticmethod
    def _context(names: list[str]) -> dict[str, Any]:
        return {"pieces": [{"name": n, **g} for n, g in zip(NAMES, PIECES)], "jewel": JEWEL, "side": _lc.SIDE,
                "end": _lc.END, "bells": _lc.BELLS, "jewels": _lc.JEWELS, "square": [SQUARE, SQUARE_POINTS],
                "open_cost": _lc.OPEN_COST,
                "seats": [{"label": seat_label(p), "name": n} for p, n in enumerate(names)]}

    def reference(self) -> dict[str, Any]:
        return self._context(["?"] * N_PLAYERS)

    # ------------------------------------------------------------- views
    def views(self, log: dict) -> list[dict[str, Any]]:
        out, marks = [], list(HOURS)
        for i, env in enumerate(self._replay(log)):
            v = self._view(env, i)
            behind = min(q["hour"] for q in v["players"])
            if i == 0:
                v["marker"] = "Start"
            elif env.done:
                v["marker"] = "End"
            elif marks and behind >= marks[0]:
                v["marker"] = f"Hour {marks.pop(0)}"
            if i < len(log["actions"]):
                p, a = log["actions"][i]
                v["next"] = {str(p): self._move(env, int(a))}
            out.append(v)
        return out

    @staticmethod
    def _move(env: LeadlightEnv, a: int, view: dict | None = None) -> dict[str, Any]:
        """An action in the renderer's terms."""
        if a == WAIT:
            return {"index": a, "kind": "wait"}
        view = view or env.game.view()
        if a < FIRST_PLACE:
            return {"index": a, "kind": "buy", "slot": a - 1}
        return {"index": a, "kind": "place", "piece": view["hand"], "cells": PLACES[view["hand"]][a - FIRST_PLACE]}

    @staticmethod
    def _view(env: LeadlightEnv, step: int) -> dict[str, Any]:
        g = env.game.view()
        glass: list[list] = [[], []]             # per window, in the order of placing
        recent: list[list[str]] = [[], []]       # what a seat did since the other last moved
        fresh, last = [0, 0], None               # and how many pieces it placed
        for e in (e for events in env.events for e in events):
            p = e["p"]
            if p != last:
                recent[p], fresh[p], last = [], 0, p
            if e["kind"] == "place":
                glass[p].append([e["piece"], e["cells"]])
                fresh[p] += 1
            else:
                recent[p].append(event_text(e))
        who = env.to_act()
        if env.done:
            title = "Game over"
        elif g["hand"] is not None:
            title = f"{seat_label(who[0])} places the {NAMES[g['hand']]}"
        else:
            title = f"Hour {g['players'][who[0]]['hour']} · {seat_label(who[0])} to play"
        return {
            "step": step, "over": env.done, "to_act": who, "title": title,
            **{k: g[k] for k in ("rack", "hand", "jewels", "square", "first")},
            "players": [{**{k: x for k, x in q.items() if k != "filled"}, "glass": s, "recent": r, "fresh": n}
                        for q, s, r, n in zip(g["players"], glass, recent, fresh)],
            "events": LeadlightPlugin._events(env),
        }

    @staticmethod
    def _events(env: LeadlightEnv) -> list[str]:
        if not env.events:
            return ["The rack is full and the day begins"]
        out = [f"{seat_label(e['p'])} {event_text(e)}" for e in env.events[-1]]
        return out + (["Game over"] if env.done else [])

    # ------------------------------------------------------------- the bot's odds
    @staticmethod
    def action_label(view: dict, a: int) -> str:
        """``view``: the engine's (``env.game.view()``)."""
        if a == WAIT:
            me, other = (view["players"][p]["hour"] for p in (view["turn"], 1 - view["turn"]))
            hours = min(other + 1, _lc.END) - me
            return f"Wait {many(hours, 'hour')}"
        if a < FIRST_PLACE:
            k = view["rack"][a - 1]
            g = PIECES[k]
            return f"Buy the {NAMES[k]} ({many(g['cost'], 'coin')}, {many(g['time'], 'hour')})"
        return f"{NAMES[view['hand']].capitalize()} on {runs(PLACES[view['hand']][a - FIRST_PLACE])}"

    def annotations(self, log: dict) -> dict[int, list[dict[str, Any]]]:
        notes = log.get("annotations") or {}
        out: dict[int, list[dict[str, Any]]] = {}
        if not notes:
            return out
        for i, env in enumerate(self._replay(log)):
            per = notes.get(str(i))
            if not per or i >= len(log["actions"]):
                continue
            seat, played = (int(x) for x in log["actions"][i])
            view, rows = env.game.view(), []
            for p, ann in sorted((int(p), a) for p, a in per.items()):
                probs = {int(k): float(q) for k, q in ann.get("probs", {}).items()}
                if p == seat:
                    probs.setdefault(played, 0.0)        # only the likeliest places are kept
                moves = [{**self._move(env, a, view), "label": self.action_label(view, a), "action": a, "p": q,
                          "chosen": p == seat and a == played} for a, q in probs.items()]
                moves.sort(key=lambda m: -m["p"])
                row: dict[str, Any] = {"player": seat_label(p), "seat": p, "moves": moves}
                if ann.get("value") is not None:
                    row["value"] = float(ann["value"])
                rows.append(row)
            out[i] = rows
        return out

    # ------------------------------------------------------------- play mode
    def play_snapshot(self, env: LeadlightEnv) -> int:
        return len(env.history)                  # what a step did is in ``env.events``

    def play_context(self, env: LeadlightEnv, names: list[str]) -> dict[str, Any]:
        return self._context(names)

    def play_events(self, prev: int | None, env: LeadlightEnv, seat: int | None) -> list[str]:
        return self._events(env)

    def play_view(self, env: LeadlightEnv, seat: int | None, prev: int | None, step: int) -> dict[str, Any]:
        v = self._view(env, step)
        v["you"] = seat
        if seat is not None and seat in env.to_act():
            g = env.game.view()
            v["legal"] = [self._move(env, a, g) for a in env.game.legal()]
        return v


PLUGIN = LeadlightPlugin()
