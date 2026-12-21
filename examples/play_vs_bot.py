"""Play one game of 7 Wonders against two copies of the site's bot, over HTTP.

    pip install requests
    python examples/play_vs_bot.py                      # against the public site
    python examples/play_vs_bot.py http://127.0.0.1:8077  # against a local server

Your agent sits in seat 0. ``choose`` is where it decides; this one picks a
random legal move. The tests run ``play`` against a local app, so this file is
the same code the developers page shows.
"""

from __future__ import annotations

import random
import sys
import time

SITE = "https://tabletop-rl.onrender.com"
BOT = {"kind": "bot", "bot": "agent:v1/latest.npz"}


def choose(legal: list[dict]) -> dict:
    """Your agent goes here: return one of the legal moves. Each has an
    ``index`` (what you send back) plus game-specific detail: for a card,
    ``kind`` (build / wonder / discard), ``card`` and ``pay`` (coins to the
    left neighbour, right neighbour, bank)."""
    return random.choice(legal)


def play(http, base: str = SITE, name: str = "my-agent") -> dict:
    """Play a full game as seat 0; returns the final status. ``http`` is
    anything with requests-style ``get`` / ``post`` (a ``requests.Session``)."""
    g = http.post(f"{base}/api/play/new", json={
        "game": "seven_wonders",
        "seats": [{"kind": "human", "name": name}, BOT, BOT],
    }).json()
    headers = {"X-Play-Token": g["token"]}          # this seat's password for this game
    while True:
        v = http.get(f"{base}/api/play/{g['id']}/view?seat=0", headers=headers).json()
        if v["status"]["done"]:
            return v["status"]
        if 0 not in v["status"]["waiting"]:            # the bots are still deciding
            time.sleep(0.2)
            continue
        me = v["view"]["players"][0]
        move = choose(me.get("legal") or me["pay_options"])   # pay_options: how to pay neighbours
        http.post(f"{base}/api/play/{g['id']}/act", headers=headers,
                  json={"seat": 0, "action_index": move["index"]})


if __name__ == "__main__":
    import requests

    status = play(requests.Session(), sys.argv[1].rstrip("/") if len(sys.argv) > 1 else SITE)
    print(status["final"])
