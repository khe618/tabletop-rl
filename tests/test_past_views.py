"""The views a table shows step by step: what a seat gets of an earlier position
(``play_past_view``) is what it saw then, and ``happened`` keeps the others' secrets."""

from __future__ import annotations

import json
import pickle
import random
from importlib import import_module

import pytest

from tabletop_rl.rl.env import make_env

GAMES = [("splendor", 3), ("ticket_to_ride", 3), ("azul", 2), ("azul", 4), ("carcassonne", 3), ("patchwork", 2), ("terraforming_mars", 3)]


@pytest.mark.parametrize("game, n", GAMES)
def test_a_past_view_is_the_view_of_its_time(game, n):
    plugin, rng = import_module(f"tabletop_rl.games.{game}").PLUGIN, random.Random(1)
    env = make_env(game, **({} if game == "patchwork" else {"n_players": n}))
    env.reset(5)
    step, secrets, seen = 0, 0, 0
    while True:
        snap = pickle.loads(pickle.dumps(plugin.play_snapshot(env)))
        for seat in (*range(n), None):
            v = json.loads(json.dumps(plugin.play_view(env, seat, None, step)))
            past = json.loads(json.dumps(plugin.play_past_view(snap, seat, None, step)))
            assert past == {k: x for k, x in v.items() if k != "legal"}
            assert len(v["happened"]) == (len(env.events[-1]) if env.events else 0)
            for e in v["happened"]:
                if game == "terraforming_mars":       # [what, seat, card, x, n]
                    if any(secret and card is not None for _, _, card, *_, secret in env.events[-1]) and e[0] in ("buy", "draw", "sell") and not env.done:
                        assert (e[2] is not None) == (e[1] == seat)
                        secrets, seen = secrets + (e[1] != seat), seen + (e[1] == seat)
                    continue
                own, hidden = e.get("p") == seat, None
                if game == "splendor" and e["kind"] == "reserve" and not (e["seen"] or env.done):
                    hidden = "card"
                elif game == "ticket_to_ride":
                    hidden = {"draw": None if e.get("open") else "card", "keep": "kept", "build": "done"}.get(e["kind"])
                if hidden:
                    assert (e[hidden] is not None) == own
                    secrets, seen = secrets + (not own), seen + own
        if env.done:
            break
        env.step({p: rng.choice(env.legal_mask(p).nonzero()[0].tolist()) for p in env.to_act()})
        step += 1
    assert (secrets > 0 and seen > 0) == (game in ("splendor", "ticket_to_ride", "terraforming_mars"))
