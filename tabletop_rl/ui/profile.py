"""The numbers on a player's profile (``/me``, and ``/players/<id>`` for others), for any game.

Each finished game an account played is boiled down once to its ``facts``, a small
JSON object kept beside the link in ``user_games``: replaying every log on every
visit would be slow on a small server. They are worked out on a visit, a few
seconds' worth at a time, and again once the game's move analysis is there
(``analysis.py``). ``summary`` adds them up, game by game.

Everything comes from the plugin contracts (``plugins.py``), so a new game needs
nothing here; what a game doesn't say (points by category, a review) is left out.
Facts hold no names. Others see only games listed on the site (``accounts.LISTED``).
"""

from __future__ import annotations

from typing import Any

from .review import add_worth, review_of

VERSION = 1        # of the facts; older ones are worked out again
RECENT = 30        # games in the graph
WORST = 5          # moves to look at again
KEEP = 3           # costly moves with their names, per game
OPPONENTS = ("trained", "scripted", "people")


def _number(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _points(final: dict, seat: int) -> tuple[float | None, list[list]]:
    """The seat's total, and ``[label, its points, the others' average]`` per
    category: the rows above the total, if they really add up to it."""
    rows = final.get("rows") or []
    at = next((i for i, r in enumerate(rows) if r.get("total")), None)
    if at is None or not all(_number(v) for v in rows[at]["values"]):
        return None, []
    total = rows[at]["values"]
    parts = [r for r in rows[:at] if all(_number(v) for v in r["values"])]
    if len(parts) < 2 or any(abs(sum(r["values"][p] for r in parts) - t) > 1e-6 for p, t in enumerate(total)):
        return total[seat], []
    n = len(total) - 1
    return total[seat], [[r["label"], r["values"][seat], round((sum(r["values"]) - r["values"][seat]) / max(1, n), 3)]
                         for r in parts]


def _opponents(raw: dict, seat: int) -> str | None:
    """``people`` if any other seat is a person's, else ``trained`` if any bot
    is, else ``scripted``; None if the log doesn't say."""
    others = [s for i, s in enumerate(raw.get("seats") or []) if i != seat]
    if not others:
        return None
    if any(s.get("kind") == "human" for s in others):
        return "people"
    return "trained" if any(str(s.get("bot")).startswith("agent:") for s in others) else "scripted"


def facts_of(plugin: Any, raw: dict, log: Any, seat: int, block: dict | None) -> dict:
    """What a profile needs from one game. ``block``: its analysis, if done."""
    final = plugin.final(log)
    score, parts = _points(final, seat)
    out = {"v": VERSION, "game": plugin.name, "players": len(final["players"]), "score": score, "parts": parts,
           "against": _opponents(raw, seat), "analysed": block is not None, "costly": None}
    if block is None:
        return out
    rows = plugin.annotations(log)
    add_worth(rows, block)
    review = review_of(raw, rows, final["players"])
    me = next((p for p in (review or {}).get("players", []) if p["seat"] == seat), None)
    if me and me["judged"]:
        views = plugin.views(log) if me["costly"] else []
        out["costly"] = {"n": len(me["costly"]), "loss": round(sum(d["loss"] for d in me["costly"]), 4), "worst": [
            {"step": d["step"], "loss": d["loss"], "played": d["played"]["label"], "better": d["better"]["label"],
             "when": ", ".join(str(views[d["step"]].get("title") or "").split(" · ")[:2])} for d in me["costly"][:KEEP]]}
    return out


def _tally(rows: list[dict]) -> dict:
    """``even``: the games someone no better or worse than the table would win."""
    return {"played": len(rows), "won": sum(r["place"] == 1 for r in rows),
            "even": round(sum(1 / r["facts"]["players"] for r in rows), 3)}


def summary(rows: list[dict], titles: dict[str, str]) -> list[dict]:
    """One entry per game, the most played first. ``rows``: ``{path, seat, place,
    agreed, decisions, facts}`` per finished game, oldest first."""
    by_game: dict[str, list[dict]] = {}
    for r in rows:
        by_game.setdefault(r["facts"]["game"], []).append(r)
    return [{"name": name, "title": titles.get(name, name), **_one(mine)}
            for name, mine in sorted(by_game.items(), key=lambda kv: -len(kv[1]))]


def _one(rows: list[dict]) -> dict:
    out = _tally(rows)
    out["places"] = [sum(r["place"] == p for r in rows) for p in range(1, max(r["facts"]["players"] for r in rows) + 1)]
    out["against"] = [{"who": who, **_tally(some)} for who in OPPONENTS
                      if (some := [r for r in rows if r["facts"]["against"] == who])]
    out["agreed"], out["decisions"] = (sum(r[k] or 0 for r in rows) for k in ("agreed", "decisions"))

    scored = [r for r in rows if r["facts"]["score"] is not None]
    if scored:
        best = max(scored, key=lambda r: r["facts"]["score"])
        out["score"] = {"average": round(sum(r["facts"]["score"] for r in scored) / len(scored), 1),
                        "best": best["facts"]["score"], "path": best["path"], "seat": best["seat"]}
    parts: dict[str, list[tuple[float, float]]] = {}
    split = [r for r in rows if r["facts"]["parts"]]
    for r in split:
        for label, mine, theirs in r["facts"]["parts"]:
            parts.setdefault(label, []).append((mine, theirs))
    out["parts"] = [{"label": k, "mine": round(sum(m for m, _ in v) / len(split), 1),
                     "theirs": round(sum(t for _, t in v) / len(split), 1)} for k, v in parts.items()]

    judged = [r for r in rows if r["facts"]["costly"]]
    if judged:
        n = len(judged)
        out["costly"] = {
            "games": n, "per_game": round(sum(r["facts"]["costly"]["n"] for r in judged) / n, 2),
            "loss": round(sum(r["facts"]["costly"]["loss"] for r in judged) / n, 4),
            "recent": [{"path": r["path"], "seat": r["seat"], "place": r["place"], "n": r["facts"]["costly"]["n"],
                        "loss": r["facts"]["costly"]["loss"]} for r in judged[-RECENT:]],
            "worst": sorted(({"path": r["path"], "seat": r["seat"], **m} for r in judged[-RECENT:]
                             for m in r["facts"]["costly"]["worst"]), key=lambda m: -m["loss"])[:WORST]}
    return out
