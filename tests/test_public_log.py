"""The log shown in public GitHub Actions gives nothing private away."""

import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location("public_log", Path(__file__).parents[1] / "deploy" / "public_log.py")
public_log = importlib.util.module_from_spec(spec)
spec.loader.exec_module(public_log)

LOG = """\
2026-12-26T06:11:29.839Z Replay viewer + play mode on http://0.0.0.0:8000/  (logs: logs, saving games to the database)
2026-12-26T06:12:00.1Z saved games: database unavailable (OperationalError), 3 waiting
2026-12-26T06:12:01.1Z no profile numbers for play/20261226_catan_seed1_Secretname.json
2026-12-26T06:12:01.1Z Traceback (most recent call last):
2026-12-26T06:12:01.1Z   File "/usr/local/lib/python3.12/site-packages/tabletop_rl/ui/app.py", line 506, in facts
2026-12-26T06:12:01.1Z     connect("postgres://secretuser:secretpass@secret.neon.tech/db")
2026-12-26T06:12:01.1Z psycopg.OperationalError: connection to "secret.neon.tech" (203.0.113.7) failed
2026-12-26T06:12:01.1Z secretuser is not permitted
2026-12-26T06:12:02.1Z sign-in failed: secret@example.org
2026-12-26T06:12:03.1Z could not keep a room of catan
"""


def test_only_known_parts_are_shown():
    shown = list(public_log.public(LOG.splitlines()))
    text = "\n".join(shown)
    assert "ecret" not in text and "203.0.113.7" not in text and "0.0.0.0" not in text
    assert "2026-12-26T06:12:00Z saved games: database unavailable (OperationalError), 3 waiting" in shown
    assert any("app.py\", line 506, in facts" in x for x in shown)
    assert "2026-12-26T06:12:01Z psycopg.OperationalError: (text hidden)" in shown
    assert "2026-12-26T06:12:03Z could not keep a room of catan" in shown
    assert sum("hidden)" in x and x.startswith("    (") for x in shown) == 2
