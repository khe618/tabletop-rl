"""Games whose players all agreed to have them shown as an example.

    python scripts/shared_games.py                       # list them, newest first
    python scripts/shared_games.py play/2026….json       # write one, without names, to samples/

Reads the database named by the DATABASE_URL environment variable. Nothing is
published by this script: a written sample still has to be committed, and named
as the game's ``review`` example in its plugin's ``about``.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    import psycopg
    from tabletop_rl.ui.plugins import Registry, discover
    from tabletop_rl.ui.saved import SCHEMA, SavedGames, anonymous, shared
    url = os.environ.get("DATABASE_URL")
    if not url:
        sys.exit("set DATABASE_URL first")
    if len(sys.argv) < 2:
        with psycopg.connect(url, prepare_threshold=None) as con:
            con.execute(SCHEMA)
            for path, game, at in con.execute(
                    "SELECT path, game, saved_at FROM saved_games WHERE shared ORDER BY saved_at DESC LIMIT 100"):
                print(f"{at:%Y-%m-%d %H:%M}  {game}  {path}")
        return
    db = SavedGames(url)
    text = db.fetch([sys.argv[1]]).get(sys.argv[1])
    db.close()
    if text is None:
        sys.exit("no such game")
    raw = json.loads(text)
    if not shared(raw):
        sys.exit("not everyone who played agreed to share this game")
    d = anonymous(raw, Registry(discover()).for_raw(raw))
    d["note"] = "An example review of a real game"
    out = ROOT / "samples" / d["game"] / f"review-{sys.argv[1][-13:-5]}.json"
    out.write_text(json.dumps(d, separators=(",", ":")), encoding="utf-8")
    print(out)


if __name__ == "__main__":
    main()
