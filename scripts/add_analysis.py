"""Work out what each move of saved games was worth and keep it in their logs.

    python scripts/add_analysis.py samples/seven_wonders/*.json

The site does this by itself for games people play (``tabletop_rl/ui/analysis.py``);
the sample games carry theirs, so nobody waits for them.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    from tabletop_rl.ui.analysis import Analyses
    from tabletop_rl.ui.play import PlayManager
    from tabletop_rl.ui.plugins import Registry, discover
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("logs", nargs="+", type=Path)
    ap.add_argument("--models", type=Path, default=ROOT / "models")
    a = ap.parse_args()
    registry = Registry(discover())
    analyses = Analyses(ROOT, PlayManager(registry, ROOT / "logs", a.models))
    for path in a.logs:
        raw = json.loads(path.read_text(encoding="utf-8"))
        raw.pop("analysis", None)
        raw["analysis"] = analyses.analyse(path.name, registry.for_raw(raw).name, raw)
        path.write_text(json.dumps(raw, separators=(",", ":")), encoding="utf-8")
        print(path)


if __name__ == "__main__":
    main()
