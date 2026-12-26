"""``scripts/prediction_check.py``: its numbers on made-up guesses whose quality is known, and a run."""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import prediction_check as pc  # noqa: E402


@pytest.mark.parametrize("wrong_deals", [0.0, 0.6])
def test_the_numbers_find_what_was_put_in(wrong_deals):
    rng, n = np.random.default_rng(0), 200_000
    noise = lambda s: s * rng.normal(size=n)  # noqa: E731
    seen, missed = noise(0.6), noise(0.3)            # what the guess knows of a position, and what it doesn't
    real = seen + missed + noise(0.5)
    fork = seen + missed + noise(wrong_deals)        # what dealing the hidden cards anew gets wrong
    m = pc.measure(np.stack([np.zeros(n), 2 * seen + 0.3, real, fork + noise(0.4), fork + noise(0.4)], 1))
    spread = lambda *s: np.sqrt(np.sum(np.square(s)))  # noqa: E731
    assert m["real"] == pytest.approx(0.6 / spread(0.6, 0.3, 0.5), abs=0.01)
    assert m["knows"] == pytest.approx(0.6 / spread(0.6, 0.3, wrong_deals), abs=0.01)
    assert m["slope"] == pytest.approx(0.5, abs=0.01)
    assert m["trust"] == pytest.approx(0.3 ** 2 / (0.3 ** 2 + wrong_deals ** 2), abs=0.02)
    assert m["with"] > m["real"] + (0.03 if not wrong_deals else 0)


@pytest.mark.parametrize("engine, model", [("dominion_core", "dominion-v1"), ("carcassonne_core", "carcassonne-2p-v1")])
def test_a_run(engine, model):
    pytest.importorskip(engine)
    path = str(ROOT / f"models/{model}/latest.npz")
    x = pc.one((path, *pc.bot(path), 6, 4, 1))
    assert x.shape == (6, pc.PARTS, 5) and np.isfinite(x).all() and (x[:, :, 0] == np.arange(pc.PARTS)).all()
    assert len(pc.summary(x)) == pc.PARTS
