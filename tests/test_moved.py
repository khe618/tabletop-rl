"""The old address after the site has moved."""

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from tabletop_rl.ui.moved import Moved


def test_everything_goes_to_the_same_path_on_the_new_address():
    with TestClient(Moved("https://example.org/"), follow_redirects=False) as c:
        for path in ("/", "/games/catan", "/watch/game?x=1&y=%2F", "/players/a%20b", "//evil.example/x"):
            r = c.request("GET", "http://testserver" + path)
            assert (r.status_code, r.headers["location"]) == (308, "https://example.org" + path)
        assert c.post("/api/play/new", json={}).status_code == 308
        assert c.get("/robots.txt").status_code == 200      # the health check


def test_rooms_are_closed():
    with TestClient(Moved("https://example.org")) as c, pytest.raises(WebSocketDisconnect):
        with c.websocket_connect("/api/rooms/x/ws"):
            pass


@pytest.mark.parametrize("bad", ["example.org", "ftp://example.org", "https://example.org/play", "https://"])
def test_a_bad_address_stops_the_start(bad):
    with pytest.raises(ValueError):
        Moved(bad)
