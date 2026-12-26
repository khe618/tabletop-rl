"""Azul on the site: replays, play mode and the bot's odds (contracts:
``tabletop_rl/ui/plugins.py``; renderer: ``ui/static/games/azul.js``).

A log is the seed and the actions, so everything shown is worked out by playing it again.
Nothing on the table is secret, so everyone gets the same view; only the legal moves are a
seat's own.

The engine keeps factories in a fixed order that says something about their content. The site
shuffles them (``_order``), and all texts number them as they are shown.
"""

from __future__ import annotations

import json
import random
from pathlib import Path
from typing import Any

import azul_core as _ac

from .env import CENTER, COLORS, LOG_VERSION, N_COLORS, TO_FLOOR, AzulEnv, action_parts

ROW_BONUS, COLUMN_BONUS, COLOR_BONUS = _ac.BONUS


def seat_label(p: int) -> str:
    return f"P{p + 1}"


def _order(env: AzulEnv, round_: int) -> list[int]:
    """The engine's factories (from 0) in the order they are shown."""
    n = env.spec.action_dim // 30 - 1
    return random.Random(f"{env.seed}/{round_}").sample(range(n), n)


def source_name(order: list[int], source: int) -> str:
    return "the center" if source == CENTER else f"factory {order.index(source - 1) + 1}"


def many(n: int, what: str) -> str:
    return f"{n} {what}{'' if n == 1 else 's'}"


def event_text(e: dict, order: list[int]) -> str:
    k = e["kind"]
    if k == "take":
        text = f"took {e['n']} {COLORS[e['color']]} from {source_name(order, e['source'])}"
        text += " to the floor" if e["line"] == TO_FLOOR else f" to line {e['line'] + 1}"
        if e["line"] != TO_FLOOR and e["fallen"]:
            text += f", {e['fallen']} fell to the floor"
        return text + (", and starts the next round" if e["marker"] else "")
    if k == "place":
        return f"put a {COLORS[e['color']]} tile in row {e['row'] + 1} (+{e['points']})"
    if k == "floor":
        return f"lost {many(e['lost'], 'point')} for the floor line"
    if k == "bonus":
        parts = [f"{many(e[key], name)} (+{e[key] * worth})" for key, name, worth in (
            ("rows", "full row", ROW_BONUS), ("columns", "full column", COLUMN_BONUS),
            ("colors", "full color", COLOR_BONUS)) if e[key]]
        return "has " + ", ".join(parts)
    raise ValueError(k)


class AzulPlugin:
    name = "azul"
    title = "Azul"
    renderer = "games/azul.js"
    stylesheet = "games/azul.css"
    rules_page = "games/azul_rules.html"
    about: dict[str, Any] = {
        "tagline": "Take tiles from the factories, fill your lines, and build the wall that scores the most.",
        "players": "2–4 players",
        "length": "usually 5 rounds",
        "image": "/static/games/azul.jpg",
        "tile": "/static/games/azul_tile.jpg",
        "sample": "@samples/azul/azul-v3-agent-selfplay_seed8.json",     # scripts/make_play_sample.py
        "learned": ("It began knowing only the rules and played about 2 million games against itself, thinking ahead in "
                    "each and learning from what it found. Before each move it looks at up to 3,200 ways the rest of the "
                    "round could go. The next round's tiles can't be known, so a second, smaller network learned only to "
                    "judge the table between two rounds. Games for three and four have bots of their own, which "
                    "learned the same way."),
        "bot": {     # with two players, thinking ahead as on the site, 400 games against each
            "name": "azul-v3",
            "trained_games": 1969152,
            "wins": [
                {"vs": "planner bots", "rate": 1.0},
                {"vs": "simple bots", "rate": 1.0},
                {"vs": "random bots", "rate": 1.0},
            ],
            "avg_score": 70.2,          # against planner bots
            "opp_avg_score": 33.1,
        },
        "credit": ("Azul is a game by Michael Kiesling, published by Next Move Games. This is an unofficial fan project "
                   "with its own artwork; the name and the game belong to their owners."),
        "official_rules": "https://cdn.svc.asmodee.net/production-nextmove/uploads/sites/4/2024/06/EN-Azul-Mini-Rule-Book_LOW_RES.pdf",
    }

    # ------------------------------------------------------------- logs
    def matches(self, raw: dict) -> bool:
        return raw.get("game") == self.name

    def load_log(self, path: str | Path) -> dict:
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
        if not self.matches(raw) or raw.get("version") != LOG_VERSION:
            raise ValueError("not an Azul log of this version")
        return raw

    def rename(self, raw: dict, names: list[str]) -> None:
        raw["players"] = list(names)

    @staticmethod
    def _names(log: dict) -> list[str]:
        return [f"{seat_label(p)} {n}" for p, n in enumerate(log["players"])]

    @staticmethod
    def _replay(log: dict):
        """The game before every step, then finished. Always the same env object."""
        env = AzulEnv(n_players=len(log["players"]))
        env.reset(log["seed"])
        yield env
        for p, a in log["actions"]:
            env.step({int(p): int(a)})
            yield env

    @staticmethod
    def _placing(scores: list[dict]) -> list[int]:
        return sorted(range(len(scores)), key=lambda p: (-scores[p]["total"], -scores[p]["full_rows"]))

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
        row = lambda label, k: {"label": label, "values": [s[k] for s in x]}   # noqa: E731
        return {"players": self._names(log), "placing": self._placing(x), "rows": [
            row("Tiles", "tiles"), row("Floor line", "floor"), row("Full rows", "rows"),
            row("Full columns", "columns"), row("Full colors", "colors"),
            {**row("Total", "total"), "total": True},
            row("Number of full rows (more wins a tie)", "full_rows"),
        ]}

    def context(self, log: dict) -> dict[str, Any]:
        return self._context(log["players"])

    @staticmethod
    def _context(names: list[str]) -> dict[str, Any]:
        return {"colors": list(COLORS), "floor": list(_ac.FLOOR_COSTS), "marker": _ac.MARKER,
                "bonus": {"row": ROW_BONUS, "column": COLUMN_BONUS, "color": COLOR_BONUS},
                "seats": [{"label": seat_label(p), "name": n} for p, n in enumerate(names)]}

    def reference(self) -> dict[str, Any]:
        return self._context(["?"] * 2)

    # ------------------------------------------------------------- views
    def views(self, log: dict) -> list[dict[str, Any]]:
        out, round_ = [], 0
        for i, env in enumerate(self._replay(log)):
            v = self._view(env, i)
            if env.done:
                v["marker"] = "End"
            elif v["round"] != round_:
                round_ = v["round"]
                v["marker"] = f"Round {round_}"
            if i < len(log["actions"]):
                p, a = log["actions"][i]
                v["next"] = {str(p): self._move(int(a), _order(env, round_))}
            out.append(v)
        return out

    @staticmethod
    def _move(a: int, order: list[int]) -> dict[str, int]:
        """An action in the renderer's terms: ``source`` 0 is the center, then the factories as shown."""
        source, color, line = action_parts(a)
        return {"index": a, "source": source and order.index(source - 1) + 1, "color": color, "line": line}

    def _view(self, env: AzulEnv, step: int) -> dict[str, Any]:
        g = env.game.view()
        order = _order(env, g["round"])
        who = env.to_act()
        return {
            "step": step, "round": g["round"], "over": env.done, "to_act": who,
            "title": "Game over" if env.done else f"Round {g['round']} · {seat_label(who[0])} to play",
            "center": g["center"], "factories": [g["factories"][i] for i in order], "marker_here": g["marker"],
            "bag": g["bag"], "lid": g["lid"], "starts_next": None if g["marker"] else g["next"],
            "players": [{**q, **x} for q, x in zip(g["players"], self._recent(env))],
            "events": self._events(env), "happened": self._happened(env),
        }

    @staticmethod
    def _recent(env: AzulEnv) -> list[dict[str, Any]]:
        """Per seat: its latest move of this round in words, and what the end of the last round
        brought it (``tally``: points for tiles, floor costs, the places filled)."""
        out: list[dict[str, Any]] = [{"recent": "", "tally": None} for _ in range(env.spec.n_players)]
        for step in reversed(env.events):
            e = step[0]
            if len(step) > 1:                      # this move ended a round
                for x in out:
                    x["tally"] = {"placed": [], "points": 0, "floor": 0}
                for e in step[1:]:
                    if e["kind"] == "place":
                        t = out[e["p"]]["tally"]
                        t["placed"].append([e["row"], (e["row"] + e["color"]) % N_COLORS])
                        t["points"] += e["points"]
                    elif e["kind"] == "floor":
                        out[e["p"]]["tally"]["floor"] = e["lost"]
                break
            if not out[e["p"]]["recent"]:
                out[e["p"]]["recent"] = event_text(e, _order(env, env.game.round))
        return out

    @staticmethod
    def _events(env: AzulEnv) -> list[str]:
        if not env.events:
            return ["The factories are filled for round 1"]
        step, now = env.events[-1], env.game.round
        dealt = step[-1]["kind"] == "deal"
        order = _order(env, now - dealt)           # the move was made in the round before
        out = [f"{seat_label(e['p'])} {event_text(e, order)}" for e in step if e["kind"] != "deal"]
        return out + ([f"The factories are filled for round {now}"] if dealt else []) + (["Game over"] if env.done else [])

    @staticmethod
    def _happened(env: AzulEnv) -> list[dict[str, Any]]:
        """The last step's events for the table to show; a source is a place as in ``_move``."""
        step = env.events[-1] if env.events else []
        order = _order(env, env.game.round - any(e["kind"] == "deal" for e in step))
        return [{**e, "source": e["source"] and order.index(e["source"] - 1) + 1} if e["kind"] == "take" else e for e in step]

    # ------------------------------------------------------------- the bot's odds
    @staticmethod
    def action_label(env: AzulEnv, a: int) -> str:
        source, color, line = action_parts(a)
        g = env.game.view()
        n = ([g["center"]] + g["factories"])[source][color]
        where = "floor" if line == TO_FLOOR else f"line {line + 1}"
        place = source_name(_order(env, g["round"]), source).removeprefix("the ")
        return f"{n} {COLORS[color]}, {place} to {where}"

    def annotations(self, log: dict) -> dict[int, list[dict[str, Any]]]:
        notes = log.get("annotations") or {}
        out: dict[int, list[dict[str, Any]]] = {}
        if not notes:
            return out
        for i, env in enumerate(self._replay(log)):
            per = notes.get(str(i))
            if not per or i >= len(log["actions"]):
                continue
            chosen = {int(log["actions"][i][0]): int(log["actions"][i][1])}
            rows = []
            for p, ann in sorted((int(p), a) for p, a in per.items()):
                moves = [{"label": self.action_label(env, int(k)), "action": int(k), "p": float(q),
                          "chosen": int(k) == chosen.get(p)} for k, q in ann.get("probs", {}).items()]
                moves.sort(key=lambda m: -m["p"])
                row: dict[str, Any] = {"player": seat_label(p), "seat": p, "moves": moves}
                if ann.get("value") is not None:
                    row["value"] = float(ann["value"])
                rows.append(row)
            out[i] = rows
        return out

    # ------------------------------------------------------------- play mode
    def play_snapshot(self, env: AzulEnv) -> dict[str, Any]:
        return self._view(env, len(env.history))         # nothing is hidden: everybody's view

    def play_context(self, env: AzulEnv, names: list[str]) -> dict[str, Any]:
        return self._context(names)

    def play_events(self, prev: dict | None, env: AzulEnv, seat: int | None) -> list[str]:
        return self._events(env)

    def play_view(self, env: AzulEnv, seat: int | None, prev: dict | None, step: int) -> dict[str, Any]:
        v = self._view(env, step)
        v["you"] = seat
        if seat is not None and seat in env.to_act():
            order = _order(env, v["round"])
            v["legal"] = [self._move(a, order) for a in env.game.legal()]
        return v

    def play_past_view(self, snap: dict, seat: int | None, prev: dict | None, step: int) -> dict[str, Any]:
        return {**snap, "step": step, "you": seat}


PLUGIN = AzulPlugin()
