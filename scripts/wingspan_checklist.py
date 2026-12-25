"""Write docs/wingspan-card-checklist.md: every Wingspan card in readable form.

    python scripts/wingspan_checklist.py

The powers are described from the structured data in our own words, so a
wrong effect or parameter shows up as a wrong sentence. The file is for a
person to compare with the real cards.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from tabletop_rl.games.wingspan.card_text import condition_text, cost, goal_text, plural, power_text, scoring_text  # noqa: E402

DATA = ROOT / "tabletop_rl" / "games" / "wingspan" / "data"
OUT = ROOT / "docs" / "wingspan-card-checklist.md"


def load(name: str):
    return json.loads((DATA / name).read_text(encoding="utf-8"))


def build() -> str:
    birds, bonus, goals = load("birds.json"), load("bonus_cards.json"), load("goals.json")
    out = [
        "# Wingspan card checklist",
        "",
        "Written by `scripts/wingspan_checklist.py` from `tabletop_rl/games/wingspan/data`; don't edit it by hand.",
        "The powers are in our own words. Compare each line with the real card, and see",
        "`wingspan-card-discrepancies.md` for the cards worth checking first.",
        "",
        f"## Birds ({len(birds)})",
        "",
    ]
    for b in birds:
        size = f"{b['wingspan']} cm" if b["wingspan"] is not None else "flightless"
        nest = f"{b['nest']} nest" if b["nest"] != "none" else "no nest"
        out.append(f"- [ ] **{b['name']}**: {', '.join(b['habitats'])}; food {cost(b['food'])}; "
                   f"{plural(b['points'], 'point')}; {nest}; {plural(b['eggs'], 'egg')}; {size}"
                   + (f"; tags {', '.join(b['tags'])}" if b["tags"] else "") + "  ")
        out.append(f"  {power_text(b['power'])}")
    out += ["", f"## Bonus cards ({len(bonus)})", "",
            "| Done | Card | A bird counts if it has | Points | Birds of 180 (of 170) | Printed % |", "|---|---|---|---|---|---|"]
    for c in bonus:
        n = "-" if c["qualifying_birds"] is None else f"{c['qualifying_birds']} ({c['qualifying_birds_original']})"
        pct = c["printed_percent"] or "-"
        out.append(f"| [ ] | {c['name']} | {condition_text(c['condition'])} | {scoring_text(c['scoring'])} | {n} | {pct} |")
    by_id = {g["id"]: g for g in goals["goals"]}
    out += ["", f"## End-of-round goals ({len(by_id)}, on {len(by_id) // 2} tiles)", "",
            "| Done | One side counts | Other side counts |", "|---|---|---|"]
    seen: set[str] = set()
    for g in goals["goals"]:
        if g["id"] not in seen:
            other = by_id[g["tile_with"]]
            seen |= {g["id"], other["id"]}
            out.append(f"| [ ] | {goal_text(g['count'])} | {goal_text(other['count'])} |")
    out += ["", "## Goal points, two players", "",
            "| Round | First | Second | Each, if tied for first |", "|---|---|---|---|"]
    out += [f"| {r['round']} | {r['first']} | {r['second']} | {r['tied_first']} |" for r in goals["two_player_scores"]]
    return "\n".join(out) + "\n"


if __name__ == "__main__":
    OUT.write_text(build(), encoding="utf-8", newline="\n")
    print(f"wrote {OUT}")
