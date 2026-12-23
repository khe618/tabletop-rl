"""``runs/study/*.npz`` (scripts/wonders_study.py) -> the article's numbers.

Win chances are shares of first places (ties split), in points out of 100.
``ci`` is the half-width of a 95% interval.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from tabletop_rl.games.seven_wonders.card_text import effects_label
from tabletop_rl.games.seven_wonders.engine.state import CARDS, WONDERS, State
from tabletop_rl.games.seven_wonders.env import WONDER_IDS, SevenWondersEnv
from tabletop_rl.games.seven_wonders.replay_plugin import SevenWondersPlugin, card_catalog
from tabletop_rl.rl.agents import load_params
from wonders_lab import AGENT, BUILD, CARD_NAMES, COLOR, N_NAMES, ROOT, WONDER, DISCARD

OUT = ROOT / "tabletop_rl" / "ui" / "static" / "blog" / "seven-wonders.json"
QUIZ = 506       # the deal behind the opening quiz: Babylon, night, with Press in hand
COL = np.array([COLOR[c] for c in CARD_NAMES])
GREEN = COL == "green"
IN_PLAY = np.array([any(c.name == n and 3 in c.min_players for c in CARDS.values()) or COLOR[n] == "purple" for n in CARD_NAMES])
SAYS = {c.name: effects_label(c.effects) for c in CARDS.values()}
BOARDS = [f"{WONDERS[w].name}, {side}" for w in WONDER_IDS for side in ("day", "night")]
r1 = lambda x: round(float(x), 1)  # noqa: E731


def pool(raw: Path, part: str) -> dict:
    parts = [np.load(f) for f in sorted(raw.glob(f"{part}-*.npz"))]
    keys = [k for k in parts[0].files if all(k in p.files for p in parts)]
    return {k: np.concatenate([p[k] for p in parts]) for k in keys}


def mean_ci(x) -> tuple[float, float]:
    return r1(100 * x.mean()), r1(196 * x.std() / len(x) ** .5)


def card_values(d: dict, keep=None) -> dict[int, tuple[float, float, int, float]]:
    """How much building each card, rather than an average one from the same hand,
    moves the win chance: least squares with one level per hand. ``{card: (value,
    ci, hands, share of those hands in which the bot built it)}``"""
    won, took = d["won"].reshape(-1, 8)[:, :7], d["took"].reshape(-1, 8)[:, :7]
    own = d["own"].reshape(-1, 8)[:, 0]
    if keep is not None:
        won, took, own = won[keep], took[keep], own[keep]
    ok = took >= 0
    row, _ = np.nonzero(ok)
    card, y = took[ok] - BUILD, won[ok].astype(float)
    used = np.unique(card)
    X = (card[:, None] == used).astype(float)
    per = np.maximum(np.bincount(row, minlength=len(won)), 1)

    def within(v):
        return v - (np.bincount(row, v, minlength=len(won)) / per)[row]
    Xd, yd = np.stack([within(X[:, k]) for k in range(len(used))], 1), within(y)
    inv = np.linalg.pinv(Xd.T @ Xd)
    b = inv @ Xd.T @ yd
    res = yd - Xd @ b
    C = np.eye(len(used)) - 1 / len(used)           # values are relative to the average card
    # errors clustered by hand
    U = np.zeros((len(won), len(used)))
    np.add.at(U, row, Xd * res[:, None])
    V = C @ inv @ (U.T @ U) @ inv @ C.T
    b = C @ b
    picks = np.bincount(own[(own >= BUILD) & (own < BUILD + N_NAMES)] - BUILD, minlength=N_NAMES)
    n = X.sum(0)
    return {int(c): (100 * b[k], 196 * V[k, k] ** .5, int(n[k]), picks[c] / n[k]) for k, c in enumerate(used)}


def tsne(D: np.ndarray, perplexity=7.0, steps=1500, seed=3) -> np.ndarray:
    n, P = len(D), np.zeros_like(D)
    for i in range(n):
        lo, hi = 1e-3, 1e4
        for _ in range(60):
            beta = (lo * hi) ** .5
            e = np.delete(D[i], i).min()
            p = np.exp(-(D[i] - e) * beta)
            p[i] = 0
            p /= p.sum()
            h = -(p[p > 0] * np.log(p[p > 0])).sum()
            lo, hi = (beta, hi) if h > np.log(perplexity) else (lo, beta)
        P[i] = p
    P = np.maximum((P + P.T) / (2 * n), 1e-12)
    Y, v = np.random.default_rng(seed).normal(0, 1e-2, (n, 2)), 0
    for t in range(steps):
        d = Y[:, None] - Y[None]
        q = 1 / (1 + (d ** 2).sum(2))
        np.fill_diagonal(q, 0)
        g = 4 * (((P * (4 if t < 250 else 1) - q / q.sum()) * q)[..., None] * d).sum(1)
        v = (0.5 if t < 250 else 0.8) * v - 20 * g
        Y = Y + v
        Y -= Y.mean(0)
    return Y


def card_map() -> dict:
    ids = np.flatnonzero(IN_PLAY)
    W = load_params(AGENT)[0]["pi"][0][:, BUILD:BUILD + N_NAMES].T[ids]
    W = W - W.mean(0)
    W /= np.linalg.norm(W, axis=1, keepdims=True)
    S = W @ W.T
    Y = tsne(1 - S)
    Y = (Y - Y.min(0)) / (Y.max(0) - Y.min(0))
    # the gaps between groups mean nothing in such a map: close them halfway, for legible names
    Y = 0.45 * Y + 0.55 * Y.argsort(0).argsort(0) / (len(Y) - 1)
    np.fill_diagonal(S, -2)
    col = COL[ids]
    near = np.argsort(-S, 1)
    n = len(ids)
    chance = sum((col == c).sum() * ((col == c).sum() - 1) for c in set(col)) / n / (n - 1)
    return {"same": r1(100 * (col[near[:, 0]] == col).mean()), "chance": r1(100 * chance),
            "cards": [{"name": CARD_NAMES[c], "color": COL[c], "say": SAYS[CARD_NAMES[c]], "x": round(float(Y[i, 0]), 3), "y": round(float(Y[i, 1]), 3),
                       "near": [[int(j), round(float(S[i, j]), 2)] for j in near[i, :4]]} for i, c in enumerate(ids)]}


def quiz_table(seed: int) -> dict:
    """The opening deal as the first player sees it, for the game's own renderer."""
    import wonders_core as wc
    env = SevenWondersEnv()
    env.reset(0)
    env.state = State.from_dict(wc.Game.new(seed).to_state_dict())
    plugin = SevenWondersPlugin()
    return {"view": plugin.play_view(env, 0, None, 0), "seats": plugin.play_context(env, ["You", "Left neighbour", "Right neighbour"])["seats"]}


def bot_pick(seed: int, tries: int = 25) -> str:
    """The first card the site's bot builds from that deal: its usual choice, looking ahead as it does there."""
    import wonders_core as wc
    from tabletop_rl.games.seven_wonders.search import N_ACT, OBS_DIM, Searcher, forward
    params = load_params(AGENT)[0]
    v = wc.VecEnv(1)
    v.set_state(0, wc.Game.new(seed).to_state_dict())
    e, s = v.to_act()
    o, m = np.empty((len(e), OBS_DIM), np.float32), np.empty((len(e), N_ACT), bool)
    v.observe_into(o, e, s)
    v.masks_into(m, e, s)
    me = np.flatnonzero(np.asarray(s) == 0)
    look = Searcher(params, sims=8, top=5, eta=15.0)      # ``Lookahead``'s settings
    logits = forward(params, o[me], m[me])[0]
    picks = [int(look.improve(v, [0], [0], o[me], logits)[0][0].argmax()) for _ in range(tries)]
    pick = max(set(picks), key=picks.count) - BUILD
    assert 0 <= pick < N_NAMES, "not a build"
    return CARD_NAMES[pick]


def figures(raw: Path) -> None:
    doc: dict = {"boards": BOARDS}
    d = pool(raw, "base")
    won, board = d["won"], d["board"]
    n = len(won)
    doc["games"] = n
    doc["board_won"] = [mean_ci(won[board == b]) for b in range(14)]
    doc["wonders"] = [WONDERS[w].name for w in WONDER_IDS]
    # seat p's left neighbour is seat p + 1, who gets p's hand in Ages I and III
    beside = {side: np.roll(board // 2, -q, 1) for side, q in (("left", 1), ("right", 2))}
    doc["beside"] = [{side: mean_ci(won[who == w]) for side, who in beside.items()} for w in range(7)]

    greens = d["city"][:, :, GREEN].sum(2)
    doc["greens"] = [{"n": k, "players": r1(100 * (greens == k).mean()), "won": mean_ci(won[greens == k])}
                     for k in range(12) if (greens == k).sum() >= 300]
    luck = np.random.default_rng(0)
    split = np.array([luck.multinomial(k, [1 / 3] * 3) for k in greens.sum(1)])
    doc["split"] = {name: {"held": [r1(x) for x in np.sort(g, 1)[:, ::-1].mean(0)], "one": r1(100 * ((g >= 6).sum(1) == 1).mean())}
                    for name, g in (("bot", greens), ("chance", split))}

    # who gets the science card thrown away
    act = d["act"]
    hand = np.unpackbits(d["hand"], axis=3)[..., :N_NAMES].astype(bool)
    sci = d["see"][..., 2:5].sum(-1)
    doc["dumps"] = {}
    for age, turns in ((2, range(6, 11)), (3, range(12, 17))):
        for side, q in (("left", -1), ("right", 1)):
            did = could = 0
            for t in turns:
                me, h, a = sci[:, :, t], hand[:, :, t], act[:, :, t]
                k = ((a >= WONDER) & (a < DISCARD + N_NAMES) & (me <= 1) & (np.roll(me, q, 1) >= 4) & (np.roll(me, -q, 1) <= 1)
                     & (h & GREEN).any(2) & (h & ~GREEN).any(2))
                did += GREEN[a[k] % N_NAMES].sum()
                could += k.sum()
            doc["dumps"][f"{age}-{side}"] = [r1(100 * did / could), int(could)]

    x = pool(raw, "deny")
    w, t = x["all_won"].reshape(-1, 8, 3)[:, :7], x["took"].reshape(-1, 8)[:, :7]
    seat, turn = x["deal"].reshape(-1, 8)[:, 0] % 3, x["turn"].reshape(-1, 8)[:, 0]
    k = t >= 0
    g = k & GREEN[np.where(k, t % N_NAMES, 0)]
    ok = g.any(1) & (k & ~g).any(1)
    nxt = np.where((turn >= 6) & (turn < 12), 2, 1)
    doc["deny"] = {"n": int(ok.sum())}
    for who, off in (("me", 0), ("scientist", nxt), ("third", 3 - nxt)):
        v = w[np.arange(len(w)), :, (seat + off) % 3]
        a, b = ((v * m).sum(1)[ok] / m.sum(1)[ok] for m in (g, k & ~g))
        doc["deny"][who] = mean_ci(a - b)

    # one seat changed, on the same deals (scripts/wonders_probe.py)
    same = pool(raw, "same")["won"]
    diff = lambda part: mean_ci(pool(raw, part)["won"] - same)  # noqa: E731
    doc["changed_games"] = len(same)
    doc["changed"] = {k: diff(k) for k in ("rush", "late-wonder-2", "late-wonder-3", "no-red-1", "no-red-2", "no-red-3", "ban-red", "ban-brown",
                                           "bluff", "secret", "army-4", "army-hidden")}
    doc["blind"] = {k: diff(f"blind-{k}") for k in ("both", "goods", "army", "science", "wonders", "memory", "scores", "coins")}
    vp = [0, *(diff(f"gift-vp{k}")[0] for k in (1, 3, 6))]
    doc["gift_points"] = vp
    doc["gifts"] = []
    for f in raw.glob("gift-*-0.npz"):
        k = f.name[5:-6]
        if k == "nothing" or k.startswith("vp"):
            continue
        v = diff(f"gift-{k}")
        card = CARDS[k[5:]].name if k.startswith("card-") else None
        doc["gifts"].append({"what": card or f"coins {k[4:]}", "color": COLOR[card] if card else None, "won": v,
                             "worth": r1(np.interp(v[0], vp, [0, 1, 3, 6]))})
    doc["gifts"].sort(key=lambda q: -q["worth"])

    x = np.load(raw / "next-0.npz")
    doc["shown"] = {f"{a}-{w}": [r1(v) for v in x[f"input-{a}-{w}"]] for a in (2, 3) for w in ("left", "right")}
    # "next" and "previous" name the player in Age III, where the signal was taken: left and right
    doc["push"] = {"left": r1(np.subtract(*x["push-2-2-next"][[1, 0]])), "right": r1(np.subtract(*x["push-2-2-previous"][[1, 0]])),
                   "random": [r1(v) for v in x["random-2-2"]]}
    doc["alike"] = {k: [round(float(v), 2) for v in x[f"same-{k}"]] for k in ("side", "role")}

    row = lambda c, v: {"name": CARD_NAMES[c], "color": COL[c], "v": r1(v[0]), "ci": r1(v[1]), "n": v[2], "picked": r1(100 * v[3])}  # noqa: E731
    doc["open"] = {}
    for age in (1, 2, 3):
        x = pool(raw, f"open{age}")
        v = card_values(x)
        doc["open"][age] = {"deals": len(x["won"]) // 8, "cards": sorted((row(c, y) for c, y in v.items()), key=lambda q: -q["v"])}
        if age == 1:
            doc["open_by_board"] = []
            for b in range(14):
                v = card_values(x, x["board"].reshape(-1, 8)[:, 0] == b)
                doc["open_by_board"].append({CARD_NAMES[c]: [r1(y[0]), r1(y[1]), r1(100 * y[3])] for c, y in v.items()})
    h = np.load(raw / "hands-0.npz")
    i = h["seed"].tolist().index(QUIZ)
    doc["quiz"] = {"boards": h["board"][i].tolist(), "cards": [
        {"name": CARD_NAMES[c], "color": COL[c], "won": mean_ci(h["won"][i][k]), "odds": round(float(h["odds"][i][k]), 3)}
        for k, c in enumerate(h["card"][i]) if c >= 0], "bot": bot_pick(QUIZ), **quiz_table(QUIZ)}
    names = set(doc["quiz"]["view"]["players"][0]["hand"])
    doc["quiz_cards"] = {c: v for c, v in card_catalog().items() if c in names}
    doc["quiz_games"] = h["won"].shape[2]
    doc["map"] = card_map()
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(doc, separators=(",", ":")), encoding="utf-8")
    print(f"wrote {OUT} ({OUT.stat().st_size // 1024} KB)")
