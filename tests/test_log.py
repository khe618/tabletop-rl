"""Game logs: save -> load -> replay round trip."""

import json

import pytest

from tabletop_rl.games.seven_wonders.bots import make_bot
from tabletop_rl.games.seven_wonders.engine.game import step
from tabletop_rl.games.seven_wonders.engine.log import GameLog, initial_state, load, replay, save
from tabletop_rl.games.seven_wonders.engine.scoring import score
from tabletop_rl.games.seven_wonders.sim import run_game

MIX = ["greedy", "random", "science", "military", "mixed"]


def _bots(seed):
    return [make_bot(MIX[(seed + k) % len(MIX)]) for k in range(3)]


def test_100_game_round_trip(tmp_path):
    for seed in range(100):
        log, final = run_game(seed, _bots(seed))
        path = tmp_path / f"g{seed}.json"
        save(log, path)
        loaded = load(path)
        assert loaded == log
        states = replay(loaded)
        assert len(states) == len(log.actions) + 1
        assert states[-1] == final
        assert [b.to_dict() for _, b in sorted(score(states[-1]).items())] == log.final_scores
        # each state is the previous one stepped with the logged decision
        assert states[0] == initial_state(log)
        for i in (0, len(log.actions) // 2, len(log.actions) - 1):
            assert step(states[i], log.actions[i]) == states[i + 1]


def test_log_uses_explicit_wonders_and_is_plain_json(tmp_path):
    log, _ = run_game(3, _bots(3))
    save(log, tmp_path / "x.json")
    d = json.loads((tmp_path / "x.json").read_text())
    assert d["version"] == 2 and d["n_players"] == 3
    assert d["wonders"] == log.wonders and d["sides"] == log.sides
    assert all(isinstance(k, str) and isinstance(v, list) for dec in d["actions"] for k, v in dec.items())
    assert len(d["final_scores"]) == 3 and "total" in d["final_scores"][0]
    assert sorted(d["placing"]) == [0, 1, 2]


def test_annotations_survive_round_trip(tmp_path):
    log, _ = run_game(4, _bots(4))
    log.annotations = {0: {0: {"probs": {12: 0.75, 40: 0.25}, "value": 0.1}},
                       5: {2: {"probs": {7: 1.0}, "value": -0.4}}}
    save(log, tmp_path / "a.json")
    loaded = load(tmp_path / "a.json")
    assert loaded.annotations == log.annotations
    assert loaded == log


def test_annotating_bot_is_recorded():
    class Annotator:
        name = "annot"

        def act(self, state, player, legal, rng):
            return legal[0]

        def act_annotated(self, state, player, legal, rng):
            return legal[0], {"probs": {0: 1.0}, "value": 0.5}

    log, _ = run_game(1, [Annotator(), make_bot("random"), make_bot("random")])
    assert log.annotations and all(0 in per for per in log.annotations.values())
    assert set(log.annotations) == {i for i, d in enumerate(log.actions) if 0 in d}


def test_replay_detects_tampering():
    log, _ = run_game(2, _bots(2))
    bad = GameLog.from_dict(log.to_dict())
    bad.final_scores[0] = dict(bad.final_scores[0], total=999)
    with pytest.raises(AssertionError):
        replay(bad)
    short = GameLog.from_dict(log.to_dict())
    short.actions = short.actions[:-1]
    with pytest.raises(AssertionError):
        replay(short)
