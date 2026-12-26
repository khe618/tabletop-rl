"""Move a trained network to another number of players.

    python -m tabletop_rl.games.ticket_to_ride.convert models/ttr3/latest.npz 4 runs/t4/start.pt

All table sizes have the same actions, and what they see has the same names
(``env.obs_layout``). Inputs that both sizes have keep their weights. New ones start at
zero, which changes nothing until training uses them, and those of a seat that is gone
are dropped. The result is a start for ``rl.train --set init_from=...``, with a numpy
twin that plays as it is.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np

from ...rl.agents import load_params, params_to_state_dict, save_npz
from .env import PLAYER_COUNTS, obs_dim, obs_layout


def players_of(params: dict) -> int:
    """The table size a network was made for, from the width of its input."""
    width = params["trunk"][0][0].shape[0]
    for n in PLAYER_COUNTS:
        if obs_dim(n) == width:
            return n
    raise ValueError(f"no table size has {width} inputs")


def convert(params: dict, n_players: int) -> dict:
    W, b = params["trunk"][0]
    old, new = obs_layout(players_of(params)), obs_layout(n_players)
    out = np.zeros((obs_dim(n_players), W.shape[1]), dtype=np.float32)
    for name in old.keys() & new.keys():
        k = min(old[name].stop - old[name].start, new[name].stop - new[name].start)      # ``last_call.more`` grows
        out[new[name].start:new[name].start + k] = W[old[name].start:old[name].start + k]
    return {**params, "trunk": [(out, b), *params["trunk"][1:]]}


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("source")
    ap.add_argument("players", type=int, choices=PLAYER_COUNTS)
    ap.add_argument("out", type=Path, help="a .pt file")
    a = ap.parse_args(argv)
    import torch
    params, meta = load_params(a.source)
    params = convert(params, a.players)
    net = {**meta["net"], "obs_dim": obs_dim(a.players)}
    a.out.parent.mkdir(parents=True, exist_ok=True)
    torch.save({"model": params_to_state_dict(params), "net": net}, a.out)
    save_npz(a.out.with_suffix(".npz"), params, {**meta, "net": net, "env_kwargs": {"n_players": a.players}})


if __name__ == "__main__":
    main()
