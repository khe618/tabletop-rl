"""Game reviews: how a person's moves compare with the trained bot's.

While a game is played, ``play.py`` has the game's default agent look at every
decision a person makes (from that seat's own view, before the move resolves)
and stores its move probabilities beside the bots'. The saved log names those
decisions in a ``review`` block::

    "review": {"by": "agent:v1/latest.npz", "steps": {"0": [0, 1, 2]}}   # seat -> steps

This module turns that block plus the plugin's annotation rows into the
summary the replay viewer shows. It knows nothing about any game.

The probabilities say what the bot would do, not how much a move costs: two
equally good moves can be 95% and 5%. What a move costs comes from the
``analysis`` of the game (``analysis.py``), once it is there: how much less
often the player wins after it than after the best move tried.
"""

from __future__ import annotations

from typing import Any

APART = 0.10     # a different move counts once the bot preferred its own by this much
COSTLY = 0.05    # a move is costly once it loses this much win chance ...
CLEAR = 2.0      # ... and that is this many standard errors from nothing


def add_worth(annotations: dict[int, list[dict]], analysis: dict | None) -> None:
    """Put the analysis' numbers on the moves of ``annotations``: ``win`` (the
    player's chance to win after it), ``loss`` (against the best move tried)
    and ``clear`` (the loss is more than luck of the playouts)."""
    for step, seats in ((analysis or {}).get("moves") or {}).items():
        for row in annotations.get(int(step), []):
            worth = seats.get(str(row.get("seat"))) or {}
            for m in row.get("moves") or []:
                got = worth.get(str(m.get("action")))
                if got:
                    m["win"], m["loss"], se = got
                    m["clear"] = m["loss"] > 0 and m["loss"] >= CLEAR * se


def review_of(raw: Any, annotations: dict[int, list[dict]], names: list[str]) -> dict | None:
    """``{"by", "players": [{seat, name, decisions, agreed, apart, costly, judged}]}``
    or None. ``apart``: every decision where the player chose something the bot
    clearly wouldn't have, biggest difference first; ``costly``: those that
    clearly lost win chance, worst first, and ``judged`` how many decisions
    have been worked out (both need ``add_worth`` first). Forced moves are left
    out. Marks the reviewed rows of ``annotations`` with ``"review": True``."""
    block = raw.get("review") if isinstance(raw, dict) else None
    if not isinstance(block, dict) or not isinstance(block.get("steps"), dict):
        return None
    players = []
    for key, steps in sorted(block["steps"].items(), key=lambda kv: int(kv[0])):
        seat, seen, costly, judged = int(key), [], [], 0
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
            if "win" in played:
                judged += 1
                if played["clear"] and played["loss"] >= COSTLY:
                    better = max((m for m in moves if "win" in m), key=lambda m: m["win"])
                    costly.append({"step": int(step), "loss": played["loss"],
                                   "played": _brief(played), "better": _brief(better)})
        if not seen:
            continue
        gap = lambda d: d["best"]["p"] - d["played"]["p"]  # noqa: E731
        apart = sorted((d for d in seen if gap(d) >= APART), key=lambda d: -gap(d))
        players.append({"seat": seat, "name": names[seat] if seat < len(names) else f"Player {seat + 1}",
                        "decisions": len(seen), "agreed": sum(d["same"] for d in seen), "apart": apart,
                        "costly": sorted(costly, key=lambda d: -d["loss"]), "judged": judged})
    return {"by": str(block.get("by") or ""), "players": players} if players else None


def _brief(m: dict) -> dict:
    return {"label": m["label"], "p": round(m["p"], 4), **({"win": m["win"]} if "win" in m else {})}
