"""Chances to win and the cost of moves in Ticket to Ride reviews (``ticket_to_ride/analysis.py``)."""

import json
import random
from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("ttr_core", reason="ttr_core is not built (see rust/ttr_core/README.md)")

from tabletop_rl.games.ticket_to_ride import analysis, engine as g  # noqa: E402
from tabletop_rl.games.ticket_to_ride.bots import BOTS  # noqa: E402
from tabletop_rl.games.ticket_to_ride.env import OBS_DIM, OBS_LAYOUT, TicketToRideEnv  # noqa: E402
from tabletop_rl.games.ticket_to_ride.vec_env import TicketToRideVecEnv  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
QUICK = dict(rough=3, more=3, few=2, many=2)


@pytest.fixture(scope="module")
def params():
    """A tiny untrained network: these tests are about the bookkeeping, not good play."""
    rng = np.random.default_rng(0)
    layer = lambda a, b: (rng.normal(0, .05, (a, b)).astype(np.float32), np.zeros(b, np.float32))  # noqa: E731
    return {"trunk": [layer(OBS_DIM, 16)], "pi": layer(16, g.N_ACTIONS), "v": layer(16, 1)}


@pytest.fixture(scope="module")
def raw():
    """Seat 0 plays at random, which reaches every kind of decision, and is reviewed."""
    env, rng, notes, steps = TicketToRideEnv(), random.Random(3), {}, []
    env.reset(3)
    while not env.done:
        acts = {p: BOTS["builder"](env.state, p, rng) for p in env.to_act()}
        if 0 in acts:
            legal = np.flatnonzero(env.legal_mask(0)).tolist()
            acts[0], i = rng.choice(legal), len(env.history)
            notes[i] = {0: {"probs": {a: 1 / len(legal) for a in legal}, "value": 0.0}}
            steps.append(i)
        env.step(acts)
    log = env.export_log(annotations=notes, players=["a", "b", "c"])
    return json.loads(json.dumps({**log, "review": {"by": "x", "steps": {"0": steps}}}))


def test_chances_and_moves_are_worked_out(params, raw):
    *_, (share, block) = analysis.Analyst(params, **QUICK).run(raw)
    assert share == 1.0 and block["moves"]
    for win in block["wins"].values():
        assert len(win) == 3 and abs(sum(win) - 1) < 1e-3
    best = [s["total"] for s in raw["final"]]
    assert block["wins"][str(len(raw["actions"]))][best.index(max(best))] > 0
    for i, seats in block["moves"].items():
        played = dict(map(tuple, raw["actions"][int(i)]))[0]
        assert str(played) in seats["0"] and len(seats["0"]) > 1
        assert min(loss for _, loss, _ in seats["0"].values()) == 0


def test_goes_on_from_where_it_was(params, raw, monkeypatch):
    done, real = [], analysis.Analyst._decision
    monkeypatch.setattr(analysis.Analyst, "_decision", lambda self, src, i, p, *a: done.append((i, p)) or real(self, src, i, p, *a))
    known, end = None, len(raw["actions"])
    for n in (1, 20, end // 2, end - 1, end):
        seen = dict(known["wins"]) if known else {}
        *_, (_, known) = analysis.Analyst(params, **QUICK).run({**raw, "actions": raw["actions"][:n]}, known)
        assert all(known["wins"][i] == w for i, w in seen.items())
        assert (str(n) in known["wins"]) == (n == end)       # no result before the end
    assert len(done) == len(set(done)) == sum(map(len, known["moves"].values()))
    *_, (_, whole) = analysis.Analyst(params, **QUICK).run(raw)
    assert whole["wins"].keys() == known["wins"].keys() and whole["moves"].keys() == known["moves"].keys()


def test_guessed_tickets_fit_the_routes():
    """With a hint the others get more tickets that are done, and the seat sees no difference."""
    env, rng = TicketToRideEnv(), random.Random(1)
    env.reset(1)
    while min(env.state.trains) > 8:
        env.step({p: BOTS["builder"](env.state, p, rng) for p in env.to_act()})
    src, v = TicketToRideVecEnv(1)._v, TicketToRideVecEnv(200)._v
    src.reset(0, 1)
    for acts in env.history:
        src.step([0] * len(acts), list(acts), list(acts.values()))
    finished, at = [], OBS_LAYOUT["ticket.done"]
    for hint in (0.0, 8.0):
        v.hint = hint
        v.fork(src, 0, 0, np.arange(200), np.arange(200))
        obs = np.empty((200, OBS_DIM), np.float32)
        v.observe_into(obs, np.arange(200), np.zeros(200, np.int64))
        assert (obs == env.observe(0)).all()
        v.observe_into(obs, np.arange(200), np.ones(200, np.int64))
        finished.append(obs[:, at].sum(1).mean())
    assert finished[1] > finished[0] + 0.5


def test_the_sample_carries_its_chances():
    raw = json.loads((ROOT / "samples/ticket_to_ride/ttr3-selfplay_seed28.json").read_text(encoding="utf-8"))
    assert len(raw["analysis"]["wins"]) > 60 and str(len(raw["actions"])) in raw["analysis"]["wins"]
