"""Write the bundled sample replay: the v1 agent in all three seats, played
through play mode (``PlayManager``) so it carries the agent's annotations.

    python scripts/make_play_sample.py [--seed 2026] [--runs models] [--agent v1/latest.npz]

Writes ``samples/seven_wonders/v1-agent-selfplay_seed<seed>.json`` (served by
``python -m tabletop_rl.ui --samples samples``).
"""

from __future__ import annotations

import argparse
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Sequence

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from tabletop_rl.ui.play import PlayManager  # noqa: E402
from tabletop_rl.ui.plugins import Registry, discover  # noqa: E402


def main(argv: Sequence[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--seed", type=int, default=2026)
    ap.add_argument("--runs", default=str(ROOT / "models"))
    ap.add_argument("--agent", default="v1/latest.npz")
    ap.add_argument("--out", default=str(ROOT / "samples" / "seven_wonders"))
    args = ap.parse_args(argv)

    with tempfile.TemporaryDirectory() as tmp:
        pm = PlayManager(Registry(discover()), Path(tmp), Path(args.runs))
        bot = f"agent:{args.agent}"
        names = ["Agent A", "Agent B", "Agent C"]
        s = pm.new("seven_wonders", [{"kind": "bot", "bot": bot, "name": n} for n in names], args.seed)
        assert s.env.done and s.log_path, "an all-bot game should finish at once"
        out = Path(args.out) / f"v1-agent-selfplay_seed{args.seed}.json"
        out.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(Path(tmp) / s.log_path, out)
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
