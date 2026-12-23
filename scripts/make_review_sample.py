"""Write the example review shown on the site.

    python scripts/make_review_sample.py --seed 33
    python scripts/add_analysis.py samples/seven_wonders/review-example_seed33.json

One seat is played by a simple scripted bot standing in for a person, through
the same play session a visitor uses; the trained bot plays the other two and
reviews it. The log's note says who played, so nobody takes it for a person.
"""

from __future__ import annotations

import argparse
import json
import random
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    from tabletop_rl.rl.env import make_env
    from tabletop_rl.ui.play import PlayManager
    from tabletop_rl.ui.plugins import Registry, discover
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--game", default="seven_wonders")
    ap.add_argument("--player", default="greedy", help="the scripted bot in the reviewed seat")
    ap.add_argument("--seed", type=int, default=11)
    ap.add_argument("--models", type=Path, default=ROOT / "models")
    ap.add_argument("--out", type=Path)
    a = ap.parse_args()
    bot, rng = make_env(a.game).scripted(a.player), random.Random(a.seed)
    with tempfile.TemporaryDirectory() as tmp:
        play = PlayManager(Registry(discover()), Path(tmp), a.models)
        agent = play.bots(a.game)[0]["id"]
        s = play.new(a.game, [{"kind": "human", "name": "Scripted player"},
                              {"kind": "bot", "bot": agent, "name": "Bot A"},
                              {"kind": "bot", "bot": agent, "name": "Bot B"}], seed=a.seed)
        while not s.env.done:
            play.act(s, 0, bot(s.env, 0, rng))
        d = json.loads((Path(tmp) / s.log_path).read_text(encoding="utf-8"))
    d["note"] = "An example review: the bot goes over a simple scripted player's game"
    out = a.out or ROOT / "samples" / a.game / f"review-example_seed{a.seed}.json"
    out.write_text(json.dumps(d, separators=(",", ":")), encoding="utf-8")
    print(out)


if __name__ == "__main__":
    main()
