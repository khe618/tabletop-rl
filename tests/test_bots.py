"""Baseline bots: legality (incl. power decisions), strength, determinism."""

import random
from collections import Counter

import pytest

from tabletop_rl.games.seven_wonders.bots import BOTS, GreedyBot, RandomBot, Weights, make_bot
from tabletop_rl.games.seven_wonders.bots.greedy import _Evaluator
from tabletop_rl.games.seven_wonders.engine.game import legal_actions, new_game, step
from tabletop_rl.games.seven_wonders.engine.state import CARDS
from tabletop_rl.games.seven_wonders.sim import play_game, run_game, tournament


@pytest.mark.parametrize("name", sorted(BOTS))
def test_bots_only_play_legal_actions_including_power_decisions(name):
    kinds = Counter()
    for seed in range(40):
        rng = random.Random(seed)
        bots = [make_bot(name), make_bot("greedy"), make_bot("random")]
        # every wonder that has a decision power, on both sides, seated with the bot
        wonders = [["halikarnassos", "babylon", "olympia"][(seed + k) % 3] for k in range(3)]
        sides = ["night" if (seed >> k) & 1 else "day" for k in range(3)]
        s = new_game(seed, wonders=wonders, sides=sides)
        while not s.is_terminal:
            kinds[s.pending.kind] += 1
            acts = {}
            for p in s.pending.players:
                legal = legal_actions(s, p)
                a = bots[p].act(s, p, legal, rng)
                assert a in legal, (name, seed, s.pending.kind, a)
                acts[p] = a
            s = step(s, acts)  # step() re-validates
    assert kinds["discard_build"] > 0 and kinds["seventh"] > 0


def test_greedy_beats_random_clearly():
    rows = {r["bot"]: r for r in tournament(["greedy", "random", "random"], 198, seed0=123)}
    g, r = rows["greedy"], rows["random"]
    assert g["first_rate"] > 0.8
    assert g["mean_score"]["total"] > r["mean_score"]["total"] + 15
    assert g["mean_placing"] < 1.3


def test_strategy_bots_lean_their_way():
    rows = {r["bot"]: r for r in tournament(["science", "military", "greedy"], 60, seed0=9)}
    assert rows["science"]["mean_score"]["science"] > rows["military"]["mean_score"]["science"]
    assert rows["military"]["mean_score"]["military"] > rows["science"]["mean_score"]["military"]


def test_games_are_deterministic_given_seed():
    for seed in (1, 2, 3):
        a = play_game(seed, [make_bot("mixed"), make_bot("random"), make_bot("greedy")])
        b = play_game(seed, [make_bot("mixed"), make_bot("random"), make_bot("greedy")])
        assert a.to_dict() == b.to_dict()
    assert play_game(1, [RandomBot()] * 3).actions != play_game(2, [RandomBot()] * 3).actions


def test_fast_points_match_engine_scoring():
    """The bot's analytic score delta equals rescoring a hypothetical state."""
    w = Weights(resource=0, chain=0, science=0, military=0, coin=0, stage=0)
    n = 0
    for seed in range(40):
        log, _ = run_game(seed, [make_bot("greedy"), make_bot("military"), make_bot("random")])
        s = new_game(seed, wonders=log.wonders, sides=log.sides)
        for acts in log.actions:
            for p in s.pending.players:
                if s.pending.kind == "pay":
                    continue
                ev = _Evaluator(s, p, w)
                for a in legal_actions(s, p):
                    if a.kind == "wonder":
                        eff = s.wonder_side(p).stages[ev.info.stages].effects
                        assert ev._value(eff, "wonder_stages", True) == ev.slow_points_delta(None)
                    elif a.kind != "discard":
                        c = CARDS[a.card_id]
                        assert ev._value(c.effects, c.color, False) == ev.slow_points_delta(c)
                    n += 1
            s = step(s, acts)
    assert n > 5000


def test_bot_does_not_read_hidden_information():
    """Changing other hands, decks and the discard pile must not change a
    pick decision."""
    s = new_game(5)
    for _ in range(4):
        s = step(s, {p: legal_actions(s, p)[0] for p in s.pending.players})
    bot = GreedyBot()
    a1 = bot.act(s, 0, legal_actions(s, 0), random.Random(0))
    t = s.copy()
    t.hands[1], t.hands[2] = list(reversed(t.hands[2])), list(t.hands[1])
    t.decks = [list(reversed(d)) for d in t.decks]
    t.discard = []
    t._cache.clear()
    a2 = bot.act(t, 0, legal_actions(t, 0), random.Random(0))
    assert a1 == a2
