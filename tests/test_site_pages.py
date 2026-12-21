"""The public pages around the app: landing, game hubs, developers,
llms.txt, sitemap, and the play-API example the developers page shows."""

from __future__ import annotations

import html
import inspect
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from tabletop_rl.ui.app import create_app

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    logs = tmp_path_factory.mktemp("logs")
    return TestClient(create_app(logs, runs_dir=ROOT / "models", public=True, samples_dir=ROOT / "samples"))


def test_landing_and_app_routes(client):
    home = client.get("/")
    assert home.status_code == 200 and "text/html" in home.headers["content-type"]
    assert home.headers["cache-control"] == "no-cache"
    assert "landing.js" in home.text
    # old "/#room=" and "/#log=" links are forwarded to the app by the page itself
    assert 'location.replace("/play" + location.hash)' in home.text
    app = client.get("/play")
    assert app.status_code == 200 and 'id="board"' in app.text


def test_listed_games_get_a_hub(client):
    games = client.get("/api/games").json()
    sw = next(g for g in games if g["name"] == "seven_wonders")
    assert sw["hub"] == "/games/seven_wonders"
    assert sw["about"]["tagline"] and sw["about"]["bot"]["wins"]
    sample = sw["about"]["sample"]
    assert client.get(f"/api/logs/{sample}").json()["annotations"]   # the landing hero needs odds
    assert client.get("/games/seven_wonders").status_code == 200
    assert client.get("/games/toy").status_code == 404     # trainer-only, no page
    assert client.get("/games/nope").status_code == 404


def test_developers_llms_and_sitemap(client):
    dev = client.get("/developers")
    assert dev.status_code == 200 and "Play a game from code" in dev.text
    llms = client.get("/llms.txt", headers={"x-forwarded-proto": "https"})
    assert llms.status_code == 200 and llms.headers["content-type"].startswith("text/")
    assert "/api/play/new" in llms.text and "https://testserver/developers" in llms.text
    assert "[7 Wonders (2nd ed.)](https://testserver/games/seven_wonders)" in llms.text
    assert "{base}" not in llms.text and "{games}" not in llms.text
    site = client.get("/sitemap.xml").text
    for path in ("/", "/developers", "/games/seven_wonders", "/rules/seven_wonders"):
        assert f"<loc>http://testserver{path}</loc>" in site
    assert "Sitemap: http://testserver/sitemap.xml" in client.get("/robots.txt").text


def test_site_url_overrides_origin(tmp_path, monkeypatch):
    monkeypatch.setenv("SITE_URL", "https://example.org/")
    c = TestClient(create_app(tmp_path, runs_dir=ROOT / "models", samples_dir=ROOT / "samples"))
    assert "<loc>https://example.org/developers</loc>" in c.get("/sitemap.xml").text


def test_documented_example_plays_a_full_game(client):
    sys.path.insert(0, str(ROOT / "examples"))
    try:
        import play_vs_bot
    finally:
        sys.path.pop(0)
    status = play_vs_bot.play(client, base="")
    assert status["done"] and status["final"]["placing"]
    # the developers page shows this exact code
    shown = html.unescape(client.get("/developers").text).replace("\r\n", "\n")
    assert inspect.getsource(play_vs_bot.play).strip() in shown
    assert inspect.getsource(play_vs_bot.choose).strip() in shown
