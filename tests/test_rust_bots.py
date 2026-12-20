"""Rust scripted bots (``wonders_core``) against the Python bots.

Where the Python bot's choice does not depend on its RNG, the Rust bot must
pick the same action on the same state. Tie-breaks and the mixed preset's
noise use a different RNG, so strength is compared statistically: short
seat-rotated tournaments must agree with Python within a few standard
errors. ``scripts/rust_bot_parity.py`` runs the larger comparison.
"""

from __future__ import annotations

import math
import random
from collections import Counter

import numpy as np
import pytest

wc = pytest.importorskip(
    "wonders_core",
    reason="wonders_core is not built: run `.venv/Scripts/maturin develop --release "
           "-m rust/wonders_core/Cargo.toml` (see rust/wonders_core/README.md)")

from tabletop_rl.games.seven_wonders.bots import BOTS, make_bot  # noqa: E402
from tabletop_rl.games.seven_wonders.engine.game import action_index, legal_actions, new_game, step  # noqa: E402
from tabletop_rl.games.seven_wonders.sim import choose_wonders, tournament  # noqa: E402

import importlib.util  # noqa: E402
from pathlib import Path  # noqa: E402

_spec = importlib.util.spec_from_file_location(
    "rust_bot_parity", Path(__file__).resolve().parent.parent / "scripts" / "rust_bot_parity.py")
parity = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(parity)


def test_bot_names_match_python():
    assert set(wc.BOT_NAMES) == set(BOTS)


def test_deterministic_decisions_match_python_exactly():
    st = parity.decision_match(30)
    print(f"\ndecision match: {dict(st)}")
    assert st["deterministic"] > 1000
    assert st["deterministic_match"] == st["deterministic"]


@pytest.mark.parametrize("name", sorted(BOTS))
def test_rust_bots_play_legal_actions_in_every_decision(name):
    kinds = Counter()
    for seed in range(12):
        wonders = [["halikarnassos", "babylon", "olympia"][(seed + k) % 3] for k in range(3)]
        sides = ["night" if (seed >> k) & 1 else "day" for k in range(3)]
        venv = wc.VecEnv(1, seed=seed, wonders=wonders, sides=sides)
        k = 0
        while not venv.done()[0]:
            e, s = venv.to_act()
            kinds[venv.game(0).pending()[0]] += 1
            acts = venv.bot_act(e, s, name, seed * 1000 + k)
            for p, a in zip(s, acts):
                assert venv.legal_mask(0, int(p))[a]
            venv.step(e, s, acts)   # raises on an illegal action
            k += 1
    assert kinds["discard_build"] > 0 and kinds["seventh"] > 0 and kinds["pay"] > 0


def test_bots_are_deterministic_given_seed():
    a = wc.play_bot_games(["mixed", "greedy", "random"], [1, 2, 3])
    b = wc.play_bot_games(["mixed", "greedy", "random"], [1, 2, 3])
    for x, y in zip(a, b):
        assert np.array_equal(x, y)
    scores, ranks, decisions = a
    assert scores.shape == (3, 3, 8) and ranks.shape == (3, 3) and decisions.shape == (3,)
    assert (scores[:, :, :7].sum(axis=2) == scores[:, :, 7]).all()
    g = wc.Game.new(5)
    assert g.bot_act(0, "mixed", 9) == g.bot_act(0, "mixed", 9)
    with pytest.raises(ValueError):
        g.bot_act(0, "nobody", 0)


@pytest.mark.parametrize("specs", [("greedy", "random", "random"), ("military", "greedy", "greedy")])
def test_tournaments_agree_with_python(specs):
    py = {r["bot"]: r for r in tournament(list(specs), 240, seed0=77)}
    rs = {r["bot"]: r for r in parity.rust_tournament(specs, 3000, seed0=5)}
    for name, p in py.items():
        r = rs[name]
        se_first = math.hypot(math.sqrt(max(p["first_rate"] * (1 - p["first_rate"]), 0.01) / p["seats"]),
                              r["first_se"])
        assert abs(r["first_rate"] - p["first_rate"]) < 4 * se_first, (name, p, r)
        sd = r["total_se"] * math.sqrt(r["seats"])
        se_total = math.hypot(sd / math.sqrt(p["seats"]), r["total_se"])
        assert abs(r["total"] - p["mean_score"]["total"]) < 4 * se_total, (name, p, r)
    if specs[0] == "greedy":
        assert rs["greedy"]["first_rate"] > 0.97 and rs["greedy"]["total"] > rs["random"]["total"] + 25
