"""Scripted Lantern Lines bots: ``bot(state, seat, rng) -> action``. They look only at
what their seat may know.

- ``random``: any legal move.
- ``sprinter``: ignores contracts after the start; collects its best cargo, builds the
  longest track it can and ends the game early.
- ``builder``: works out the cheapest way to finish its contracts and collects for
  those tracks; takes another contract when it is done with plenty of pieces left, and
  otherwise spends the rest on long tracks.
"""

from __future__ import annotations

import random

import numpy as np

from . import engine as g


def _keep(s: g.State, p: int, picky: bool) -> int:
    """The subset of the offer with the best points for the pieces it takes."""
    d = s.dist(p)
    legal = np.flatnonzero(s.legal_mask(p)[g.KEEP:g.BUILD]) + 1
    def worth(k: int) -> float:
        total, need = 0.0, 0.0
        for i, c in enumerate(s.offers[p]):
            if k >> i & 1:
                a, b, pts = g.CONTRACTS[c]
                left = float(d[a, b])
                ok = left <= s.pieces[p] - 4
                total += (pts if ok else -2 * pts)
                need += left * .7 if ok else 0
        if not picky:
            return -need
        return total - max(0.0, need - .6 * s.pieces[p]) * 3
    return g.KEEP + max((int(k) for k in legal), key=worth) - 1


def _draw(s: g.State, p: int, want: np.ndarray, m: np.ndarray, rng: random.Random) -> int:
    """Take the face-up card most wanted, a lantern if short, else the deck's."""
    open_ = [c for c in range(6) if m[g.DRAW_OPEN + c] and want[c] > 0]
    if open_:
        return g.DRAW_OPEN + max(open_, key=lambda c: (want[c], rng.random()))
    if m[g.DRAW_OPEN + g.LANTERN] and want.max() > 0:
        return g.DRAW_OPEN + g.LANTERN
    if m[g.DRAW_DECK]:
        return g.DRAW_DECK
    return int(rng.choice(np.flatnonzero(m).tolist()))


def random_bot(s: g.State, p: int, rng: random.Random) -> int:
    return int(rng.choice(np.flatnonzero(s.legal_mask(p)).tolist()))


def _longest(s: g.State, p: int, m: np.ndarray, least: int) -> int | None:
    """The longest track that can be built, with the fewest lanterns."""
    can = [i for i in np.flatnonzero(m[g.BUILD:]) if g.B_LEN[i] >= least]
    if not can:
        return None
    lanterns = lambda i: max(0, int(g.B_LEN[i]) - s.hands[p][g.B_CARGO[i]])          # noqa: E731
    return g.BUILD + int(max(can, key=lambda i: (g.B_LEN[i] - .6 * lanterns(i), -i)))


def _want_long(s: g.State, p: int) -> np.ndarray:
    """Cargo that brings the longest free tracks closest."""
    want = np.zeros(6)
    for t, (_, _, n, cargo) in enumerate(g.TRACKS):
        if s.owner[t] >= 0 or n > s.pieces[p]:
            continue
        for c in range(6) if cargo is None else (cargo,):
            short = n - s.hands[p][c]
            if short > 0:
                want[c] = max(want[c], n - short * .8)
    return np.maximum(want, 0)


def sprinter(s: g.State, p: int, rng: random.Random) -> int:
    if s.phase in (g.SETUP, g.CHOOSE):
        return _keep(s, p, picky=False)
    m = s.legal_mask(p)
    if s.phase == g.TURN:
        urgent = s.final_turns is not None or sum(s.hands[p]) >= 11
        a = _longest(s, p, m, 1 if urgent or s.pieces[p] <= 5 else 3)
        if a is not None:
            return a
        m[g.DRAW_CONTRACTS] = m[g.DRAW_CONTRACTS] and not (m[:g.DRAW_CONTRACTS].any() or m[g.BUILD:].any())
    return _draw(s, p, _want_long(s, p), m, rng)


def _plan(s: g.State, p: int) -> list[int]:
    """Free tracks on a cheapest way to join every open contract that can still be
    done, the dearest contract first (each way uses those before it)."""
    owner, left = s.owner.copy(), s.pieces[p]
    plan: list[int] = []
    for c in sorted(s.contracts[p], key=lambda c: -g.CONTRACTS[c][2]):
        a, b, _ = g.CONTRACTS[c]
        d = g.distances(owner, p) if plan else s.dist(p)
        if not 0 < d[a, b] <= left:
            continue
        at = a
        seen = {a}
        while at != b:              # walk down the distances to b
            for t in np.flatnonzero((g.T_A == at) | (g.T_B == at)):
                to = int(g.T_B[t] if g.T_A[t] == at else g.T_A[t])
                cost = 0 if owner[t] == p else g.T_LEN[t]
                if owner[t] in (-1, p) and to not in seen and d[at, b] == cost + d[to, b]:
                    break
            else:
                break
            if owner[t] < 0:
                plan.append(int(t))
                owner[t] = p
                left -= int(g.T_LEN[t])
            seen.add(to)
            at = to
    return plan


def builder(s: g.State, p: int, rng: random.Random) -> int:
    if s.phase in (g.SETUP, g.CHOOSE):
        return _keep(s, p, picky=True)
    m = s.legal_mask(p)
    plan = _plan(s, p)
    if s.phase == g.TURN:
        can = [i for i in np.flatnonzero(m[g.BUILD:]) if g.B_TRACK[i] in plan]
        if can:
            # the hardest to replace first: long, then few lanterns; keep cargo other planned tracks need
            need = np.zeros(6)
            for t in plan:
                if g.TRACKS[t][3] is not None:
                    need[g.TRACKS[t][3]] += g.TRACKS[t][2]
            def key(i):
                t, c = g.BUILDS[i]
                n, open_ = g.TRACKS[t][2], g.TRACKS[t][3] is None
                return (n - 1.5 * max(0, n - s.hands[p][c]) - (.5 * need[c] if open_ else 0), -i)
            return g.BUILD + int(max(can, key=key))
        if not plan:
            low = min(s.pieces)
            if m[g.DRAW_CONTRACTS] and s.final_turns is None and s.pieces[p] >= 14 and low >= 10:
                return g.DRAW_CONTRACTS
            a = _longest(s, p, m, 1 if s.final_turns is not None or s.pieces[p] <= 5 else 3)
            if a is not None:
                return a
        elif s.final_turns is not None:
            a = _longest(s, p, m, 1)
            if a is not None:
                return a
        if m[:g.DRAW_CONTRACTS].any() or m[g.BUILD:].any():
            m[g.DRAW_CONTRACTS] = False
    if plan:
        want = np.zeros(6)
        for t in plan:
            _, _, n, cargo = g.TRACKS[t]
            if cargo is not None:
                want[cargo] = max(want[cargo], 1 + n - .1 * max(0, n - s.hands[p][cargo])
                                  if s.hands[p][cargo] < n else 0)
            else:
                c = int(np.argmax(s.hands[p][:6]))
                if s.hands[p][c] < n:
                    want[c] = max(want[c], n)
    else:
        want = _want_long(s, p)
    return _draw(s, p, want, m, rng)


BOTS = {"random": random_bot, "sprinter": sprinter, "builder": builder}
