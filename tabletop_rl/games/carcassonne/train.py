"""Train the Carcassonne bot: it learns what a position is worth.

    python -m tabletop_rl.games.carcassonne.train --run-dir runs/carcassonne --minutes 30 [--resume]

A turn here can end in a hundred different positions, and which ones changes with every
tile, so there is no fixed list of moves for the shared trainer's network to choose from.
This bot looks at each position it could leave and plays the one it values most. The
network (``rust/carcassonne_core/src/net.rs`` runs it, ``Values`` here trains it) says how
the seat that just moved will place and by what margin.

It starts from games of the scripted planner, then learns from its own: the target for a
position is a mix (``lam``) of what the network says after that seat's next turn and what
came later, down to the final result. With ``ahead`` > 0 a share of the moves is also
thought through (``search.rs``): the best few are followed through the same futures, and
the network learns how they compare. That says far more about which move is better than
the final result of one game does, but it is slow, so it is for a network that has
learned the basics. All the playing happens in Rust; torch only learns.
After every round ``latest.pt``, ``latest.npz`` (the site's format) and a line in
``metrics.jsonl`` are written, so a run can stop at any time and go on with ``--resume``.
"""

from __future__ import annotations

import argparse
import json
import os
import time
from dataclasses import asdict, dataclass, fields
from pathlib import Path

import numpy as np
import torch
import carcassonne_core as tc
from torch import nn

from .agent import save, strength

MARGIN_WEIGHT = 4.0        # margins are in 50 points, so their errors are small numbers


@dataclass
class Config:
    players: int = 3
    token: int = 96              # width of the layers for features of the map
    place: int = 64              # and for empty places
    head: tuple[int, int] = (256, 128)
    start_games: int = 3000      # of the planner, before self-play
    games: int = 400             # a round
    keep: int = 8                # rounds of games kept to learn from
    reuse: float = 2.0           # times each position is learned from, on average
    batch: int = 1024
    lr: float = 1e-3
    lr_end: float = 1e-4         # reached after lr_games
    lr_games: int = 150_000
    average: float = 0.9995      # the bot is a running average of the network; 0: the network itself
    explore: float = 0.1
    temp: float = 0.05
    lam: float = 0.7
    ahead: float = 0.0           # share of moves thought through while playing
    sims: int = 8                # futures followed for each of the `top` best moves then
    top: int = 5
    horizon: int = 1             # the mover's own later turns in each
    ahead_weight: float = 10.0   # of the comparisons in the loss
    ahead_batch: int = 64        # comparisons in a step
    threads: int = 4
    test_every: int = 25         # rounds
    seed: int = 0


class Values(nn.Module):
    def __init__(self, c: Config):
        super().__init__()
        t, h, (a, b) = c.token, c.place, c.head
        self.token = nn.ModuleList([nn.Linear(tc.TOKEN_DIM, t), nn.Linear(t, t)])
        self.place = nn.ModuleList([nn.Linear(tc.PLACE_DIM, h), nn.Linear(h, h)])
        self.head = nn.ModuleList([nn.Linear(tc.GLOBAL_DIM + t + h, a), nn.Linear(a, b), nn.Linear(b, 2)])
        nn.init.zeros_(self.head[2].weight)
        nn.init.zeros_(self.head[2].bias)

    def forward(self, glob, tokens, row, places, place_row):
        parts = [glob]
        for layers, items, of in ((self.token, tokens, row), (self.place, places, place_row)):
            h = torch.relu(layers[1](torch.relu(layers[0](items))))
            parts.append(torch.zeros(len(glob), h.shape[1]).index_add_(0, of, h) * 0.1)
        x = torch.cat(parts, 1)
        return self.head[2](torch.relu(self.head[1](torch.relu(self.head[0](x)))))

    def layers(self) -> list[tuple[np.ndarray, np.ndarray]]:
        return [(np.ascontiguousarray(m.weight.detach().numpy().T), m.bias.detach().numpy().copy())
                for m in (*self.token, *self.place, *self.head)]


class Rows:
    """Items of many positions in one long array, ``at[i]:at[i + 1]`` being position i's."""

    def __init__(self, items, count):
        self.items, self.at = items.astype(np.float16), np.concatenate([[0], np.cumsum(count)])

    def take(self, i: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """The items of positions ``i``, and how many each has."""
        n = self.at[i + 1] - self.at[i]
        first = np.repeat(self.at[i] - np.concatenate([[0], np.cumsum(n)[:-1]]), n)
        return self.items[first + np.arange(len(first))], n


class Games:
    """A round of positions to learn from, and what thinking ahead compared."""

    def __init__(self, positions, compared=None, sizes=(), scores=()):
        self.glob, features, n_features, places, n_places, self.y = positions
        self.rows, self.scores = (Rows(features, n_features), Rows(places, n_places)), scores
        self.compared = Games(compared) if len(sizes) else None
        self.ends = np.cumsum(sizes)        # of each comparison's rows, in `compared`

    def __len__(self):
        return len(self.glob)


def compare(net: Values, g: Games, picks: np.ndarray) -> torch.Tensor:
    """Squared error of the differences between moves, for some of a round's comparisons."""
    sizes = np.diff(g.ends, prepend=0)[picks]
    rows = np.concatenate([np.arange(g.ends[i] - n, g.ends[i]) for i, n in zip(picks, sizes)])
    inputs, y = batch([g.compared], [rows])
    of = torch.from_numpy(np.repeat(np.arange(len(picks)), sizes))
    err = net(*inputs) - y
    mean = torch.zeros(len(picks), 2).index_add_(0, of, err) / torch.from_numpy(sizes)[:, None].float()
    return ((err - mean[of]) ** 2).mean(0)


def batch(parts: list[Games], picks: list[np.ndarray]) -> tuple[list[torch.Tensor], torch.Tensor]:
    """The network's inputs for the picked positions of each part, and their targets."""
    inputs = [torch.from_numpy(np.concatenate([g.glob[i] for g, i in zip(parts, picks)]))]
    for k in range(2):
        items, n = zip(*(g.rows[k].take(i) for g, i in zip(parts, picks)))
        n = np.concatenate(n)
        inputs += [torch.from_numpy(np.concatenate(items).astype(np.float32)),
                   torch.from_numpy(np.repeat(np.arange(len(n)), n))]
    return inputs, torch.from_numpy(np.concatenate([g.y[i] for g, i in zip(parts, picks)]))


class Run:
    def __init__(self, folder: Path, c: Config, resume: bool, start: Path | None = None):
        """``start``: a bot's ``.npz`` to go on from, for instance one for another number of
        players, instead of learning from the planner first."""
        self.dir, self.c = folder, c
        self.games = self.rounds = 0
        self.steps, self.seconds = 0, 0.0
        ck = torch.load(folder / "latest.pt", weights_only=False) if resume else None
        torch.manual_seed(c.seed)
        torch.set_num_threads(c.threads)
        self.net, self.mean = Values(c), Values(c)
        self.opt = torch.optim.Adam(self.net.parameters(), lr=c.lr)
        self.buffer: list[Games] = []
        if ck:
            self.net.load_state_dict(ck["net"])
            self.mean.load_state_dict(ck.get("mean", ck["net"]))
            self.opt.load_state_dict(ck["opt"])
            self.games, self.rounds, self.seconds = ck["games"], ck["rounds"], ck["seconds"]
            self.steps = ck.get("steps", 0)
        elif (folder / "latest.pt").exists():
            raise SystemExit(f"{folder} has a run already: --resume, or another --run-dir")
        else:
            if start:
                with np.load(start, allow_pickle=False) as z, torch.no_grad():
                    for i, m in enumerate((*self.net.token, *self.net.place, *self.net.head)):
                        m.weight.copy_(torch.from_numpy(z[f"W{i}"].T.copy()))
                        m.bias.copy_(torch.from_numpy(z[f"b{i}"]))
                self.rounds = 1
            self.mean.load_state_dict(self.net.state_dict())
        folder.mkdir(parents=True, exist_ok=True)

    def player(self) -> tc.Net:
        return tc.Net(self.mean.layers())

    def learn(self, passes: float) -> dict:
        c, sizes = self.c, np.array([len(g) for g in self.buffer])
        rng = np.random.default_rng([c.seed, self.rounds])
        ends, total = np.cumsum(sizes), int(sizes.sum())
        done = min(1.0, self.games / c.lr_games)
        for g in self.opt.param_groups:
            g["lr"] = c.lr * (c.lr_end / c.lr) ** done
        losses, compared = [], []
        sources = [g for g in self.buffer if g.compared]
        for _ in range(max(1, int(len(self.buffer[-1]) * passes / c.batch))):
            i = np.sort(rng.integers(0, total, c.batch))
            part = np.searchsorted(ends, i, side="right")
            used = np.unique(part)
            inputs, y = batch([self.buffer[k] for k in used],
                              [i[part == k] - (ends[k] - sizes[k]) for k in used])
            err = ((self.net(*inputs) - y) ** 2).mean(0)
            self.opt.zero_grad(set_to_none=True)
            loss = err[0] + MARGIN_WEIGHT * err[1]
            if sources and c.ahead:
                g = sources[rng.integers(len(sources))]
                gap = compare(self.net, g, rng.integers(0, len(g.ends), min(c.ahead_batch, len(g.ends))))
                loss = loss + c.ahead_weight * (gap[0] + MARGIN_WEIGHT * gap[1])
                compared.append(gap[0].item())
            loss.backward()
            nn.utils.clip_grad_norm_(self.net.parameters(), 1.0)
            self.opt.step()
            with torch.no_grad():
                # Short at first, so that the untrained network is soon forgotten.
                self.steps += 1
                keep = min(c.average, self.steps / (self.steps + 10))
                for m, w in zip(self.mean.parameters(), self.net.parameters()):
                    m.lerp_(w, 1 - keep)
            losses.append(err.detach().numpy())
        place, margin = np.mean(losses, 0)
        extra = {"loss_compared": float(np.mean(compared))} if compared else {}
        return extra | {"lr": self.opt.param_groups[0]["lr"], "loss_place": float(place), "loss_margin": float(margin)}

    def round(self) -> dict:
        c = self.c
        t = time.perf_counter()
        seed = 1_000_003 * (c.seed + 1) + self.games
        if self.rounds == 0:
            self.buffer = [Games(*tc.lessons("planner", c.start_games, seed, c.players, threads=c.threads))]
            n = c.start_games
        else:
            data = tc.lessons(self.player(), c.games, seed, c.players, explore=c.explore, temp=c.temp, lam=c.lam, ahead=c.ahead,
                              sims=c.sims if c.ahead else 0, top=c.top, rounds=c.horizon, threads=c.threads)
            self.buffer = (self.buffer + [Games(*data)])[-c.keep:]
            n = c.games
        played = time.perf_counter()
        m = self.learn(4.0 if self.rounds == 0 else c.reuse)
        end = time.perf_counter()
        self.games += n
        self.rounds += 1
        self.seconds += end - t
        m |= {"round": self.rounds, "games": self.games, "seconds": round(self.seconds, 1),
              "play_s": round(played - t, 2), "learn_s": round(end - played, 2),
              "mean_score": round(float(np.mean(self.buffer[-1].scores)), 1)}
        if self.rounds % c.test_every == 1:
            m |= {"vs_planner": round(strength(self.player(), "planner", 300, players=c.players, threads=c.threads)["first"], 1)}
        self.save()
        with open(self.dir / "metrics.jsonl", "a") as f:
            f.write(json.dumps(m) + "\n")
        return m

    def save(self) -> None:
        ck = {"net": self.net.state_dict(), "mean": self.mean.state_dict(), "steps": self.steps,
              "opt": self.opt.state_dict(), "config": asdict(self.c), "games": self.games, "rounds": self.rounds,
              "seconds": self.seconds}
        torch.save(ck, self.dir / "latest.tmp")
        os.replace(self.dir / "latest.tmp", self.dir / "latest.pt")
        save(self.dir / "latest.npz", self.mean.layers(), self.games, self.c.players)


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--run-dir", type=Path, required=True)
    ap.add_argument("--minutes", type=float, default=10)
    ap.add_argument("--resume", action="store_true")
    ap.add_argument("--start", type=Path, metavar="NPZ", help="go on from this bot instead of the planner's games")
    ap.add_argument("--set", nargs="*", default=[], metavar="KEY=VALUE", help="settings of Config, as JSON values")
    a = ap.parse_args(argv)
    old = {}
    if a.resume:
        old = torch.load(a.run_dir / "latest.pt", weights_only=False)["config"]
    new = {k: json.loads(v) for k, _, v in (x.partition("=") for x in a.set)}
    known = {f.name for f in fields(Config)}
    if set(new) - known:
        raise SystemExit(f"unknown settings: {sorted(set(new) - known)}")
    run = Run(a.run_dir, Config(**{**old, **new}), a.resume, a.start)
    stop = time.monotonic() + 60 * a.minutes
    while time.monotonic() < stop:
        m = run.round()
        if "vs_planner" in m or run.rounds % 10 == 0:
            print(json.dumps(m), flush=True)


if __name__ == "__main__":
    main()
