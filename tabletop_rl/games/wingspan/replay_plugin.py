"""Wingspan for the viewer and play mode (contracts: ``tabletop_rl/ui/plugins.py``).

The renderer is ``ui/static/games/wingspan.js``. A view is one decision:

- ``round``, ``active`` (whose turn), ``tray``, ``dice`` (in the birdfeeder, by
  face), ``deck``, ``discard`` (counts), ``goals`` (each with every count now
  and the points given so far);
- ``players``: ``food``, ``board`` (rows of birds with ``eggs``, ``cached``,
  ``tucked``), ``hand`` (None: not to be seen), ``hand_n``, ``bonus`` (likewise),
  ``score`` by category, ``turns_left``;
- ``cause``: the answer that led here, for the table to show (see ``_cause``);
- ``ask``: the question for the viewer, or in a replay the one answered next
  (see ``_ask``); None if there is none.

Everything a seat may not know is taken out in ``_view`` by the table at the top
of ``rust/wingspan_core/src/state.rs``. With more than two players the texts call
the others P1, P2..., for which the renderer puts their names. What happened (``_events``) is worked out
from the states before and after an answer, since the engine keeps no log.
"""

from __future__ import annotations

import json
from collections import Counter
from functools import lru_cache
from pathlib import Path
from typing import Any

from .card_text import condition_text, either, goal_text, plural, power_body, scoring_text
from .env import ACTIONS, CATEGORIES, OBS_LAYOUT, PLAYER_COUNTS, WingspanEnv, replay

DATA = Path(__file__).resolve().parent / "data"
STATIC, ART = Path(__file__).resolve().parents[2] / "ui" / "static", "games/wingspan_birds"   # scripts/wingspan_art.py
HABITATS = ("forest", "grassland", "wetland")
FOODS = ("invertebrate", "seed", "fish", "fruit", "rodent")
EGG_COST = (0, 1, 1, 2, 2)
TURNS = (8, 7, 6, 5)
ALL = "all"            # a viewer who may know everything: a replay
CATEGORY_LABELS = {"birds": "Birds", "bonus_cards": "Bonus cards", "goals": "Round goals", "eggs": "Eggs",
                   "cached_food": "Cached food", "tucked_cards": "Tucked cards"}
# answers that name no card from a hand
OPEN_ANSWERS = {"gain_food", "lay_eggs", "draw_cards", "die", "place", "tray", "deck", "reroll", "yes", "no", "done"}
WHEN = {"brown": "When its row is used", "white": "When played", "pink": "Once between your turns"}


def _load(name: str):
    return json.loads((DATA / name).read_text(encoding="utf-8"))


BIRDS: dict[str, dict] = {b["id"]: b for b in _load("birds.json")}
BONUS: dict[str, dict] = {b["id"]: b for b in _load("bonus_cards.json")}
_GOALS = _load("goals.json")
GOALS: dict[str, dict] = {g["id"]: g for g in _GOALS["goals"]}
GOAL_POINTS = _GOALS["scores"]


def _cap(s: str) -> str:
    return s[:1].upper() + s[1:]


def _bird(b: str) -> str:
    return BIRDS[b]["name"]


def _foods(n: dict[str, int]) -> str:
    return ", ".join(f"{k} {f}" for f, k in n.items() if k)


@lru_cache(maxsize=1)
def card_catalog() -> dict[str, Any]:
    """Every card as the table needs it, with its text in our words."""
    birds = {}
    for b in BIRDS.values():
        p = b["power"]
        birds[b["id"]] = {
            **{k: b[k] for k in ("name", "habitats", "food", "points", "nest", "eggs", "wingspan")},
            "symbols": [t for t in b["tags"] if t in ("predator", "flocking")],
            "art": f"/static/{ART}/{b['id']}.webp" if (STATIC / ART / f"{b['id']}.webp").is_file() else None,
            "power": p and {"color": p["color"], "when": WHEN[p["color"]], "text": _cap(power_body(p)) + "."},
        }
    return {
        "birds": birds,
        "bonus": {c["id"]: {"name": c["name"], "counts": condition_text(c["condition"]),
                            "scoring": scoring_text(c["scoring"])} for c in BONUS.values()},
        "goals": {g["id"]: {"text": _cap(goal_text(g["count"])), "count": g["count"]} for g in GOALS.values()},
        "goal_points": GOAL_POINTS,
    }


# --------------------------------------------------------------------------- #
# Counting (as rust/wingspan_core/src/score.rs)
# --------------------------------------------------------------------------- #
def _nests(bird: str, nest: str) -> bool:
    return BIRDS[bird]["nest"] in (nest, "star")


def goal_count(goal: str, board: dict[str, list[dict]]) -> int:
    c = GOALS[goal]["count"]
    rows = [board[c["habitat"]]] if "habitat" in c else list(board.values())
    places = [x for r in rows for x in r]
    if c["type"] == "birds":
        return len(places)
    if c["type"] == "egg_sets":
        return min(sum(x["eggs"] for x in r) for r in board.values())
    if "nest" in c:
        places = [x for x in places if _nests(x["bird"], c["nest"])]
    if c["type"] == "birds_with_eggs":
        return sum(x["eggs"] > 0 for x in places)
    return sum(x["eggs"] for x in places)


def _counts_for(c: dict, b: dict) -> bool:
    """Whether bird ``b`` counts for a bonus card's condition ``c``."""
    t, food = c["type"], b["food"]
    shown = set(food["any"]) if "any" in food else {f for f, n in food["all"].items() if n}
    return {
        "tag": lambda: c["tag"] in b["tags"],
        "name_contains": lambda: c["text"].lower() in b["name"].lower(),
        "food_includes": lambda: c["food"] in shown,
        "food_only": lambda: shown == {c["food"]},
        "habitat_only": lambda: b["habitats"] == [c["habitat"]],
        "nest": lambda: _nests(b["id"], c["nest"]),
        "points_below": lambda: b["points"] < c["points"],
        "wingspan_above": lambda: b["wingspan"] is None or b["wingspan"] > c["wingspan"],
        "wingspan_at_most": lambda: b["wingspan"] is None or b["wingspan"] <= c["wingspan"],
    }[t]()


def bonus_progress(card: str, board: dict[str, list[dict]], hand_n: int) -> tuple[int, int]:
    """How many a bonus card counts now, and the points that gives."""
    c, s = BONUS[card]["condition"], BONUS[card]["scoring"]
    places = [x for r in board.values() for x in r]
    if c["type"] == "cards_in_hand":
        n = hand_n
    elif c["type"] == "fewest_birds_habitat":
        n = min(len(r) for r in board.values())
    elif c["type"] == "eggs_at_least":
        n = sum(x["eggs"] >= c["eggs"] for x in places)
    else:
        n = sum(_counts_for(c, BIRDS[x["bird"]]) for x in places)
    if s["type"] == "per_bird":
        return n, n * s["points"]
    return n, max((t["points"] for t in s["tiers"] if n >= t["min"]), default=0)


# --------------------------------------------------------------------------- #
# Answers and questions in words
# --------------------------------------------------------------------------- #
def answer_label(name: str, kind: str | None = None, seat: int = 0, players: int = 2) -> str:
    """An answer of the engine as a move ("Take a fish die"), given by ``seat`` at a table of ``players``."""
    what, _, rest = name.partition(":")
    if name in GOES_FIRST and players > 2:
        return f"P{(seat + GOES_FIRST.index(name)) % players + 1} goes first"
    if what == "bird":
        verb = {"turn": "Play", "play_another": "Play", "setup_birds": "Keep", "tuck": "Tuck", "draft_pick": "Take",
                "discard_card": "Discard", "card_for_die": "Discard"}.get(kind or "", "Choose")
        return f"{verb} {_bird(rest)}"
    if what == "bonus":
        return f"Keep {BONUS[rest]['name']}"
    if what == "food":
        verb = {"gain_food": "Gain", "give_food": "Give", "setup_food": "Discard", "food_for_egg": "Pay"}.get(kind or "", "Pay")
        return f"{verb} {rest}"
    if what == "die":
        face, _, taken = rest.partition(":")
        return f"Take the two-food die as {taken}" if taken else f"Take {face}"
    if what == "place":
        h, _, c = rest.partition(":")
        return f"{_cap(h)}, place {int(c) + 1}"
    if what == "tray":
        return f"Take tray card {int(rest) + 1}"
    if what == "habitat":
        return f"In the {rest}"
    done = {"setup_birds": "That's all", "play_another": "Play no more"}.get(kind or "", "Skip")
    return {
        "gain_food": "Gain food", "lay_eggs": "Lay eggs", "draw_cards": "Draw cards", "reroll": "Reroll the birdfeeder",
        "deck": "Draw from the deck", "yes": "Pay as printed" if kind == "pay_food" else "Yes", "no": "No", "done": done,
        "me_first": "I go first", "opponent_first": "My opponent goes first",
    }.get(name, name)


# by how many places to the left of the seat asked
GOES_FIRST = ("me_first", "opponent_first", *(f"opponent{k}_first" for k in range(2, PLAYER_COUNTS[-1])))


def _left(n: int) -> str:
    return f" ({n} left)" if n > 1 else ""


def _question(d: dict, due: str, playable: bool = True) -> str:
    """What is asked, in a sentence."""
    k, n = d["kind"], d["n"]
    bird = _bird(d["bird"]) if d["bird"] else ""
    power = BIRDS[d["bird"]]["power"] if d["bird"] else None
    return {
        "setup_birds": lambda: "Choose the birds to keep. Each one costs you a food",
        "setup_food": lambda: f"Choose a food to give up{_left(n)}",
        "setup_bonus": lambda: "Choose a bonus card to keep",
        "turn": lambda: "Your turn: play a bird or use a habitat" if playable else "Your turn: use a habitat",
        "habitat": lambda: f"Where will {bird} live?",
        "pay_eggs": lambda: f"Choose a bird to lose an egg, to pay for {bird}{_left(n)}",
        "pay_food": lambda: f"Pay for {bird}: {due}",
        "take_die": lambda: f"Take a die from the birdfeeder{_left(n)}",
        "take_all": lambda: f"Take every {either(power['food']) if power else ''} die from the birdfeeder?",
        "cache_it": lambda: f"Cache the food on {bird}? Cached food is worth a point but can't be spent",
        "lay_egg": lambda: f"Lay an egg on a bird{_left(n)}",
        "draw": lambda: f"Draw a card from the tray or the deck{_left(n)}",
        "card_for_die": lambda: "Discard a card to take one more die?",
        "food_for_egg": lambda: "Pay a food to lay one more egg?",
        "egg_for_card": lambda: "Give up an egg to draw one more card?",
        "use_power": lambda: "Use this power?",
        "who_first": lambda: "Who takes a die first?",
        "tuck": lambda: f"Tuck a card from your hand under {bird}",
        "gain_food": lambda: f"Choose a food to gain{_left(n)}",
        "give_food": lambda: "Choose a food to give up",
        "discard_egg": lambda: "Choose a bird to lose an egg",
        "draft_pick": lambda: "Choose a card to keep",
        "keep_bonus": lambda: "Choose a bonus card to keep",
        "play_another": lambda: "Play another bird?",
        "repeat": lambda: "Choose a bird in this row to use its power again",
        "move": lambda: f"Move {bird} to another habitat?",
        "discard_card": lambda: f"Discard a card from your hand{_left(n)}",
    }[k]()


def _due(obs) -> str:
    """What is left to pay for a bird, from the observation."""
    x = obs[OBS_LAYOUT["food_due"]]
    if x[6] > 0:
        return "one more food, standing in for the one you are missing"
    need, any_of = {}, []
    for f, v in zip(FOODS, x[:5]):
        v = float(v)
        if abs(v - 0.5) < 0.01:            # thirds are foods needed, a half is one of a choice
            any_of.append(f)
        elif v > 0.01:
            need[f] = round(v * 3)
    parts = [_foods(need)] if need else []
    if any_of:
        parts.append(" or ".join(any_of))
    if x[5] > 0.01:
        parts.append(plural(round(float(x[5]) * 3), "food") + " of any type")
    return " and ".join(parts) + " to go"


class WingspanPlugin:
    name = WingspanEnv.name
    title = "Wingspan"
    renderer = "games/wingspan.js"
    stylesheet = "games/wingspan.css"
    # a new game: without the four strongest birds unless asked for
    play_options = {"strong_birds": False}
    play_choices = [{"option": "strong_birds", "label": "Include the four strongest birds", "on": "The four strongest birds are in the deck",
                     "hint": "Common Raven, Chihuahuan Raven, Franklin's Gull and Killdeer. Many players leave them out."}]
    rules_link = "https://stonemaiergames.com/games/wingspan/rules/"
    first_bot = "greedy"        # of the scripted bots; trained ones come before them
    about: dict[str, Any] = {
        "tagline": "Bring birds to your woods, fields and wetlands, and make each turn there worth more than the last.",
        "players": f"{PLAYER_COUNTS[0]} to {PLAYER_COUNTS[-1]} players",
        "length": "4 rounds, 26 turns each",
        "image": "/static/games/wingspan.jpg",
        "tile": "/static/games/wingspan_tile.jpg",
        "sample": "@samples/wingspan/wingspan-v1-agent-selfplay_seed8.json",     # scripts/make_play_sample.py
        "join": 146,     # round 3: lay eggs, or one of two birds
        "learned": ("It began knowing only the rules and played about 1.8 million games against itself. In "
                    "260,000 of them it also tried out moves by playing on from them, and learned from what worked. "
                    "The last 600,000 taught it to tell better who is ahead. At the table it tries its likeliest "
                    "answers out up to four turns ahead, each time with other guesses at the cards it can't see. "
                    "That won an earlier version 74% of its games against itself without. "
                    "Each number of players has a bot of its own; larger tables look less far ahead."),
        "bot": {     # rl/evaluate.py, 10,000 games against each, without thinking ahead
            "name": "wingspan-v1",
            "trained_games": 1759536,
            "wins": [
                {"vs": "greedy bots", "rate": 0.893},
                {"vs": "egg-laying bots", "rate": 0.913},
            ],
            "avg_score": 88.7,          # against greedy bots
            "opp_avg_score": 73.3,
        },
        "credit": ("Wingspan is a game by Elizabeth Hargrave, published by Stonemaier Games. This is an unofficial fan "
                   "project with its own bird paintings; the name and the game belong to their owners."),
        "official_rules": rules_link,
    }

    # ------------------------------------------------------------- logs
    def matches(self, raw: dict) -> bool:
        return raw.get("game") == self.name

    def load_log(self, path: str | Path) -> dict:
        return json.loads(Path(path).read_text(encoding="utf-8"))

    def rename(self, raw: dict, names: list[str]) -> None:
        raw["players"] = list(names)

    def meta(self, log: dict) -> dict[str, Any]:
        players, final, winner = list(log["players"]), log.get("final"), None
        if final:
            w = final["winners"]
            best = final["scores"][w[0]]["total"]
            winner = f"{players[w[0]]} ({best})" if len(w) == 1 else f"Shared win ({best})"
        return {"title": " vs ".join(players), "seed": log["seed"], "players": players, "winner": winner,
                "decisions": len(log["actions"]), "annotated": bool(log.get("annotations"))}

    def context(self, log: dict) -> dict[str, Any]:
        return self._context(log["players"], log["strong_birds"])

    @staticmethod
    def _context(names: list[str], strong: bool) -> dict[str, Any]:
        return {"names": list(names), "strong_birds": bool(strong), "answers": INDEX, **card_catalog()}

    def views(self, log: dict) -> list[dict]:
        env = replay(log, 0)
        snap = self.play_snapshot(env)
        out = []
        for i in range(len(log["actions"]) + 1):
            prev = snap if i else None
            if i:
                env.step({p: a for p, a in log["actions"][i - 1]})
                snap = self.play_snapshot(env)
            chosen = {p: a for p, a in log["actions"][i]} if i < len(log["actions"]) else {}
            v = self._view(snap, ALL, prev, i, chosen)
            if snap["done"]:
                v["marker"] = "End"
            elif prev is None:
                v["marker"] = "Setup"
            elif snap["setup"] is False and (prev["setup"] or prev["round"] != snap["round"]):
                v["marker"] = f"Round {snap['round']}"
            out.append(v)
        return out

    def final(self, log: dict) -> dict[str, Any]:
        final = log.get("final")
        if not final:
            return {"players": list(log["players"]), "rows": [], "placing": []}
        scores = final["scores"]
        env = replay(log)
        food = [sum(p["food"].values()) for p in json.loads(env.game.state())["players"]]
        keys = [(s["total"], f) for s, f in zip(scores, food)]
        place = [sum(k > mine for k in keys) for mine in keys]
        rows = [{"label": "Place", "values": [("1st", "2nd", "3rd", "4th", "5th")[k] for k in place]}]
        rows += [{"label": CATEGORY_LABELS[c], "values": [s[c] for s in scores]} for c in CATEGORIES]
        rows.append({"label": "Total", "values": [s["total"] for s in scores], "total": True})
        rows.append({"label": "Food left (tiebreak)", "values": food})
        return {"players": list(log["players"]), "rows": rows,
                "placing": sorted(range(len(place)), key=place.__getitem__)}

    def annotations(self, log: dict) -> dict[int, list[dict]]:
        notes = log.get("annotations") or {}
        if not notes:
            return {}
        out, env = {}, replay(log, 0)
        for i, step in enumerate(log["actions"]):
            chosen = {p: a for p, a in step}
            rows = []
            for p, ann in sorted(notes.get(str(i), {}).items()):
                p = int(p)
                kind = (env.game.current(p) or {}).get("kind")
                moves = [{"label": answer_label(ACTIONS[int(k)], kind, p, len(log["players"])), "action": int(k), "p": float(v),
                          "chosen": int(k) == chosen.get(p)} for k, v in ann.get("probs", {}).items()]
                row: dict[str, Any] = {"player": log["players"][p], "seat": p, "moves": sorted(moves, key=lambda m: -m["p"])}
                if ann.get("value") is not None:
                    row["value"] = float(ann["value"])
                rows.append(row)
            if rows:
                out[i] = rows
            env.step(chosen)
        return out

    # ------------------------------------------------------------- play mode
    def play_snapshot(self, env) -> dict[str, Any]:
        """Everything about a position, hidden cards included: never sent as it is."""
        g = env.game
        s = json.loads(g.state())
        s["done"] = env.done
        s["setup"] = any(p["setup"] < 3 for p in s["players"])
        s["scores"] = g.scores()
        s["last"] = env.last
        s["asked"] = {}
        for p in env.to_act():
            d = g.current(p)
            d["legal"] = g.legal(p)
            if d["kind"] == "pay_food":
                d["due"] = _due(env.observe(p))
            s["asked"][p] = d
        return s

    def play_context(self, env, names: list[str]) -> dict[str, Any]:
        return self._context(names, env.game.strong_birds)

    def play_view(self, env, seat: int | None, prev: dict | None, step: int) -> dict[str, Any]:
        return self._view(self.play_snapshot(env), seat, prev, step, {})

    def play_past_view(self, snap: dict, seat: int | None, prev: dict | None, step: int) -> dict[str, Any]:
        """The view ``seat`` had at an earlier position, without its question."""
        return {**self._view(snap, seat, prev, step, {}), "ask": None}

    def play_events(self, prev: dict | None, env, seat: int | None) -> list[str]:
        return self._events(prev, self.play_snapshot(env), seat)

    # ------------------------------------------------------------- one view
    def _view(self, s: dict, viewer: int | str | None, prev: dict | None, step: int, chosen: dict[int, int]) -> dict:
        over = s["done"]
        rnd = min(s["round"], 4)
        goals = []
        for r, g in enumerate(s["goals"]):
            goals.append({"id": g, "round": r + 1, "over": over or r + 1 < s["round"],
                          "counts": [goal_count(g, p["board"]) for p in s["players"]],
                          "points": [p["goal_points"][r] for p in s["players"]]})
        players = []
        for p, x in enumerate(s["players"]):
            own = viewer in (p, ALL)
            hidden_setup = s["setup"] and not own       # what is kept is secret until both are ready
            score = dict(s["scores"][p])
            if not (own or over):
                score["total"] -= score["bonus_cards"]
                score["bonus_cards"] = None
            hand = x["hand"]
            players.append({
                "food": None if hidden_setup else x["food"],
                "board": {h: [{k: y[k] for k in ("bird", "eggs", "cached", "tucked", "used")} for y in x["board"][h]]
                          for h in HABITATS},
                "hand": hand if own else None,
                "hand_n": None if hidden_setup else len(hand),
                "bonus": [dict(zip(("n", "points"), bonus_progress(b, x["board"], len(hand))), id=b) for b in x["bonus"]]
                if own or over else None,
                "bonus_n": None if hidden_setup else len(x["bonus"]),
                "score": score, "turns_left": 0 if over else x["turns_left"],
                "dealt": x["dealt"] if own and s["setup"] else None,
                "dealt_bonus": x["dealt_bonus"] if own and s["setup"] else None,
            })
        ask = None
        if viewer == ALL:
            asks = {p: self._ask(s, p, d, chosen.get(p)) for p, d in s["asked"].items()}
            ask = next(iter(asks.values()), None)
        else:
            asks = None
            if viewer in s["asked"]:
                ask = self._ask(s, viewer, s["asked"][viewer], None)
        if over:
            title = "Game over"
        elif s["setup"]:
            title = "Setup"
        else:
            title = f"Round {rnd} of 4"
        v = {
            "step": step, "title": title, "events": self._events(prev, s, viewer), "cause": self._cause(prev, s),
            "you": viewer if viewer != ALL else None,
            "round": rnd, "turns": TURNS[rnd - 1], "setup": s["setup"], "active": None if over or s["setup"] else s["active"],
            "first": s["first"], "over": over, "tray": s["tray"], "dice": s["dice"], "deck": len(s["deck"]),
            "discard": len(s["discard"]), "goals": goals, "players": players, "ask": ask,
        }
        if asks and len(asks) > 1:
            v["asks"] = {str(p): a for p, a in asks.items()}
        return v

    def _ask(self, s: dict, seat: int, d: dict, chosen: int | None) -> dict[str, Any]:
        """The question for ``seat``: ``text``, ``source`` (the bird whose power it
        is: ``bird``, its ``place`` and ``owner``, ``text``), the ``options`` as
        [action index, answer], and what goes with some kinds (``plays``, ``blocked``,
        ``cards``)."""
        me, k = s["players"][seat], d["kind"]
        plays = [a[5:] for a in d["legal"] if a.startswith("bird:")] if k in ("turn", "play_another") else []
        ask: dict[str, Any] = {
            "seat": seat, "kind": k, "n": d["n"], "bird": d["bird"], "text": _question(d, d.get("due", ""), bool(plays)),
            "options": [[INDEX[a], a, answer_label(a, k, seat, len(s["players"]))] for a in d["legal"]],
        }
        if chosen is not None:
            ask["chosen"] = chosen
        if d["place"]:
            p = BIRDS[d["bird"]]["power"]
            _, h, c = d["place"].split(":")
            ask["source"] = {"bird": d["bird"], "place": f"{h}:{c}", "owner": d["owner"],
                             "text": _cap(power_body(p)) + "." if p else ""}
        if k in ("turn", "play_another"):
            only = None
            if k == "play_another":
                w = BIRDS[d["bird"]]["power"]["habitat"]
                only = ask["source"]["place"].split(":")[0] if w == "same" and "source" in ask else w
            room = self._open(me, only)
            ask["plays"] = {b: [h for h in BIRDS[b]["habitats"] if h in room] for b in plays}
            ask["blocked"] = {b: self._blocked(me, b, only) for b in me["hand"] if b not in ask["plays"]}
        if k == "draft_pick" or (k == "draw" and s["draft"]):
            ask["cards"] = s["draft"]
        return ask

    @staticmethod
    def _open(me: dict, only: str | None = None, eggs: bool = True) -> list[str]:
        """Habitats with a free place (whose egg cost can be paid)."""
        have = sum(x["eggs"] for r in me["board"].values() for x in r)
        return [h for h in HABITATS if only in (None, h) and len(me["board"][h]) < 5
                and (not eggs or EGG_COST[len(me["board"][h])] <= have)]

    def _blocked(self, me: dict, bird: str, only: str | None) -> str:
        homes = set(BIRDS[bird]["habitats"])
        if not homes & set(self._open(me, only, eggs=False)):
            return "Can't be played here" if only else "No free place"
        return "Not enough eggs" if not homes & set(self._open(me, only)) else "Not enough food"

    # ------------------------------------------------------------- what happened
    @staticmethod
    def _cause(prev: dict | None, s: dict) -> dict[str, Any] | None:
        """The answer between two positions, as anyone at the table may know it:
        ``seat``, the ``kind`` of question, the ``bird`` whose power asked (with its
        ``place`` and ``owner``), and the ``answer`` unless it could name a hidden
        card. None in setup, which is secret."""
        if prev is None or prev["setup"] or len(s["last"]) != 1:
            return None
        ((seat, a),) = s["last"].items()
        d = prev["asked"][seat]
        out: dict[str, Any] = {"seat": seat, "kind": d["kind"]}
        if d["place"]:
            _, h, c = d["place"].split(":")
            out |= {"bird": d["bird"], "place": f"{h}:{c}", "owner": d["owner"]}
        if ACTIONS[a].partition(":")[0] in OPEN_ANSWERS:
            out["answer"] = ACTIONS[a]
        return out

    def _events(self, prev: dict | None, s: dict, viewer: int | str | None) -> list[str]:
        """What ``viewer`` saw happen between two positions."""
        if prev is None:
            return ["Cards dealt"]
        if s["setup"]:
            return []                      # secret until both are ready
        n = len(s["players"])
        who = lambda p: self._who(p, viewer, n)                                             # noqa: E731
        if prev["setup"]:
            out = [f"{who(p)} kept {plural(len(x['hand']), 'bird')} and {plural(sum(x['food'].values()), 'food')}"
                   for p, x in enumerate(s["players"])]
            return out + [f"{who(s['first'])} {'go' if s['first'] == viewer else 'goes'} first"]
        out: list[str] = []
        actor = next(iter(prev["asked"]), prev["active"])
        for p in ((actor + k) % n for k in range(n)):
            did = self._changes(prev, s, p, viewer)
            if did:
                out.append(f"{who(p)} {'; '.join(did)}")
        hunted = s["last_hunt"]
        if hunted and (hunted != prev["last_hunt"] or (hunted in s["discard"]) != (hunted in prev["discard"])):
            caught = any(hunted in x["tucked_seen"] for x in s["players"])
            span = BIRDS[hunted]["wingspan"]
            out.append(f"The hunt turned up {_bird(hunted)} ({span} cm): {'caught and tucked' if caught else 'too big, discarded'}")
        if s["last_roll"] != prev["last_roll"]:
            faces = ", ".join(f"{n} {f.replace('_or_', '/')}" for f, n in s["last_roll"].items() if n)
            if faces:
                out.append(f"Dice rolled outside the birdfeeder: {faces}")
        for r in range(4):
            if s["round"] > prev["round"] == r + 1:
                pts = [x["goal_points"][r] for x in s["players"]]
                out.append(f"Round {r + 1} goal ({_cap(goal_text(GOALS[s['goals'][r]]['count']))}): "
                           + ", ".join(f"{who(p)} {x}" for p, x in enumerate(pts)))
        if s["done"]:
            out.append("Game over")
        return out

    @staticmethod
    def _who(p: int, viewer: int | str | None, players: int) -> str:
        return "You" if p == viewer else f"P{p + 1}" if viewer in (ALL, None) or players > 2 else "Your opponent"

    def _changes(self, prev: dict, s: dict, p: int, viewer: int | str | None) -> list[str]:
        """What changed for seat ``p``, as verbs."""
        a, b = prev["players"][p], s["players"][p]
        own = viewer in (p, ALL)
        out = []
        was = {x["bird"]: (h, x) for h, r in a["board"].items() for x in r}
        now = {x["bird"]: (h, x) for h, r in b["board"].items() for x in r}
        new = [c for c in now if c not in was]
        out += [f"played {_bird(c)} in the {now[c][0]}" for c in new]
        out += [f"moved {_bird(c)} to the {now[c][0]}" for c in now if c in was and was[c][0] != now[c][0]]
        food = {f: b["food"][f] - a["food"][f] for f in FOODS}
        if gained := _foods({f: n for f, n in food.items() if n > 0}):
            out.append(f"gained {gained}")
        if spent := _foods({f: -n for f, n in food.items() if n < 0}):
            out.append(f"spent {spent}")
        for key, up, down in (("eggs", "laid {} on {}", "took {} from {}"), ("cached", "cached {} food on {}", ""),
                              ("tucked", "tucked {} under {}", "")):
            for c, (_, x) in now.items():
                n = x[key] - (was[c][1][key] if c in was else 0)
                if n:
                    amount = {"eggs": plural(abs(n), "egg"), "cached": str(n), "tucked": plural(abs(n), "card")}[key]
                    out.append((up if n > 0 else down).format(amount, _bird(c)))
        old, held = set(a["hand"]), set(b["hand"])
        drawn = held - old
        if drawn:
            open_ = {c for c in drawn if own or c in b["shown"]}
            names = [_bird(c) for c in sorted(open_)]
            if len(drawn) > len(open_):
                names.append(plural(len(drawn) - len(open_), "card") + " from the deck")
            out.append("drew " + ", ".join(names))
        gone = sorted((old - held) & set(s["discard"]) - set(prev["discard"]))
        if gone:
            out.append("discarded " + ", ".join(_bird(c) for c in gone))
        cards = Counter(b["bonus"]) - Counter(a["bonus"])
        if cards:
            out.append("kept " + (", ".join(BONUS[c]["name"] for c in cards) if own else "a new bonus card"))
        return out


INDEX = {a: i for i, a in enumerate(ACTIONS)}
PLUGIN = WingspanPlugin()

__all__ = ["PLUGIN", "WingspanPlugin", "answer_label", "bonus_progress", "card_catalog", "goal_count"]
