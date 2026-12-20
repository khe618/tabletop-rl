"""Differential tests: the Rust engine (``wonders_core``) against the Python
reference engine.

Both engines start from the same state (Python ``new_game`` deals, or a Rust
deal fed to Python through ``State.from_dict``) and receive the same actions.
After every step the full state dicts, the pending decision and every seat's
legal actions / mask must match; at the end so must scores, placing and
ranks. Payment options are also compared on sampled (state, seat, card)
triples, including synthetic cities with lots of "one of" production.

The default run plays a few hundred games. Set ``WONDERS_RUST_FULL=1`` for the
full differential run (3,000 games).
"""

from __future__ import annotations

import os
import random

import numpy as np
import pytest

wc = pytest.importorskip(
    "wonders_core",
    reason="wonders_core is not built: run `.venv/Scripts/maturin develop --release "
           "-m rust/wonders_core/Cargo.toml` (see rust/wonders_core/README.md)")

from tabletop_rl.games.seven_wonders.engine.cards import load_cards, load_wonders  # noqa: E402
from tabletop_rl.games.seven_wonders.engine.game import (  # noqa: E402
    ACTION_SIZE, CARD_NAMES, PAY_BASE, PAY_K, State, action_index, all_game_cards,
    legal_actions, legal_mask, new_game, payment_choices, placing, ranks, score, step,
)
from tabletop_rl.games.seven_wonders.engine.payment import payment_options, stage_options  # noqa: E402
from tabletop_rl.games.seven_wonders.sim import choose_wonders  # noqa: E402

FULL = os.environ.get("WONDERS_RUST_FULL") == "1"
N_GAMES = 3000 if FULL else 300
CARDS = load_cards()
WONDER_IDS = [w.id for w in load_wonders()]
POWER_SIDES = [("babylon", "night"), ("halikarnassos", "day"), ("halikarnassos", "night"),
               ("olympia", "day"), ("olympia", "night")]


def pays(opts):
    return [(o.left, o.right, o.bank) for o in opts]


def setup_for(i: int) -> tuple[int, list[str] | None, list[str] | None, bool]:
    """Game ``i``: (n_players, wonders, sides, rust_deal). Mostly 3 players;
    a third of the games force a power wonder (several in some), a sixth are
    dealt by Rust, a few use 4-7 players."""
    rng = random.Random(f"setup:{i}")
    n = 3 if i % 10 else rng.randint(4, 7)
    rust_deal = i % 6 == 5
    if i % 3 == 1:
        forced = rng.sample(POWER_SIDES, rng.randint(1, 2))
        if len({w for w, _ in forced}) < len(forced):
            forced = forced[:1]
        others = [w for w in WONDER_IDS if w not in {f[0] for f in forced}]
        rest = rng.sample(others, n - len(forced))
        seats = forced + [(w, rng.choice(("day", "night"))) for w in rest]
        rng.shuffle(seats)
        return n, [w for w, _ in seats], [s for _, s in seats], rust_deal
    w, s = choose_wonders(i, n)
    return n, w, s, rust_deal


def choose(rng: random.Random, s: State, p: int, build_heavy: bool = True) -> object:
    """Random legal action. Build-heavy (default): wonder stages and builds are
    favoured so cities grow large and every power fires. Pay picks are always
    uniform, so non-minimal splits are taken."""
    acts = legal_actions(s, p)
    if build_heavy and s.pending.kind in ("pick", "seventh"):
        r = rng.random()
        wonder = [a for a in acts if a.kind == "wonder"]
        builds = [a for a in acts if a.kind in ("build", "build_free")]
        if wonder and r < 0.3:
            return rng.choice(wonder)
        if builds and r < 0.9:
            return rng.choice(builds)
    return rng.choice(acts)


def assert_same(s: State, g, where: str) -> None:
    d = s.to_dict()
    rd = g.to_state_dict()
    if rd != d:
        diff = {k: (d[k], rd.get(k)) for k in d if d[k] != rd.get(k)}
        raise AssertionError(f"{where}: state differs: {diff}")
    assert g.pending() == (s.pending.kind, list(s.pending.players)), where
    assert g.is_terminal == s.is_terminal
    for p in range(s.n_players):
        py = [action_index(a) for a in legal_actions(s, p)]
        assert g.legal_actions(p) == py, f"{where}: legal actions of seat {p}"
        assert np.array_equal(np.frombuffer(g.legal_mask(p), dtype=np.uint8).astype(bool),
                              legal_mask(s, p)), f"{where}: legal mask of seat {p}"


def play_pair(i: int, stats: dict) -> None:
    n, wonders, sides, rust_deal = setup_for(i)
    if rust_deal:
        g = wc.Game.new(i, n_players=n, wonders=wonders, sides=sides)
        s = State.from_dict(g.to_state_dict())
    else:
        s = new_game(i, n_players=n, wonders=wonders, sides=sides)
        g = wc.Game.from_state_dict(s.to_dict())
    rng = random.Random(i * 7919 + 13)
    build_heavy = i % 4 != 3   # every 4th game: uniformly random play
    assert_same(s, g, f"game {i} start")
    while not s.is_terminal:
        acts = {p: choose(rng, s, p, build_heavy) for p in s.pending.players}
        idx = {p: action_index(a) for p, a in acts.items()}
        kind = s.pending.kind
        stats[kind] = stats.get(kind, 0) + 1
        for p, a in acts.items():
            if kind == "pay":
                assert g.payment_choices(p) == pays(payment_choices(s, p))
                opts = payment_choices(s, p)
                if (a.card_id[0], a.card_id[1]) != (opts[0].left, opts[0].right):
                    stats["non_minimal_pay"] = stats.get("non_minimal_pay", 0) + 1
            else:
                assert g.payment_choices(p, idx[p]) == pays(payment_choices(s, p, a)), \
                    f"game {i} decision {s.decisions}: payment choices of {a}"
                stats[a.kind] = stats.get(a.kind, 0) + 1
        s = step(s, acts)
        g.step(idx)
        assert_same(s, g, f"game {i} after decision {s.decisions} ({kind} {acts})")
    py_score = score(s)
    assert g.score() == [py_score[p].to_dict() for p in range(s.n_players)]
    assert g.placing() == placing(s)
    assert g.ranks() == ranks(s)
    stats["games"] = stats.get("games", 0) + 1


def test_rust_matches_python_on_random_games():
    stats: dict = {}
    for i in range(N_GAMES):
        play_pair(i, stats)
    print(f"\ndifferential games: {stats}")
    # every decision kind and every power-driven kind actually happened
    for k in ("pick", "pay", "discard_build", "seventh", "build", "build_free", "wonder",
              "discard", "non_minimal_pay"):
        assert stats.get(k, 0) > 0, f"no {k} in {N_GAMES} games"


# ----------------------------------------------------------- payment options
def random_city_state(rng: random.Random) -> State:
    """Synthetic 3-player state: big random cities (distinct names), random
    wonder stages and coins. Not a reachable game, but every rule that reads
    cities applies, which stresses payment enumeration."""
    w = rng.sample(WONDER_IDS, 3)
    sides = [rng.choice(("day", "night")) for _ in range(3)]
    s = new_game(rng.randrange(1 << 30), wonders=w, sides=sides)
    for p in range(3):
        seen, city = set(), []
        for c in rng.sample(CARDS, rng.randint(0, 22)):
            if c.name not in seen:
                seen.add(c.name)
                city.append(c.id)
        s.cities[p] = city
        k = rng.randint(0, len(s.wonder_side(p).stages))
        s.wonder_cards[p] = [c.id for c in rng.sample(CARDS, k)]
        s.coins[p] = rng.randint(0, 20)
    s._cache.clear()
    return s


def compare_payments(s: State, rng: random.Random, n_cards: int) -> int:
    g = wc.Game.from_state_dict(s.to_dict())
    checked = 0
    for p in range(s.n_players):
        assert g.stage_options(p) == pays(stage_options(s, p))
        for c in rng.sample(CARDS, n_cards):
            assert g.payment_options(p, c.id) == pays(payment_options(s, p, c.cost)), \
                f"seat {p} card {c.id}"
            checked += 1
    return checked


def test_payment_options_match_on_sampled_game_states():
    rng = random.Random(42)
    checked = 0
    for i in range(40 if not FULL else 400):
        s = new_game(10_000 + i)
        target = rng.randint(0, 60)
        while not s.is_terminal and s.decisions < target:
            s = step(s, {p: choose(rng, s, p) for p in s.pending.players})
        checked += compare_payments(s, rng, 20)
    assert checked > 0


def test_payment_options_match_on_synthetic_big_cities():
    rng = random.Random(7)
    for _ in range(150 if not FULL else 1500):
        compare_payments(random_city_state(rng), rng, 25)


# ----------------------------------------------------------- API behaviour
def test_constants_match_python_encoding():
    assert wc.ACTION_SIZE == ACTION_SIZE
    assert (wc.PAY_BASE, wc.PAY_K) == (PAY_BASE, PAY_K)
    assert tuple(wc.CARD_NAMES) == CARD_NAMES


def test_illegal_actions_raise_and_leave_the_game_unchanged():
    s = new_game(3)
    g = wc.Game.from_state_dict(s.to_dict())
    before = g.to_state_dict()
    legal0 = g.legal_actions(0)
    bad = next(i for i in range(ACTION_SIZE) if i not in legal0)
    ok = {p: g.legal_actions(p)[0] for p in range(3)}
    with pytest.raises(ValueError):
        g.step({**ok, 0: bad})
    with pytest.raises(ValueError):
        g.step({0: ok[0], 1: ok[1]})          # a seat is missing
    with pytest.raises(ValueError):
        g.step({**ok, 0: PAY_BASE})            # pay action in a pick
    assert g.to_state_dict() == before
    g.step(ok)
    assert g.decisions == 1


def test_rust_deal_is_a_valid_setup():
    for seed in range(50):
        n = 3 + seed % 5
        g = wc.Game.new(seed, n_players=n)
        d = g.to_state_dict()
        init = g.initial_deal()
        assert len(set(d["wonders"])) == n and all(x in ("day", "night") for x in d["sides"])
        assert init["wonders"] == d["wonders"] and init["sides"] == d["sides"]
        assert [len(x) for x in init["decks"]] == [7 * n] * 3
        assert init["hands"][0] == d["hands"] and d["decks"] == [[], init["decks"][1], init["decks"][2]]
        everything = [c for deck in init["decks"] for c in deck] + init["removed"]
        assert sorted(everything) == sorted(all_game_cards(n).elements())
        assert init["removed"] == sorted(init["removed"])
        assert all(c.endswith("_guild") for c in init["removed"])
        # the deal survives a round trip through Python's state
        assert wc.Game.from_state_dict(d).initial_deal() == init
    g = wc.Game.new(1, wonders=["babylon", "olympia", "rhodes"], sides=["night", "day", "day"])
    assert g.to_state_dict()["wonders"] == ["babylon", "olympia", "rhodes"]
    assert wc.Game.new(1).initial_deal() == wc.Game.new(1).initial_deal()   # deterministic
    with pytest.raises(ValueError):
        wc.Game.new(1, wonders=["babylon", "babylon", "rhodes"])


def test_play_random_and_simulate_random_finish_games():
    g = wc.Game.new(9)
    k = g.play_random(1)
    assert g.is_terminal and k == g.decisions and k >= 18
    games, decisions, _ = wc.simulate_random(20, 3)
    assert games == 20 and decisions >= 20 * 18
