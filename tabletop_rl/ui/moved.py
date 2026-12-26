"""What the old address serves once the site has moved: every request goes to
the same path on the new one. With ``MOVED_TO`` set, ``python -m tabletop_rl.ui``
runs only this, so the old copy never opens the database that the new one uses."""

from __future__ import annotations

from urllib.parse import urlsplit


class Moved:
    """ASGI app. 308 keeps the method and body, so API clients that follow
    redirects still work; browsers carry over the ``#...`` of a link."""

    def __init__(self, to: str):
        parts = urlsplit(to.strip())
        if parts.scheme not in ("http", "https") or not parts.netloc or parts.path.strip("/") or parts.query or parts.fragment:
            raise ValueError(f"MOVED_TO must be an address like https://example.org, not {to!r}")
        self.to = f"{parts.scheme}://{parts.netloc}"

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] == "lifespan":
            while True:
                kind = (await receive())["type"]
                await send({"type": f"{kind}.complete"})
                if kind == "lifespan.shutdown":
                    return
        if scope["type"] == "websocket":
            await receive()
            await send({"type": "websocket.close", "code": 1001})
            return
        if scope["path"] == "/robots.txt":      # the host's health check; crawlers may follow the redirects
            status, headers, body = 200, [(b"content-type", b"text/plain")], b"User-agent: *\nAllow: /\n"
        else:
            url = self.to.encode() + (scope.get("raw_path") or scope["path"].encode())
            if scope.get("query_string"):
                url += b"?" + scope["query_string"]
            status, headers, body = 308, [(b"location", url)], b""
        await send({"type": "http.response.start", "status": status,
                    "headers": [*headers, (b"content-length", str(len(body)).encode())]})
        await send({"type": "http.response.body", "body": body})
