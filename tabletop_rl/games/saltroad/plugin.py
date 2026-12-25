"""Saltroad on the site: replays, play mode and the bot's odds (contracts:
``tabletop_rl/ui/plugins.py``; renderer: ``ui/static/games/saltroad.js``).

A log is the seed and the actions, so everything shown is worked out by playing it again.
While a game is on, a seat isn't shown the other's hand, what the other draws or looks at, or
what either deck holds in store; which cards a player owns is open, as buying is. A finished
game shows both hands.
"""

from __future__ import annotations

import json
from itertools import groupby
from pathlib import Path
from typing import Any, Iterable

import saltroad_core as _sc

from .env import BUY, CARDS, CHOOSE, DONE, KIND, LOG_VERSION, N_PLAYERS, PACK, SaltroadEnv

NAMES = [c["name"] for c in CARDS]
LARGER = {KIND["Sand"]: KIND["Trinket"], KIND["Trinket"]: KIND["Idol"], KIND["Idol"]: KIND["Colossus"]}
PHASES = {"road": "on the road", "market": "at the market", "look": "looks ahead", "stow": "puts a card back",
          "sweep": "removes cards", "trade": "trades a card", "recover": "takes a card back"}
MARKED = (5, 10, 15, 20)     # days a replay can jump to


def seat_label(p: int) -> str:
    return f"P{p + 1}"


def many(n: int, what: str) -> str:
    return f"{n} {what}{'' if n == 1 else 's'}"


def listed(names: Iterable[str]) -> str:
    """ "a", "2 Sacks of Salt and Sand": like cards counted, in the order given."""
    names = list(names)
    parts = [f"{names.count(x)} x {x}" if names.count(x) > 1 else x for x in dict.fromkeys(names)]
    return " and ".join([", ".join(parts[:-1]), parts[-1]] if len(parts) > 1 else parts)


def cards(pile: dict[int, int]) -> list[int]:
    return [k for k, n in sorted(pile.items()) for _ in range(n)]


def event_texts(events: list[tuple], seat: int | None, everything: bool = False) -> list[str]:
    """What the events of a step look like to a seat (None: to a spectator)."""
    out = []
    for (what, p), same in groupby(events, key=lambda e: e[:2]):
        same = list(same)
        n = sum(e[3] for e in same)
        names = [NAMES[e[2]] for e in same for _ in range(e[3]) if e[2] is not None]
        shown = everything or p == seat or not any(e[4] for e in same)
        text = {
            "play": lambda: f"played {listed(names)}",
            "draw": lambda: f"drew {listed(names) if shown else many(n, 'card')}",
            "pack": lambda: f"packed {listed(names)}",
            "salt": lambda: f"earned {n} salt",
            "light": lambda: f"got {n} daylight",
            "market": lambda: f"went to the market with {n} salt",
            "buy": lambda: f"bought {listed(names)}",
            "gain": lambda: f"got {listed(names)}",
            "remove": lambda: f"removed {listed(names)} from the game",
            "discard": lambda: f"discarded {listed(names)}",
            "take": lambda: f"took {listed(names) if shown else 'one of the next cards'}",
            "stow": lambda: f"put {listed(names) if shown else 'a card'} on top of the deck",
            "recover": lambda: f"took {listed(names)} back",
            "raided": lambda: f"lost {listed(names)} from the saddlebag",
            "shade": lambda: "will have 1 daylight less",
            "guarded": lambda: "was guarded by a Watchdog",
            "cheaper": lambda: "pays 2 less for company today",
            "camp": lambda: "made camp",
            "shuffle": lambda: "shuffled the discard pile into a new deck",
        }.get(what)
        if text:                                  # dawn: the title says whose day it is
            out.append(f"{seat_label(p)} {text()}")
    return out


class SaltroadPlugin:
    name = "saltroad"
    title = "Saltroad"
    renderer = "games/saltroad.js"
    stylesheet = "games/saltroad.css"
    rules_page = "games/saltroad_rules.html"
    about: dict[str, Any] = {
        "tagline": "Lead a caravan along the salt road: hire company, haul salt, and bring home the finest relics.",
        "players": "2 players",
        "length": "about 15 turns each",
        "image": "/static/games/saltroad.jpg",
        "sample": "@samples/saltroad/saltroad-v1-agent-selfplay_seed14.json",     # scripts/make_play_sample.py
        "learned": ("It began knowing only the rules and played about 750,000 games, mostly against itself. In half of "
                    "them both players started with a few extra cards, so that it got to know all of them. "
                    "Before a move, it plays its likeliest choices some days ahead a few dozen times, guessing what it can’t see."),
        "bot": {     # without thinking ahead, 6,000 games against each
            "name": "saltroad-v1",
            "trained_games": 753152,
            "wins": [
                {"vs": "planner bots", "rate": 0.98},
                {"vs": "simple bots", "rate": 0.99},
                {"vs": "random bots", "rate": 1.0},
            ],
            "avg_score": 56.4,          # against planner bots, 2,000 games
            "opp_avg_score": 27.9,
        },
        "credit": "Saltroad is an original deck-building game, with its own cards, rules, name and artwork, made for this site.",
    }

    # ------------------------------------------------------------- logs
    def matches(self, raw: dict) -> bool:
        return raw.get("game") == self.name

    def load_log(self, path: str | Path) -> dict:
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
        if not self.matches(raw) or raw.get("version") != LOG_VERSION:
            raise ValueError("not a Saltroad log of this version")
        return raw

    def rename(self, raw: dict, names: list[str]) -> None:
        raw["players"] = list(names)

    @staticmethod
    def _names(log: dict) -> list[str]:
        return [f"{seat_label(p)} {n}" for p, n in enumerate(log["players"])]

    @staticmethod
    def _replay(log: dict):
        """The game before every step, then finished. Always the same env object."""
        env = SaltroadEnv()
        env.reset(log["seed"])
        yield env
        for p, a in log["actions"]:
            env.step({int(p): int(a)})
            yield env

    @staticmethod
    def _placing(scores: list[dict]) -> list[int]:
        return sorted(range(N_PLAYERS), key=lambda p: (-scores[p]["total"], scores[p]["cards"], -p))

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
            row("Trinkets", "trinkets"), row("Idols", "idols"), row("Colossi", "colossi"),
            row("Chroniclers", "chroniclers"), {**row("Total", "total"), "total": True},
            row("Cards in the caravan (fewer wins a tie)", "cards"),
        ]}

    def context(self, log: dict) -> dict[str, Any]:
        return self._context(log["players"])

    @staticmethod
    def _context(names: list[str]) -> dict[str, Any]:
        return {"cards": CARDS, "days": _sc.DAYS,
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
            elif marks and v["day"] >= marks[0]:
                v["marker"] = f"Day {marks.pop(0)}"
            if i < len(log["actions"]):
                p, a = log["actions"][i]
                v["next"] = {str(p): self._move(int(a))}
            out.append(v)
        return out

    @staticmethod
    def _move(a: int) -> dict[str, Any]:
        """An action in the renderer's terms."""
        if a == DONE:
            return {"index": a, "kind": "done"}
        kind = "play" if a < PACK else "pack" if a < BUY else "buy" if a < CHOOSE else "choose"
        return {"index": a, "kind": kind, "card": a % len(CARDS)}

    @staticmethod
    def _view(env: SaltroadEnv, step: int, seat: int | None, everything: bool = False) -> dict[str, Any]:
        g = env.game.view(0)
        who, seats = env.to_act(), []
        for p, q in enumerate(g["seats"]):
            known = everything or p == seat
            hand = cards(q["hand"])
            seats.append({
                "hand": hand if known else None, "hand_size": len(hand), "deck": q["deck"],
                "top": list(q["top"])[::-1] if known else [],
                **{k: cards(q[k]) for k in ("discard", "played", "bag", "all")},
                "shaded": q["shaded"], "prestige": q["prestige"], "day": SaltroadPlugin._last_day(env, p),
            })
        acting = everything or (who and who[0] == seat)
        return {
            "step": step, "over": env.done, "to_act": who,
            "title": "Game over" if env.done else f"Day {g['day']} · {seat_label(who[0])} {PHASES[g['phase']]}",
            **{k: g[k] for k in ("day", "phase", "light", "salt", "room", "sweeps", "cheaper", "sand", "leader")},
            # what the goods in hand will add at the market: only its owner knows
            "goods": g["goods"] if acting and g["phase"] != "market" else 0,
            "look": cards(g["look"]) if acting else [], "look_size": sum(g["look"].values()),
            "market": [{"card": k, "left": n, "cost": c} for k, n, c in g["market"]],
            "seats": seats,
            "events": SaltroadPlugin._events(env, seat, everything),
        }

    @staticmethod
    def _last_day(env: SaltroadEnv, p: int) -> dict[str, list[int]]:
        """What a seat openly did on its latest day, so far or as a whole."""
        out: dict[str, list[int]] = {"played": [], "bought": [], "got": [], "removed": [], "lost": []}
        for step in env.events:
            for what, q, card, n, _ in step:
                if q != p:
                    continue
                if what == "dawn":
                    out = {k: [] for k in out}
                key = {"play": "played", "buy": "bought", "gain": "got", "remove": "removed", "raided": "lost"}.get(what)
                if key:
                    out[key] += [card] * n
        return out

    @staticmethod
    def _events(env: SaltroadEnv, seat: int | None, everything: bool = False) -> list[str]:
        if not env.events:
            return ["The caravans set out"]
        return event_texts(env.events[-1], seat, everything) + (["Game over"] if env.done else [])

    # ------------------------------------------------------------- the bot's odds
    @staticmethod
    def action_label(view: dict, a: int) -> str:
        """``view``: the engine's (``env.game.view(0)``)."""
        phase, name = view["phase"], NAMES[a % len(CARDS)]
        if a == DONE:
            return {"road": "Go to the market", "market": "End the day", "sweep": "Remove no more",
                    "trade": "Trade nothing"}[phase]
        if a < PACK:
            return f"Play {name}"
        if a < BUY:
            return f"Pack {name}"
        if a < CHOOSE:
            return f"Buy {name} for {next(c for k, _, c in view['market'] if k == a - BUY)}"
        return {"look": f"Take {name}", "stow": f"Put {name} on the deck", "sweep": f"Remove {name}",
                "trade": f"Trade {name} for {NAMES[LARGER.get(a - CHOOSE, 0)]}", "recover": f"Take {name} back"}[phase]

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
            view, rows = env.game.view(0), []
            for p, ann in sorted((int(p), a) for p, a in per.items()):
                moves = [{**self._move(int(a)), "label": self.action_label(view, int(a)), "action": int(a), "p": float(q),
                          "chosen": p == seat and int(a) == played} for a, q in ann.get("probs", {}).items()]
                moves.sort(key=lambda m: -m["p"])
                row: dict[str, Any] = {"player": seat_label(p), "seat": p, "moves": moves}
                if ann.get("value") is not None:
                    row["value"] = float(ann["value"])
                rows.append(row)
            out[i] = rows
        return out

    # ------------------------------------------------------------- play mode
    def play_snapshot(self, env: SaltroadEnv) -> int:
        return len(env.history)                  # what a step did is in ``env.events``

    def play_context(self, env: SaltroadEnv, names: list[str]) -> dict[str, Any]:
        return self._context(names)

    def play_events(self, prev: int | None, env: SaltroadEnv, seat: int | None) -> list[str]:
        return self._events(env, seat)

    def play_view(self, env: SaltroadEnv, seat: int | None, prev: int | None, step: int) -> dict[str, Any]:
        v = self._view(env, step, seat, everything=env.done)
        v["you"] = seat
        if seat is not None and seat in env.to_act():
            v["legal"] = [self._move(a) for a in env.game.legal(0)]
        return v


PLUGIN = SaltroadPlugin()
