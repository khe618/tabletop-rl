"""The public pages around the app: landing, game hubs, developers,
llms.txt, sitemap, and the play-API example the developers page shows."""

from __future__ import annotations

import html
import inspect
import json
import re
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


def test_replays_live_under_watch(client):
    """Playing and watching are separate pages; old replay links still work."""
    app = client.get("/play").text
    assert 'id="log-list"' not in app and 'id="scrubber"' not in app
    assert 'location.replace("/watch/game" + location.hash)' in app
    replay = client.get("/watch/game")
    assert replay.status_code == 200 and replay.headers["cache-control"] == "no-cache"
    assert 'id="scrubber"' in replay.text and "/static/replay.js" in replay.text and 'href="/watch"' in replay.text
    static = ROOT / "tabletop_rl" / "ui" / "static"
    for f in static.glob("*.js"):
        assert "/play#log=" not in f.read_text(encoding="utf-8"), f.name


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
    assert "{base}" not in llms.text and "{games}" not in llms.text and "{posts}" not in llms.text
    site = client.get("/sitemap.xml").text
    for path in ("/", "/games", "/watch", "/blog", "/blog/introducing-tabletop-rl", "/developers", "/games/seven_wonders", "/rules/seven_wonders"):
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


def test_pages_link_to_each_other_not_to_sections(client):
    """The header leads to real pages, the same ones everywhere, and to play."""
    for page in ("/", "/games", "/watch", "/blog", "/blog/introducing-tabletop-rl", "/developers", "/games/seven_wonders"):
        r = client.get(page)
        assert r.status_code == 200 and r.headers["cache-control"] == "no-cache"
        header = r.text.split("<header", 1)[1].split("</header>", 1)[0]
        assert re.findall(r'href="([^"]+)"', header) == ["/", "/games", "/watch", "/blog", "/developers", "/play#play"]


def test_game_page_assets_exist(client):
    about = next(g for g in client.get("/api/games").json() if g["name"] == "seven_wonders")["about"]
    assert client.get(about["image"]).headers["content-type"] == "image/jpeg"
    for g in client.get("/api/games").json():
        for pic in ("image", "tile"):
            if pic in g.get("about", {}):
                assert client.get(g["about"][pic]).headers["content-type"] == "image/jpeg"
    t = client.get(about["training"]).json()
    assert len(t["games"]) >= 20 and t["games"][-1] == about["bot"]["trained_games"]
    assert all(len(s["rate"]) == len(t["games"]) and 0 <= min(s["rate"]) and max(s["rate"]) <= 1 for s in t["series"])
    s = client.get(about["strategy"]).json()
    assert len(s["rows"]) == 14 and len(s["average"]) == len(s["parts"])     # 7 wonders, 2 sides
    assert [r["won"] for r in s["rows"]] == sorted((r["won"] for r in s["rows"]), reverse=True)
    assert all(len(r["parts"]) == len(s["parts"]) and 0 < r["won"] < 1 and r["more"] for r in s["rows"])


def test_landing_names_no_game_or_bot(client):
    """The page's own copy is about the project: games come from /api/games."""
    static = ROOT / "tabletop_rl" / "ui" / "static"
    for text in (client.get("/").text, (static / "landing.js").read_text(encoding="utf-8")):
        low = text.lower()
        for word in ("wonders", "seven_wonders", "v2/latest", "million"):
            assert word not in low


def test_home_highlights_and_insights(client):
    """A few games are highlighted, and findings are there for games that aren't on the site yet too."""
    from tabletop_rl.ui.app import HIGHLIGHTS
    games = {g["name"]: g["about"] for g in client.get("/api/games").json() if g.get("about")}
    places = {n: a["highlight"] for n, a in games.items() if "highlight" in a}
    assert places == {n: i for i, n in enumerate(HIGHLIGHTS) if n in games} and len(places) >= 3
    for n, about in games.items():
        if "insight" in about:
            assert client.get(about["insight"]).json()["title"], n
    assert "insight" in games["seven_wonders"] and "insight" in games["wingspan"]
    static = ROOT / "tabletop_rl" / "ui" / "static"
    kinds = set(re.search(r"const KINDS = {(.*?)}", (static / "insights.js").read_text(encoding="utf-8"))[1].replace(" ", "").split(","))
    for f in (static / "games").glob("*_insight.json"):
        d = json.loads(f.read_text(encoding="utf-8"))
        assert d["kind"] in kinds and d["note"] and d["measure"] and d["games"] >= 1000 and d["players"] > 1, f.name
        for r in d["rows"] if d["kind"] == "bars" else ():
            assert r["value"] >= 0 and (not d.get("percent") or r["value"] <= 1), f.name
            assert "pic" not in r or client.get(r["pic"]).status_code == 200, r["name"]


def test_home_joins_a_game_at_a_decision(client):
    """``about["join"]`` belongs to ``about["sample"]``: a view where the front seat has a real choice."""
    joins = [g["about"] for g in client.get("/api/games").json() if "join" in (g.get("about") or {})]
    assert joins
    for about in joins:
        rows = client.get(f"/api/logs/{about['sample']}").json()["annotations"][str(about["join"])]
        front = next(r for r in rows if r["seat"] == 0)
        assert max(m["p"] for m in front["moves"]) < 0.8


def test_home_example_review(client):
    g = next(g for g in client.get("/api/games").json() if g.get("about", {}).get("review"))
    log = client.get(f"/api/logs/{g['about']['review']}").json()
    (p,) = log["review"]["players"]
    assert len(p["apart"]) >= 3 and "Scripted" in p["name"]     # never passed off as a person


def test_blog(client):
    """Every post is served, listed under its own title and complete; the old page leads to the blog."""
    blog = ROOT / "tabletop_rl" / "ui" / "static" / "site" / "blog"
    index = client.get("/blog").text
    posts = [f.stem for f in blog.glob("*.html") if f.stem != "index"]
    assert len(posts) >= 2 and sorted(re.findall(r'href="/blog/([^"]+)"', index)) == sorted(posts)
    for slug in posts:
        r = client.get(f"/blog/{slug}")
        assert r.status_code == 200 and f'<link rel="canonical" href="/blog/{slug}">' in r.text
        title = re.search(r"<h1[^>]*>(.*?)</h1>", r.text, re.S)[1]
        assert title in index and "<time datetime=" in r.text and 'name="description"' in r.text
        for src in re.findall(r'(?:src|href)="(/static/[^"]+)"', r.text):
            assert client.get(src).status_code == 200, src
    assert client.get("/blog/nope").status_code == 404 and client.get("/blog/index").status_code == 404
    old = client.get("/how-it-learns", follow_redirects=False)
    assert old.status_code == 301 and old.headers["location"] == "/blog/introducing-tabletop-rl"


def test_article_numbers(client):
    """The 7 Wonders article's data has everything its figures draw."""
    d = client.get("/static/blog/seven-wonders.json").json()
    assert len(d["boards"]) == len(d["board_won"]) == len(d["open_by_board"]) == 14
    assert abs(sum(w for w, _ in d["board_won"]) / 14 - 100 / 3) < 1
    assert [len(d["open"][a]["cards"]) for a in "123"] == [21, 21, 26]
    assert len(d["beside"]) == len(d["wonders"]) == 7 and len(d["push"]["random"]) == 200 and len(d["gifts"]) == 20
    # the signal taken from the right-hand neighbour is the one that moves the bot in Age II
    assert d["push"]["right"] > 2 * max(map(abs, d["push"]["random"])) > d["push"]["left"] > 0
    names = {c["name"] for c in d["map"]["cards"]}
    # the quiz's table, drawn by the game's renderer, is the deal behind its numbers, and hides what we can't see
    q = d["quiz"]
    me, *others = q["view"]["players"]
    can = {d["quiz_cards"][e["card"]]["name"] for e in me["legal"] if e["kind"] == "build"}
    assert len(me["hand"]) == 7 and can == {c["name"] for c in q["cards"]} <= names
    assert [f"{s['wonder']}, {s['side']}" for s in q["seats"]] == [d["boards"][b] for b in q["boards"]]
    assert all(p["hand"] == [] for p in others)
    # what the page says about it: Press is the best card, and the bot builds it
    assert max(q["cards"], key=lambda c: c["won"][0])["name"] == q["bot"] == "Press"


def test_blackjack_recording(client):
    """The introduction's bot ends on the exact strategy card, and its hands can be drawn."""
    d = client.get("/static/blog/blackjack.json").json()
    steps, first, last = d["steps"], d["steps"][0], d["steps"][-1]
    assert [s["at"] for s in steps] == sorted({s["at"] for s in steps}) and last["at"] == d["total"]
    assert len(d["learned"]) == len(d["exact"]) == 260
    answer = "".join("shd"[v.index(max(v))] for v in d["exact"])
    assert all(len(s["card"]) == 260 and s["right"] == sum(a == b for a, b in zip(s["card"], answer)) for s in steps)
    assert first["right"] == 0 and last["card"] == answer
    assert abs(last["per100"] - d["perfect"]) < .01
    # what the bot saw agrees with the exact values, worked out separately
    assert max(abs(a - b) for x, y in zip(d["learned"], d["exact"]) for a, b in zip(x, y)) < .01
    hand = re.compile(r"[A2-9TJQK]{3}(h[A2-9TJQK])*(s|d[A2-9TJQK])?(/[A2-9TJQK]{2,})?[-+=]")
    assert all(hand.fullmatch(h) for s in steps for h in s["hands"])


def test_installed_package_has_every_page():
    """A new folder under static/ needs a pattern in pyproject.toml, or an install lacks it."""
    import tomllib
    from pathlib import Path

    import tabletop_rl.ui as ui

    package = Path(ui.__file__).parent
    config = tomllib.loads((package.parents[1] / "pyproject.toml").read_text(encoding="utf-8"))
    patterns = config["tool"]["setuptools"]["package-data"]["tabletop_rl.ui"]
    packed = {f for p in patterns for f in package.glob(p)}
    assert {f for f in (package / "static").rglob("*") if f.is_file()} <= packed
