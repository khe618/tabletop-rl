"""Fairweather on the site: replays, play mode and the bot's odds (contracts:
``tabletop_rl/ui/plugins.py``; renderer: ``ui/static/games/fairweather.js``).

A log is the seed and the actions, so everything shown is worked out by playing it again.
Nothing in the game is known to one player only.
"""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any

from .env import (BANK, CHART, DEALS, END, FERRY, FILL, GOOD, GOODS, LIGHT, LOG_VERSION, N_PLAYERS, NO, OFFER, PAIRS, PICK,
                  SETTLE, YES, FairweatherEnv, pair)

ISLES = [name for name, _, _ in CHART["isles"]]
SIGNS = CHART["signs"]
ORDERS = CHART["orders"]
MARKED = (3, 6, 9, 12, 15, 18, 21, 24)       # rounds a replay can jump to


def seat_label(p: int) -> str:
    return f"P{p + 1}"


def goods_text(goods: dict[int, int]) -> str:
    """ "2 driftwood, 1 pearl and 1 slate" """
    parts = [f"{n} {'pearl' if GOODS[g] == 'Pearls' and n == 1 else GOODS[g].lower()}" for g, n in sorted(goods.items()) if n]
    return " and ".join([", ".join(parts[:-1]), parts[-1]] if len(parts) > 1 else parts)


def lane_text(lane: int) -> str:
    a, b = CHART["lanes"][lane]
    return f"between {ISLES[a]} and {ISLES[b]}"


def offer_text(give: int, gives: int, get: int, gets: int) -> str:
    return f"{goods_text({give: gives})} for {goods_text({get: gets})}"


def event_texts(events: list[tuple], offer: tuple | None) -> list[str]:
    """``offer``: what was on the table before these events."""
    out: list[str] = []
    got: dict[int, Counter] = {}
    for what, p, a, b, n in events:
        if what == "yield":
            got.setdefault(p, Counter())[a] += n
    for what, p, a, b, n in events:
        who = seat_label(p)
        if what == "yield":
            if p in got:
                out.append(f"{who} got {goods_text(got.pop(p))}")
        elif what == "dawn":
            out.append(f"{who}’s day: {SIGNS[a]} twice" if a == b else f"{who}’s day: {SIGNS[a]} and {SIGNS[b]}")
        elif what == "offer":
            pass                                       # the title says it
        elif what == "deal" and offer:
            out.append(f"{who} swapped {offer_text(*offer)} with {seat_label(a)}")
        elif what in ("yes", "no"):
            out.append(f"{who} {'would do it' if what == 'yes' else 'said no'}")
        else:
            out.append({
                "shuffle": lambda: "The weather deck was shuffled",
                "house": lambda: f"{who} built a house on {ISLES[a]}",
                "light": lambda: f"{who} built a lighthouse on {ISLES[a]}",
                "ferry": lambda: f"{who} started a ferry {lane_text(a)}",
                "fill": lambda: f"{who} filled the order of the {ORDERS[a][0]} for {n} renown",
                "range": lambda: f"{who} has houses among all five goods: {n} renown",
                "bank": lambda: f"{who} swapped {offer_text(a, n, b, 1)} with the mainland",
                "toll": lambda: f"{who} paid {seat_label(b)} {goods_text({a: 1})} for the ferry",
                "discard": lambda: f"{who} threw out {goods_text({a: 1})}",
            }[what]())
    return out


class FairweatherPlugin:
    name = "fairweather"
    title = "Fairweather"
    renderer = "games/fairweather.js"
    stylesheet = "games/fairweather.css"
    rules_page = "games/fairweather_rules.html"
    about: dict[str, Any] = {
        "tagline": "Settle a chain of islands, live by the weather, and trade with your neighbours for what you lack.",
        "players": "3 players",
        "length": "about 7 rounds",
        "sample": "@samples/fairweather/fairweather-v1-agent-selfplay_seed14.json",     # scripts/make_play_sample.py
        "learned": ("It began by watching a simple scripted player, and then learned by playing, mostly against itself. "
                    "Nobody told it which trades are good: it makes and takes the offers that won it games. Before a move, it plays its likeliest choices "
                    "some days ahead a few times, each time with other weather."),
        "credit": "Fairweather is an original trading and settling game, with its own map, rules, name and artwork, made for this site.",
    }

    # ------------------------------------------------------------- logs
    def matches(self, raw: dict) -> bool:
        return raw.get("game") == self.name

    def load_log(self, path: str | Path) -> dict:
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
        if not self.matches(raw) or raw.get("version") != LOG_VERSION:
            raise ValueError("not a Fairweather log of this version")
        return raw

    def rename(self, raw: dict, names: list[str]) -> None:
        raw["players"] = list(names)

    @staticmethod
    def _names(log: dict) -> list[str]:
        return [f"{seat_label(p)} {n}" for p, n in enumerate(log["players"])]

    @staticmethod
    def _replay(log: dict):
        """The game before every step, then finished. Always the same env object."""
        env = FairweatherEnv()
        env.reset(log["seed"])
        yield env
        for p, a in log["actions"]:
            env.step({int(p): int(a)})
            yield env

    @staticmethod
    def _placing(scores: list[dict]) -> list[int]:
        return sorted(range(N_PLAYERS), key=lambda p: (-scores[p]["total"], -scores[p]["goods"], -p))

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
            row("Houses", "houses"), row("Lighthouses", "lights"), row("Orders", "orders"),
            row("All five goods", "range"), {**row("Total", "total"), "total": True},
            row("Goods left (more wins a tie)", "goods"),
        ]}

    def context(self, log: dict) -> dict[str, Any]:
        return self._context(log["players"])

    @staticmethod
    def _context(names: list[str]) -> dict[str, Any]:
        return {**CHART, "seats": [{"label": seat_label(p), "name": n} for p, n in enumerate(names)]}

    def reference(self) -> dict[str, Any]:
        return self._context(["?"] * N_PLAYERS)

    # ------------------------------------------------------------- views
    def views(self, log: dict) -> list[dict[str, Any]]:
        out, marks = [], list(MARKED)
        for i, env in enumerate(self._replay(log)):
            v = self._view(env, i)
            if i == 0:
                v["marker"] = "Start"
            elif env.done:
                v["marker"] = "End"
            elif marks and v["round"] >= marks[0]:
                v["marker"] = f"Round {marks.pop(0)}"
            if i < len(log["actions"]):
                p, a = log["actions"][i]
                v["next"] = {str(p): self._move(int(a), v["turn"])}
            out.append(v)
        return out

    @staticmethod
    def _move(a: int, turn: int) -> dict[str, Any]:
        """An action in the renderer's terms."""
        d: dict[str, Any] = {"index": a}
        if a < LIGHT:
            return {**d, "kind": "house", "isle": a - SETTLE}
        if a < FERRY:
            return {**d, "kind": "light", "isle": a - LIGHT}
        if a < FILL:
            return {**d, "kind": "ferry", "lane": a - FERRY}
        if a < BANK:
            return {**d, "kind": "fill", "slot": a - FILL}
        if a < OFFER:
            give, get = pair(a - BANK)
            return {**d, "kind": "bank", "give": give, "get": get}
        if a < GOOD:
            deal, k = divmod(a - OFFER, PAIRS)
            give, get = pair(k)
            return {**d, "kind": "offer", "give": give, "get": get, "gives": DEALS[deal][0], "gets": DEALS[deal][1]}
        if a < YES:
            return {**d, "kind": "good", "good": a - GOOD}
        if a in (YES, NO):
            return {**d, "kind": "yes" if a == YES else "no"}
        if a < END:
            return {**d, "kind": "pick", "seat": (turn + 1 + a - PICK) % N_PLAYERS}
        return {**d, "kind": "end"}

    @staticmethod
    def _title(g: dict, over: bool) -> str:
        if over:
            return "Game over"
        turn, who = seat_label(g["turn"]), seat_label(g["actor"])
        if g["phase"] == "place":
            return f"Setting out · {who} chooses an island"
        what = {
            "day": lambda: f"{who}’s day",
            "answer": lambda: f"{turn} offers {offer_text(*_offer(g))}, {who} answers",
            "pick": lambda: f"{who} picks who to swap with",
            "toll": lambda: f"{who} pays {seat_label(g['toll'])} for the ferry",
            "store": lambda: f"{who} has too many goods to store",
        }[g["phase"]]()
        return f"Round {g['round']} · {what}"

    @staticmethod
    def _view(env: FairweatherEnv, step: int) -> dict[str, Any]:
        g = env.game.view(0)
        news = FairweatherPlugin._news(env)
        for p, q in enumerate(g["seats"]):
            q["news"] = news[p]
            q["houses"] = sum(p in x["houses"] for x in g["isles"])
            q["lights"] = sum(p == x["light"] for x in g["isles"])
            q["ferries"] = g["ferries"].count(p)
        g["offer"] = _offer(g)
        return {**g, "step": step, "to_act": env.to_act(), "title": FairweatherPlugin._title(g, env.done),
                "events": FairweatherPlugin._events(env)}

    @staticmethod
    def _news(env: FairweatherEnv) -> list[list[str]]:
        """What each seat built, filled and swapped on its latest day, so far or as a whole."""
        out: list[list[str]] = [[] for _ in range(N_PLAYERS)]
        offer = None
        for step in env.events:
            for what, p, a, b, n in step:
                if what == "dawn":
                    out[p] = []
                elif what == "deal" and offer:
                    out[p].append(f"Swapped {offer_text(*offer)} with {seat_label(a)}")
                elif what in NEWS:
                    out[p].append(NEWS[what](a, b, n))
            offer = _on_the_table(step, offer)
        return out

    @staticmethod
    def _events(env: FairweatherEnv) -> list[str]:
        if not env.events:
            return ["Three households set out for the islands"]
        offer = None
        if any(e[0] == "deal" for e in env.events[-1]):
            offer = next(o for s in reversed(env.events) if (o := _on_the_table(s, None)))
        return event_texts(env.events[-1], offer) + (["Game over"] if env.done else [])

    # ------------------------------------------------------------- the bot's odds
    @staticmethod
    def action_label(view: dict, a: int) -> str:
        """``view``: the engine's (``env.game.view(0)``)."""
        m = FairweatherPlugin._move(a, view["turn"])
        rates = view["seats"][view["turn"]]["rates"]
        return {
            "house": lambda: f"House on {ISLES[m['isle']]}",
            "light": lambda: f"Lighthouse on {ISLES[m['isle']]}",
            "ferry": lambda: f"Ferry {lane_text(m['lane'])}",
            "fill": lambda: f"Fill the order of the {ORDERS[view['orders'][m['slot']]][0]}",
            "bank": lambda: f"Mainland: {offer_text(m['give'], rates[m['give']], m['get'], 1)}",
            "offer": lambda: f"Offer {offer_text(m['give'], m['gives'], m['get'], m['gets'])}",
            "good": lambda: f"{'Pay' if view['phase'] == 'toll' else 'Throw out'} {goods_text({m['good']: 1})}",
            "yes": lambda: "Accept", "no": lambda: "Refuse",
            "pick": lambda: f"Swap with {seat_label(m['seat'])}",
            "end": lambda: "End the day",
        }[m["kind"]]()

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
                moves = [{**self._move(int(a), view["turn"]), "label": self.action_label(view, int(a)), "action": int(a),
                          "p": float(q), "chosen": p == seat and int(a) == played} for a, q in ann.get("probs", {}).items()]
                moves.sort(key=lambda m: -m["p"])
                row: dict[str, Any] = {"player": seat_label(p), "seat": p, "moves": moves}
                if ann.get("value") is not None:
                    row["value"] = float(ann["value"])
                rows.append(row)
            out[i] = rows
        return out

    # ------------------------------------------------------------- play mode
    def play_snapshot(self, env: FairweatherEnv) -> int:
        return len(env.history)                  # what a step did is in ``env.events``

    def play_context(self, env: FairweatherEnv, names: list[str]) -> dict[str, Any]:
        return self._context(names)

    def play_events(self, prev: int | None, env: FairweatherEnv, seat: int | None) -> list[str]:
        return self._events(env)

    def play_view(self, env: FairweatherEnv, seat: int | None, prev: int | None, step: int) -> dict[str, Any]:
        v = self._view(env, step)
        v["you"] = seat
        if seat is not None and seat in env.to_act():
            v["legal"] = [self._move(a, v["turn"]) for a in env.game.legal(0)]
        return v


NEWS = {
    "house": lambda a, b, n: f"House on {ISLES[a]}",
    "light": lambda a, b, n: f"Lighthouse on {ISLES[a]}",
    "ferry": lambda a, b, n: f"Ferry {lane_text(a)}",
    "fill": lambda a, b, n: f"Order of the {ORDERS[a][0]}",
    "bank": lambda a, b, n: f"Mainland: {offer_text(a, n, b, 1)}",
}


def _offer(g: dict) -> list[int] | None:
    """The offer in the engine's view, as (give, gives, get, gets)."""
    return list(g["offer"]) if g["offer"] else None


def _on_the_table(step: list[tuple], offer: tuple | None) -> tuple | None:
    """The offer after a step's events, from the one before them."""
    for what, p, a, b, n in step:
        if what == "offer":
            offer = (a, n // 4, b, n % 4)
    return offer


PLUGIN = FairweatherPlugin()
