"""``python -m wonders.ui [--port 8077] [--logs logs] [--host 127.0.0.1]``

Serves the replay viewer for every game log (``*.json``, recursive) under
``--logs``. Open http://localhost:8077/ in a browser.
"""

from __future__ import annotations

import argparse
from typing import Sequence


def main(argv: Sequence[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="python -m wonders.ui", description="Replay viewer")
    ap.add_argument("--port", type=int, default=8077)
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--logs", default="logs", help="directory searched for *.json game logs")
    args = ap.parse_args(argv)

    import uvicorn

    from .app import create_app

    app = create_app(args.logs)
    print(f"Replay viewer on http://{args.host}:{args.port}/  (logs: {args.logs})")
    uvicorn.run(app, host=args.host, port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
