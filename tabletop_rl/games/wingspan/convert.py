"""Start a bot for one number of players from a bot trained for another.

    python -m tabletop_rl.games.wingspan.convert models/wingspan-v1/latest.npz --players 4 --out runs/w4/start.pt

Inputs and answers are matched by what they mean ("the opponent" is the seat to the left
at every count). New inputs start with weight 0, so the network plays as it did until training finds a use for
them. New answers (who goes first) start as copies of "my opponent goes first".
Give the result to the trainer as ``init_from``.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np

from ...rl.agents import load_npz, npz_path, save_npz
from .env import ACTIONS, PLAYER_COUNTS, env_spec, obs_layout


def convert(params: dict, players: int) -> dict:
    """A network (``load_npz``'s) made to fit a table of ``players``."""
    spec = env_spec(players)
    (w, b), *deeper = params["trunk"]
    new = np.zeros((spec.obs_dim, w.shape[1]), w.dtype)
    made_for = next(n for n in PLAYER_COUNTS if env_spec(n).obs_dim == len(w))
    old = obs_layout(made_for)
    for name, at in obs_layout(players).items():      # a part per player is longer at a bigger table
        if name in old:
            k = min(at.stop - at.start, old[name].stop - old[name].start)
            new[at.start:at.start + k] = w[old[name].start:old[name].start + k]
    like = ACTIONS.index("opponent_first")
    col = [a if a < params["pi"][1].size else like for a in range(spec.action_dim)]
    return {**params, "trunk": [(new, b), *deeper], "pi": (params["pi"][0][:, col], params["pi"][1][col])}


def main() -> None:
    import torch

    from ...rl.policy import PolicyNet
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("start", help="checkpoint (.npz)")
    ap.add_argument("--players", type=int, required=True, choices=PLAYER_COUNTS)
    ap.add_argument("--out", required=True, help="the .pt to write (and an .npz beside it)")
    a = ap.parse_args()
    params, meta = load_npz(a.start)
    params = convert(params, a.players)
    spec = env_spec(a.players)
    net = {**meta["net"], "obs_dim": spec.obs_dim, "action_dim": spec.action_dim}
    model = PolicyNet(spec.obs_dim, spec.action_dim, net["hidden"], net["blocks"])
    model.load_state_dict({k: torch.from_numpy(v) for k, v in state_dict(params).items()})
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    torch.save({"model": model.state_dict(), "net": net}, out)
    save_npz(npz_path(out), params, {"net": net, "game": "wingspan", "env_kwargs": {"n_players": a.players}})
    print(f"wrote {out}")


def state_dict(params: dict) -> dict:
    """The network's arrays under torch's names; the reverse of ``agents.state_dict_to_params``."""
    layers = {f"trunk.{i}": x for i, x in enumerate(params["trunk"])} | {"pi": params["pi"], "v": params["v"]}
    if params.get("blocks"):
        layers |= {f"blocks.{i}.{m}": x for i, block in enumerate(params["blocks"]) for m, x in zip(("norm", "a", "b"), block)}
        layers["norm"] = params["norm"]
    return {f"{k}.{part}": np.ascontiguousarray(x.T) for k, (w, b) in layers.items() for part, x in (("weight", w), ("bias", b))}


if __name__ == "__main__":
    main()
