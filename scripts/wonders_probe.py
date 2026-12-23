"""Experiments on what the 7 Wonders network pays attention to and believes.

    python scripts/wonders_probe.py PART...      # -> runs/study/PART-0.npz

One seat (deal number modulo 3) is different, the rest is the shipped bot, on the
deals of ``wonders_study.py``'s ``ban-none``, so every part can be compared with it.

- ``blind-X``: the seat sees somebody else's X, taken from another game at the same
  moment, instead of the real one. What it can legally do stays true.
- ``bluff`` ``bluff1``: from Age II, both rivals see three (one) science cards in the
  seat's city that aren't there. ``secret``: they never see its science.
- ``gift-X``: the seat starts with something extra.
- ``cap-brown-N``: it never builds more than N brown cards.
- ``late-wonder-A``: no wonder stage before Age A. ``no-red-A``: no red card in Age A.
- ``army-N``: both rivals see N shields it does not have, or (hidden) none it has.
- ``quit-T``: no science card after its first T turns.
- ``rush``: it builds its first wonder stage as soon as it can.
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from tabletop_rl.games.seven_wonders.engine.cards import COLORS  # noqa: E402
from tabletop_rl.games.seven_wonders.engine.state import CARDS  # noqa: E402
from wonders_lab import AGE, BUILD, CARD_NAMES, COLOR, L, N_NAMES, PICK, WONDER, Lab  # noqa: E402
from wonders_study import FREE, RAW, turn_of  # noqa: E402

DEALS = 18_000
COL = np.array([COLOR[c] for c in CARD_NAMES])
RIVALS = ("left", "right")


def cols(*parts: str) -> np.ndarray:
    return np.concatenate([np.arange(L[p].start, L[p].stop) for p in parts])


def cards_of(who: str, *colours: str) -> np.ndarray:
    """A city's built flags and card counts for some colours."""
    return np.concatenate([L[f"{who}.built"].start + np.flatnonzero(np.isin(COL, colours)),
                           [L[f"{who}.colors"].start + COLORS.index(c) for c in colours]])


def rivals(f) -> np.ndarray:
    return np.concatenate([f(w) for w in RIVALS])


BLIND = {
    "memory": cols("track_left", "track_right", "gone", "own_discards"),
    "left": cols("left"), "right": cols("right"), "both": cols("left", "right"),
    "coins": rivals(lambda w: cols(f"{w}.coins")),
    "army": rivals(lambda w: np.concatenate([cols(f"{w}.shields"), cards_of(w, "red")])),
    "science": rivals(lambda w: np.concatenate([cols(f"{w}.science", f"{w}.science_wild"), cards_of(w, "green")])),
    "goods": rivals(lambda w: np.concatenate([cols(f"{w}.prod_fixed", f"{w}.prod_flex", f"{w}.trade_fixed", f"{w}.trade_flex"),
                                              cards_of(w, "brown", "grey")])),
    "wonders": rivals(lambda w: cols(f"{w}.wonder", f"{w}.side", f"{w}.stages", f"{w}.stages_left", f"{w}.powers")),
    "scores": rivals(lambda w: cols(f"{w}.score")),
    "own-score": cols("self.score"), "own-coins": cols("self.coins"),
}


def finish(r, seeds, extra=None) -> dict:
    at = np.arange(len(seeds)), seeds % 3
    return {"won": r["won"][at], "points": r["points"][at], "all_won": r["won"], "all_points": r["points"], "city": r["city"], **(extra or {})}


def plain(lab, seeds, **hooks) -> dict:
    """A run that also counts everyone's science cards and what they bury."""
    n = len(seeds)
    greens, buried, could = (np.zeros((n, 3), np.int16) for _ in range(3))
    green = np.flatnonzero(COL == "green")

    def watch(j, s, o, m, a, z, v):
        greens[j, s] += np.isin(a, np.concatenate([green + BUILD, green + FREE]))
        out = (a >= WONDER) & (a < WONDER + 2 * N_NAMES) & (o[:, L["hand"]][:, green].sum(1) > 0) & (turn_of(o) >= 6)
        could[j, s] += out
        buried[j, s] += out & np.isin(a % N_NAMES, green)
    r = lab.play(seeds, watch=watch, **hooks)
    return finish(r, seeds, {"greens": greens, "buried": buried, "could": could})


def blind(what):
    idx = BLIND[what]

    def run(lab, seeds):
        rng = np.random.default_rng(5)

        def see(j, s, o):
            k = np.flatnonzero(s == seeds[j] % 3)
            kind = o[k][:, L["decision"]].argmax(1)
            for q in np.unique(kind):
                rows = k[kind == q]
                o[rows[:, None], idx] = o[rng.permutation(rows)[:, None], idx]
        return plain(lab, seeds, see=see)
    return run


def army(shields):
    """The rivals see this many shields too many in the seat's city (or none at all)."""
    def run(lab, seeds):
        def see(j, s, o):
            for w, step in (("left", 1), ("right", 2)):
                k = np.flatnonzero((s + step) % 3 == seeds[j] % 3)
                if shields is None:
                    o[k[:, None], np.append(cards_of(w, "red"), L[f"{w}.shields"].start)] = 0
                else:
                    o[k, L[f"{w}.shields"].start] += shields / 10
        return plain(lab, seeds, see=see)
    return run


def liar(cards, hide=False):
    """What the rivals see of the seat's science."""
    ids = [CARD_NAMES.index(c) for c in cards]
    g = COLORS.index("green")

    def run(lab, seeds):
        def see(j, s, o):
            me = seeds[j] % 3
            for w, step in (("left", 1), ("right", 2)):
                k = np.flatnonzero((s + step) % 3 == me)
                if hide:
                    o[k[:, None], cards_of(w, "green")] = 0
                    o[k[:, None], cols(f"{w}.science", f"{w}.science_wild")] = 0
                    sc = L[f"{w}.score"]
                    o[k, sc.stop - 1] -= o[k, sc.start + 4] * 20 / 80
                    o[k, sc.start + 4] = 0
                    continue
                k = k[turn_of(o[k]) >= 6]
                o[k[:, None], L[f"{w}.built"].start + np.array(ids)] = 1
                o[k, L[f"{w}.colors"].start + g] += len(ids) / 5
                for i in range(len(ids)):
                    o[k, L[f"{w}.science"].start + i] += 1 / 5
        return plain(lab, seeds, see=see)
    return run


GIFTS = {"nothing": {}, "coin1": {"coins": 1}, "coin3": {"coins": 3}, "coin6": {"coins": 6}, "vp1": {"military": [1]},
         "vp3": {"military": [3]}, "vp6": {"military": [6]},
         **{f"card-{c}": {"card": c} for c in ("lumber_yard", "stone_pit", "clay_pool", "ore_vein", "press_i", "loom_i", "glassworks_i",
                                               "timber_yard", "clay_pit", "marketplace", "west_trading_post", "east_trading_post",
                                               "guard_tower", "apothecary", "workshop", "scriptorium", "altar")}}


def gift(what):
    g = GIFTS[what]

    def run(lab, seeds):
        def start(v, slot, job):
            v.reset(slot, int(seeds[job]))
            d, p = v.game(slot).to_state_dict(), int(seeds[job] % 3)
            d["coins"][p] += g.get("coins", 0)
            d["military"][p] = list(g.get("military", []))
            if "card" in g:
                d["cities"][p] = [g["card"]]
            v.set_state(slot, d)
        return plain(lab, seeds, start=start)
    return run


def rule(ids_for):
    """The seat may not take ``ids_for(obs row) -> actions``, if it has any other."""
    def run(lab, seeds):
        def change(j, s, o, m, a, z):
            k = np.flatnonzero(s == seeds[j] % 3)
            no = ids_for(o[k])
            hit = no[np.arange(len(k)), a[k]]
            k, no = k[hit], no[hit]
            if len(k):
                y = np.where(no, -2e9, z[k].cpu().numpy())
                b = y.argmax(1)
                ok = m[k, b]
                a[k[ok]] = b[ok]
        return plain(lab, seeds, change=change)
    return run


def _acts(where) -> np.ndarray:
    x = np.zeros(533, bool)
    x[where] = True
    return x


_RED = _acts([k + i for k in (BUILD, FREE) for i in np.flatnonzero(COL == "red")])
_BROWN = _acts([k + i for k in (BUILD, FREE) for i in np.flatnonzero(COL == "brown")])
_GREEN = _acts([k + i for k in (BUILD, FREE) for i in np.flatnonzero(COL == "green")])
_STAGE = _acts(np.arange(WONDER, WONDER + N_NAMES))


def rush(lab, seeds):
    done = np.zeros(len(seeds), bool)

    def change(j, s, o, m, a, z):
        k = np.flatnonzero((s == seeds[j] % 3) & ~done[j] & (o[:, PICK] > 0) & m[:, _STAGE].any(1))
        if len(k):
            a[k] = WONDER + z[k][:, WONDER:WONDER + N_NAMES].argmax(1).cpu().numpy()
            done[j[k]] = True
    return plain(lab, seeds, change=change)


PARTS = {"same": plain, "rush": rush, "bluff": liar(("Apothecary", "Workshop", "Scriptorium")), "bluff1": liar(("Apothecary",)),
         "secret": liar((), hide=True),
         "army-1": army(1), "army-2": army(2), "army-4": army(4), "army-hidden": army(None),
         **{f"quit-{t}": rule(lambda o, t=t: (turn_of(o) >= t)[:, None] & _GREEN) for t in (6, 9, 12)},
         **{f"blind-{w}": blind(w) for w in BLIND}, **{f"gift-{g}": gift(g) for g in GIFTS},
         **{f"cap-brown-{n}": rule(lambda o, n=n: (np.rint(o[:, L["self.colors"].start + COLORS.index("brown")] * 5) >= n)[:, None] & _BROWN) for n in (1, 2, 3, 4)},
         **{f"late-wonder-{a}": rule(lambda o, a=a: (turn_of(o) < 6 * (a - 1))[:, None] & _STAGE) for a in (2, 3)},
         **{f"no-red-{a}": rule(lambda o, a=a: (turn_of(o) // 6 == a - 1)[:, None] & _RED) for a in (1, 2, 3)}}


def main() -> None:
    args = sys.argv[1:]
    deals = DEALS
    if args and args[0].isdigit():
        deals, args = int(args[0]), args[1:]
    lab = Lab()
    RAW.mkdir(parents=True, exist_ok=True)
    for p in args or PARTS:
        t = time.time()
        r = PARTS[p](lab, np.arange(deals))
        np.savez_compressed(RAW / f"{p}-0.npz", **r)
        print(f"{p}: {time.time() - t:.0f}s, wins {100 * r['won'].mean():.1f}", flush=True)


if __name__ == "__main__":
    main()
