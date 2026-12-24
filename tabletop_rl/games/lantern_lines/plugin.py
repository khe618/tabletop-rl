"""Lantern Lines on the site: replays, play mode and the bot's odds
(contracts: ``tabletop_rl/ui/plugins.py``; renderer: ``ui/static/games/lantern_lines.js``).

A log is the seed and the actions, so everything shown is worked out by playing it
again. One function builds every view; ``viewer`` says who is looking: ``ALL`` (replays,
everything open), a seat, or None (a spectator). Cards drawn from the deck, hands,
contracts and offers of other seats only appear for ``ALL``.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np

from . import engine as g
from .env import LanternLinesEnv

ALL = -1
CATEGORIES = {"tracks": "Tracks", "contracts": "Contracts finished", "missed": "Contracts missed",
              "network": "Largest network"}


def seat_label(p: int) -> str:
    return f"P{p + 1}"


def track_name(t: int) -> str:
    return f"{g.TOWNS[g.TRACKS[t][0]]}–{g.TOWNS[g.TRACKS[t][1]]}"


def contract_name(c: int) -> str:
    return f"{g.TOWNS[g.CONTRACTS[c][0]]}–{g.TOWNS[g.CONTRACTS[c][1]]}"


def pay_text(cargo: int, real: int, lanterns: int) -> str:
    s = f"{real} {g.CARDS[cargo]}"
    return s + (f" and {lanterns} lantern" + ("s" if lanterns > 1 else "") if lanterns else "")


def _payment(s: g.State, p: int, t: int, cargo: int) -> tuple[int, int]:
    n = g.TRACKS[t][2]
    real = min(n, s.hands[p][cargo])
    return real, n - real


def action_label(s: g.State, p: int, a: int) -> str:
    if a == g.DRAW_DECK:
        return "Draw from the deck"
    if a == g.DRAW_CONTRACTS:
        return "Look at new contracts"
    if a == g.PASS:
        return "Pass"
    if a < g.DRAW_CONTRACTS:
        return f"Take the {g.CARDS[a - g.DRAW_OPEN]}"
    if a < g.BUILD:
        k = a - g.KEEP + 1
        return "Keep " + ", ".join(contract_name(c) for i, c in enumerate(s.offers[p]) if k >> i & 1)
    t, cargo = g.BUILDS[a - g.BUILD]
    return f"Build {track_name(t)}" + (f" with {g.CARDS[cargo]}" if g.TRACKS[t][3] is None else "")


def _sees(viewer: int | None, p: int) -> bool:
    return viewer in (ALL, p)


def event_text(e: dict, viewer: int | None) -> str:
    k, own = e["kind"], _sees(viewer, e["p"])
    if k == "draw":
        return (f"took {g.CARDS[e['card']]}" if e["open"]
                else f"drew {g.CARDS[e['card']]} from the deck" if own else "drew from the deck")
    if k == "contracts":
        return f"looked at {e['n']} contracts"
    if k == "keep":
        n = f"kept {e['n']} contract" + ("s" if e["n"] > 1 else "")
        return f"{n}: {', '.join(contract_name(c) for c in e['kept'])}" if own else n
    if k == "build":
        n = g.TRACKS[e["track"]][2]
        s = f"built {track_name(e['track'])} with {pay_text(e['cargo'], e['real'], e['lanterns'])} (+{g.TRACK_POINTS[n]})"
        if own and e["done"]:
            s += ", finishing " + " and ".join(contract_name(c) for c in e["done"])
        return s
    if k == "last_call":
        return "is almost out of track: everyone has one more turn"
    return "had to pass"


class LanternLinesPlugin:
    name = "lantern_lines"
    title = "Lantern Lines"
    renderer = "games/lantern_lines.js"
    stylesheet = "games/lantern_lines.css"
    rules_page = "games/lantern_lines_rules.html"
    about: dict[str, Any] = {
        "tagline": "Collect cargo, build railways across an island and join the towns on your secret contracts.",
        "players": "3 players",
        "length": "about 15 turns each",
        "image": "/static/games/lantern_lines.jpg",
        "sample": "@samples/lantern_lines/lantern1-selfplay_seed53.json",
        # rl.evaluate --greedy --games 1500 --seed 7000000: one seat against two of the same bot
        "bot": {
            "name": "lantern1",
            "trained_games": 459776,
            "wins": [
                {"vs": "builder bots", "rate": 0.579},
                {"vs": "sprinter bots", "rate": 0.926},
                {"vs": "random bots", "rate": 0.999},
            ],
            "avg_score": 59.4,          # against the builders, the strongest of them
            "opp_avg_score": 35.0,
        },
        "learned": ("It began knowing only the rules, and learned by playing, mostly against itself. It sees what "
                    "you would see in its seat: its own cards and contracts, and what lies on the table."),
        "credit": "Lantern Lines is an original game made for this site. Its island, contracts and art are our own.",
    }

    # ------------------------------------------------------------- logs
    def matches(self, raw: dict) -> bool:
        return raw.get("game") == self.name

    def load_log(self, path: str | Path) -> dict:
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
        if not self.matches(raw) or raw.get("version") != 1:
            raise ValueError("not a Lantern Lines log of this version")
        return raw

    def rename(self, raw: dict, names: list[str]) -> None:
        raw["players"] = list(names)

    @staticmethod
    def _names(log: dict) -> list[str]:
        return [f"{seat_label(p)} {n}" for p, n in enumerate(log["players"])]

    @staticmethod
    def _replay(log: dict):
        """The game before every step, then finished. Always the same env object."""
        env = LanternLinesEnv()
        env.reset(log["seed"])
        yield env
        for step in log["actions"]:
            env.step({int(p): int(a) for p, a in step})
            yield env

    def _end(self, log: dict) -> LanternLinesEnv:
        for env in self._replay(log):
            pass
        return env

    @staticmethod
    def _placing(env: LanternLinesEnv) -> list[int]:
        keys = env.state.rank_keys()
        return sorted(range(g.N_PLAYERS), key=lambda p: keys[p], reverse=True)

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
        rows.append({"label": "Contracts (done / held)", "values": [
            f"{sum(s.finished(p))}/{len(s.contracts[p])}" for p in range(g.N_PLAYERS)]})
        rows.append({"label": "Towns in network", "values": [
            g.largest_network(s.owner, p) for p in range(g.N_PLAYERS)]})
        return {"players": self._names(log), "rows": rows, "placing": self._placing(env)}

    def context(self, log: dict) -> dict[str, Any]:
        return self._context(log["players"])

    @staticmethod
    def _context(names: list[str]) -> dict[str, Any]:
        return {
            "towns": g.MAP["towns"], "cards": list(g.CARDS), "copies": list(g.COPIES), "pieces": g.PIECES,
            "tracks": [{"a": a, "b": b, "length": n, "cargo": c, "points": g.TRACK_POINTS[n]}
                       for a, b, n, c in g.TRACKS],
            "contracts": [{"a": a, "b": b, "points": x} for a, b, x in g.CONTRACTS],
            "network_bonus": g.NETWORK_BONUS,
            "seats": [{"label": seat_label(p), "name": n} for p, n in enumerate(names)],
        }

    def reference(self) -> dict[str, Any]:
        return self._context(["?"] * g.N_PLAYERS)

    # ------------------------------------------------------------- views
    def views(self, log: dict) -> list[dict[str, Any]]:
        out, called = [], False
        for i, env in enumerate(self._replay(log)):
            v = self._view(env, ALL, i)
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

    def _title(self, env: LanternLinesEnv) -> str:
        s = env.state
        if s.done:
            return "Game over"
        if s.phase == g.SETUP:
            return "Start · everyone chooses contracts"
        what = {g.TURN: "to play", g.SECOND: "takes a second card", g.CHOOSE: "chooses contracts"}[s.phase]
        return f"Turn {env.turns // g.N_PLAYERS + 1} · {seat_label(s.turn)} {what}"

    @staticmethod
    def _move(s: g.State, p: int, a: int) -> dict[str, Any]:
        """An action as the renderer's pieces: what to mark when it is chosen."""
        if a >= g.BUILD:
            t, cargo = g.BUILDS[a - g.BUILD]
            real, lanterns = _payment(s, p, t, cargo)
            return {"kind": "build", "index": a, "track": t, "cargo": cargo, "real": real, "lanterns": lanterns}
        if a >= g.KEEP:
            return {"kind": "keep", "index": a, "mask": a - g.KEEP + 1}
        if a == g.PASS:
            return {"kind": "pass", "index": a}
        if a == g.DRAW_CONTRACTS:
            return {"kind": "contracts", "index": a}
        return {"kind": "deck", "index": a} if a == g.DRAW_DECK else {"kind": "open", "index": a, "card": a - g.DRAW_OPEN}

    def _view(self, env: LanternLinesEnv, viewer: int | None, step: int) -> dict[str, Any]:
        s = env.state
        scores = s.scores()
        players = []
        for p in range(g.N_PLAYERS):
            pl: dict[str, Any] = {
                "pieces": s.pieces[p], "cards": sum(s.hands[p]), "contract_count": len(s.contracts[p]),
                "points": scores[p]["tracks"], "network": g.largest_network(s.owner, p),
                "recent": [event_text(e, viewer) for e in env.recent(p)],
            }
            if _sees(viewer, p) or s.done:
                pl["contracts"] = self._contracts(s, p, s.contracts[p])
            if _sees(viewer, p):
                pl["hand"] = list(s.hands[p])
                pl["offer"] = self._contracts(s, p, s.offers[p])
            if s.done:
                pl["total"] = scores[p]["total"]
            players.append(pl)
        return {
            "step": step, "title": self._title(env), "phase": s.phase, "to_act": s.to_act(),
            "owner": s.owner.tolist(), "market": list(s.market), "deck": len(s.deck),
            "discard": sum(s.discard), "contract_deck": len(s.contract_deck), "last_turns": s.final_turns,
            "fresh": [e["track"] for p in range(g.N_PLAYERS) for e in env.recent(p) if e["kind"] == "build"],
            "players": players, "events": self._events(env, viewer),
        }

    @staticmethod
    def _contracts(s: g.State, p: int, cs: list[int]) -> list[dict[str, Any]]:
        out = []
        for c in cs:
            left = float(s.dist(p)[g.CONTRACTS[c][0], g.CONTRACTS[c][1]])
            out.append({"id": c, "left": None if left > s.pieces[p] else int(left)})
        return out

    @staticmethod
    def _events(env: LanternLinesEnv, viewer: int | None) -> list[str]:
        if not env.events:
            return ["Cards and contracts dealt"]
        out = [f"{seat_label(e['p'])} {event_text(e, viewer)}" for e in env.events[-1]]
        return out + (["Game over"] if env.done else [])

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
    def play_snapshot(self, env: LanternLinesEnv) -> int:
        return len(env.history)          # what a step did is in ``env.events``

    def play_context(self, env: LanternLinesEnv, names: list[str]) -> dict[str, Any]:
        return self._context(names)

    def play_events(self, prev: int | None, env: LanternLinesEnv, seat: int | None) -> list[str]:
        return self._events(env, seat)

    def play_view(self, env: LanternLinesEnv, seat: int | None, prev: int | None, step: int) -> dict[str, Any]:
        v = self._view(env, seat, step)
        v["you"] = seat
        if seat is not None and seat in env.to_act():
            v["legal"] = [self._move(env.state, seat, int(a)) for a in np.flatnonzero(env.legal_mask(seat))]
        return v


PLUGIN = LanternLinesPlugin()
