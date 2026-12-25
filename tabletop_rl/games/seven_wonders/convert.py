"""Move a trained network to another number of players.

    python -m tabletop_rl.games.seven_wonders.convert models/v2/latest.npz 4 runs/w4/start.pt

Every table size has the 3-player inputs first and then its own
(``env.obs_layout``), and all sizes have the same actions. So a network keeps
what it knows: inputs that both sizes have keep their weights, and the new ones
start at zero, which leaves its play as it was until training uses them. The
result is a start for ``rl.train --set init_from=...``, with a numpy twin that
plays as it is.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np

from ...rl.agents import load_params, save_npz
from .env import OBS_DIM, PLAYER_COUNTS, obs_dim, obs_layout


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
    out[:OBS_DIM] = W[:OBS_DIM]
    for name, sl in new.items():
        if name in old:
            out[sl] = W[old[name]]
    return {**params, "trunk": [(out, b), *params["trunk"][1:]]}


def state_dict(params: dict) -> dict:
    """The numpy parameters as ``PolicyNet.load_state_dict`` takes them."""
    import torch
    out = {}

    def put(name, pair):
        out[f"{name}.weight"] = torch.from_numpy(np.array(pair[0].T, order="C"))
        out[f"{name}.bias"] = torch.from_numpy(np.array(pair[1]))

    for i, pair in enumerate(params["trunk"]):
        put(f"trunk.{i}", pair)
    put("pi", params["pi"])
    put("v", params["v"])
    for i, block in enumerate(params.get("blocks") or ()):
        for name, pair in zip(("norm", "a", "b"), block):
            put(f"blocks.{i}.{name}", pair)
    if params.get("blocks"):
        put("norm", params["norm"])
    return out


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
    torch.save({"model": state_dict(params), "net": net}, a.out)
    save_npz(a.out.with_suffix(".npz"), params,
             {**meta, "net": net, "env_kwargs": {"n_players": a.players}})


if __name__ == "__main__":
    main()
