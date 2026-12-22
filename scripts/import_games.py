"""Copy finished games from a local logs directory into the database.

    python scripts/import_games.py play/2026….json [more …] [--logs logs]

They keep their paths, so the links people have to them work again. Reads the
database URL from the DATABASE_URL environment variable, or asks for it.
"""

from __future__ import annotations

import argparse
import getpass
import json
import os
import sys
import time
from pathlib import Path


def main() -> None:
    from tabletop_rl.ui.saved import PATH, SavedGames, Unavailable
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("paths", nargs="+")
    ap.add_argument("--logs", type=Path, default=Path("logs"))
    a = ap.parse_args()
    games = {p: (a.logs / p).read_text(encoding="utf-8") for p in a.paths}
    for p in games:
        if not PATH.fullmatch(p):
            sys.exit(f"not a played game's path: {p}")
    db = SavedGames(os.environ.get("DATABASE_URL") or getpass.getpass("Database URL (not shown): ").strip())
    try:
        have = db.fetch(games)
    except Unavailable:
        sys.exit("can't reach the database; check the URL")
    for p, text in games.items():
        if p in have:                       # never replace what is already there
            print("already saved", p)
        else:
            raw = json.loads(text)
            db.put(p, raw["game"], raw, text)
    end = time.monotonic() + 60
    while db.waiting and time.monotonic() < end:
        time.sleep(0.2)
    try:
        ok = set(db.fetch(games))
    except Unavailable:
        ok = set()
    db.close()
    for p in games:
        print("saved" if p in ok else "NOT SAVED", p)
    sys.exit(0 if ok == set(games) else 1)


if __name__ == "__main__":
    main()
