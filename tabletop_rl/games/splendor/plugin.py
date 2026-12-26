"""Splendor on the site: replays, play mode and the bot's odds (contracts:
``tabletop_rl/ui/plugins.py``; renderer: ``ui/static/games/splendor.js``).

A log is the seed and the actions, so everything shown is worked out by playing it again. One
function builds every view; ``viewer`` says who is looking: ``ALL`` (replays, everything
open), a seat, or None (a spectator). The only secrets are the cards drawn from a deck into
someone's hand: others see their level. Cards reserved from the board stay known to all.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np

from . import engine as g
from .env import LOG_VERSION, N, SplendorEnv

ALL = -1


def seat_label(p: int) -> str:
    return f"P{p + 1}"


def _join(parts: list[str]) -> str:
    return " and ".join([", ".join(parts[:-1]), parts[-1]] if len(parts) > 1 else parts)


def card_name(card: int) -> str:
    c = g.CARDS[card]
    points = f", {c.points} point{'s' if c.points > 1 else ''}" if c.points else ""
    return f"{g.COLORS[c.color]} card (level {c.level + 1}{points})"


def card_offer(card: int) -> str:
    """A card on offer, told apart from any other: "red card (2 points; 3 white, 5 black)"."""
    c = g.CARDS[card]
    cost = ", ".join(f"{n} {g.COLORS[k]}" for k, n in enumerate(c.cost) if n)
    points = f"{c.points} point{'s' if c.points > 1 else ''}; " if c.points else ""
    return f"{g.COLORS[c.color]} card ({points}{cost})"


def noble_name(k: int) -> str:
    return "the noble for " + _join([f"{n} {g.COLORS[c]}" for c, n in enumerate(g.NOBLES[k]) if n])


def gems_text(gems: list[int]) -> str:
    """Token colors, as in ``take``: "2 red" or "white, blue and green"."""
    return f"2 {g.COLORS[gems[0]]}" if len(gems) == 2 and gems[0] == gems[1] else _join([g.COLORS[c] for c in gems])


def pay_text(pay: list[int]) -> str:
    return "for " + _join([f"{n} {g.TOKENS[c]}" for c, n in enumerate(pay) if n]) if any(pay) else "for free"


def action_label(s: g.State, p: int, a: int) -> str:
    if a < g.RESERVE:
        return "Take " + gems_text(list(g.TAKES[a]) if a < g.PAIR else [a - g.PAIR] * 2)
    if a < g.RESERVE_DECK:
        return f"Reserve the {card_offer(s.board[a - g.RESERVE])}"
    if a < g.BUY:
        return f"Reserve from the level {a - g.RESERVE_DECK + 1} deck"
    if a < g.GIVE:
        more = a >= g.BUY_CHOOSE
        place = a - (g.BUY_CHOOSE if more else g.BUY)
        return (f"Buy the {'reserved ' if place >= g.N_BOARD else ''}{card_offer(s.card_at(p, place))}"
                + (", paying with more gold" if more else ""))
    if a < g.VISIT:
        return f"Give back {g.TOKENS[a - g.GIVE]}"
    if a < g.SWAP:
        return f"Take {noble_name(s.nobles[a - g.VISIT])}"
    if a < g.PAID:
        return f"Pay gold in place of {g.COLORS[a - g.SWAP]}"
    return "Pay" if a == g.PAID else "Pass"


def _sees(viewer: int | None, p: int) -> bool:
    return viewer in (ALL, p)


def event_text(e: dict, viewer: int | None) -> str:
    k = e["kind"]
    if k == "take":
        return "took " + gems_text(e["gems"])
    if k == "reserve":
        what = (f"the {card_name(e['card'])}" if e["seen"] or _sees(viewer, e["p"])
                else f"a level {g.CARDS[e['card']].level + 1} card") + ("" if e["seen"] else " from the deck")
        return f"reserved {what}" + (" and took a gold" if e["gold"] else "")
    if k == "buy":
        return f"bought {'their reserved' if e['reserved'] else 'the'} {card_name(e['card'])} " + pay_text(e['pay'])
    if k == "give":
        return f"gave back {g.TOKENS[e['token']]}"
    if k == "noble":
        return f"was visited by {noble_name(e['noble'])} (+{g.NOBLE_POINTS})"
    if k == "last_round":
        return f"has {g.GOAL} points: this is the last round"
    return "had to pass"


class SplendorPlugin:
    name = "splendor"
    title = "Splendor"
    renderer = "games/splendor.js"
    stylesheet = "games/splendor.css"
    rules_page = "games/splendor_rules.html"
    # The bot's numbers are with its thinking ahead, from `python -m tabletop_rl.rl.search --game splendor
    # --a models/splendor-v2/latest.npz --a-sims 16 --a-horizon 3 --a-eta 40 --a-top 10
    # --a-min-prob 0.003 --b planner --games 1800`
    # on 2026-12-25; refresh them, and the sample, when the model changes.
    # They are for three players; docs/experiments/splendor-13-two-and-four-players.md has the others.
    about: dict[str, Any] = {
        "tagline": "Collect gems and buy cards that make the next ones cheaper. The first to 15 points ends the game.",
        "players": "3 players",
        "length": "about 25 to 30 turns each",
        "image": "/static/games/splendor.jpg",
        "sample": "@samples/splendor/splendor-v2-agent-selfplay_seed19.json",     # scripts/make_play_sample.py
        "join": 54,     # round 17: which gems to take
        "learned": ("It first copied a simple scripted player, then played about 4.4 million games, mostly against "
                    "itself. Before each move it tries its best few ideas out a few turns ahead. Tables for two and for "
                    "four have bots of their own, which started from this one and practiced at their size of table."),
        "bot": {
            "name": "splendor-v2",
            "trained_games": 4368128,
            "wins": [
                {"vs": "planner bots", "rate": 0.92},
                {"vs": "shopper bots", "rate": 0.936},
                {"vs": "random bots", "rate": 0.997},
            ],
            "avg_score": 15.9,          # against planner bots
            "opp_avg_score": 9.0,
        },
        "credit": ("Splendor is a game by Marc André, published by Space Cowboys. This is an unofficial fan project "
                   "with its own artwork; the name and the game belong to their owners."),
        "official_rules": "https://www.spacecowboys.fr/splendor-english",
    }

    # ------------------------------------------------------------- logs
    def matches(self, raw: dict) -> bool:
        return raw.get("game") == self.name

    def load_log(self, path: str | Path) -> dict:
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
        if not self.matches(raw) or raw.get("version") != LOG_VERSION:
            raise ValueError("not a Splendor log of this version")
        return raw

    def rename(self, raw: dict, names: list[str]) -> None:
        raw["players"] = list(names)

    @staticmethod
    def _names(log: dict) -> list[str]:
        return [f"{seat_label(p)} {n}" for p, n in enumerate(log["players"])]

    @staticmethod
    def _replay(log: dict):
        """The game before every step, then finished. Always the same env object."""
        env = SplendorEnv(n_players=len(log["players"]))
        env.reset(log["seed"])
        yield env
        for p, a in log["actions"]:
            env.step({int(p): int(a)})
            yield env

    def _end(self, log: dict) -> SplendorEnv:
        for env in self._replay(log):
            pass
        return env

    @staticmethod
    def _placing(env: SplendorEnv) -> list[int]:
        keys = env.state.rank_keys()
        return sorted(range(env.n), key=lambda p: keys[p], reverse=True)

    def meta(self, log: dict) -> dict[str, Any]:
        names, winner = self._names(log), None
        if log.get("final"):
            best = max(range(len(names)), key=lambda p: (log["final"][p]["total"], -log["final"][p]["bought"]))
            winner = f"{names[best]} ({log['final'][best]['total']})"
        return {"title": " vs ".join(log["players"]), "seed": log["seed"], "players": names, "winner": winner,
                "decisions": len(log["actions"]), "annotated": bool(log.get("annotations"))}

    def final(self, log: dict) -> dict[str, Any]:
        env = self._end(log)
        if not env.done:
            return {"players": self._names(log), "rows": [], "placing": []}
        scores = env.score_breakdown()
        return {"players": self._names(log), "placing": self._placing(env), "rows": [
            {"label": "Cards", "values": [x["cards"] for x in scores]},
            {"label": "Nobles", "values": [x["nobles"] for x in scores]},
            {"label": "Total", "values": [x["total"] for x in scores], "total": True},
            {"label": "Cards bought (fewer wins a tie)", "values": [x["bought"] for x in scores]},
        ]}

    def context(self, log: dict) -> dict[str, Any]:
        return self._context(log["players"])

    @staticmethod
    def _context(names: list[str]) -> dict[str, Any]:
        return {
            "tokens": list(g.TOKENS), "goal": g.GOAL, "limit": g.TOKEN_LIMIT, "noble_points": g.NOBLE_POINTS,
            "cards": [{"level": c.level, "color": c.color, "points": c.points, "cost": list(c.cost)} for c in g.CARDS],
            "nobles": [list(k) for k in g.NOBLES],
            "seats": [{"label": seat_label(p), "name": n} for p, n in enumerate(names)],
        }

    def reference(self) -> dict[str, Any]:
        return self._context(["?"] * N)

    # ------------------------------------------------------------- views
    def views(self, log: dict) -> list[dict[str, Any]]:
        out, called = [], False
        for i, env in enumerate(self._replay(log)):
            v = self._view(self.play_snapshot(env), ALL, i)
            if i == 0:
                v["marker"] = "Start"
            elif env.done:
                v["marker"] = "End"
            elif env.state.last_round and not called:
                called, v["marker"] = True, "Last round"
            if i < len(log["actions"]):
                p, a = log["actions"][i]
                v["next"] = {str(p): self._move(env.state, int(p), int(a))}
            out.append(v)
        return out

    @staticmethod
    def _title(s: g.State) -> str:
        if s.done:
            return "Game over"
        what = {g.TURN: "to play", g.RETURN: "gives back gems", g.NOBLE: "chooses a noble", g.PAY: "chooses how to pay"}
        return f"Round {s.rounds + 1} · {seat_label(s.turn)} {what[s.phase]}"

    @staticmethod
    def _move(s: g.State, p: int, a: int) -> dict[str, Any]:
        """An action in the renderer's terms."""
        m: dict[str, Any] = {"index": a}
        if a < g.RESERVE:
            return m | {"kind": "take", "gems": list(g.TAKES[a]) if a < g.PAIR else [a - g.PAIR] * 2}
        if a < g.RESERVE_DECK:
            return m | {"kind": "reserve", "place": a - g.RESERVE}
        if a < g.BUY:
            return m | {"kind": "deck", "level": a - g.RESERVE_DECK}
        if a < g.GIVE:
            more = a >= g.BUY_CHOOSE
            place = a - (g.BUY_CHOOSE if more else g.BUY)
            return m | {"kind": "choose" if more else "buy", "place": place, "pay": s.payment(p, s.card_at(p, place))}
        if a < g.VISIT:
            return m | {"kind": "give", "token": a - g.GIVE}
        if a < g.SWAP:
            return m | {"kind": "noble", "place": a - g.VISIT}
        if a < g.PAID:
            return m | {"kind": "swap", "token": a - g.SWAP}
        return m | {"kind": "paid" if a == g.PAID else "pass"}

    def _view(self, at: dict[str, Any], viewer: int | None, step: int) -> dict[str, Any]:
        """A position (``play_snapshot``) as ``viewer`` sees it."""
        s = at["state"]
        return {
            "step": step, "title": self._title(s), "phase": s.phase, "to_act": s.to_act(), "round": s.rounds + 1,
            "bank": list(s.bank), "decks": [len(d) for d in s.decks], "board": list(s.board), "nobles": list(s.nobles),
            "last_round": s.last_round, "paying": s.paying and {"place": s.paying[0], "pay": list(s.paying[1])},
            "players": [{
                "tokens": list(s.tokens[p]), "bonus": list(s.bonus[p]), "points": s.points[p],
                "bought": len(s.bought[p]), "nobles": list(s.visits[p]),
                "hand": [{"level": g.CARDS[c].level, "card": c if seen or s.done or _sees(viewer, p) else None,
                          "secret": not seen} for c, seen in s.hand[p]],
                "recent": [event_text(e, viewer) for e in at["recent"][p]],
            } for p in range(s.n)],
            "events": self._events(at["events"], s.done, viewer),
            "happened": self._happened(at["events"], s.done, viewer),
        }

    @staticmethod
    def _events(events: list[dict] | None, over: bool, viewer: int | None) -> list[str]:
        if events is None:
            return ["Cards, nobles and gems laid out"]
        out = [f"{seat_label(e['p'])} {event_text(e, viewer)}" for e in events]
        return out + (["Game over"] if over else [])

    @staticmethod
    def _happened(events: list[dict] | None, over: bool, viewer: int | None) -> list[dict[str, Any]]:
        """The last step's events for the table to show, without a card that ``viewer`` doesn't see."""
        return [{**e, "card": None} if e["kind"] == "reserve" and not (e["seen"] or over or _sees(viewer, e["p"])) else e
                for e in events or []]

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
            chosen = {int(log["actions"][i][0]): int(log["actions"][i][1])}
            rows = []
            for p, ann in sorted((int(p), a) for p, a in per.items()):
                moves = [{"label": action_label(env.state, p, int(k)), "action": int(k), "p": float(q),
                          "chosen": int(k) == chosen.get(p)} for k, q in ann.get("probs", {}).items()]
                moves.sort(key=lambda m: -m["p"])
                row: dict[str, Any] = {"player": seat_label(p), "seat": p, "moves": moves}
                if ann.get("value") is not None:
                    row["value"] = float(ann["value"])
                rows.append(row)
            out[i] = rows
        return out

    # ------------------------------------------------------------- play mode
    def play_snapshot(self, env: SplendorEnv) -> dict[str, Any]:
        """All that a view shows; ``events`` is None before the first step."""
        return {"state": env.state.copy(), "recent": [env.recent(p) for p in range(env.n)],
                "events": env.events[-1] if env.events else None}

    def play_context(self, env: SplendorEnv, names: list[str]) -> dict[str, Any]:
        return self._context(names)

    def play_events(self, prev: dict | None, env: SplendorEnv, seat: int | None) -> list[str]:
        return self._events(env.events[-1] if env.events else None, env.done, seat)

    def play_view(self, env: SplendorEnv, seat: int | None, prev: dict | None, step: int) -> dict[str, Any]:
        v = self._view(self.play_snapshot(env), seat, step)
        v["you"] = seat
        if seat is not None and seat in env.to_act():
            v["legal"] = [self._move(env.state, seat, int(a)) for a in np.flatnonzero(env.legal_mask(seat))]
        return v

    def play_past_view(self, snap: dict, seat: int | None, prev: dict | None, step: int) -> dict[str, Any]:
        return {**self._view(snap, seat, step), "you": seat}


PLUGIN = SplendorPlugin()
