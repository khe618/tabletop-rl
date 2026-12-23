"""Does the 7 Wonders network turn "left" and "right" into "gets my cards next"?

    python scripts/wonders_next.py      # -> runs/study/next-0.npz, about a minute

Hands go left in Ages I and III and right in Age II. The input only says what each
neighbour has and which Age it is. We show the network the same position with and without
science in one neighbour's city, and follow the average difference through its layers.
Then we add that difference to other positions, against 200 random ones of equal length.
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import torch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from wonders_lab import L, N_NAMES, PICK, WONDER, CARD_NAMES, Lab  # noqa: E402
from wonders_probe import COL, cards_of, cols  # noqa: E402
from wonders_study import RAW, turn_of  # noqa: E402
from tabletop_rl.games.seven_wonders.engine.cards import COLORS  # noqa: E402

GREEN = np.flatnonzero(COL == "green")
SHOWN = [CARD_NAMES.index(c) for c in ("Apothecary", "Workshop", "Scriptorium", "Dispensary")]


def positions(lab, seeds):
    """Moments in Ages II and III when the bot isn't a scientist but holds some science."""
    keep: list = []

    def watch(j, s, o, m, a, z, v):
        t = turn_of(o)
        h = o[:, L["hand"]] > 0
        g = h[:, GREEN].sum(1)
        k = np.flatnonzero((o[:, PICK] > 0) & (t >= 6) & (t % 6 < 5) & (g > 0) & (g < h.sum(1))
                           & (o[:, L["self.science"]].sum(1) < .25) & m[:, WONDER:WONDER + 2 * N_NAMES].any(1))
        keep.append((o[k].copy(), m[k].copy(), t[k] // 6 + 1, j[k]))
    lab.play(seeds, watch=watch)
    return [np.concatenate(x) for x in zip(*keep)]


def show(o, who, on):
    """The same positions with four science cards in a neighbour's city, or none."""
    o = o.copy()
    o[:, cards_of(who, "green")] = 0
    o[:, cols(f"{who}.science", f"{who}.science_wild")] = 0
    if on:
        o[:, L[f"{who}.built"].start + np.array(SHOWN)] = 1
        o[:, L[f"{who}.colors"].start + COLORS.index("green")] = 4 / 5
        o[:, L[f"{who}.science"]] = np.array([2, 1, 1]) / 5
    return o


def main() -> None:
    lab = Lab()
    net, dev = lab.net, lab.net.dev
    o, m, age, deal = positions(lab, np.arange(700_000, 703_000))
    fit = deal % 2 == 0
    out_ids = torch.zeros(m.shape[1], dtype=torch.bool, device=dev)
    out_ids[WONDER:WONDER + 2 * N_NAMES] = True
    green = torch.zeros_like(out_ids)
    for base in (WONDER, WONDER + N_NAMES):
        green[torch.as_tensor(GREEN + base, device=dev)] = True

    def dumps(rows, x=None, layer=None, push=None) -> float:
        """Chance that the card it buries or sells is a science card."""
        p = []
        for r in np.array_split(rows, max(len(rows) // 4000, 1)):
            z, _ = net((o if x is None else x)[r], m[r], None if push is None else lambda h, k: h + push if k == layer else h)
            z = z.softmax(1)
            p.append((z[:, green].sum(1) / z[:, out_ids].sum(1).clamp_min(1e-9)).cpu().numpy())
        return 100 * float(np.concatenate(p).mean())

    def inner(x):
        H = [[] for _ in range(4)]
        for part in np.array_split(np.arange(len(x)), max(len(x) // 4000, 1)):
            net(x[part], np.ones((len(part), m.shape[1]), bool), lambda h, k: (H[k].append(h.clone()), h)[1])
        return [torch.cat(h) for h in H]
    d, res = {}, {}
    for a in (2, 3):
        rows = np.flatnonzero(fit & (age == a))
        test = np.flatnonzero(~fit & (age == a))
        for who in ("left", "right"):
            on, off = inner(show(o[rows], who, True)), inner(show(o[rows], who, False))
            d[a, who] = [(x - y).mean(0) for x, y in zip(on, off)]
            T = o.copy()
            T[test] = show(o[test], who, True)
            U = o.copy()
            U[test] = show(o[test], who, False)
            res[f"input-{a}-{who}"] = [dumps(test, U), dumps(test, T)]
            print(f"Age {a}, science shown on the {who}: dumps science {res[f'input-{a}-{who}'][0]:.1f} -> {res[f'input-{a}-{who}'][1]:.1f}  ({len(test)} positions)")
    cos = lambda x, y: float(torch.nn.functional.cosine_similarity(x, y, 0))  # noqa: E731
    nxt, prev = {2: "right", 3: "left"}, {2: "left", 3: "right"}
    res["same-role"] = [np.mean([cos(d[2, f[2]][k], d[3, f[3]][k]) for f in (nxt, prev)]) for k in range(4)]
    res["same-side"] = [np.mean([cos(d[2, w][k], d[3, w][k]) for w in ("left", "right")]) for k in range(4)]
    print("likeness across Ages, by layer: same side", np.round(res["same-side"], 2), "same role", np.round(res["same-role"], 2))
    g = torch.Generator(device=dev).manual_seed(0)
    for a in (2, 3):
        test = np.flatnonzero(~fit & (age == a))[:8000]
        plain = dumps(test)
        for k in (1, 2, 3):
            for role, f in (("next", nxt), ("previous", prev)):
                other = 5 - a                 # the direction comes from the other Age
                v = d[other, f[other]][k]
                res[f"push-{a}-{k}-{role}"] = [plain, dumps(test, layer=k, push=v), dumps(test, layer=k, push=-v)]
            size = d[5 - a, nxt[5 - a]][k].norm()
            few = test[:2000]
            r0 = dumps(few)
            rnd = []
            for _ in range(200 if k == 2 else 40):
                v = torch.randn(512, generator=g, device=dev)
                rnd.append(dumps(few, layer=k, push=v / v.norm() * size) - r0)
            res[f"random-{a}-{k}"] = rnd
            print(f"Age {a} layer {k}: plain {plain:.1f}; + 'next is a scientist' {res[f'push-{a}-{k}-next'][1]:.1f}, minus {res[f'push-{a}-{k}-next'][2]:.1f}; "
                  f"+ 'previous is' {res[f'push-{a}-{k}-previous'][1]:.1f}; random change sd {np.std(rnd):.1f}, max {np.abs(rnd).max():.1f} of {len(rnd)}")
    np.savez_compressed(RAW / "next-0.npz", **{k: np.array(v) for k, v in res.items()})


if __name__ == "__main__":
    main()
