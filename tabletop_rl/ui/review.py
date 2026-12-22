"""Game reviews: how a person's moves compare with the trained bot's.

While a game is played, ``play.py`` has the game's default agent look at every
decision a person makes (from that seat's own view, before the move resolves)
and stores its move probabilities beside the bots'. The saved log names those
decisions in a ``review`` block::

    "review": {"by": "agent:v1/latest.npz", "steps": {"0": [0, 1, 2]}}   # seat -> steps

This module turns that block plus the plugin's annotation rows into the
summary the replay viewer shows. It knows nothing about any game.

The probabilities say what the bot would do, not how much a move costs: a
difference is worth a look, not proof of a mistake.
"""

from __future__ import annotations

from typing import Any

APART = 0.10     # a different move counts once the bot preferred its own by this much
CLOSE = 0.60     # a close call: the bot's favourite move was below this
MAX_CLOSE = 3


def review_of(raw: Any, annotations: dict[int, list[dict]], names: list[str]) -> dict | None:
    """``{"by", "players": [{seat, name, decisions, agreed, apart, close}]}`` or
    None. ``apart``: every decision where the player chose something the bot
    clearly wouldn't have, biggest difference first; ``close``: decisions the
    bot itself found hard. Forced moves are left out. Marks the reviewed rows
    of ``annotations`` with ``"review": True``."""
    block = raw.get("review") if isinstance(raw, dict) else None
    if not isinstance(block, dict) or not isinstance(block.get("steps"), dict):
        return None
    players = []
    for key, steps in sorted(block["steps"].items(), key=lambda kv: int(kv[0])):
        seat, seen = int(key), []
        for step in steps:
            row = next((r for r in annotations.get(int(step), []) if r.get("seat") == seat), None)
            if row is None:
                continue
            row["review"] = True
            moves = row.get("moves") or []
            played = next((m for m in moves if m["chosen"]), None)
            if played is None or len(moves) < 2:
                continue
            best = max(moves, key=lambda m: m["p"])
            # a tie with the bot's favourite is agreement
            best = played if played["p"] >= best["p"] else best
            seen.append({"step": int(step), "same": best is played,
                         "played": _brief(played), "best": _brief(best)})
        if not seen:
            continue
        gap = lambda d: d["best"]["p"] - d["played"]["p"]  # noqa: E731
        apart = sorted((d for d in seen if gap(d) >= APART), key=lambda d: -gap(d))
        close = sorted((d for d in seen if d["best"]["p"] < CLOSE and d not in apart), key=lambda d: d["best"]["p"])
        players.append({"seat": seat, "name": names[seat] if seat < len(names) else f"Player {seat + 1}",
                        "decisions": len(seen), "agreed": sum(d["same"] for d in seen),
                        "apart": apart, "close": close[:MAX_CLOSE]})
    return {"by": str(block.get("by") or ""), "players": players} if players else None


def _brief(m: dict) -> dict:
    return {"label": m["label"], "p": round(m["p"], 4)}
