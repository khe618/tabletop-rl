"""``python -m tabletop_rl.ui [--port 8077] [--logs logs] [--runs runs] [--host 127.0.0.1]
[--samples DIR] [--public]``

Serves the replay viewer for every game log (``*.json``, recursive) under
``--logs``, and play mode (hot-seat games against the agents under ``--runs``
and the scripted bots; finished games are saved to ``<logs>/play/``). Open
http://localhost:8077/ in a browser.

``--samples DIR`` adds the logs under DIR to the list (as ``@samples/...``).
``--public`` is for a server on the internet: the log list then shows only the
samples and the games the visiting browser played itself.
"""

from __future__ import annotations

import argparse
from typing import Sequence


def main(argv: Sequence[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="python -m tabletop_rl.ui", description="Replay viewer")
    ap.add_argument("--port", type=int, default=8077)
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--logs", default="logs", help="directory searched for *.json game logs")
    ap.add_argument("--runs", default="runs", help="training runs (agent checkpoints for play mode)")
    ap.add_argument("--samples", default=None, help="directory of sample logs, always listed")
    ap.add_argument("--public", action="store_true",
                    help="internet-facing: list only samples + the browser's own games")
    args = ap.parse_args(argv)

    import uvicorn

    from .app import create_app

    app = create_app(args.logs, runs_dir=args.runs, public=args.public, samples_dir=args.samples)
    print(f"Replay viewer + play mode on http://{args.host}:{args.port}/  (logs: {args.logs}, runs: {args.runs}"
          + (f", samples: {args.samples}" if args.samples else "") + (", public" if args.public else "") + ")")
    uvicorn.run(app, host=args.host, port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
