"""Numbers behind the blog's 7 Wonders article.

    python scripts/wonders_study.py run PART [--deals N] [--first SEED]   # one experiment -> runs/study/PART-SEED.npz
    python scripts/wonders_study.py figures                              # -> static/blog/seven-wonders.json

Parts (all games are the shipped bot in all three seats):

- ``base``: plain self-play, with what every seat did and saw at each turn.
- ``open1`` ``open2`` ``open3``: one seat's first turn of an Age, played once
  for every card it could build there, everything else the same.
- ``ban-COLOUR``, ``ban-wonder``, ``ban-none``: one seat never builds that colour.
- ``bury``: one seat's first wonder stage, with each card of its hand put under it.
- ``deny``: the same, at the first stage built while the seat has at most one science
  symbol and the player its hand goes to next has four or more.
- ``hands``: opening hands for the article's quiz, each card tried on many redeals of
  what the player can't see.

The article uses ``base bury deny hands``, every ``ban-*``, ``open1 open2 open3``, and also
``open1`` from 100000, 108000, ... 156000 and ``open2 open3`` from 200000. ``figures`` also
needs every part of ``wonders_probe.py``, and ``wonders_next.py``.

Different ``--first`` seeds give more of the same; ``figures`` pools them. The
parts don't depend on each other, so two or three can run at the same time.
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from tabletop_rl.games.seven_wonders.engine.cards import COLORS  # noqa: E402
from wonders_lab import BUILD, KIND_INDEX, COLOR, CARD_NAMES, L, N_NAMES, PAY_BASE, PICK, ROOT, WONDER, Lab, share  # noqa: E402

RAW = ROOT / "runs" / "study"
FREE = KIND_INDEX["build_free"] * N_NAMES
SEAT = L["self"].start


def turn_of(o: np.ndarray) -> np.ndarray:
    return np.rint(o[:, L["progress"].start] * 18).astype(int) - 1


def base(lab: Lab, seeds) -> dict:
    n = len(seeds)
    act = np.full((n, 3, 18), -1, np.int16)
    val = np.full((n, 3, 18), np.nan, np.float32)
    hand = np.zeros((n, 3, 18, (N_NAMES + 7) // 8), np.uint8)
    see = np.zeros((n, 3, 18, 8), np.float32)       # coins shields science*3 wild stages military
    board = np.zeros((n, 3), np.int8)
    cols = [L["self.coins"].start, L["self.shields"].start, *range(L["self.science"].start, L["self.science"].stop),
            L["self.science_wild"].start, L["self.stages"].start, L["self.military"].start]

    def watch(j, s, o, m, a, z, v):
        p = o[:, PICK] > 0
        j, s, o, a, v = j[p], s[p], o[p], a[p], v[p]
        t = turn_of(o)
        act[j, s, t], val[j, s, t] = a, v
        hand[j, s, t] = np.packbits(o[:, L["hand"]] > 0, axis=1)
        see[j, s, t] = o[:, cols] * [20, 10, 5, 5, 5, 3, 4, 18]
        board[j, s] = o[:, L["self.wonder"]].argmax(1) * 2 + o[:, L["self.side"]].argmax(1)
    r = lab.play(seeds, watch=watch)
    return {**r, "act": act, "val": val, "hand": hand, "see": see, "board": board}


SLOTS = 8       # one per card of a hand, and one for the bot's own choice


def _variants(lab: Lab, seeds, when, kind: int) -> dict:
    """Each deal ``SLOTS`` times; at the seat's first decision where ``when`` holds,
    copy ``i`` takes the ``i``-th legal action of ``kind`` instead."""
    jobs = np.repeat(seeds, SLOTS)
    done, took, own = np.zeros(len(jobs), bool), np.full(len(jobs), -1, np.int16), np.full(len(jobs), -1, np.int16)
    board = np.zeros(len(jobs), np.int8)
    turn, greens = np.full(len(jobs), -1, np.int8), np.zeros(len(jobs), np.int8)
    green = L["self.colors"].start + COLORS.index("green")

    def change(j, s, o, m, a, z):
        rows = np.flatnonzero((s == jobs[j] % 3) & ~done[j] & (o[:, PICK] > 0))
        rows = rows[when(o[rows], a[rows])]
        for r in rows:
            k, slot = j[r], j[r] % SLOTS
            done[k], own[k] = True, a[r]
            turn[k] = turn_of(o[r:r + 1])[0]
            board[k] = o[r, L["self.wonder"]].argmax() * 2 + o[r, L["self.side"]].argmax()
            greens[k] = round(5 * o[r, green])
            legal = np.flatnonzero(m[r, kind:kind + N_NAMES])
            if slot == SLOTS - 1:
                took[k] = a[r]
            elif slot < len(legal):
                a[r] = took[k] = kind + legal[slot]
    r = lab.play(jobs, change=change)
    won = r["won"][np.arange(len(jobs)), jobs % 3]
    return {"won": won, "all_won": r["won"], "took": took, "own": own, "deal": jobs, "board": board, "turn": turn,
            "greens": greens}      # science cards the seat had


def opening(age: int):
    return lambda lab, seeds: _variants(lab, seeds, lambda o, a: turn_of(o) == (age - 1) * 6, BUILD)


def bury(lab: Lab, seeds) -> dict:
    return _variants(lab, seeds, lambda o, a: (a >= WONDER) & (a < WONDER + N_NAMES), WONDER)


def _next_is_scientist(o, a):
    turn = turn_of(o)
    sci = lambda who: np.rint(5 * o[:, L[f"{who}.science"]].sum(1))  # noqa: E731
    nxt = np.where((turn >= 6) & (turn < 12), sci("right"), sci("left"))    # Age II passes the other way
    green = [i for i, c in enumerate(CARD_NAMES) if COLOR[c] == "green"]
    have = (o[:, L["hand"]][:, green] > 0).sum(1)
    size = (o[:, L["hand"]] > 0).sum(1)
    return ((a >= WONDER) & (a < WONDER + N_NAMES) & (nxt >= 4) & (sci("self") <= 1)
            & (have > 0) & (have < size) & (turn % 6 < 5))


def deny(lab: Lab, seeds) -> dict:
    return _variants(lab, seeds, _next_is_scientist, WONDER)


# seeds of the quiz's hands, picked for variety from 24 tried (500 to 523)
QUIZ = (523, 506, 521, 516, 503)


def hands(lab: Lab, seeds, copies: int = 1000) -> dict:
    import wonders_core as wc
    if len(seeds) == len(QUIZ):         # the default: the article's hands, on deals not used to choose them
        seeds, copies = QUIZ, 4000
    out = {"seed": [], "board": [], "card": [], "odds": [], "won": []}
    for seed in seeds:
        src = wc.VecEnv(1)
        src.reset(0, int(seed))
        rows = np.flatnonzero(src.legal_mask(0, 0)[BUILD:BUILD + N_NAMES])
        obs = src.observe(0, 0)[None]
        odds = lab.net(obs, src.legal_mask(0, 0)[None])[0].softmax(1)[0].cpu().numpy()
        jobs = np.repeat(rows, copies)
        todo = np.ones(len(jobs), bool)

        def change(j, s, o, m, a, z):
            k = (s == 0) & todo[j]
            a[k] = jobs[j[k]]
            todo[j[k]] = False
        r = lab.play(jobs, change=change, start=lambda v, i, j: v.fork(src, 0, 0, [i], [int(seed) * 100_003 + (10_000 if copies > 1000 else 0) + j % copies]))
        won = r["won"][:, 0].reshape(len(rows), copies)
        out["seed"].append(int(seed))
        out["board"].append([int(obs[0, L[f"{w}.wonder"]].argmax() * 2 + obs[0, L[f"{w}.side"]].argmax()) for w in ("self", "left", "right")])
        pad = lambda x, v=-1: np.concatenate([x, np.full(7 - len(x), v)])  # noqa: E731
        out["card"].append(pad(rows))
        out["odds"].append(pad(odds[rows]))
        out["won"].append(np.concatenate([won, np.full((7 - len(rows), copies), np.nan)]))
    return out


def ban(what: str):
    names = [i for i, c in enumerate(CARD_NAMES) if COLOR[c] == what]
    ids = [k + i for k in (BUILD, FREE) for i in names] if what != "wonder" else list(range(WONDER, WONDER + N_NAMES))
    if what == "none":
        ids = []

    def run(lab: Lab, seeds) -> dict:
        seeds, forced = np.asarray(seeds), [0]

        def change(j, s, o, m, a, z):
            rows = np.flatnonzero((s == seeds[j] % 3) & np.isin(a, ids))
            if len(rows):
                y = z[rows].cpu().numpy()
                y[:, ids] = -2e9
                b = y.argmax(1)
                ok = m[rows, b]         # nothing else to take from the discard pile: leave it
                a[rows[ok]] = b[ok]
                forced[0] += int((~ok).sum())
        r = lab.play(seeds, change=change)
        at = np.arange(len(seeds)), seeds % 3
        return {"won": r["won"][at], "points": r["points"][at], "all_points": r["points"], "forced": forced}
    return run


COLOURS = ("brown", "grey", "blue", "yellow", "red", "green", "purple")
PARTS = {"base": (base, 60_000), "bury": (bury, 8_000), "deny": (deny, 9_000), "hands": (hands, len(QUIZ)), **{f"open{a}": (opening(a), 8_000) for a in (1, 2, 3)},
         **{f"ban-{c}": (ban(c), 18_000) for c in (*COLOURS, "wonder", "none")}}


def run(part: str, deals: int | None, first: int) -> None:
    fn, default = PARTS[part]
    t = time.time()
    out = fn(Lab(), np.arange(first, first + (deals or default)))
    RAW.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(RAW / f"{part}-{first}.npz", **out)
    print(f"{part} from {first}: {time.time() - t:.0f}s", flush=True)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("what", choices=("run", "figures"))
    ap.add_argument("parts", nargs="*", metavar="PART", help=" ".join(PARTS))
    ap.add_argument("--deals", type=int)
    ap.add_argument("--first", type=int, default=0)
    a = ap.parse_args()
    if a.what == "run":
        for p in a.parts:
            run(p, a.deals, a.first)
    else:
        from wonders_figures import figures
        figures(RAW)


if __name__ == "__main__":
    main()
