"""What each bot's own games show: the figures under "What the bots worked out" on the home page.

    python scripts/game_insights.py wingspan azul splendor ...      (all games without names)

Every seat is the site's bot, always playing its likeliest move without thinking ahead. Writes
``<game>_insight.json`` next to the game's renderer; the site shows it once the game is listed
(``_about`` in ``ui/app.py``), and ``ui/static/insights.js`` draws it. One to three minutes a game
on four cores.

A file has ``title``, ``note``, ``games``, ``players`` (what was measured, for the figure's last
line) and ``kind`` with that kind's data:

- ``bars``: ``rows`` of ``name``, ``value`` and maybe ``sub``, ``pic`` (an image) or ``shape``
  (rows of ``#``); ``percent`` or ``unit``; ``even``: an even share, drawn as a line.
- ``pairs``: ``rows`` of ``name`` and two ``values``, named in ``series``; ``even``.
- ``line``: ``x``, ``values``, ``x_label``, ``row_label``; ``even``.
- ``grid``: ``rows`` of shares, and ``row_label``.
- ``map``: ``size``, ``places`` (name, x, y, and label: whether to write the name),
  ``links`` (from, to, share).
"""

from __future__ import annotations

import argparse
import json
import multiprocessing as mp
import os
import random
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Callable, Iterator

for _v in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS"):       # one per worker process
    os.environ.setdefault(_v, "1")

import numpy as np  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "tabletop_rl" / "ui" / "static" / "games"


# ------------------------------------------------------------------ playing
def model(name: str) -> str:
    return str(ROOT / "models" / name / "latest.npz")


def vec_games(game: str, net: str, first: int, n: int, n_envs: int = 64, **kw: Any) -> Iterator[dict]:
    """Logs of finished games, from the game's batched env."""
    from tabletop_rl.rl.agents import load_params
    from tabletop_rl.rl.npolicy import forward
    from tabletop_rl.rl.vecenv import make_vec_env
    params, venv = load_params(net)[0], make_vec_env(game, n_envs, **kw)
    seeds, active = iter(range(first, first + n)), np.zeros(n_envs, bool)

    def deal(e: int) -> None:
        seed = next(seeds, None)
        active[e] = seed is not None
        if active[e]:
            venv.reset(e, seed)

    for e in range(n_envs):
        deal(e)
    rows = n_envs * venv.spec.n_players
    obs, legal = np.empty((rows, venv.spec.obs_dim), np.float32), np.empty((rows, venv.spec.action_dim), bool)
    while active.any():
        ids, seats = venv.to_act()
        ids, seats = ids[active[ids]], seats[active[ids]]
        k = len(ids)
        venv.observe_into(obs[:k], ids, seats)
        venv.masks_into(legal[:k], ids, seats)
        for e in venv.step(ids, seats, np.argmax(forward(params, obs[:k], legal[:k])[0], 1)).tolist():
            yield venv.export_log(e)
            deal(e)


def env_games(game: str, agent: Any, first: int, n: int) -> Iterator[Any]:
    """Envs with a finished game each (the same object again)."""
    from tabletop_rl.rl.env import make_env
    env, rng = make_env(game), random.Random(first)
    for seed in range(first, first + n):
        env.reset(seed)
        while not env.done:
            env.step({p: int(agent.act(env, p, rng)) for p in env.to_act()})
        yield env


def replayed(env: Any, log: dict) -> Any:
    env.reset(log["seed"])
    for p, a in log["actions"]:
        env.step({p: a})
    return env


def shares(points: Any) -> list[float]:
    """Each seat's share of the win."""
    r = np.asarray(points, float)
    top = r >= r.max() - 1e-6
    return (top / top.sum()).tolist()


def spread(play: Callable[[tuple[int, int]], list], games: int, workers: int = 4) -> list:
    with mp.Pool(workers) as pool:
        return [x for part in pool.map(play, [(1_000_000 * (i + 1), games // workers) for i in range(workers)]) for x in part]


def rates(pairs: Any) -> dict[Any, tuple[float, int]]:
    """``(key, value)`` pairs -> each key's mean and count."""
    d = defaultdict(list)
    for k, v in pairs:
        d[k].append(v)
    return {k: (float(np.mean(v)), len(v)) for k, v in d.items()}


def a(noun: str) -> str:
    return f"{'an' if noun[0] in 'AEIOU' else 'a'} {noun}"


def pct(x: float) -> str:
    return f"{int(100 * x + 0.5)}%"


# ------------------------------------------------------------------ the games
def seven_wonders() -> dict:
    """From the strategy figure's games (``site_stats.py``)."""
    s = json.loads((STATIC / "seven_wonders_strategy.json").read_text(encoding="utf-8"))
    won = defaultdict(dict)
    for r in s["rows"]:
        name, side = r["name"].split(", ")
        won[name][side] = r["won"]
    rows = sorted(({"name": n, "values": [w["day"], w["night"]]} for n, w in won.items()), key=lambda r: -max(r["values"]))
    best, worst = s["rows"][0], s["rows"][-1]
    say = lambda r: r["name"].replace(", ", " by ")  # noqa: E731
    return {"title": "Your wonder decides a lot before the first card",
            "note": f"The bot wins {pct(best['won'])} of its games with {say(best)}, and {pct(worst['won'])} with {say(worst)}.",
            "games": s["games"], "players": 3, "measure": "Share of games won with each wonder, day and night side",
            "kind": "pairs", "series": ["Day", "Night"], "rows": rows, "even": round(1 / 3, 4)}


def _wingspan(job: tuple[int, int]) -> list:
    import wingspan_core
    out = []
    for log in vec_games("wingspan", model("wingspan-v1"), *job, strong_birds=False):
        g = wingspan_core.Game(log["seed"], log["strong_birds"])
        dealt = [p["dealt"] for p in json.loads(g.state())["players"]]
        won = shares([s["total"] for s in log["final"]["scores"]])
        if len(log["final"]["winners"]) == 1:        # level on points: unused food decides
            won = [float(p in log["final"]["winners"]) for p in (0, 1)]
        out += [(bird, won[p]) for p in (0, 1) for bird in dealt[p]]
    return out


def wingspan(games: int = 24000) -> dict:
    from tabletop_rl.games.wingspan.replay_plugin import card_catalog
    names = {k: v["name"] for k, v in card_catalog()["birds"].items()}
    r = rates(spread(_wingspan, games))
    order = sorted(r, key=lambda b: -r[b][0])
    picked = [*order[:6], *order[-2:]]
    print({b: r[b] for b in picked})
    return {"title": "One bird in your opening hand can tip the game",
            "note": f"Dealt {a(names[order[0]])} at the start, the bot goes on to win {pct(r[order[0]][0])}. "
                    f"With {a(names[order[-1]])} it wins {pct(r[order[-1]][0])}.",
            "games": games, "players": 2, "measure": "Share of games won when dealt the bird: the best six and the worst two of the deck",
            "kind": "bars", "percent": True, "even": 0.5,
            "rows": [{"name": names[b], "value": round(r[b][0], 3), "pic": f"/static/games/wingspan_birds/{b}.webp"} for b in picked]}


def _catan(job: tuple[int, int]) -> list:
    out = []
    for log in vec_games("catan", model("catan-v1"), *job):
        won = shares([s["total"] for s in log["final"]])
        out += [((s["road"] > 0, s["army"] > 0), won[p]) for p, s in enumerate(log["final"])]
    return out


def catan(games: int = 8000) -> dict:
    r = rates(spread(_catan, games))
    road, army = r[True, False][0], r[False, True][0]
    return {"title": "Longest Road beats Largest Army",
            "note": f"Both are worth two points. But a bot that ends with only the road wins {pct(road)} of the time, and with only the army {pct(army)}.",
            "games": games, "players": 4, "measure": "Share of games won, by what the player holds at the end",
            "kind": "bars", "percent": True, "even": 0.25,
            "rows": [{"name": n, "value": round(r[k][0], 3)} for n, k in
                     (("Both", (True, True)), ("Longest Road", (True, False)), ("Largest Army", (False, True)), ("Neither", (False, False)))]}


def _ticket_to_ride(job: tuple[int, int]) -> list:
    from tabletop_rl.rl.agents import PolicyAgent, load_params
    return [[r for r, o in enumerate(e.state.owner.tolist()) if o >= 0]
            for e in env_games("ticket_to_ride", PolicyAgent(load_params(model("ttr3"))[0]), *job)]


def ticket_to_ride(games: int = 4000) -> dict:
    from tabletop_rl.games.ticket_to_ride.engine import MAP
    cities, routes = MAP["cities"], MAP["routes"]
    at = {c["name"]: i for i, c in enumerate(cities)}
    n = Counter(pair for own in spread(_ticket_to_ride, games) for pair in {(routes[r]["a"], routes[r]["b"]) for r in own})
    links = sorted(({"from": at[a], "to": at[b], "share": round(n[a, b] / games, 3)}
                    for a, b in dict.fromkeys((r["a"], r["b"]) for r in routes)), key=lambda x: x["share"])
    named = {i for x in links[-6:] for i in (x["from"], x["to"])} | {at["New York"], at["Miami"], at["San Francisco"]}
    top = links[-1]
    return {"title": "The bot heads for the long routes in the north",
            "note": f"Darker, thicker routes are claimed more often. {cities[top['from']]['name']} to {cities[top['to']]['name']} is taken in "
                    f"{pct(top['share'])} of games.",
            "games": games, "players": 3, "measure": "Share of games in which somebody claims the route",
            "kind": "map", "size": [max(c["x"] for c in cities) + 50, max(c["y"] for c in cities) + 30],
            "places": [{"name": c["name"], "x": c["x"], "y": c["y"], "label": i in named} for i, c in enumerate(cities)], "links": links}


def _splendor(job: tuple[int, int]) -> list:
    from tabletop_rl.games.splendor.engine import CARDS
    from tabletop_rl.games.splendor.env import SplendorEnv
    env, out = SplendorEnv(), []
    for log in vec_games("splendor", model("splendor-v2"), *job):
        won = shares(replayed(env, log).rewards())
        if 1.0 in won:
            p = won.index(1.0)
            cards = [CARDS[e["card"]] for step in env.events for e in step if e["kind"] == "buy" and e["p"] == p]
            out.append(([sum(c.points for c in cards if c.level == k) for k in range(3)] + [log["final"][p]["nobles"]],
                        [sum(c.level == k for c in cards) for k in range(3)]))
    return out


def splendor(games: int = 12000) -> dict:
    wins = spread(_splendor, games)
    points, cards = np.mean([w[0] for w in wins], 0), np.mean([w[1] for w in wins], 0)
    none = float(np.mean([w[0][3] == 0 for w in wins]))
    rows = [{"name": f"Level {k + 1} cards", "value": round(points[k], 1), "sub": f"{cards[k]:.1f} bought"} for k in (2, 1, 0)]
    return {"title": "You can win without the nobles",
            "note": f"{pct(none)} of winners never got one. Two or so expensive cards bring most of their points.",
            "games": games, "players": 3, "measure": "The winner's points, by where they came from (average)",
            "kind": "bars", "unit": "points", "rows": [*rows, {"name": "Nobles", "value": round(points[3], 1)}]}


def _azul(job: tuple[int, int]) -> list:
    from tabletop_rl.games.azul.env import AzulEnv
    env = AzulEnv()
    return [p["wall"] for log in vec_games("azul", model("azul-v1"), *job) for p in replayed(env, log).game.view()["players"]]


def azul(games: int = 20000) -> dict:
    walls = np.array(spread(_azul, games), dtype=bool)
    full = walls.all(1).mean(0)
    return {"title": "The wall grows from the second column",
            "note": f"The bot completes the second column in {pct(full[1])} of games, and the first in {pct(full[0])}.",
            "games": games, "players": 2, "measure": "How often each space on the wall is filled by the end",
            "kind": "grid", "rows": walls.mean(0).round(3).tolist(), "row_label": "Line"}


def _carcassonne(job: tuple[int, int]) -> list:
    from tabletop_rl.games.carcassonne import agent
    out = []
    for env in env_games("carcassonne", agent.Agent(agent.load(model("carcassonne-v1"))), *job):
        placed, won = Counter(e["seat"] for step in env.events for e in step if e["what"] == "settled"), shares(env.rewards())
        out += [(placed[p], won[p]) for p in range(3)]
    return out


def carcassonne(games: int = 2400) -> dict:
    r = rates(spread(_carcassonne, games))
    x = sorted(k for k, (_, n) in r.items() if n >= 100)
    lo, hi = x[1], x[-1]
    return {"title": "Keep your meeples working",
            "note": f"You have seven, and get one back whenever it scores. Placing {hi} over a game wins {pct(r[hi][0])}, placing {lo} wins {pct(r[lo][0])}.",
            "games": games, "players": 3, "measure": "Share of games won, by meeples placed during the game",
            "kind": "line", "x": x, "values": [round(r[k][0], 3) for k in x], "x_label": "Meeples placed", "row_label": "Meeples", "even": round(1 / 3, 4)}


def _patchwork(job: tuple[int, int]) -> list:
    from tabletop_rl.games.patchwork.agent import Agent
    from tabletop_rl.rl.agents import load_params
    out = []
    for env in env_games("patchwork", Agent(load_params(model("patchwork-v1"))[0]), *job):
        first: dict[int, int] = {}
        for step in env.events:
            for e in step:
                if e["kind"] == "buy":
                    first.setdefault(e["p"], e["patch"])
        won = shares(env.rewards())
        out += [(patch, won[p]) for p, patch in first.items()]
    return out


def patchwork(games: int = 20000) -> dict:
    from tabletop_rl.games.patchwork.env import PIECES
    r = rates(spread(_patchwork, games))
    order = sorted((k for k, (_, n) in r.items() if n >= 400), key=lambda k: -r[k][0])
    many = lambda n, what: f"{n} {what}{'' if n == 1 else 's'}"  # noqa: E731
    cost = lambda p: f"{'free' if not p['cost'] else many(p['cost'], 'button')}, {p['time']} time"  # noqa: E731
    best, picked = PIECES[order[0]], [*order[:4], *order[-3:]]
    print({k: r[k] for k in picked})
    return {"title": "The best first patch costs no buttons" if not best["cost"] else "A good first patch pays you back",
            "note": f"A bot that starts its quilt with the free cross wins {pct(r[order[0]][0])}. Cheap patches that earn no buttons start it badly.",
            "games": games, "players": 2, "measure": "Share of games won, by the first patch bought: the best four and the worst three",
            "kind": "bars", "percent": True, "even": 0.5,
            "rows": [{"name": cost(PIECES[k])[0].upper() + cost(PIECES[k])[1:], "sub": f"earns {PIECES[k]['income']}",
                      "value": round(r[k][0], 3), "shape": PIECES[k]["shape"]} for k in picked]}


def _dominion(job: tuple[int, int]) -> list:
    from tabletop_rl.games.dominion.plugin import DominionPlugin
    out = []
    for log in vec_games("dominion", model("dominion-v1"), *job):
        for env in DominionPlugin._replay(log):
            pass
        v = env.game.view(0)
        out += [(kind, s["all"].get(kind, 0) > 0) for kind, _ in v["supply"] if kind > 6 for s in v["seats"]]
    return out


def dominion(games: int = 12000) -> dict:
    import dominion_core
    names = [c["name"] for c in dominion_core.cards()]
    r = {names[k]: v[0] for k, v in rates(spread(_dominion, games)).items()}
    print(sorted(((round(v, 3), k) for k, v in r.items()), reverse=True))
    top = sorted(r, key=r.get, reverse=True)[:6]
    rows = [*top, "Laboratory", "Village", "Chapel"]
    return {"title": "Always a Witch, never a Chapel",
            "note": "The bot buys a Witch nearly every time it can. It never found a use for Chapel, which many strong players love, so there may be a way to beat it.",
            "games": games, "players": 2, "measure": "How often a player owns the card at the end, when it is in the game",
            "kind": "bars", "percent": True, "rows": [{"name": n, "value": round(r[n], 3)} for n in dict.fromkeys(rows)]}


def _terraforming_mars(job: tuple[int, int]) -> list:
    """Each player's corporation, and whether they won: the first thing a player does is to choose one."""
    from tabletop_rl.games.terraforming_mars.env import CARDS, TAKE
    out = []
    for log in vec_games("terraforming_mars", model("terraforming-mars-v1"), *job):
        chosen: dict[int, str] = {}
        for p, a in log["actions"]:
            if p not in chosen:
                chosen[p] = CARDS[a - TAKE]["name"]
        out += [(name, log["won"][p]) for p, name in chosen.items()]
    return out


def terraforming_mars(games: int = 6000) -> dict:
    r = rates(spread(_terraforming_mars, games))
    print(sorted(((round(v, 3), n, k) for k, (v, n) in r.items()), reverse=True))
    order = sorted((k for k, (_, n) in r.items() if n >= 300), key=lambda k: -r[k][0])
    best, worst = order[0], order[-1]
    return {"title": f"{best} {'start' if best.endswith('s') else 'starts'} best",
            "note": f"A player who starts with {best} wins {pct(r[best][0])} of the games between two bots, and one with {worst} {pct(r[worst][0])}.",
            "games": games, "players": 2, "measure": "Share of games won, by the corporation a player chose: the best four and the worst three",
            "kind": "bars", "percent": True, "even": 0.5, "rows": [{"name": k, "value": round(r[k][0], 3)} for k in [*order[:4], *order[-3:]]]}


GAMES = {f.__name__: f for f in (seven_wonders, wingspan, catan, ticket_to_ride, splendor, azul, carcassonne, patchwork, dominion,
                                 terraforming_mars)}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("games", nargs="*", default=list(GAMES), help=", ".join(GAMES))
    ap.add_argument("--out", type=Path, default=STATIC)
    args = ap.parse_args()
    for name in args.games:
        doc = GAMES[name]()
        (args.out / f"{name}_insight.json").write_text(json.dumps(doc, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
        print(f"{name}: {doc['title']}. {doc['note']}", flush=True)


if __name__ == "__main__":
    main()
