"""Optional accounts: sign in with Google, so a player's finished games follow
them to any device (design: ``docs/superpowers/specs/2026-12-22-accounts-design.md``).

Google is asked for the ``openid`` and ``profile`` scopes: ``sub``, an
identifier that never changes, and the first name, which fills in the name box
of a new account. Names here are public, so it is only a suggestion: it stays in
memory until the player saves a name, theirs or another. The rest of the profile
(full name, picture) is ignored. Playing never needs an account.

The browser holds a random session token in an HttpOnly cookie; the database
holds only its SHA-256. Users are cached for ``CACHE_FOR`` seconds so that
ordinary requests don't query the database; there is one server, so signing out
and deleting an account clear the cache at once.

Never log a token, a code, a ``sub`` or a name.
"""

from __future__ import annotations

import base64
import gzip
import hashlib
import hmac
import json
import logging
import re
import secrets
import threading
import time
import urllib.parse
import urllib.request
from collections import OrderedDict, deque
from dataclasses import dataclass
from typing import Any, Callable

from .play import GONE_NAME, PlayError
from .rooms import clean_name
from .saved import PATH, SavedGames

log = logging.getLogger(__name__)

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
ISSUERS = ("https://accounts.google.com", "accounts.google.com")
SESSION_COOKIE, SIGNIN_COOKIE = "__Host-session", "__Host-signin"
SESSION_SECONDS = 90 * 24 * 3600
SIGNIN_SECONDS = 600           # to get through Google's screens
CACHE_FOR = 300.0
MAX_CACHED = 5000
ATTEMPTS, ATTEMPT_WINDOW = 20, 600.0    # sign-ins per address
PAGE = 20                      # games per request
MAX_ADD = 50                   # as many as a browser remembers

_TOKEN = re.compile(r"([A-Za-z0-9_-]{43})\.([A-Za-z0-9_-]{43})")
_NEXT = re.compile(r"/(?![/\\])[^\\\x00-\x20\x7f]{0,400}")


class SignInFailed(Exception):
    """The sign-in can't be completed (the message is for the log: no secrets)."""


@dataclass(frozen=True)
class User:
    id: int
    name: str      # "" until they choose one


def safe_next(path: Any) -> str:
    """``path`` if it is a page of this site, else the account page."""
    return path if isinstance(path, str) and _NEXT.fullmatch(path) else "/me"


def _hash(token: str) -> bytes:
    return hashlib.sha256(token.encode()).digest()


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


class Accounts:
    def __init__(self, db: SavedGames, client_id: str, client_secret: str, site: str,
                 token_url: str = TOKEN_URL, clock: Callable[[], float] = time.time):
        self.db = db
        self.site = site.rstrip("/")
        self._id, self._secret, self._token_url, self._clock = client_id, client_secret, token_url, clock
        self._lock = threading.Lock()
        self._cache: OrderedDict[bytes, tuple[float, User | None]] = OrderedDict()
        self._changes = 0          # sign-outs, renames and deletions so far
        self._tries: dict[str, deque] = {}
        self._suggested: OrderedDict[int, str] = OrderedDict()     # user id -> name, until they save one

    # ------------------------------------------------------------- signing in
    @property
    def _callback(self) -> str:
        return f"{self.site}/auth/google/callback"      # never from the request's host

    def begin(self, next_path: Any) -> tuple[str, str]:
        """``(Google's address, the sign-in cookie)``."""
        flow = {"state": secrets.token_urlsafe(32), "nonce": secrets.token_urlsafe(32),
                "verifier": secrets.token_urlsafe(48), "next": safe_next(next_path)}
        query = urllib.parse.urlencode({
            "client_id": self._id, "redirect_uri": self._callback, "response_type": "code", "scope": "openid profile",
            "state": flow["state"], "nonce": flow["nonce"], "prompt": "select_account",
            "code_challenge": _b64(_hash(flow["verifier"])), "code_challenge_method": "S256"})
        return f"{AUTH_URL}?{query}", _b64(json.dumps(flow).encode())

    def allow(self, ip: str | None) -> bool:
        """Whether this address may try again; counts the attempt."""
        now = self._clock()
        with self._lock:
            for key in [k for k, q in self._tries.items() if now - q[-1] >= ATTEMPT_WINDOW]:
                del self._tries[key]
            q = self._tries.setdefault(ip or "", deque(maxlen=ATTEMPTS))
            if len(q) == ATTEMPTS and now - q[0] < ATTEMPT_WINDOW:
                return False
            q.append(now)
            return True

    def finish(self, code: str | None, state: str | None, cookie: str | None) -> tuple[str, str]:
        """``(session token, where to go next)`` for Google's reply."""
        try:
            flow = json.loads(_unb64(cookie or ""))
            want, nonce, verifier = str(flow["state"]), str(flow["nonce"]), str(flow["verifier"])
        except (ValueError, KeyError, TypeError):
            raise SignInFailed("no sign-in in progress") from None
        if not code or not state or not hmac.compare_digest(state.encode(), want.encode()):
            raise SignInFailed("state does not match")
        sub, first = self._subject(self._exchange(code, verifier), nonce)
        token = self._new_token()

        def save(con) -> tuple[int, str]:
            # (DO UPDATE, not DO NOTHING: it returns the row either way)
            uid, name = con.execute(
                "INSERT INTO users (google_sub) VALUES (%s) ON CONFLICT (google_sub) "
                "DO UPDATE SET google_sub = EXCLUDED.google_sub RETURNING id, name", (sub,)).fetchone()
            con.execute("DELETE FROM sessions WHERE expires_at < now()")
            con.execute("INSERT INTO sessions (token_hash, user_id, expires_at) "
                        "VALUES (%s, %s, now() + %s * interval '1 second')", (_hash(token), uid, SESSION_SECONDS))
            return uid, name
        uid, name = self.db.run(save)
        if first and not name:
            with self._lock:
                self._suggested[uid] = first
                while len(self._suggested) > MAX_CACHED:
                    self._suggested.popitem(last=False)
        target = safe_next(flow.get("next"))
        return token, target if name or target == "/me" else f"/me?{urllib.parse.urlencode({'next': target})}"

    @staticmethod
    def next_of(cookie: str | None) -> str:
        """Where a sign-in that didn't work was going."""
        try:
            return safe_next(json.loads(_unb64(cookie or ""))["next"])
        except (ValueError, KeyError, TypeError):
            return "/me"

    def _exchange(self, code: str, verifier: str) -> str:
        body = urllib.parse.urlencode({
            "code": code, "client_id": self._id, "client_secret": self._secret, "code_verifier": verifier,
            "redirect_uri": self._callback, "grant_type": "authorization_code"}).encode()
        try:
            with urllib.request.urlopen(urllib.request.Request(self._token_url, data=body), timeout=10) as r:
                return str(json.loads(r.read(65536))["id_token"])
        except Exception as e:  # noqa: BLE001 - the type only: the rest may hold the code
            raise SignInFailed(f"token exchange: {type(e).__name__}") from None

    def _subject(self, id_token: str, nonce: str) -> tuple[str, str]:
        """The Google account the token names, and its first name if it has one. It came straight from Google's
        token endpoint over TLS, which OpenID Connect Core 3.1.3.7 accepts in
        place of checking its signature."""
        try:
            claims = json.loads(_unb64(id_token.split(".")[1]))
            ok = (claims["iss"] in ISSUERS and claims["aud"] == self._id
                  and float(claims["exp"]) > self._clock()
                  and hmac.compare_digest(str(claims["nonce"]).encode(), nonce.encode()))
            sub = claims["sub"]
        except (ValueError, KeyError, TypeError, IndexError):
            raise SignInFailed("unreadable ID token") from None
        if not ok or not isinstance(sub, str) or not 0 < len(sub) <= 255:
            raise SignInFailed("ID token refused")
        first = claims.get("given_name")
        try:
            return sub, clean_name(first) if isinstance(first, str) else ""
        except PlayError:              # nothing left of it
            return sub, ""

    def suggested(self, user: User) -> str:
        """A name for the box of someone who hasn't chosen one."""
        with self._lock:
            return "" if user.name else self._suggested.get(user.id, "")

    # ------------------------------------------------------------- sessions
    def _sign(self, part: str) -> str:
        return _b64(hmac.new(self._secret.encode(), b"session:" + part.encode(), hashlib.sha256).digest())

    def _new_token(self) -> str:
        """Random, and signed so that made-up cookies never reach the database."""
        part = secrets.token_urlsafe(32)
        return f"{part}.{self._sign(part)}"

    def user(self, token: str | None) -> User | None:
        """Who holds ``token``. Raises ``Unavailable`` if that can't be known."""
        m = _TOKEN.fullmatch(token or "")
        if m is None or not hmac.compare_digest(self._sign(m[1]), m[2]):
            return None
        key, now = _hash(token), time.monotonic()
        with self._lock:
            hit = self._cache.get(key)
            if hit is not None and now < hit[0]:
                return hit[1]
            changes = self._changes
        row = self.db.run(lambda con: con.execute(
            "SELECT u.id, u.name FROM sessions s JOIN users u ON u.id = s.user_id "
            "WHERE s.token_hash = %s AND s.expires_at > now()", (key,)).fetchone())
        user = User(*row) if row else None
        with self._lock:
            if self._changes != changes:       # it may be out of date already
                return user
            self._cache[key] = (now + CACHE_FOR, user)
            while len(self._cache) > MAX_CACHED:
                self._cache.popitem(last=False)
        return user

    def _forget(self, uid: int) -> None:
        with self._lock:
            self._changes += 1
            self._suggested.pop(uid, None)
            for key in [k for k, (_, u) in self._cache.items() if u is not None and u.id == uid]:
                del self._cache[key]

    def sign_out(self, token: str) -> None:
        self.db.run(lambda con: con.execute("DELETE FROM sessions WHERE token_hash = %s", (_hash(token),)))
        with self._lock:
            self._changes += 1
            self._cache.pop(_hash(token), None)

    def set_name(self, user: User, name: str) -> None:
        self.db.run(lambda con: con.execute("UPDATE users SET name = %s WHERE id = %s", (name, user.id)))
        self._forget(user.id)

    # ------------------------------------------------------------- games
    def games(self, user: User, before: str | None = None, mine: list[str] = ()) -> dict:
        """A page of the account's games, newest first, its numbers, and how
        many of ``mine`` (a browser's list) could be added to it. The numbers
        leave out added games, which anyone could claim, and seats taken over
        part-way."""
        mine = [p for p in mine if PATH.fullmatch(p)][:MAX_ADD]

        def read(con) -> dict:
            rows = con.execute(
                "SELECT path, seat FROM user_games WHERE user_id = %s AND (%s::text IS NULL OR path < %s) "
                "ORDER BY path DESC LIMIT %s", (user.id, before, before, PAGE + 1)).fetchall()
            played, won, agreed, decisions = con.execute(
                "SELECT count(*), count(*) FILTER (WHERE place = 1), coalesce(sum(agreed), 0), "
                "coalesce(sum(decisions), 0) FROM user_games WHERE user_id = %s AND played AND place IS NOT NULL",
                (user.id,)).fetchone()
            (new,) = con.execute(
                "SELECT count(*) FROM saved_games g WHERE path = ANY(%s) AND NOT EXISTS "
                "(SELECT 1 FROM user_games u WHERE u.user_id = %s AND u.path = g.path)", (mine, user.id)).fetchone()
            return {"games": [{"path": p, "seat": s} for p, s in rows[:PAGE]], "more": len(rows) > PAGE,
                    "numbers": {"played": played, "won": won, "agreed": int(agreed), "decisions": int(decisions)},
                    "addable": new}
        return self.db.run(read)

    def add(self, user: User, paths: list[str]) -> int:
        """List a browser's games in the account. Finished games are public, so
        a path proves nothing: these never count in the numbers."""
        paths = [p for p in paths if isinstance(p, str) and PATH.fullmatch(p)][:MAX_ADD]
        return self.db.run(lambda con: con.execute(
            "INSERT INTO user_games (user_id, path, played) SELECT %s, path, false FROM saved_games "
            "WHERE path = ANY(%s) ON CONFLICT DO NOTHING", (user.id, paths)).rowcount)

    # ------------------------------------------------------------- deleting
    def delete(self, user: User, rename: Callable[[dict, list[str]], None]) -> dict[str, str]:
        """Delete the account and take its name out of its games (the caller
        has told ``PlayManager.gone`` about it, for games not over yet).
        ``rename(raw, names)`` puts names in a raw log. Returns the changed
        logs, ``{path: JSON}``, for the copies on the disk."""
        self.db.settle(user.id)        # a game still waiting to be saved would keep the name

        def work(con) -> dict[str, str]:
            changed = {}
            seats: dict[str, list[int]] = {}
            for path, seat in con.execute("SELECT path, seat FROM named_seats WHERE user_id = %s", (user.id,)):
                seats.setdefault(path, []).append(seat)
            rows = con.execute("SELECT path, shared, log FROM saved_games WHERE path = ANY(%s) "
                               "ORDER BY path FOR UPDATE", (list(seats),)).fetchall()
            for path, shared, blob in rows:
                raw = json.loads(gzip.decompress(bytes(blob)))
                for seat in seats[path]:
                    raw["seats"][seat]["name"] = GONE_NAME
                rename(raw, [s["name"] for s in raw["seats"]])
                con.execute("UPDATE saved_games SET log = %s WHERE path = %s",
                            (gzip.compress(json.dumps(raw, separators=(",", ":")).encode()), path))
                if not shared:
                    raw.pop("public", None)
                changed[path] = json.dumps(raw, separators=(",", ":"))
            con.execute("DELETE FROM users WHERE id = %s", (user.id,))
            return changed
        changed = self.db.run(work)
        self._forget(user.id)
        return changed
