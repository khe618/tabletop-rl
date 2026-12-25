"""Start Splendor's network for 2 or 4 players from the one for three, as a head start for training.

    python scripts/splendor_seats.py --from runs/v2/latest.pt --players 4 --out runs/four/start.pt

Most of what a seat sees means the same with any number of players. What is about the other
seats is carried over so that the new network at first sees a game for three: with two players,
the one opponent stands on both sides; with four, the three share the weights of two.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import torch

from tabletop_rl.games.splendor.env import LAYOUTS, N
from tabletop_rl.rl.agents import ckpt_meta, save_npz, state_dict_to_params
from tabletop_rl.rl.policy import make_net

# how much of each seat of three (me, left, right) goes into each seat of the new game
SEATS = {2: ((1, 0, 0), (0, 1, 1)), 4: ((1, 0, 0), (0, 2 / 3, 0), (0, 1 / 3, 1 / 3), (0, 0, 2 / 3))}
PLACES = {2: ((1, 0, 0), (0, 0, 1)), 4: ((1, 0, 0), (0, 1, 0), (0, .5, .5), (0, 0, 1))}      # in the turn order
HANDS = {2: ((0, 1),), 4: ((0, 1), (1, .5), (1, 1))}         # each other seat's hand: like which of the two, how much


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--from", dest="src", required=True, help=".pt of the network for three, with item layers")
    ap.add_argument("--players", type=int, choices=tuple(SEATS), required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    n, src = a.players, torch.load(a.src, map_location="cpu", weights_only=False)
    old, new = LAYOUTS[N], LAYOUTS[n]
    seats, w, d = torch.tensor(SEATS[n], dtype=torch.float32), src["model"], src["net"]["item_width"]
    net = src["net"] | {"obs_dim": new.dim, "items": [[s, k, x, list(acts)] for s, k, x, acts in new.items]}
    model = make_net(net)
    out = {k: v.clone() for k, v in w.items() if not k.startswith(("items.read", "items.act", "items.rest", "items.table"))}

    # the columns outside the sets: new = move @ old, for weights that are (inputs, outputs)
    full = torch.zeros(new.dim, old.dim)
    for name, at in new.at.items():
        who, _, what = name.partition(".")
        if name == "place":
            full[at, old.at[name]] = torch.tensor(PLACES[n])
        elif who in new.seats and what != "hand":
            for j, seat in enumerate(old.seats):
                full[at, old.at[f"{seat}.{what}"]] = torch.eye(at.stop - at.start) * seats[new.seats.index(who), j]
        elif name in old.at and at.stop - at.start == old.at[name].stop - old.at[name].start:
            full[at, old.at[name]] = torch.eye(at.stop - at.start)
    rest = full[model.items.rest][:, w["items.rest"]]
    out["items.ctx.weight"] = w["items.ctx.weight"] @ rest.T

    # the sets: board, hand, each other seat's hand, nobles. (set for three, how much, columns that are about seats)
    groups = [(0, 1, seats[1:, 1:]), (1, 1, None), *((2 + i, x, None) for i, x in HANDS[n]), (4, 1, seats)]
    trunk, was = [w["trunk.0.weight"][:, :rest.shape[1]] @ rest.T], w["trunk.0.weight"][:, rest.shape[1]:]
    for i, (j, much, about) in enumerate(groups):
        read = w[f"items.read.{j}.weight"]
        if about is not None:
            k = about.shape[1]
            read = torch.cat([read[:, :-k], read[:, -k:] @ about.T], 1)
        out[f"items.read.{i}.weight"], out[f"items.read.{i}.bias"] = read, w[f"items.read.{j}.bias"]
        for part in ("weight", "bias"):
            out[f"items.act.{i}.{part}"] = w[f"items.act.{j}.{part}"]
        trunk.append(was[:, 2 * d * j:2 * d * (j + 1)] * much)
    out["trunk.0.weight"] = torch.cat(trunk, 1)
    out["items.rest"], out["items.table"] = model.items.rest, model.items.table
    model.load_state_dict(out)

    ck = {"model": model.state_dict(), "net": net, "config": {"game": "splendor", "env_kwargs": {"n_players": n}},
          "iteration": 0, "total_games": 0}
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    torch.save(ck, a.out)
    save_npz(Path(a.out).with_suffix(".npz"), state_dict_to_params(ck["model"]), ckpt_meta(ck))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
