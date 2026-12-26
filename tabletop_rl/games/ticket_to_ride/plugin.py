"""Ticket to Ride on the site: replays, play mode and the bot's odds
(tickets: ``tabletop_rl/ui/plugins.py``; renderer: ``ui/static/games/ticket_to_ride.js``).

A log is the seed and the actions, so everything shown is worked out by playing it
again. One function builds every view; ``viewer`` says who is looking: ``ALL`` (replays,
everything open), a seat, or None (a spectator). Cards drawn from the deck, hands,
tickets and offers of other seats only appear for ``ALL``.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np

from . import engine as g
from .env import TicketToRideEnv

ALL = -1
CATEGORIES = {"routes": "Routes", "tickets": "Tickets finished", "missed": "Tickets missed",
              "path": "Longest path"}


def seat_label(p: int) -> str:
    return f"P{p + 1}"


def route_name(t: int) -> str:
    return f"{g.CITIES[g.ROUTES[t][0]]}–{g.CITIES[g.ROUTES[t][1]]}"


def ticket_name(c: int) -> str:
    return f"{g.CITIES[g.TICKETS[c][0]]}–{g.CITIES[g.TICKETS[c][1]]}"


def pay_text(color: int, real: int, locos: int) -> str:
    wild = f"{locos} locomotive" + ("s" if locos > 1 else "")
    return " and ".join(([f"{real} {g.CARDS[color]}"] if real else []) + ([wild] if locos else []))


def action_label(s: g.State, p: int, a: int) -> str:
    if a == g.DRAW_DECK:
        return "Draw from the deck"
    if a == g.DRAW_TICKETS:
        return "Draw destination tickets"
    if a == g.PASS:
        return "Pass"
    if a < g.DRAW_TICKETS:
        return f"Take the {g.CARDS[a - g.DRAW_OPEN]}"
    if a < g.BUILD:
        k = a - g.KEEP + 1
        return "Keep " + ", ".join(ticket_name(c) for i, c in enumerate(s.offers[p]) if k >> i & 1)
    t, color, locos = g.BUILDS[a - g.BUILD]
    twin = f" ({g.CARDS[g.ROUTES[t][3]]})" if g.TWIN[t] >= 0 and g.ROUTES[t][3] is not None else ""
    return f"Claim {route_name(t)}{twin} with {pay_text(color, g.ROUTES[t][2] - locos, locos)}"


def _sees(viewer: int | None, p: int) -> bool:
    return viewer in (ALL, p)


def event_text(e: dict, viewer: int | None) -> str:
    k, own = e["kind"], _sees(viewer, e["p"])
    if k == "draw":
        return (f"took {g.CARDS[e['card']]}" if e["open"]
                else f"drew {g.CARDS[e['card']]} from the deck" if own else "drew from the deck")
    if k == "tickets":
        return f"drew {e['n']} tickets"
    if k == "keep":
        n = f"kept {e['n']} ticket" + ("s" if e["n"] > 1 else "")
        return f"{n}: {', '.join(ticket_name(c) for c in e['kept'])}" if own else n
    if k == "build":
        n = g.ROUTES[e["route"]][2]
        s = f"claimed {route_name(e['route'])} with {pay_text(e['color'], e['real'], e['locos'])} (+{g.ROUTE_POINTS[n]})"
        if own and e["done"]:
            s += ", finishing " + " and ".join(ticket_name(c) for c in e["done"])
        return s
    if k == "replaced":
        return "saw three locomotives face up, so all five cards were replaced"
    if k == "last_call":
        return "is almost out of trains: everyone has one more turn"
    return "had to pass"


class TicketToRidePlugin:
    name = "ticket_to_ride"
    title = "Ticket to Ride"
    renderer = "games/ticket_to_ride.js"
    stylesheet = "games/ticket_to_ride.css"
    rules_page = "games/ticket_to_ride_rules.html"
    about: dict[str, Any] = {
        "tagline": "Collect train cards, claim routes across the country and join the cities on your secret tickets.",
        "players": "2–5 players",
        "length": "about 25 turns each",
        "image": "/static/games/ticket_to_ride.jpg",
        "tile": "/static/games/ticket_to_ride_tile.jpg",
        "sample": "@samples/ticket_to_ride/ttr3-selfplay_seed28.json",
        "join": 110,     # turn 21: which of two routes to claim
        # rl.evaluate --greedy --games 1500 --seed 7000000: one seat against two of the same bot,
        # without thinking ahead; with it, 97.4% +/- 1.0 against the builders (docs/experiments/ttr-05)
        "bot": {
            "name": "ttr3",
            "trained_games": 1198080,
            "wins": [
                {"vs": "builder bots", "rate": 0.937},
                {"vs": "sprinter bots", "rate": 0.993},
                {"vs": "random bots", "rate": 1.0},
            ],
            "avg_score": 112.7,         # against the builders, the strongest of them
            "opp_avg_score": 47.4,
        },
        "learned": ("It began by copying a simple scripted bot that builds for its tickets, and then learned by "
                    "playing, mostly against itself. It sees what you would see in its seat: its own cards and "
                    "tickets, and what lies on the table. Before each move it tries its best few ideas out a few "
                    "turns ahead. There is one bot for each number of players; the others began as copies of the "
                    "three-player one."),
        "credit": ("Ticket to Ride is a game by Alan R. Moon, published by Days of Wonder. This is an unofficial fan "
                   "project with its own artwork; the name and the game belong to their owners."),
        "official_rules": ("https://cdn.svc.asmodee.net/production-daysofwonder/uploads/2024/07/"
                           "7201-T2R-Rules-EN-20240423_LOWRES.pdf"),
    }

    # ------------------------------------------------------------- logs
    def matches(self, raw: dict) -> bool:
        return raw.get("game") == self.name

    def load_log(self, path: str | Path) -> dict:
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
        if not self.matches(raw) or raw.get("version") != 1:
            raise ValueError("not a Ticket to Ride log of this version")
        return raw

    def rename(self, raw: dict, names: list[str]) -> None:
        raw["players"] = list(names)

    @staticmethod
    def _names(log: dict) -> list[str]:
        return [f"{seat_label(p)} {n}" for p, n in enumerate(log["players"])]

    @staticmethod
    def _replay(log: dict):
        """The game before every step, then finished. Always the same env object."""
        env = TicketToRideEnv(n_players=len(log["players"]))
        env.reset(log["seed"])
        yield env
        for step in log["actions"]:
            env.step({int(p): int(a) for p, a in step})
            yield env

    def _end(self, log: dict) -> TicketToRideEnv:
        for env in self._replay(log):
            pass
        return env

    @staticmethod
    def _placing(env: TicketToRideEnv) -> list[int]:
        keys = env.state.rank_keys()
        return sorted(range(env.n_players), key=lambda p: keys[p], reverse=True)

    def meta(self, log: dict) -> dict[str, Any]:
        names, winner = self._names(log), None
        if log.get("final"):
            env = self._end(log)
            best = self._placing(env)[0]
            winner = f"{names[best]} ({log['final'][best]['total']})"
        return {"title": " vs ".join(log["players"]), "seed": log["seed"], "players": names, "winner": winner,
                "decisions": len(log["actions"]), "annotated": bool(log.get("annotations"))}

    def final(self, log: dict) -> dict[str, Any]:
        env = self._end(log)
        if not env.done:
            return {"players": self._names(log), "rows": [], "placing": []}
        s, scores = env.state, env.score_breakdown()
        rows = [{"label": label, "values": [x[k] for x in scores]} for k, label in CATEGORIES.items()]
        rows.append({"label": "Total", "values": [x["total"] for x in scores], "total": True})
        rows.append({"label": "Tickets (done / held)", "values": [
            f"{sum(s.finished(p))}/{len(s.tickets[p])}" for p in range(s.n)]})
        rows.append({"label": "Longest path, in trains", "values": [
            g.longest_path(s.owner, p) for p in range(s.n)]})
        return {"players": self._names(log), "rows": rows, "placing": self._placing(env)}

    def context(self, log: dict) -> dict[str, Any]:
        return self._context(log["players"])

    @staticmethod
    def _context(names: list[str]) -> dict[str, Any]:
        return {
            "cities": g.MAP["cities"], "cards": list(g.CARDS), "copies": list(g.COPIES), "trains": g.TRAINS,
            "routes": [{"a": a, "b": b, "length": n, "color": c, "points": g.ROUTE_POINTS[n],
                        "bend": g.MAP["routes"][i].get("bend", 0), "twin": int(g.TWIN[i])}
                       for i, (a, b, n, c) in enumerate(g.ROUTES)],
            "tickets": [{"a": a, "b": b, "points": x} for a, b, x in g.TICKETS],
            "path_bonus": g.PATH_BONUS,
            "seats": [{"label": seat_label(p), "name": n} for p, n in enumerate(names)],
        }

    def reference(self) -> dict[str, Any]:
        return self._context(["?"] * g.N_PLAYERS)

    # ------------------------------------------------------------- views
    def views(self, log: dict) -> list[dict[str, Any]]:
        out, called = [], False
        for i, env in enumerate(self._replay(log)):
            v = self._view(self.play_snapshot(env), ALL, i)
            if i == 0:
                v["marker"] = "Start"
            elif env.done:
                v["marker"] = "End"
            elif env.state.final_turns is not None and not called:
                called, v["marker"] = True, "Last call"
            step = log["actions"][i] if i < len(log["actions"]) else []
            v["next"] = {str(p): self._move(env.state, p, a) for p, a in step}
            out.append(v)
        return out

    @staticmethod
    def _title(s: g.State, turns: int) -> str:
        if s.done:
            return "Game over"
        if s.phase == g.SETUP:
            return "Start · everyone chooses tickets"
        what = {g.TURN: "to play", g.SECOND: "takes a second card", g.CHOOSE: "chooses tickets"}[s.phase]
        return f"Turn {turns // s.n + 1} · {seat_label(s.turn)} {what}"

    @staticmethod
    def _move(s: g.State, p: int, a: int) -> dict[str, Any]:
        """An action as the renderer's trains: what to mark when it is chosen."""
        if a >= g.BUILD:
            t, color, locos = g.BUILDS[a - g.BUILD]
            real = g.ROUTES[t][2] - locos
            return {"kind": "build", "index": a, "route": t, "color": color, "real": real, "locos": locos}
        if a >= g.KEEP:
            return {"kind": "keep", "index": a, "mask": a - g.KEEP + 1}
        if a == g.PASS:
            return {"kind": "pass", "index": a}
        if a == g.DRAW_TICKETS:
            return {"kind": "tickets", "index": a}
        return {"kind": "deck", "index": a} if a == g.DRAW_DECK else {"kind": "open", "index": a, "card": a - g.DRAW_OPEN}

    def _view(self, at: dict[str, Any], viewer: int | None, step: int) -> dict[str, Any]:
        """A position (``play_snapshot``) as ``viewer`` sees it."""
        s = at["state"]
        scores = s.scores()
        players = []
        for p in range(s.n):
            pl: dict[str, Any] = {
                "trains": s.trains[p], "cards": sum(s.hands[p]), "ticket_count": len(s.tickets[p]),
                "points": scores[p]["routes"], "path": g.longest_path(s.owner, p),
                "recent": [event_text(e, viewer) for e in at["recent"][p]],
            }
            if _sees(viewer, p) or s.done:
                pl["tickets"] = self._tickets(s, p, s.tickets[p])
            if _sees(viewer, p):
                pl["hand"] = list(s.hands[p])
                pl["offer"] = self._tickets(s, p, s.offers[p])
            if s.done:
                pl["total"] = scores[p]["total"]
            players.append(pl)
        return {
            "step": step, "title": self._title(s, at["turns"]), "phase": s.phase, "to_act": s.to_act(),
            "owner": s.owner.tolist(), "market": list(s.market), "deck": len(s.deck),
            "discard": sum(s.discard), "ticket_deck": len(s.ticket_deck), "last_turns": s.final_turns,
            "fresh": [e["route"] for did in at["recent"] for e in did if e["kind"] == "build"],
            "players": players, "events": self._events(at["events"], s.done, viewer),
            "happened": self._happened(at["events"], viewer),
        }

    @staticmethod
    def _tickets(s: g.State, p: int, cs: list[int]) -> list[dict[str, Any]]:
        out = []
        for c in cs:
            left = float(s.dist(p)[g.TICKETS[c][0], g.TICKETS[c][1]])
            out.append({"id": c, "left": None if left > s.trains[p] else int(left)})
        return out

    @staticmethod
    def _events(events: list[dict] | None, over: bool, viewer: int | None) -> list[str]:
        if events is None:
            return ["Cards and tickets dealt"]
        out = [f"{seat_label(e['p'])} {event_text(e, viewer)}" for e in events]
        return out + (["Game over"] if over else [])

    @staticmethod
    def _happened(events: list[dict] | None, viewer: int | None) -> list[dict[str, Any]]:
        """The last step's events for the table to show, without what ``viewer`` doesn't see: the
        cards that others drew from the deck, and which tickets they keep and finish."""
        secret = {"draw": "card", "keep": "kept", "build": "done"}
        return [{**e, secret[e["kind"]]: None} if e["kind"] in secret and not e.get("open") and not _sees(viewer, e["p"]) else e
                for e in events or []]

    # ------------------------------------------------------------- the bot's odds
    def annotations(self, log: dict) -> dict[int, list[dict[str, Any]]]:
        notes = log.get("annotations") or {}
        out: dict[int, list[dict[str, Any]]] = {}
        if not notes:
            return out
        for i, env in enumerate(self._replay(log)):
            per = notes.get(str(i))
            if not per:
                continue
            chosen = {int(p): int(a) for p, a in log["actions"][i]} if i < len(log["actions"]) else {}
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
    def play_snapshot(self, env: TicketToRideEnv) -> dict[str, Any]:
        """All that a view shows; ``events`` is None before the first step."""
        state = env.state.copy()
        state.rng = None                 # large, and no view needs it
        return {"state": state, "recent": [env.recent(p) for p in range(env.n_players)],
                "events": env.events[-1] if env.events else None, "turns": env.turns}

    def play_context(self, env: TicketToRideEnv, names: list[str]) -> dict[str, Any]:
        return self._context(names)

    def play_events(self, prev: dict | None, env: TicketToRideEnv, seat: int | None) -> list[str]:
        return self._events(env.events[-1] if env.events else None, env.done, seat)

    def play_view(self, env: TicketToRideEnv, seat: int | None, prev: dict | None, step: int) -> dict[str, Any]:
        v = self._view(self.play_snapshot(env), seat, step)
        v["you"] = seat
        if seat is not None and seat in env.to_act():
            v["legal"] = [self._move(env.state, seat, int(a)) for a in np.flatnonzero(env.legal_mask(seat))]
        return v

    def play_past_view(self, snap: dict, seat: int | None, prev: dict | None, step: int) -> dict[str, Any]:
        return {**self._view(snap, seat, step), "you": seat}


PLUGIN = TicketToRidePlugin()
