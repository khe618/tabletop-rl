"""``python -m tabletop_rl.ui [--port 8077] [--logs logs] [--runs runs] [--host 127.0.0.1]
[--samples DIR] [--public]``

Serves the replay viewer for every game log (``*.json``, recursive) under
``--logs``, and play mode (hot-seat games against the agents under ``--runs``
and the scripted bots; finished games are saved to ``<logs>/play/``). Open
http://localhost:8077/ in a browser.

``--samples DIR`` adds the logs under DIR to the list (as ``@samples/...``).
``--public`` is for a server on the internet: the log list then shows only the
newest finished games (samples still open from their links).

With a Postgres URL in the ``DATABASE_URL`` environment variable, finished
games are kept there too and outlive this machine's disk (``saved.py``). With
``GOOGLE_CLIENT_ID``, ``GOOGLE_CLIENT_SECRET`` and ``SITE_URL`` as well, people
can sign in (``accounts.py``).

With ``MOVED_TO`` set to the site's new address, it only sends everyone there
(``moved.py``).
"""

from __future__ import annotations

import argparse
import os
from typing import Sequence


def main(argv: Sequence[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="python -m tabletop_rl.ui", description="Replay viewer")
    ap.add_argument("--port", type=int, default=8077)
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--logs", default="logs", help="directory searched for *.json game logs")
    ap.add_argument("--runs", default="runs", help="training runs (agent checkpoints for play mode)")
    ap.add_argument("--samples", default=None, help="directory of sample logs")
    ap.add_argument("--public", action="store_true",
                    help="internet-facing: list only the newest finished games")
    args = ap.parse_args(argv)

    # before numpy loads: its many threads only slow down the bots' small networks,
    # badly so on a server that may use a fraction of one core
    for k in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS"):
        os.environ.setdefault(k, "1")

    import uvicorn

    moved_to = os.environ.get("MOVED_TO", "").strip()
    if moved_to:
        from .moved import Moved
        print(f"Moved: sending everyone to {moved_to}")
        uvicorn.run(Moved(moved_to), host=args.host, port=args.port, log_level="warning")
        return

    from .app import create_app

    saved = None
    if os.environ.get("DATABASE_URL", "").strip():
        from .saved import SavedGames
        saved = SavedGames(os.environ["DATABASE_URL"].strip())
    accounts = None
    google = [os.environ.get(k, "").strip() for k in ("GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET", "SITE_URL")]
    if saved is not None and all(google):
        from .accounts import Accounts
        accounts = Accounts(saved, *google)
    app = create_app(args.logs, runs_dir=args.runs, public=args.public, samples_dir=args.samples, saved=saved,
                     accounts=accounts)
    print(f"Replay viewer + play mode on http://{args.host}:{args.port}/  (logs: {args.logs}, runs: {args.runs}"
          + (f", samples: {args.samples}" if args.samples else "") + (", public" if args.public else "") + (", saving games to the database" if saved else "") + (", accounts" if accounts else "") + ")")
    uvicorn.run(app, host=args.host, port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
