"""Replay-viewer plugin for 7 Wonders: turns a ``GameLog`` into render-ready JSON.

The generic viewer (``tabletop_rl.ui``) knows nothing about the game. It calls the
methods below and hands each view to the browser renderer
``tabletop_rl/ui/static/games/seven_wonders.js``.

View ``i`` is the state after ``i`` decisions (view 0 = the deal, the last
view = game over). It carries:

- ``title`` / ``marker`` / ``events``: the generic fields the shell shows
  (step label, jump-to markers, the "what happened" list);
- the public board plus every hand (replays are omniscient);
- ``players[p].next``: what seat ``p`` chooses at this decision (the logged
  action), so the renderer can highlight the card about to be played;
- ``players[p].events``: what happened to seat ``p`` in the decision that led
  here (built X paying ..., wonder stage, discarded, chained free, ...).

Static per-log data (card texts, wonder boards, seat labels) is in
``context(log)`` so it is not repeated in every view.
"""

from __future__ import annotations

from collections import Counter
from pathlib import Path
from typing import Any

from tabletop_rl.games.seven_wonders.card_text import (
    COLOR_LABEL, cost_sentence, effect_sentences, effects_label,
)
from tabletop_rl.games.seven_wonders.engine.cards import COLORS, Cost, Effect, load_cards, load_wonders
from tabletop_rl.games.seven_wonders.engine.game import (
    TURNS_PER_AGE, action_index, index_action, legal_actions, payment_choices, priced_actions, production,
    science_counts,
)
from tabletop_rl.games.seven_wonders.engine.log import GameLog, load, replay
from tabletop_rl.games.seven_wonders.engine.powers import discard_build_options
from tabletop_rl.games.seven_wonders.engine.scoring import CATEGORIES, score
from tabletop_rl.games.seven_wonders.engine.state import CARDS, PAY, WONDERS, Action, State

AGE_NAMES = {1: "Age I", 2: "Age II", 3: "Age III"}
ROMAN = ("I", "II", "III", "IV", "V")
DECISION_LABELS = {
    "pick": "everyone picks a card",
    "pay": "choosing how to pay neighbours",
    "discard_build": "Halikarnassos builds from the discard pile",
    "seventh": "Babylon plays its seventh card",
    "done": "game over",
}
CATEGORY_LABELS = {
    "military": "Military", "treasury": "Treasury", "wonder": "Wonder",
    "civilian": "Civilian (blue)", "science": "Science (green)",
    "commercial": "Commercial (yellow)", "guilds": "Guilds (purple)",
}


# --------------------------------------------------------------------------- #
# Card / wonder text
# --------------------------------------------------------------------------- #
def cost_text(cost: Cost) -> str:
    parts = []
    if cost.coin:
        parts.append(f"{cost.coin} coin" + ("s" if cost.coin > 1 else ""))
    for r, n in cost.resources().items():
        parts.append(f"{n} {r}" if n > 1 else r)
    return ", ".join(parts) or "free"


def _of_text(of: str, plural: bool = False) -> str:
    if of == "wonder_stages":
        return "wonder stage" + ("s" if plural else "")
    return f"{of} card" + ("s" if plural else "")


_SCOPE = {"self": "yours", "neighbors": "your neighbours'",
          "self_and_neighbors": "yours and your neighbours'"}


def effect_text(e: Effect) -> str:
    t = e.type
    if t == "produce":
        res = " / ".join(e.resources)
        s = f"produces {res}" if len(e.resources) == 1 else f"produces one of {res}"
        return s if e.tradable else s + " (not tradable)"
    if t == "vp":
        return f"{e.n} VP"
    if t == "coins":
        return f"+{e.n} coins"
    if t == "shields":
        return f"{e.n} shield" + ("s" if e.n > 1 else "")
    if t == "science":
        return f"science: {e.symbol}"
    if t == "science_choice":
        return "science: any one symbol (chosen at the end)"
    if t == "trade_discount":
        dirs = " and ".join(e.directions)
        return f"buy {e.kinds} resources for 1 coin from the {dirs} neighbour" + (
            "s" if len(e.directions) > 1 else "")
    if t == "coins_per":
        return f"+{e.n} coin per {_of_text(e.of)} ({_SCOPE[e.scope]}), now"
    if t == "vp_per":
        return f"{e.n} VP per {_of_text(e.of)} ({_SCOPE[e.scope]}) at the end"
    if t == "decorators":
        return "7 VP if your wonder is complete"
    if t == "play_seventh_card":
        return "play the seventh card of each Age"
    if t == "build_from_discard":
        return "build a card from the discard pile for free"
    if t == "free_first_of_each_color":
        return "build the first card of each colour for free"
    if t == "free_first_of_age":
        return "build the first card of each Age for free"
    if t == "free_last_of_age":
        return "build the last card of each Age for free"
    return t


def effect_data(e: Effect) -> dict[str, Any]:
    """An effect as plain JSON for the icon renderer (default fields left out)."""
    d: dict[str, Any] = {"type": e.type}
    if e.resources:
        d["resources"] = list(e.resources)
        d["tradable"] = e.tradable
    if e.n:
        d["n"] = e.n
    for k in ("symbol", "kinds", "of", "scope"):
        v = getattr(e, k)
        if v is not None:
            d[k] = v
    if e.directions:
        d["directions"] = list(e.directions)
    return d


def cost_data(cost: Cost) -> dict[str, int]:
    """``{"coin": n, resource: n, ...}`` with zero entries left out."""
    d = {"coin": cost.coin} if cost.coin else {}
    d.update(cost.resources())
    return d


def stage_data(st) -> dict[str, Any]:
    return {"cost": cost_text(st.cost), "effect": effects_text(st.effects),
            "cost_data": cost_data(st.cost),
            "effects": [effect_data(e) for e in st.effects],
            "label": effects_label(st.effects), "text": effect_sentences(st.effects),
            "cost_text": cost_sentence(st.cost)}


def wonder_catalog() -> list[dict[str, Any]]:
    """Every wonder, both sides, for the rules page."""
    out = []
    for w in load_wonders():
        sides = {}
        for side_name in ("day", "night"):
            sd = w.side(side_name)
            sides[side_name] = {"name": sd.name, "resource": sd.resource,
                                "stages": [stage_data(st) for st in sd.stages]}
        out.append({"id": w.id, "name": w.name, "sides": sides})
    return out


def effects_text(effects) -> str:
    return "; ".join(effect_text(e) for e in effects) or "no effect"


def _card_catalog() -> dict[str, dict[str, Any]]:
    cards = load_cards()
    by_in: dict[str, list[str]] = {}
    by_out: dict[str, list[str]] = {}
    for c in cards:
        for s in c.chain_in:
            by_in.setdefault(s, []).append(c.name)
        for s in c.chain_out:
            by_out.setdefault(s, []).append(c.name)
    out = {}
    for c in cards:
        upgrades = sorted({n for s in c.chain_out for n in by_in.get(s, [])})
        free_from = sorted({n for s in c.chain_in for n in by_out.get(s, [])})
        tip = [f"{c.name} — Age {ROMAN[c.age - 1]}, {c.color}",
               f"Cost: {cost_text(c.cost)}",
               f"Effect: {effects_text(c.effects)}"]
        if free_from:
            tip.append(f"Free if you have: {', '.join(free_from)}")
        if upgrades:
            tip.append(f"Chains to (free): {', '.join(upgrades)}")
        sym_from = {sym: sorted({n for n in by_out.get(sym, [])}) for sym in c.chain_in}
        sym_to = {sym: sorted({n for n in by_in.get(sym, [])}) for sym in c.chain_out}
        out[c.id] = {"name": c.name, "color": c.color, "age": c.age,
                     "kind": COLOR_LABEL[c.color],
                     "cost": cost_text(c.cost), "effect": effects_text(c.effects),
                     "tip": "\n".join(tip),
                     # card face caption and tooltip sentences (card_text.py)
                     "label": effects_label(c.effects),
                     "text": effect_sentences(c.effects),
                     "cost_text": cost_sentence(c.cost),
                     # structured, for the card faces
                     "cost_data": cost_data(c.cost),
                     "effects": [effect_data(e) for e in c.effects],
                     "chain_in": list(c.chain_in), "chain_out": list(c.chain_out),
                     "chain_from": sym_from, "chain_to": sym_to,
                     "free_from": free_from, "upgrades": upgrades}
    return out


_CATALOG: dict[str, dict[str, Any]] | None = None


def card_catalog() -> dict[str, dict[str, Any]]:
    global _CATALOG
    if _CATALOG is None:
        _CATALOG = _card_catalog()
    return _CATALOG


def _name(cid: str) -> str:
    return CARDS[cid].name


# --------------------------------------------------------------------------- #
# Labels
# --------------------------------------------------------------------------- #
def seat_label(p: int) -> str:
    return f"P{p + 1}"


def pay_text(left: int, right: int, bank: int, p: int, n: int) -> str:
    parts = []
    if left:
        parts.append(f"{left} to {seat_label((p + 1) % n)} (left)")
    if right:
        parts.append(f"{right} to {seat_label((p - 1) % n)} (right)")
    if bank:
        parts.append(f"{bank} to the bank")
    return ", ".join(parts)


def action_label(a: Action, held: Action | None = None) -> str:
    """Short label of an action (no state needed)."""
    if a.kind == PAY:
        left, right = a.card_id
        s = f"pay {left} left / {right} right"
        return s if held is None else f"{action_label(held)} — {s}"
    name = _name(a.card_id)
    return {
        "build": f"Build {name}",
        "build_free": f"Build {name} free (Olympia)",
        "wonder": f"Wonder stage with {name}",
        "discard": f"Discard {name} (+3)",
    }.get(a.kind, f"{a.kind} {name}")


# --------------------------------------------------------------------------- #
# Plugin
# --------------------------------------------------------------------------- #
class SevenWondersPlugin:
    name = "seven_wonders"
    title = "7 Wonders (2nd ed.)"
    renderer = "games/seven_wonders.js"
    stylesheet = "games/seven_wonders.css"
    rules_page = "games/seven_wonders_rules.html"
    # Public listing for the landing page and the game hub. The bot numbers are
    # from `evaluate --agent models/v2/latest.npz --games 6000` on 2026-12-22
    # (without thinking ahead, 6000+ games per table); refresh them when the model changes.
    about = {
        "featured": True,   # the home page's main game
        "image": "/static/games/seven_wonders.jpg",
        "tile": "/static/games/seven_wonders_tile.jpg",
        # both from scripts/site_stats.py
        "training": "/static/games/seven_wonders_training.json",
        "strategy": "/static/games/seven_wonders_strategy.json",
        "article": {"href": "/blog/seven-wonders-three-players", "title": "What a self-taught bot says about three-player 7 Wonders"},
        "tagline": "Draft cards over three ages to build a city and one of the seven wonders.",
        "players": "3 players",
        "length": "18 picks over three ages",
        "sample": "@samples/seven_wonders/v2-agent-selfplay_seed2044.json",
        "review": "@samples/seven_wonders/review-example_seed33.json",   # scripts/make_review_sample.py
        "credit": ("7 Wonders is a game by Antoine Bauza, published by Repos Production. This is an "
                   "unofficial fan project; card names and rules belong to their owners."),
        "official_rules": "https://rprod.com/en/games/7-wonders",
        "bot": {
            "name": "v2",
            "trained_games": 4867584,
            "wins": [
                {"vs": "greedy bots", "rate": 0.910},
                {"vs": "military bots", "rate": 0.845},
                {"vs": "science bots", "rate": 0.971},
                {"vs": "a mixed table", "rate": 0.906},
            ],
            "avg_score": 61.9,
            "opp_avg_score": 47.2,
        },
    }

    def reference(self) -> dict[str, Any]:
        """Static game data for the rules page: every card and wonder side."""
        return {"cards": card_catalog(), "colors": list(COLORS), "wonders": wonder_catalog()}

    def rename(self, raw: dict, names: list[str]) -> None:
        """Put ``names`` in a raw log in place of the players' own."""
        raw["bots"] = list(names)

    # ------------------------------------------------------------- loading
    def matches(self, raw: dict) -> bool:
        if raw.get("game") is not None:
            return raw.get("game") == self.name
        return all(k in raw for k in ("wonders", "sides", "actions", "seed"))

    def load_log(self, path: str | Path) -> GameLog:
        return load(path)

    def meta(self, log: GameLog) -> dict[str, Any]:
        players = [self._seat_name(log, p) for p in range(log.n_players)]
        winner = None
        if log.final_scores and log.placing:
            best = log.placing[0]
            top = log.final_scores[best]["total"]
            # ties on total are broken by coins, which the log does not keep;
            # placing[0] is the engine's winner
            winner = f"{players[best]} ({top})"
        return {
            "title": " vs ".join(log.bots) if log.bots else f"{log.n_players} players",
            "seed": log.seed,
            "players": players,
            "winner": winner,
            "decisions": len(log.actions),
            "annotated": bool(log.annotations),
        }

    def _seat_name(self, log: GameLog, p: int) -> str:
        bot = log.bots[p] if p < len(log.bots) else "?"
        w = WONDERS[log.wonders[p]].name
        return f"{seat_label(p)} {bot} · {w} ({log.sides[p]})"

    # ------------------------------------------------------------- context
    def context(self, log: GameLog) -> dict[str, Any]:
        seats = []
        for p in range(log.n_players):
            side = WONDERS[log.wonders[p]].side(log.sides[p])
            seats.append({
                "label": seat_label(p),
                "bot": log.bots[p] if p < len(log.bots) else "?",
                "wonder_id": log.wonders[p],
                "wonder": side.name,
                "side": log.sides[p],
                "resource": side.resource,
                "stages": [stage_data(st) for st in side.stages],
            })
        return {"cards": card_catalog(), "colors": list(COLORS), "seats": seats}

    # ------------------------------------------------------------- views
    def views(self, log: GameLog) -> list[dict[str, Any]]:
        states = replay(log, check=False)
        out = []
        seen_ages: set[int] = set()
        for i, s in enumerate(states):
            prev = states[i - 1] if i else None
            acts = log.actions[i - 1] if i else {}
            nxt = log.actions[i] if i < len(log.actions) else {}
            v = self._view(i, s, prev, acts, nxt)
            if s.is_terminal:
                v["marker"] = "End"
            elif s.age not in seen_ages:
                seen_ages.add(s.age)
                v["marker"] = AGE_NAMES[s.age]
            out.append(v)
        return out

    def _view(self, i: int, s: State, prev: State | None, acts: dict[int, Action],
              nxt: dict[int, Action]) -> dict[str, Any]:
        n = s.n_players
        kind = s.pending.kind
        sc = score(s)
        per_player_events, events = self._events(s, prev, acts) if prev is not None else (
            [[] for _ in range(n)], ["Cards dealt for Age I"])
        moves = self._moves(s, prev) if prev is not None else [[] for _ in range(n)]
        players = []
        for p in range(n):
            info = s.info(p)
            prod = production(s, p)
            prod_parts = [f"{r}×{k}" if k > 1 else r for r, k in prod["fixed"].items()]
            prod_parts += ["/".join(c) for c in prod["choice"]]
            city: dict[str, list[str]] = {c: [] for c in COLORS}
            for cid in s.cities[p]:
                city[CARDS[cid].color].append(cid)
            pl: dict[str, Any] = {
                "coins": s.coins[p],
                "shields": info.shields,
                "military": list(s.military[p]),
                "military_points": sum(s.military[p]),
                "science": science_counts(s, p),
                "stages_built": len(s.wonder_cards[p]),
                "wonder_cards": list(s.wonder_cards[p]),
                "vp": sc[p].total,
                "production": ", ".join(prod_parts),
                "city": city,
                "hand": list(s.hands[p]),
                "pending": kind if p in s.pending.players else None,
                "next": None,
                "events": per_player_events[p],
                "moves": moves[p],
                # change since the previous view (for badges / coin pulses)
                "coins_delta": s.coins[p] - prev.coins[p] if prev is not None else 0,
                "military_new": list(s.military[p][len(prev.military[p]):]) if prev is not None else [],
            }
            if p in nxt:
                a = nxt[p]
                held = None
                if a.kind == PAY and s.held and s.held[p] is not None:
                    held = Action(*s.held[p])
                pl["next"] = {
                    "kind": a.kind,
                    "card": held.card_id if held else (a.card_id if a.kind != PAY else None),
                    "card_kind": held.kind if held else a.kind,
                    "label": action_label(a, held),
                }
                if kind == "discard_build":
                    pl["next"]["label"] = f"Build {_name(a.card_id)} from the discard (free)"
            if kind == PAY and s.held and s.held[p] is not None:
                h = Action(*s.held[p])
                pl["held"] = action_label(h)
                pl["held_card"] = {"card": h.card_id, "card_kind": h.kind}
                if p in s.pending.players:
                    pl["pay_options"] = [
                        {"left": o.left, "right": o.right, "bank": o.bank,
                         "chosen": p in nxt and tuple(nxt[p].card_id) == (o.left, o.right)}
                        for o in payment_choices(s, p)]
            if kind == "discard_build" and p in s.pending.players:
                pl["discard_options"] = discard_build_options(s, p)
            players.append(pl)
        age_name = AGE_NAMES[s.age]
        title = (f"Game over" if s.is_terminal else
                 f"{age_name} · turn {s.turn} · {DECISION_LABELS[kind]}")
        return {
            "step": i,
            "title": title,
            "age": s.age,
            "turn": s.turn,
            "pass": "right" if s.age == 2 else "left",
            "decision": {"kind": kind, "players": list(s.pending.players),
                         "label": DECISION_LABELS[kind]},
            "players": players,
            "discard": list(s.discard),
            "events": events,
        }

    # ------------------------------------------------------------- moves
    def _moves(self, s: State, prev: State) -> list[list[dict[str, Any]]]:
        """Structured per-seat card movements of the decision that led to ``s``
        (for badges and the step animation). Each move: ``card``, ``kind``
        (build | build_free | wonder | discard | leftover), ``src`` (hand |
        discard), ``dst`` (city | wonder | discard), plus for played cards
        ``pay`` [left, right, bank], ``gain`` (coins this turn incl. trade
        income), ``via`` (paid | own | nocost | chain | olympia | discard_pile),
        ``stage`` (wonder stage index) and ``seventh`` (Babylon's extra card)."""
        n = s.n_players
        out: list[list[dict[str, Any]]] = [[] for _ in range(n)]
        if s.pending.kind == PAY and prev.pending.kind != PAY:
            return out   # picks are held, nothing has moved yet
        src_kind = prev.held_kind if prev.pending.kind == PAY else prev.pending.kind
        for e in s.last:
            p, cid, k = e["player"], e["card"], e["kind"]
            left, right, bank = e.get("pay", [0, 0, 0])
            m: dict[str, Any] = {"card": cid, "kind": k, "src": "hand",
                                 "pay": [left, right, bank], "gain": e.get("gain", 0),
                                 "seventh": src_kind == "seventh"}
            if e.get("from_discard"):
                m.update(src="discard", dst="city", via="discard_pile", kind="build")
            elif k in ("build", "build_free"):
                m["dst"] = "city"
                card = CARDS[cid]
                if k == "build_free":
                    m["via"] = "olympia"
                elif left or right or bank:
                    m["via"] = "paid"
                elif card.cost.is_free:
                    m["via"] = "nocost"
                elif set(card.chain_in) & prev.info(p).chain_symbols:
                    m["via"] = "chain"
                else:
                    m["via"] = "own"
            elif k == "wonder":
                m.update(dst="wonder", stage=e.get("stage", 0),
                         via="paid" if (left or right or bank) else "own")
            else:
                m["dst"] = "discard"
            out[p].append(m)
        if src_kind == "pick" and prev.turn == TURNS_PER_AGE:
            played = {e["player"]: e["card"] for e in s.last}
            for p in range(n):
                left_over = list(prev.hands[p])
                if p in played and played[p] in left_over:
                    left_over.remove(played[p])
                for cid in left_over:
                    if cid in s.discard and not (s.pending.kind == "seventh" and p in s.pending.players):
                        out[p].append({"card": cid, "kind": "leftover", "src": "hand", "dst": "discard"})
        return out

    # ------------------------------------------------------------- events
    def _events(self, s: State, prev: State, acts: dict[int, Action],
                viewer: int | None = None):
        """What happened in the step ``prev -> s``: ``(per_seat, all)`` texts.
        ``viewer`` None: omniscient (replays). Otherwise only what seat
        ``viewer`` may know (play mode): held picks, the card under a wonder
        stage, other seats' discarded cards and leftover cards stay hidden
        (``SPECTATOR``: a viewer who owns no seat sees only public events)."""
        n = s.n_players
        own = lambda p: viewer is None or p == viewer  # noqa: E731
        per: list[list[str]] = [[] for _ in range(n)]
        events: list[str] = []

        def add(p: int | None, text: str) -> None:
            if p is None:
                events.append(text)
            else:
                per[p].append(text)
                events.append(f"{seat_label(p)} {text}")

        src = prev.held_kind if prev.pending.kind == PAY else prev.pending.kind
        if s.pending.kind == PAY and prev.pending.kind != PAY:
            # picks are held until the payment decision; replays may show them
            if viewer is not None:
                if viewer in s.pending.players:
                    add(viewer, "must choose how to pay for the pick")
                return per, events
            for p in sorted(acts):
                if p in s.pending.players:
                    add(p, f"picked “{action_label(acts[p])}” and must choose how to pay")
                else:
                    add(p, f"picked “{action_label(acts[p])}” (resolves after payment)")
            return per, events

        for e in s.last:
            p = e["player"]
            cid = e["card"]
            name = _name(cid)
            left, right, bank = e.get("pay", [0, 0, 0])
            paid = pay_text(left, right, bank, p, n)
            gain = e.get("gain", 0)
            suffix = " as its seventh card (Babylon)" if src == "seventh" else ""
            k = e["kind"]
            if e.get("from_discard"):
                text = f"built {name} from the discard pile for free (Halikarnassos)"
            elif k == "build_free":
                text = f"built {name} for free (Olympia)"
            elif k == "build":
                card = CARDS[cid]
                if paid:
                    text = f"built {name}, paying {paid}"
                elif card.cost.is_free:
                    text = f"built {name} (no cost)"
                elif set(card.chain_in) & prev.info(p).chain_symbols:
                    text = f"built {name} free via chain"
                else:
                    text = f"built {name} with own resources"
            elif k == "wonder":
                stage = e.get("stage", 0)
                text = (f"built wonder stage {ROMAN[stage]} (tucked {name})" if own(p)
                        else f"built wonder stage {ROMAN[stage]}")
                if paid:
                    text += f", paying {paid}"
            else:
                text = f"discarded {name} for 3 coins" if own(p) else "discarded a card for 3 coins"
                gain -= 3
            text += suffix
            if gain > 0:
                text += f" · +{gain} coin" + ("s" if gain > 1 else "") + " this turn"
            add(p, text)

        # trade income received by players who did not act (e.g. Babylon's
        # seventh card or a Halikarnassos build paid nothing to them)
        acted = {e["player"] for e in s.last}
        for p in range(n):
            if p not in acted and s.coins[p] > prev.coins[p]:
                add(p, f"received {s.coins[p] - prev.coins[p]} coins in trade")

        # end of an Age's sixth turn: leftover cards
        if src == "pick" and prev.turn == TURNS_PER_AGE:
            played = {e["player"]: e["card"] for e in s.last}
            for p in range(n):
                left_over = list(prev.hands[p])
                if p in played and played[p] in left_over:
                    left_over.remove(played[p])
                if not own(p):
                    continue
                for cid in left_over:
                    if s.pending.kind == "seventh" and p in s.pending.players:
                        add(p, f"keeps {_name(cid)} for the seventh-card turn (Babylon)")
                    elif cid in s.discard:
                        add(p, f"last card {_name(cid)} is discarded")

        # military at the end of an Age
        if any(len(s.military[p]) > len(prev.military[p]) for p in range(n)):
            age = prev.age
            parts = []
            for p in range(n):
                new = s.military[p][len(prev.military[p]):]
                toks = " ".join(f"{t:+d}" for t in new) or "no change"
                parts.append(f"{seat_label(p)} {toks}")
            events.append(f"Military ({AGE_NAMES[age]}): " + ", ".join(parts))
            for p in range(n):
                new = s.military[p][len(prev.military[p]):]
                if new:
                    per[p].append("military: " + " ".join(f"{t:+d}" for t in new))
        if s.is_terminal:
            events.append("Game over")
        elif s.age > prev.age:
            events.append(f"{AGE_NAMES[s.age]} begins: new hands dealt")
        return per, events

    # ------------------------------------------------------------- final
    def final(self, log: GameLog) -> dict[str, Any]:
        players = [self._seat_name(log, p) for p in range(log.n_players)]
        rows = []
        if log.final_scores:
            place = {seat: i + 1 for i, seat in enumerate(log.placing)}
            rows.append({"label": "Place", "values": [_ordinal(place[p]) for p in range(log.n_players)]})
            for c in CATEGORIES:
                rows.append({"label": CATEGORY_LABELS.get(c, c),
                             "values": [b[c] for b in log.final_scores]})
            rows.append({"label": "Total", "values": [b["total"] for b in log.final_scores],
                         "total": True})
            end = replay(log, check=False)[-1]
            seats = range(log.n_players)
            rows.append({"label": "Coins left (tiebreak)", "values": [end.coins[p] for p in seats]})
            rows.append({"label": "Cards built", "values": [len(end.cities[p]) for p in seats]})
            rows.append({"label": "Wonder stages", "values": [
                f"{len(end.wonder_cards[p])}/{len(end.wonder_side(p).stages)}" for p in seats]})
        return {"players": players, "rows": rows, "placing": list(log.placing)}

    # ------------------------------------------------------------- annotations
    def annotations(self, log: GameLog) -> dict[int, list[dict[str, Any]]]:
        out: dict[int, list[dict[str, Any]]] = {}
        states = replay(log, check=False) if log.annotations else []
        for i, per in sorted(log.annotations.items()):
            chosen_acts = log.actions[i] if i < len(log.actions) else {}
            rows = []
            for p, ann in sorted(per.items()):
                chosen = action_index(chosen_acts[p]) if p in chosen_acts else None
                # an index names a card, not which copy: Glassworks is another
                # card id in Age II, so look the move up among the legal ones
                legal = {action_index(a): a for a in legal_actions(states[i], p)} if i < len(states) else {}
                moves = []
                for k, prob in ann.get("probs", {}).items():
                    move = {"label": f"action {k}", "action": int(k), "p": float(prob), "chosen": int(k) == chosen}
                    try:
                        act = legal.get(int(k)) or index_action(int(k))
                        move["label"] = action_label(act)
                        if act.kind != PAY:   # lets the renderer put the odds on the card
                            move.update(card=act.card_id, kind=act.kind)
                    except (ValueError, KeyError):
                        pass
                    moves.append(move)
                moves.sort(key=lambda m: -m["p"])
                row: dict[str, Any] = {"player": seat_label(p), "seat": p, "moves": moves}
                if ann.get("value") is not None:
                    row["value"] = float(ann["value"])
                rows.append(row)
            out[i] = rows
        return out


    # ------------------------------------------------------------- play mode
    # The generic play session (tabletop_rl/ui/play.py) drives a SevenWondersEnv
    # and asks for one seat's view at a time. A play view has the replay
    # view's shape minus everything that seat may not know: other seats'
    # hands (a count only), their held picks and payment state, the cards
    # under their wonder stages, the discard pile's faces (only counts and
    # ages; Halikarnassos sees the faces while it searches the pile) and
    # other seats' discarded / leftover cards. The seat's own entry gains
    # ``legal`` (every legal move with its action index and cheapest
    # payment), ``blocked`` (why a hand card cannot be built / used for a
    # stage) and indexed, cheapest-first ``pay_options``.
    # ``seat`` None is a spectator: every seat is shown as an "other" seat,
    # nobody gets ``legal`` / ``blocked`` / ``pay_options``, and ``you`` is None.
    def play_snapshot(self, env) -> State:
        return env.state   # states are immutable: step() returns a new one

    def play_context(self, env, names: list[str]) -> dict[str, Any]:
        s = env.state
        log = GameLog(seed=s.seed, n_players=s.n_players, wonders=list(s.wonders),
                      sides=list(s.sides), bots=list(names))
        return self.context(log)

    def play_events(self, prev: State | None, env, seat: int | None) -> list[str]:
        if prev is None:
            return ["Cards dealt for Age I"]
        return self._events(env.state, prev, {}, viewer=_viewer(seat))[1]

    def play_view(self, env, seat: int | None, prev: State | None, step: int) -> dict[str, Any]:
        s: State = env.state
        n = s.n_players
        v = self._view(step, s, prev, {}, {})
        if prev is not None:
            per, events = self._events(s, prev, {}, viewer=_viewer(seat))
        else:
            per, events = [[] for _ in range(n)], ["Cards dealt for Age I"]
        v["events"] = events
        v["you"] = seat
        kind = s.pending.kind
        searching = kind == "discard_build" and seat in s.pending.players

        # a pay decision is an engine detail: to everyone but the payers it
        # looks like the pick is still going on
        if kind == PAY:
            acting = [p for p, h in enumerate(s.held) if h is not None]
            payer = seat in s.pending.players
            shown = PAY if payer else s.held_kind
            others = [p for p in acting if p != seat]
            v["decision"] = {"kind": shown, "players": acting if payer else others,
                             "label": DECISION_LABELS[shown]}
            if not payer:
                v["title"] = f"{AGE_NAMES[s.age]} · turn {s.turn} · {DECISION_LABELS[s.held_kind]}"
            for p, pl in enumerate(v["players"]):
                if p == seat:
                    pl["pending"] = PAY if payer else None
                else:
                    pl["pending"] = s.held_kind if p in acting else None

        v["discard_count"] = len(s.discard)
        v["discard_ages"] = [CARDS[c].age for c in s.discard]
        if not searching:
            v["discard"] = []
        for p, pl in enumerate(v["players"]):
            pl["events"] = per[p]
            pl["wonder_ages"] = [CARDS[c].age for c in s.wonder_cards[p]]
            pl["hand_count"] = len(s.hands[p])
            if p == seat:
                continue
            pl["hand"] = []
            pl["wonder_cards"] = [None] * len(s.wonder_cards[p])
            pl["next"] = None
            for k in ("held", "held_card", "pay_options", "discard_options"):
                pl.pop(k, None)
            moves = []
            for m in pl["moves"]:
                # a card going face down (wonder stage, discard, an Age's
                # leftover) moves in public, but its face stays hidden
                if m["dst"] in ("wonder", "discard"):
                    m = {**m, "card": None, "age": CARDS[m["card"]].age}
                moves.append(m)
            pl["moves"] = moves
        if seat is not None and seat in s.pending.players:
            self._play_choices(s, seat, v["players"][seat])
        return v

    def _play_choices(self, s: State, seat: int, me: dict[str, Any]) -> None:
        kind = s.pending.kind
        if kind == PAY:
            opts = sorted(payment_choices(s, seat), key=lambda o: (o.total, max(o.left, o.right), o.left))
            me["pay_options"] = [
                {"left": o.left, "right": o.right, "bank": o.bank, "chosen": False,
                 "index": action_index(Action(PAY, (o.left, o.right)))} for o in opts]
            return
        if kind == "discard_build":
            me["legal"] = [{"kind": "build", "card": cid, "index": action_index(Action("build", cid)),
                            "pay": [0, 0, 0], "note": "free, from the discard pile"}
                           for cid in discard_build_options(s, seat)]
            return
        info = s.info(seat)
        legal = []
        for a, pay in priced_actions(s, seat):
            entry = {"kind": a.kind, "card": a.card_id, "index": action_index(a),
                     "pay": [pay.left, pay.right, pay.bank]}
            if a.kind in ("build", "wonder"):
                entry["options"] = len(payment_choices(s, seat, a))
            if a.kind == "build" and pay.total == 0:
                card = CARDS[a.card_id]
                entry["note"] = ("free" if card.cost.is_free else
                                 "free by chain" if set(card.chain_in) & info.chain_symbols else
                                 "own resources")
            elif a.kind == "wonder" and pay.total == 0:
                entry["note"] = "own resources"
            elif a.kind == "build_free":
                entry["note"] = "free (Olympia)"
            legal.append(entry)
        me["legal"] = legal
        have = {(e["kind"], e["card"]) for e in legal}
        side = s.wonder_side(seat)
        blocked: dict[str, dict[str, str]] = {}
        for cid in s.hands[seat]:
            why = {}
            if ("build", cid) not in have:
                why["build"] = "already built" if CARDS[cid].name in info.names else "can't afford"
            if ("wonder", cid) not in have:
                why["wonder"] = ("wonder complete" if len(s.wonder_cards[seat]) >= len(side.stages)
                                 else "can't afford the stage")
            blocked[cid] = why
        me["blocked"] = blocked


SPECTATOR = -1   # ``_events`` viewer for a spectator: no seat is "own"


def _viewer(seat: int | None) -> int:
    """The ``_events`` viewer of a play seat (None: a spectator, who must
    not get the omniscient replay text that ``viewer=None`` means there)."""
    return SPECTATOR if seat is None else seat


def _ordinal(n: int) -> str:
    return f"{n}{ {1: 'st', 2: 'nd', 3: 'rd'}.get(n if n < 20 else n % 10, 'th') }"


PLUGIN = SevenWondersPlugin()
