"""Dominion on the site: replays, play mode and the bot's odds (contracts:
``tabletop_rl/ui/plugins.py``; renderer: ``ui/static/games/dominion.js``).

A log is the seed and the actions, so everything shown is worked out by playing it again.
While a game is on, a seat isn't shown the others' hands, what they draw or look at, what
they still held at clean-up, or the order of any deck. How many of each card a player
owns is shown, as anyone could have kept count. A finished game shows all hands.
"""

from __future__ import annotations

import json
from itertools import groupby
from pathlib import Path
from typing import Any, Iterable

import dominion_core as _sc

from .env import BUY, CARDS, CHOOSE, DONE, LOG_VERSION, N_PLAYERS, DominionEnv

NAMES = [c["name"] for c in CARDS]
# phase: (what somebody is doing, choosing card {}, choosing nothing (more))
PHASES = {
    "action": ("plays actions", "Play {}", "End the action phase"),
    "buy": ("buys", "Buy {}", "End the turn"),
    "cellar": ("discards for a Cellar", "Discard {}", "Discard no more"),
    "chapel": ("trashes cards", "Trash {}", "Trash no more"),
    "react": ("can show a Moat", "Show {}", "Don't show the Moat"),
    "harbinger": ("goes through the discard pile", "Put {} on the deck", "Take nothing back"),
    "vassal": ("can play the card turned up", "Play {}", "Don't play it"),
    "gain": ("gains a card", "Gain {}", "Gain nothing"),
    "bureaucrat": ("puts a victory card back", "Put {} on the deck", ""),
    "militia": ("discards for a Militia", "Discard {}", ""),
    "moneylender": ("can trash a Copper", "Trash {}", "Trash nothing"),
    "poacher": ("discards for a Poacher", "Discard {}", ""),
    "remodel": ("trashes a card", "Trash {}", ""),
    "throne": ("picks a card for a Throne Room", "Play {} twice", "Play nothing"),
    "bandit": ("loses a treasure", "Lose {}", ""),
    "library": ("draws with a Library", "Keep {}", "Set it aside"),
    "mine": ("can trash a treasure", "Trash {}", "Trash nothing"),
    "minegain": ("gains a treasure", "Gain {}", "Gain nothing"),
    "sentrytrash": ("looks at the next cards", "Trash {}", "Trash no more"),
    "sentrydiscard": ("looks at the next cards", "Discard {}", "Discard no more"),
    "sentryorder": ("puts cards back", "Put {} on top", ""),
    "artisangain": ("gains a card", "Gain {} into the hand", "Gain nothing"),
    "artisanput": ("puts a card on the deck", "Put {} on the deck", ""),
}
SHOWN = ("bandit", "vassal")     # phases in which all see the cards that were turned up
MARKED = (5, 10, 15, 20, 30, 40, 60)     # turns a replay can jump to


def seat_label(p: int) -> str:
    return f"P{p + 1}"


def many(n: int, what: str) -> str:
    return f"{n} {what}{'' if n == 1 else 's'}"


def listed(names: Iterable[str]) -> str:
    """ "a", "2 x Silver and Estate": like cards counted, in the order given."""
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
            "actions": lambda: f"got {many(n, 'action')}",
            "buys": lambda: f"got {many(n, 'buy')}",
            "coins": lambda: f"got {many(n, 'coin')}",
            "pay": lambda: f"put down {listed(names)}",
            "buy": lambda: f"bought {listed(names)}",
            "gain": lambda: f"gained {listed(names)}",
            "fetch": lambda: f"gained {listed(names)} into the hand",
            "ontop": lambda: f"gained {listed(names)} onto the deck",
            "trash": lambda: f"trashed {listed(names)}",
            "discard": lambda: f"discarded {listed(names)}",
            "topdeck": lambda: f"put {listed(names) if shown else many(n, 'card')} on top of the deck",
            "recall": lambda: f"put {listed(names)} from the discard pile on the deck",
            "reveal": lambda: f"showed {listed(names)}",
            "moat": lambda: "showed a Moat",
            "aside": lambda: f"set {listed(names)} aside",
            "look": lambda: f"looked at {listed(names) if shown else many(n, 'card')}",
            "cleanup": lambda: "ended the turn",
            "shuffle": lambda: "shuffled the discard pile into a new deck",
        }.get(what)
        if text:                                  # turn: the title says whose it is
            out.append(f"{seat_label(p)} {text()}")
    return out


class DominionPlugin:
    name = "dominion"
    title = "Dominion"
    renderer = "games/dominion.js"
    stylesheet = "games/dominion.css"
    rules_page = "games/dominion_rules.html"
    about: dict[str, Any] = {
        "tagline": "Build a deck card by card, play it better each time round, and end with the most points.",
        "players": "2 to 4 players",
        "length": "about 20 turns each",
        "image": "/static/games/dominion.jpg",
        "tile": "/static/games/dominion_tile.jpg",
        "sample": "@samples/dominion/dominion-v1-agent-selfplay_seed14.json",      # scripts/make_play_sample.py
        "learned": ("It began knowing only the rules and learned by playing against itself, with ten different kingdom "
                    "cards in every game. Before each move it plays out a turn or two in 64 ways, without seeing your "
                    "hand. Tables for three and four have bots of their own, which each started from the bot for one player "
                    "fewer and practiced at their size of table."),
        "bot": {
            "name": "dominion-v1",
            "trained_games": 844800,
            "wins": [                   # 6,000 games each, without thinking ahead
                {"vs": "planner bots", "rate": 0.765},
                {"vs": "simple bots", "rate": 0.905},
                {"vs": "random bots", "rate": 1.0},
            ],
            "avg_score": 40.2,          # against planner bots
            "opp_avg_score": 33.3,
        },
        "credit": ("Dominion is a game by Donald X. Vaccarino, published by Rio Grande Games. This is an unofficial fan "
                   "project with its own artwork and wording; the name and the game belong to their owners."),
        "official_rules": "https://www.riograndegames.com/wp-content/uploads/2016/09/Dominion2E.pdf",
    }

    # ------------------------------------------------------------- logs
    def matches(self, raw: dict) -> bool:
        return raw.get("game") == self.name

    def load_log(self, path: str | Path) -> dict:
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
        if not self.matches(raw) or raw.get("version") != LOG_VERSION:
            raise ValueError("not a Dominion log of this version")
        return raw

    def rename(self, raw: dict, names: list[str]) -> None:
        raw["players"] = list(names)

    @staticmethod
    def _names(log: dict) -> list[str]:
        return [f"{seat_label(p)} {n}" for p, n in enumerate(log["players"])]

    @staticmethod
    def _replay(log: dict):
        """The game before every step, then finished. Always the same env object."""
        env = DominionEnv.of_log(log)
        yield env
        for p, a in log["actions"]:
            env.step({int(p): int(a)})
            yield env

    @staticmethod
    def _placing(scores: list[dict]) -> list[int]:
        """Best first; nobody if the win is shared."""
        key = lambda p: (-scores[p]["total"], scores[p]["turns"])   # noqa: E731
        order = sorted(range(len(scores)), key=key)
        return [] if key(order[0]) == key(order[1]) else order

    def meta(self, log: dict) -> dict[str, Any]:
        names, winner = self._names(log), None
        if log.get("final"):
            best = self._placing(log["final"])
            winner = f"{names[best[0]]} ({log['final'][best[0]]['total']})" if best else None
        return {"title": " vs ".join(log["players"]), "seed": log["seed"], "players": names, "winner": winner,
                "decisions": len(log["actions"]), "annotated": bool(log.get("annotations"))}

    def final(self, log: dict) -> dict[str, Any]:
        for env in self._replay(log):
            pass
        if not env.done:
            return {"players": self._names(log), "rows": [], "placing": []}
        x = env.score_breakdown()
        row = lambda label, k: {"label": label, "values": [int(s[k]) for s in x]}   # noqa: E731
        gardens = [row("Gardens", "gardens")] if any(k == NAMES.index("Gardens") for k, _ in env.game.view(0)["supply"]) else []
        return {"players": self._names(log), "placing": self._placing(x), "rows": [
            row("Estates", "estates"), row("Duchies", "duchies"), row("Provinces", "provinces"), *gardens,
            row("Curses", "curses"), {**row("Total", "total"), "total": True},
            row("Turns (fewer wins a tie)", "turns"), row("Cards in the deck", "cards"),
        ]}

    def context(self, log: dict) -> dict[str, Any]:
        return self._context(log["players"])

    @staticmethod
    def _context(names: list[str]) -> dict[str, Any]:
        return {"cards": CARDS, "basic": _sc.BASIC,
                "seats": [{"label": seat_label(p), "name": n} for p, n in enumerate(names)]}

    def reference(self) -> dict[str, Any]:
        return self._context(["?"] * N_PLAYERS)

    # ------------------------------------------------------------- views
    def views(self, log: dict) -> list[dict[str, Any]]:
        out, marks = [], list(MARKED)
        for i, env in enumerate(self._replay(log)):
            v = self._view(self.play_snapshot(env), i, None, everything=True)
            if i == 0:
                v["marker"] = "Start"
            elif env.done:
                v["marker"] = "End"
            elif marks and v["round"] >= marks[0]:
                v["marker"] = f"Turn {marks.pop(0)}"
            if i < len(log["actions"]):
                p, a = log["actions"][i]
                v["next"] = {str(p): self._move(int(a), v["phase"])}
            out.append(v)
        return out

    @staticmethod
    def _move(a: int, phase: str) -> dict[str, Any]:
        """An action in the renderer's terms."""
        label = DominionPlugin.action_label({"phase": phase}, a)
        if a == DONE:
            return {"index": a, "kind": "done", "label": label}
        return {"index": a, "kind": "play" if a < BUY else "buy" if a < CHOOSE else "choose", "card": a % len(CARDS), "label": label}

    @staticmethod
    def _view(at: dict, step: int, seat: int | None, everything: bool = False) -> dict[str, Any]:
        """A position (``play_snapshot``) as ``seat`` sees it (None: a spectator)."""
        g, over = at["game"], at["over"]
        who, seats, turn, phase = at["to_act"], [], g["turn"], g["phase"]
        for p, q in enumerate(g["seats"]):
            known = everything or p == seat
            hand, unseen = cards(q["hand"]), {} if known else q["unseen"]
            seats.append({
                "hand": hand if known else None, "hand_size": len(hand), "deck": q["deck"],
                # the next card first; None: a card that only its owner saw
                "top": [k if known or both else None for k, both in reversed(q["top"])],
                "discard": cards({k: n - unseen.get(k, 0) for k, n in q["discard"].items()}), "unseen": sum(unseen.values()),
                **{k: cards(q[k]) for k in ("played", "aside", "all")},
                "turns": q["turns"], "points": q["points"], "did": at["did"][p],
            })
        return {
            "step": step, "over": over, "to_act": who, "turn": turn, "round": g["seats"][turn]["turns"] + (not over),
            "title": "Game over" if over else f"Turn {g['seats'][turn]['turns'] + 1} · {seat_label(who[0])} {PHASES[phase][0]}",
            **{k: g[k] for k in ("phase", "actions", "buys", "coins", "left", "limit", "attack", "winners", "empty")},
            # what the treasures in hand will add: only their owner knows
            "treasure": g["treasure"] if (everything or turn == seat) and phase != "buy" else 0,
            "look": cards(g["look"]) if everything or turn == seat or phase in SHOWN else [], "look_size": sum(g["look"].values()),
            "supply": [{"card": k, "left": n} for k, n in g["supply"]], "trash": cards(g["trash"]),
            "seats": seats,
            "events": DominionPlugin._events(at["events"], over, seat, everything),
            "happened": DominionPlugin._happened(at["events"], seat, everything),
        }

    @staticmethod
    def _happened(events: list[tuple] | None, seat: int | None, everything: bool) -> list[list]:
        """The last step's events for the table to show, ``[what, seat, card, n]``; ``card`` is
        None for one that ``seat`` doesn't see."""
        return [[what, p, None if private and not everything and p != seat else card, n] for what, p, card, n, private in events or []]

    @staticmethod
    def _last_turn(env: DominionEnv, p: int) -> dict[str, list[int]]:
        """What a seat openly did since its latest turn began, and what was done to it."""
        out: dict[str, list[int]] = {"bought": [], "gained": [], "trashed": [], "discarded": [], "played": []}
        keys = {"play": "played", "buy": "bought", "gain": "gained", "fetch": "gained", "ontop": "gained", "trash": "trashed",
                "discard": "discarded"}
        for step in env.events:
            for what, q, card, n, _ in step:
                if q == p and what == "turn":
                    out = {k: [] for k in out}
                elif q == p and what in keys:
                    out[keys[what]] += [card] * n
        return out

    @staticmethod
    def _events(events: list[tuple] | None, over: bool, seat: int | None, everything: bool = False) -> list[str]:
        if events is None:
            return ["Everyone drew five cards"]
        return event_texts(events, seat, everything) + (["Game over"] if over else [])

    # ------------------------------------------------------------- the bot's odds
    @staticmethod
    def action_label(view: dict, a: int) -> str:
        """``view``: the engine's (``env.game.view(0)``)."""
        _, some, none = PHASES[view["phase"]]
        return none if a == DONE else some.format(NAMES[a % len(CARDS)])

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
                moves = [{**self._move(int(a), view["phase"]), "action": int(a), "p": float(q),
                          "chosen": p == seat and int(a) == played} for a, q in ann.get("probs", {}).items()]
                moves.sort(key=lambda m: -m["p"])
                row: dict[str, Any] = {"player": seat_label(p), "seat": p, "moves": moves}
                if ann.get("value") is not None:
                    row["value"] = float(ann["value"])
                rows.append(row)
            out[i] = rows
        return out

    # ------------------------------------------------------------- play mode
    def play_snapshot(self, env: DominionEnv) -> dict[str, Any]:
        """All that a view shows; ``events`` is None before the first step."""
        return {"game": env.game.view(0), "over": env.done, "to_act": env.to_act(), "events": env.events[-1] if env.events else None,
                "did": [self._last_turn(env, p) for p in range(env.spec.n_players)]}

    def play_context(self, env: DominionEnv, names: list[str]) -> dict[str, Any]:
        return self._context(names)

    def play_events(self, prev: dict | None, env: DominionEnv, seat: int | None) -> list[str]:
        return self._events(env.events[-1] if env.events else None, env.done, seat)

    def play_view(self, env: DominionEnv, seat: int | None, prev: dict | None, step: int) -> dict[str, Any]:
        v = self._view(self.play_snapshot(env), step, seat, everything=env.done)
        v["you"] = seat
        if seat is not None and seat in env.to_act():
            v["legal"] = [self._move(a, v["phase"]) for a in env.game.legal(0)]
        return v

    def play_past_view(self, snap: dict, seat: int | None, prev: dict | None, step: int) -> dict[str, Any]:
        return {**self._view(snap, step, seat, everything=snap["over"]), "you": seat}


PLUGIN = DominionPlugin()
