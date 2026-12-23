"""Look for ideas inside the 7 Wonders network, then edit them and see if play changes.

    python scripts/wonders_concepts.py read    # what can be read from its 512 numbers
    python scripts/wonders_concepts.py steer   # change "the next player will be a scientist"

``read`` fits a linear probe to the 512 numbers after each layer, and the same probe to
the raw input as a baseline: only what beats the baseline was worked out by the network.
Probes are fitted on one set of deals and scored on another. ``steer`` adds a probe's
direction, or a random one of equal length, in one seat (deal number modulo 3).
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

import numpy as np
import torch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from wonders_lab import BUILD, L, N_NAMES, PICK, WONDER, Lab  # noqa: E402
from wonders_probe import COL, finish  # noqa: E402
from wonders_study import FREE, RAW, turn_of  # noqa: E402

FIRST = 400_000        # deals nobody else uses
TURNS = (0, 2, 4, 6, 8, 10, 12, 14, 16)
GREEN = np.flatnonzero(COL == "green")
RED = np.flatnonzero(COL == "red")


def builds(a, ids):
    return np.isin(a, np.concatenate([ids + BUILD, ids + FREE]))


def collect(lab, seeds, layers=(0, 1, 2, 3), raw=True):
    """Input, inner numbers and what happens next, for each seat at some turns."""
    n, T = len(seeds), len(TURNS)
    slot = np.full(18, -1)
    slot[list(TURNS)] = np.arange(T)
    X = np.zeros((n, 3, T, 1227), np.float16) if raw else None
    H = {k: np.zeros((n, 3, T, 512), np.float16) for k in layers}
    act = np.full((n, 3, 18), -1, np.int16)
    val = np.zeros((n, 3, T), np.float32)

    def where(j, s, o):
        k = np.flatnonzero((o[:, PICK] > 0) & (slot[np.minimum(turn_of(o), 17)] >= 0))
        return k, (j[k], s[k], slot[turn_of(o[k])])

    def inside(j, s, o, h, layer):
        if layer in H:
            k, at = where(j, s, o)
            H[layer][at] = h[torch.as_tensor(k, device=h.device)].half().cpu().numpy()
        return h

    def watch(j, s, o, m, a, z, v):
        k, at = where(j, s, o)
        if raw:
            X[at] = o[k]
        val[at] = v[k]
        p = np.flatnonzero(o[:, PICK] > 0)
        act[j[p], s[p], turn_of(o[p])] = a[p]
    r = lab.play(seeds, watch=watch, inside=inside)
    return X, H, act, val, r


def targets(act, won):
    """name -> (n, 3, T) truth values, for things the network is never told."""
    n, T = len(act), len(TURNS)
    total = builds(act, GREEN).sum(2) >= 6
    turn = lambda ids: builds(act, ids)[:, :, list(TURNS)]  # noqa: E731
    wide = lambda x: np.repeat(x[:, :, None], T, 2)  # noqa: E731
    left = lambda x: np.roll(x, -1, 1)  # noqa: E731
    stage = ((act >= WONDER) & (act < WONDER + N_NAMES))[:, :, list(TURNS)]
    return {"i-scientist": wide(total), "left-scientist": wide(left(total)), "left-wins": wide(left(won > .5)),
            "left-now-green": left(turn(GREEN)), "left-now-red": left(turn(RED)), "left-now-stage": left(stage)}


def ridge(A, y, lam):
    """Least squares with a penalty, on the GPU. Returns weights and the mean."""
    mu, my = A.mean(0), y.mean(0)
    A = A - mu
    G = A.T @ A
    G.diagonal().add_(lam * G.diagonal().mean() + 1e-3)
    w = torch.linalg.solve(G, A.T @ (y - my))
    return w, mu


def auc(score, y):
    r = score.argsort().argsort().double() + 1
    p = y.sum()
    q = len(y) - p
    return float((r[y].sum() - p * (p + 1) / 2) / (p * q)) if p >= 30 and q >= 30 else float("nan")


def read(lab):
    n = 6000
    X, H, act, val, r = collect(lab, np.arange(FIRST, FIRST + n))
    Y = targets(act, r["won"])
    cut, out = 4000, {}
    for src, D in {"input": X, **{f"layer{k}": h for k, h in H.items()}}.items():
        for t in range(len(TURNS)):
            A = torch.as_tensor(D[:, :, t], device=lab.net.dev).float()
            fit, mid, test = A[:3200].flatten(0, 1), A[3200:cut].flatten(0, 1), A[cut:].flatten(0, 1)
            y = torch.as_tensor(np.stack([v[:, :, t] for v in Y.values()], -1), device=lab.net.dev)
            yf, ym, yt = (a.flatten(0, 1) for a in (y[:3200], y[3200:cut], y[cut:]))
            best = [(-1, None)] * len(Y)
            for lam in (.01, .1, 1, 10):      # chosen on the middle deals, scored on the last
                w, mu = ridge(fit, yf.float(), lam)
                a, b = (mid - mu) @ w, (test - mu) @ w
                for i in range(len(Y)):
                    s = auc(a[:, i], ym[:, i])
                    if s > best[i][0]:
                        best[i] = (s, auc(b[:, i], yt[:, i]))
            for i, k in enumerate(Y):
                out.setdefault(k, {}).setdefault(src, []).append(best[i][1])
    print("AUC at turns", [t + 1 for t in TURNS])
    for k, v in out.items():
        print(k)
        for src, a in v.items():
            print(f"  {src:7s}", np.array([np.nan if x is None else x for x in a]).round(3))
    np.savez_compressed(RAW / "concepts-0.npz", turns=np.array(TURNS) + 1,
                        **{f"{k}/{s}": np.array(a, float) for k, v in out.items() for s, a in v.items()})


def direction(lab, layer, what):
    """One unit's worth of ``what`` in the 512 numbers after a layer (Ages II and III)."""
    X, H, act, val, r = collect(lab, np.arange(FIRST + 20_000, FIRST + 26_000), (layer,), raw=False)
    y = targets(act, r["won"])[what][:, :, 3:]
    A = torch.as_tensor(H[layer][:, :, 3:].reshape(-1, 512), device=lab.net.dev).float()
    w, mu = ridge(A, torch.as_tensor(y.reshape(-1, 1), device=lab.net.dev).float(), .1)
    u = w[:, 0] / w.norm()
    s = (A - mu) @ u
    y = torch.as_tensor(y.reshape(-1), device=lab.net.dev)
    return u, float(s[y].mean()), float(s[~y].mean()), mu, float((A - mu).norm(dim=1).mean())


def steer(lab, layers=(1, 2), deals=6000):
    seeds = np.arange(FIRST + 40_000, FIRST + 40_000 + deals)
    out = {}
    for layer in layers:
        u, hi, lo, mu, size = direction(lab, layer, "left-scientist")
        g = torch.Generator(device=lab.net.dev).manual_seed(1)
        rnd = torch.randn(512, generator=g, device=lab.net.dev)
        rnd = rnd - (rnd @ u) * u
        rnd /= rnd.norm()
        print(f"layer {layer}: yes {hi:.2f}, no {lo:.2f}, typical size {size:.1f}")
        for name, d in {"scientist": u, "random": rnd}.items():
            for dose in (-4, -2, -1, 0, 1, 2, 4):
                if dose == 0 and name == "random":
                    continue
                push = dose * (hi - lo) * d
                buried, could, own = np.zeros(deals), np.zeros(deals), np.zeros(deals)

                def inside(j, s, o, h, k):
                    if k == layer:
                        on = (s == seeds[j] % 3) & (turn_of(o) >= 6)
                        h = h + torch.as_tensor(on, device=h.device)[:, None] * push
                    return h

                def watch(j, s, o, m, a, z, v):
                    k = np.flatnonzero((s == seeds[j] % 3) & (o[:, PICK] > 0) & (turn_of(o) >= 6))
                    has = o[k][:, L["hand"]][:, GREEN].sum(1)
                    all_ = o[k][:, L["hand"]].sum(1)
                    k = k[(has > 0) & (has < all_)]
                    out_ = a[k] >= WONDER
                    np.add.at(could, j[k], out_)
                    np.add.at(buried, j[k], out_ & np.isin(a[k] % N_NAMES, GREEN))
                    np.add.at(own, j[k], builds(a[k], GREEN))
                r = lab.play(seeds, watch=watch, inside=inside)
                won = finish(r, seeds)["won"]
                out[f"{layer}/{name}/{dose}"] = [buried.sum() / could.sum(), own.mean(), won.mean(), could.sum()]
                print(f"  {name:9s} {dose:+d}: buries science {100 * out[f'{layer}/{name}/{dose}'][0]:.1f}% of {could.sum():.0f}, "
                      f"builds {own.mean():.2f}, wins {100 * won.mean():.1f}", flush=True)
    np.savez_compressed(RAW / f"steer-{''.join(map(str, layers))}.npz", **{k: np.array(v) for k, v in out.items()})


if __name__ == "__main__":
    t0 = time.time()
    for part in sys.argv[1:] or ["read", "steer"]:
        {"read": read, "steer": steer, "steer1": lambda x: steer(x, (1,)), "steer2": lambda x: steer(x, (2,))}[part](Lab())
        print(f"{part}: {time.time() - t0:.0f}s")
