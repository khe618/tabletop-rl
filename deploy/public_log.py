"""Makes the site's log fit for GitHub Actions, where anyone can read it.

Reads ``docker compose logs -t --no-log-prefix`` and keeps only what is known to
be harmless: when, the site's own messages without the names, links and
addresses in them, and where in the code an error happened. Everything else,
the text of errors included, is hidden; the full log stays on the server.
"""

from __future__ import annotations

import re
import sys
from typing import Iterable, Iterator

GAME = r"[a-z_]{1,30}"
MESSAGES = re.compile("|".join((
    r"saved games: database unavailable \(\w+\), \d+ waiting",
    r"saved games: read failed \(\w+\)",
    r"accounts: database failed \(\w+\)",
    rf"could not (?:keep|follow) a (?:game|room) of {GAME}",
    rf"can't continue a game of {GAME}",
    rf"no (?:reviewer|numbers) for {GAME}",
    rf"review failed for {GAME}",
    rf"{GAME} bots don't think ahead here",
    rf"no move analysis for {GAME} here",
    r"could not let go of a game", r"could not analyse", r"no profile numbers for", r"analysis not kept on disk",
    r"sign-in failed", r"Replay viewer \+ play mode on",
    r"(?:ERROR|WARNING|INFO): +(?:Exception in ASGI application|Started server process|Waiting for application startup"
    r"|Application startup complete|Application startup failed|Shutting down|Finished server process)")))
TRACE = re.compile(r"[ |+-]*(?:Traceback \(most recent call last\):|During handling of the above exception, another exception occurred:"
                   r"|The above exception was the direct cause of the following exception:)$")
FRAME = re.compile(r'[ |]*File "[^"]{1,200}", line \d+, in [\w.<>]+$')
ERROR = re.compile(r"[ |]*((?:[A-Za-z_]\w*\.)*[A-Z]\w*(?:Error|Exception|Exit|Interrupt|Timeout|Unavailable|Failed|Warning|Group))(:.*)?$")
STAMP = re.compile(r"(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)\S* ?")


def public(lines: Iterable[str]) -> Iterator[str]:
    hidden = 0
    for line in lines:
        line = line.rstrip("\r\n")
        m = STAMP.match(line)
        when, text = (m[1] + "Z ", line[m.end():]) if m else ("", line)
        if not text.strip():
            continue
        if TRACE.match(text) or FRAME.match(text):
            shown = text
        elif m := ERROR.match(text):
            shown = m[1] + (": (text hidden)" if m[2] else "")
        elif m := MESSAGES.match(text):
            shown = m[0] + (" (rest hidden)" if m.end() < len(text) else "")
        else:
            hidden += 1
            continue
        if hidden:
            yield f"    ({hidden} hidden)"
            hidden = 0
        yield when + shown
    if hidden:
        yield f"    ({hidden} hidden)"


if __name__ == "__main__":
    sys.stdin.reconfigure(encoding="utf-8", errors="replace")
    print("\n".join(public(sys.stdin)) or "the log is empty")
