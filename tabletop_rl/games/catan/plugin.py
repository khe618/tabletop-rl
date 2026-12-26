"""Catan on the site: replays, play mode and the bot's odds (contracts:
``tabletop_rl/ui/plugins.py``; renderer: ``ui/static/games/catan.js``).

A log is the seed and the actions, so everything shown is worked out by playing it again. In a
live game, a player sees only their own cards, and only the thief and the victim learn which
card was stolen; a replay shows everything.
"""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any, Iterable

from .env import (BANK, BUY, CANCEL, CITY, DEALS, DEVS, END, GET, GIVE, HOUSE, ISLAND, LOG_VERSION, N_PLAYERS, NO, PICK, PLAY,
                  PROPOSE, QUICK, RES, RESOURCES, ROAD, ROBBER, ROLL, STEAL, YES, CatanEnv, pair)

MARKED = range(4, 80, 4)                     # rounds a replay can jump to
TERRAIN = ("hills", "forest", "pasture", "fields", "mountains", "desert")      # in the order of the resources
ALL = -1                                     # looks at everybody's cards


def seat_label(p: int) -> str:
    return f"P{p + 1}"


def cards_text(cards: Iterable[int]) -> str:
    """How many of each resource, in words: "2 wool, 1 brick and 1 ore"."""
    parts = [f"{n} {RESOURCES[r].lower()}" for r, n in enumerate(cards) if n]
    return " and ".join([", ".join(parts[:-1]), parts[-1]] if len(parts) > 1 else parts) or "nothing"


def one(r: int, n: int = 1) -> str:
    return cards_text([n if k == r else 0 for k in range(len(RESOURCES))])


def offer_text(g: dict) -> str:
    return f"{cards_text(g['give'])} for {cards_text(g['get'])}"


def hex_text(g: dict, h: int) -> str:
    land = TERRAIN[g["terrain"][h]]
    return f"the {land} with {g['tokens'][h]}" if g["tokens"][h] else f"the {land}"


def corner_text(g: dict, i: int) -> str:
    """The hexes round a corner: "wool 9, ore 6"."""
    at = [h for h, nodes in enumerate(ISLAND["hex_nodes"]) if i in nodes]
    return ", ".join(f"{RESOURCES[g['terrain'][h]].lower()} {g['tokens'][h]}" if g["tokens"][h] else "desert" for h in at)


def road_text(g: dict, e: int) -> str:
    """By its ends, as roads have no names of their own."""
    a, b = ISLAND["edges"][e]
    return f"between {corner_text(g, a)} and {corner_text(g, b)}"


def event_texts(events: list[tuple], g: dict, seat: int | None, where: bool = False) -> list[str]:
    """What happened, for whoever sits in ``seat`` (None for a spectator, ``ALL`` for a replay);
    ``g``: the game afterwards; ``where``: with the corners, for the game log, which has no board."""
    out: list[str] = []
    got: dict[int, Counter] = {}
    for what, p, a, _, n in events:
        if what in ("gain", "discard"):
            got.setdefault(p, Counter())[a] += n
    for what, p, a, b, n in events:
        who = seat_label(p)
        if what in ("gain", "discard"):
            if p in got:
                cards = got.pop(p)
                out.append(f"{who} {'got' if what == 'gain' else 'discarded'} {cards_text(cards[r] for r in range(5))}")
            continue
        out += {
            "roll": lambda: [f"{who} rolled {n}"],
            "short": lambda: [f"The bank doesn’t have enough {RESOURCES[a].lower()}"],
            "house": lambda: [f"{who} built a settlement" + (f" at {corner_text(g, a)}" if where else "")],
            "city": lambda: [f"{who} built a city" + (f" at {corner_text(g, a)}" if where else "")],
            "road": lambda: [f"{who} built a road"],
            "robber": lambda: [f"{who} moved the robber to {hex_text(g, a)}"],
            "steal": lambda: [f"{who} stole {one(a) if seat in (ALL, p, b) else 'a card'} from {seat_label(b)}"],
            "buy": lambda: [f"{who} bought a development card" + (f": {DEVS[a]}" if seat in (ALL, p) else "")],
            "play": lambda: [f"{who} played {DEVS[a]}"],
            "monopoly": lambda: [f"{who} took {one(a, n)} from {seat_label(b)}"] if n else [],
            "bank": lambda: [f"{who} swapped {one(a, n)} for {one(b)} with the bank"],
            "offer": lambda: [f"{who} offered {offer_text(g)}"],
            "yes": lambda: [f"{who} would do it"],
            "no": lambda: [f"{who} said no"],
            "deal": lambda: [f"{who} swapped {offer_text(g)} with {seat_label(a)}"],
            "longestroad": lambda: [f"{who} has the longest road: {n}"],
            "largestarmy": lambda: [f"{who} has the largest army: {n} knights"],
            "roadlost": lambda: ["Nobody has the longest road any more"],
            "win": lambda: [f"{who} won with {n} points"],
        }[what]()
    return out


class CatanPlugin:
    name = "catan"
    title = "Catan"
    renderer = "games/catan.js"
    stylesheet = "games/catan.css"
    rules_page = "games/catan_rules.html"
    about: dict[str, Any] = {
        "tagline": "Settle an island of hexes, trade what you have for what you need, and be the first to ten points.",
        "players": "3–4 players",
        "length": "about 18 rounds",
        "tile": "/static/games/catan_tile.jpg",
        "sample": "@samples/catan/catan-v1-agent-selfplay_seed14.json",     # scripts/make_play_sample.py
        "official_rules": "https://cdn.shopify.com/s/files/1/0024/8617/3749/files/catan-25th-rules_eng-200313.pdf",
        "learned": ("The bot for four began by watching a simple scripted player, and then played 72,000 games, mostly against "
                    "itself. The bot for three started from that one and played 95,000 more. Nobody told them where to settle or which "
                    "trades are good: they do what won them games. Against scripted players, the first wins 49% of its games for four, "
                    "where 25% is even, and the second 62% of its games for three, where 33% is even. Before a move, they play their "
                    "likeliest choices a turn ahead a few times, each time with other dice and other guesses at the cards they can’t see."),
        "credit": ("An unofficial fan version of Catan, designed by Klaus Teuber. Not affiliated with or endorsed by Catan GmbH or "
                   "Catan Studio. The rules are those of the base game; the artwork and the words are this site’s own."),
    }

    # ------------------------------------------------------------- logs
    def matches(self, raw: dict) -> bool:
        return raw.get("game") == self.name

    def load_log(self, path: str | Path) -> dict:
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
        if not self.matches(raw) or raw.get("version") != LOG_VERSION:
            raise ValueError("not a Catan log of this version")
        return raw

    def rename(self, raw: dict, names: list[str]) -> None:
        raw["players"] = list(names)

    @staticmethod
    def _names(log: dict) -> list[str]:
        return [f"{seat_label(p)} {n}" for p, n in enumerate(log["players"])]

    @staticmethod
    def _replay(log: dict):
        """The game before every step, then finished. Always the same env object."""
        env = CatanEnv(n_players=log.get("n_players", N_PLAYERS))
        env.reset(log["seed"])
        yield env
        for p, a in log["actions"]:
            env.step({int(p): int(a)})
            yield env

    @staticmethod
    def _placing(rewards) -> list[int]:
        return sorted(range(len(rewards)), key=lambda p: (-float(rewards[p]), p))

    def meta(self, log: dict) -> dict[str, Any]:
        names, winner = self._names(log), None
        if log.get("final"):
            most = max(s["total"] for s in log["final"])
            best = [n for n, s in zip(names, log["final"]) if s["total"] == most]
            # only the turn limit makes them share a win, short of the points to win
            winner = " and ".join(best if most < ISLAND["win"] else best[:1]) + f" ({most})"
        return {"title": " vs ".join(log["players"]), "seed": log["seed"], "players": names, "winner": winner,
                "decisions": len(log["actions"]), "annotated": bool(log.get("annotations"))}

    def final(self, log: dict) -> dict[str, Any]:
        for env in self._replay(log):
            pass
        if not env.done:
            return {"players": self._names(log), "rows": [], "placing": []}
        x = env.score_breakdown()
        row = lambda label, k: {"label": label, "values": [int(s[k]) for s in x]}   # noqa: E731
        return {"players": self._names(log), "placing": self._placing(env.rewards()), "rows": [
            row("Settlements", "settlements"), row("Cities", "cities"), row("Longest road", "road"), row("Largest army", "army"),
            row("Victory point cards", "cards"), {**row("Total", "total"), "total": True},
        ]}

    def context(self, log: dict) -> dict[str, Any]:
        return self._context(log["players"])

    @staticmethod
    def _context(names: list[str]) -> dict[str, Any]:
        return {**ISLAND, "seats": [{"label": seat_label(p), "name": n} for p, n in enumerate(names)]}

    def reference(self) -> dict[str, Any]:
        return self._context(["?"] * N_PLAYERS)

    # ------------------------------------------------------------- views
    def views(self, log: dict) -> list[dict[str, Any]]:
        out, marks = [], list(MARKED)
        for i, env in enumerate(self._replay(log)):
            v = self._view(self.play_snapshot(env), i, ALL)
            if i == 0:
                v["marker"] = "Start"
            elif env.done:
                v["marker"] = "End"
            elif marks and v["round"] >= marks[0]:
                v["marker"] = f"Round {marks.pop(0)}"
            if i < len(log["actions"]):
                p, a = log["actions"][i]
                v["next"] = {str(p): self._move(int(a), int(p), env.spec.n_players)}
            out.append(v)
        return out

    @staticmethod
    def _move(a: int, p: int, n: int) -> dict[str, Any]:
        """An action of seat ``p``, of ``n``, in the renderer's terms."""
        d: dict[str, Any] = {"index": a}
        for start, kind, key in KINDS:           # from the last to the first
            if a >= start:
                break
        if kind == "quick":
            deal, k = divmod(a - start, GIVE - BANK)
            give, get = pair(k)
            return {**d, "kind": kind, "give": give, "get": get, "gives": DEALS[deal][0], "gets": DEALS[deal][1]}
        if kind == "bank":
            give, get = pair(a - start)
            return {**d, "kind": kind, "give": give, "get": get}
        if key == "seat":
            return {**d, "kind": kind, "seat": (p + 1 + a - start) % n}
        return {**d, "kind": kind, **({key: a - start} if key else {})}

    @staticmethod
    def _title(g: dict, over: bool) -> str:
        if over:
            return "Game over"
        turn, who = seat_label(g["turn"]), seat_label(g["actor"])
        what = {
            "place": f"{who} places a settlement",
            "lay": f"{who} places a road",
            "roll": f"{who} is about to roll",
            "main": f"{who} trades and builds",
            "discard": f"{who} has too many cards",
            "robber": f"{who} moves the robber",
            "steal": f"{who} picks who to steal from",
            "free": f"{who} places a free road",
            "plenty": f"{who} takes a card from the bank",
            "monopoly": f"{who} names a resource",
            "offer": f"{who} puts an offer together",
            "answer": f"{turn} offers {offer_text(g)}, {who} answers",
            "pick": f"{who} picks who to swap with",
        }[g["phase"]]
        return f"{'Round ' + str(g['round']) if g['turns'] else 'Setup'} · {what}"

    @staticmethod
    def _view(at: dict, step: int, seat: int | None) -> dict[str, Any]:
        """A position (``play_snapshot``) as ``seat`` sees it (None for a spectator, ``ALL`` for a replay)."""
        g, over = at["game"], at["over"]
        n, seats = len(g["seats"]), []
        for p, q in enumerate(g["seats"]):
            seats.append({**q, "news": CatanPlugin._news(at, p, seat), "cards": sum(q["hand"]), "devs": sum(q["dev"]) + sum(q["fresh"])})
            if not (seat in (ALL, p) or over):
                seats[p] |= {"hand": None, "dev": None, "fresh": None, "points": q["open_points"]}
        g = {**g, "seats": seats, "round": (g["turns"] + n - 1) // n}
        return {**g, "step": step, "to_act": at["to_act"], "title": CatanPlugin._title(g, over),
                "events": CatanPlugin._events(at["events"], g, over, seat), "happened": CatanPlugin._happened(at["events"], seat)}

    @staticmethod
    def _happened(events: list[tuple] | None, seat: int | None) -> list[list]:
        """The last step's events for the table to show, ``[what, seat, a, b, n]``; ``a`` is
        None for a card that ``seat`` doesn't know."""
        out = []
        for what, p, a, b, n in events or []:
            hidden = (what == "steal" and seat not in (ALL, p, b)) or (what == "buy" and seat not in (ALL, p))
            out.append([what, p, None if hidden else a, b, n])
        return out

    @staticmethod
    def _news(at: dict, p: int, seat: int | None) -> list[str]:
        """What seat ``p`` did in its latest turn, so far or as a whole. Nothing for the setup: the
        board shows it."""
        turn, out = at["turns"][p], []
        if not turn or turn[0][0][0] != "roll":
            return []
        built = Counter(e[0] for e, _ in turn)
        for (what, _, a, b, n), offer in turn:
            if what == "roll":
                out.append(f"Rolled {n}")
            elif what == "deal":
                out.append(f"Swapped {offer_text(offer)} with {seat_label(a)}")
            elif what in BUILT:
                if k := built.pop(what, 0):          # all of a kind at once
                    out.append(f"Built {'a ' + BUILT[what][0] if k == 1 else f'{k} {BUILT[what][1]}'}")
            else:
                out.append(NEWS[what](at["game"], a, b, n, seat in (ALL, p, b if what == "steal" else p)))
        return out

    @staticmethod
    def _turns(env: CatanEnv) -> list[list[tuple]]:
        """Each seat's own events since its latest roll, those worth telling, with the offer a deal was for."""
        out: list[list[tuple]] = [[] for _ in range(env.spec.n_players)]
        offers, offer = iter(env.offers), None
        for step in env.events:
            for e in step:
                what, p = e[:2]
                if what == "offer":
                    offer = next(offers)
                elif what == "roll":
                    out[p] = [(e, None)]
                elif what == "deal":
                    out[p].append((e, offer))
                elif what in NEWS or what in BUILT:
                    out[p].append((e, None))
        return out

    @staticmethod
    def _events(events: list[tuple] | None, g: dict, over: bool, seat: int | None, where: bool = False) -> list[str]:
        if events is None:
            return [f"{len(g['seats'])} players reach the island"]
        return event_texts(events, g, seat, where) + (["Game over"] if over else [])

    # ------------------------------------------------------------- the bot's odds
    @staticmethod
    def action_label(view: dict, a: int) -> str:
        """``view``: the engine's (``env.game.view(0)``)."""
        m = CatanPlugin._move(a, view["actor"], len(view["seats"]))
        return {
            "house": lambda: f"Settlement at {corner_text(view, m['node'])}",
            "city": lambda: f"City at {corner_text(view, m['node'])}",
            "road": lambda: f"Road {road_text(view, m['edge'])}",
            "robber": lambda: f"Robber to {hex_text(view, m['hex'])}",
            "steal": lambda: f"Steal from {seat_label(m['seat'])}",
            "res": lambda: {"discard": "Discard ", "plenty": "Take ", "monopoly": "All "}[view["phase"]] + RESOURCES[m["res"]].lower(),
            "roll": lambda: "Roll the dice",
            "buy": lambda: "Buy a development card",
            "play": lambda: f"Play {DEVS[m['dev']]}",
            "bank": lambda: f"Bank: {one(m['give'], view['seats'][view['actor']]['rates'][m['give']])} for {one(m['get'])}",
            "give": lambda: f"Offer {'another ' if sum(view['give']) and view['phase'] == 'offer' else ''}{RESOURCES[m['res']].lower()}",
            "get": lambda: f"Ask for {RESOURCES[m['res']].lower()}",
            "quick": lambda: f"Offer {one(m['give'], m['gives'])} for {one(m['get'], m['gets'])}",
            "propose": lambda: f"Propose {offer_text(view)}",
            "cancel": lambda: "Drop the offer",
            "yes": lambda: "Accept", "no": lambda: "Refuse",
            "pick": lambda: f"Swap with {seat_label(m['seat'])}",
            "end": lambda: "End the turn",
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
                moves = [{**self._move(int(a), p, env.spec.n_players), "label": self.action_label(view, int(a)), "action": int(a),
                          "p": float(q), "chosen": p == seat and int(a) == played} for a, q in ann.get("probs", {}).items()]
                moves.sort(key=lambda m: -m["p"])
                row: dict[str, Any] = {"player": seat_label(p), "seat": p, "moves": moves}
                if ann.get("value") is not None:
                    row["value"] = float(ann["value"])
                rows.append(row)
            out[i] = rows
        return out

    # ------------------------------------------------------------- play mode
    def play_snapshot(self, env: CatanEnv) -> dict[str, Any]:
        """All that a view shows; ``events`` is None before the first step."""
        return {"game": env.game.view(0), "over": env.done, "to_act": env.to_act(),
                "events": env.events[-1] if env.events else None, "turns": self._turns(env)}

    def play_context(self, env: CatanEnv, names: list[str]) -> dict[str, Any]:
        return self._context(names)

    def play_events(self, prev: dict | None, env: CatanEnv, seat: int | None) -> list[str]:
        return self._events(env.events[-1] if env.events else None, env.game.view(0), env.done, seat, where=True)

    def play_view(self, env: CatanEnv, seat: int | None, prev: dict | None, step: int) -> dict[str, Any]:
        v = self._view(self.play_snapshot(env), step, seat)
        v["you"] = seat
        if seat is not None and seat in env.to_act():
            v["legal"] = [self._move(a, seat, env.spec.n_players) for a in env.game.legal(0)]
        return v

    def play_past_view(self, snap: dict, seat: int | None, prev: dict | None, step: int) -> dict[str, Any]:
        return {**self._view(snap, step, seat), "you": seat}


# where each kind of action starts, the last first, and what its number stands for
KINDS = ((QUICK, "quick", None), (END, "end", None), (PICK, "pick", "seat"), (NO, "no", None), (YES, "yes", None), (CANCEL, "cancel", None),
         (PROPOSE, "propose", None), (GET, "get", "res"), (GIVE, "give", "res"), (BANK, "bank", None), (PLAY, "play", "dev"),
         (BUY, "buy", None), (ROLL, "roll", None), (RES, "res", "res"), (STEAL, "steal", "seat"), (ROBBER, "robber", "hex"),
         (ROAD, "road", "edge"), (CITY, "city", "node"), (HOUSE, "house", "node"))

BUILT = {"house": ("settlement", "settlements"), "city": ("city", "cities"), "road": ("road", "roads")}

# (view, a, b, n, whether the cards may be named)
NEWS = {
    "steal": lambda g, a, b, n, own: f"Stole {one(a) if own else 'a card'} from {seat_label(b)}",
    "buy": lambda g, a, b, n, own: f"Bought {DEVS[a] if own else 'a development card'}",
    "play": lambda g, a, b, n, own: f"Played {DEVS[a]}",
    "bank": lambda g, a, b, n, own: f"Bank: {one(a, n)} for {one(b)}",
}


PLUGIN = CatanPlugin()
