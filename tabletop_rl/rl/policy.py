"""Shared policy/value network (torch, learner side only).

MLP trunk ``obs -> hidden... (ReLU)`` with a policy head over the fixed action
space and a scalar value head. Illegal actions get logit ``MASK_VALUE``.
With ``blocks`` > 0 the last trunk layer is followed by that many residual
blocks (``x + B relu(A norm(x))``) and a final norm + ReLU, instead of a ReLU.
With ``items`` (a game's ``ITEMS``: ``(start, things, width, action starts)`` for each set
of like things in the observation) every thing in a set goes through the same weights and
the same head for its actions, wherever it lies. With ``item_ids`` every thing also has
numbers of its own, added where its facts come in: for sets whose things are always the same
ones, such as all cards of a game, which then needn't say in the observation what each is. Of
those, a thing whose facts are all 0 isn't there: it is left out, which saves most of the work.
``numpy_params()`` exports the weights for the torch-free numpy forward in
``npolicy`` that rollout workers run.
"""

from __future__ import annotations

from typing import Sequence

import numpy as np
import torch
from torch import nn

from .npolicy import MASK_VALUE


class Block(nn.Module):
    def __init__(self, d: int):
        super().__init__()
        self.norm, self.a, self.b = nn.LayerNorm(d), nn.Linear(d, d), nn.Linear(d, d)
        nn.init.orthogonal_(self.a.weight, gain=2 ** 0.5)
        nn.init.zeros_(self.a.bias)
        nn.init.zeros_(self.b.weight)      # starts as the identity
        nn.init.zeros_(self.b.bias)

    def forward(self, x):
        return x + self.b(torch.relu(self.a(self.norm(x))))


class ItemLayers(nn.Module):
    """See ``npolicy._items_in`` and ``_items_out``, which compute the same in numpy."""

    def __init__(self, obs_dim: int, groups: Sequence, d: int, d_trunk: int, ids: bool = False):
        super().__init__()
        self.groups = [(int(s), int(k), int(w), [int(a) for a in acts]) for s, k, w, acts in groups]
        inside = {c for s, k, w, _ in self.groups for c in range(s, s + k * w)}
        self.register_buffer("rest", torch.tensor([c for c in range(obs_dim) if c not in inside], dtype=torch.long))
        # kept with the weights, so that they can be used without the game's code
        rows = [[s, k, w, *acts] for s, k, w, acts in self.groups]
        table = torch.full((len(rows), max(map(len, rows))), -1, dtype=torch.long)
        for i, r in enumerate(rows):
            table[i, :len(r)] = torch.tensor(r)
        self.register_buffer("table", table)
        self.ctx, self.mix, self.out = nn.Linear(len(self.rest), d), nn.Linear(d, d), nn.Linear(d, d)
        self.z = nn.Linear(d_trunk, d, bias=False)
        self.read = nn.ModuleList(nn.Linear(w, d) for _, _, w, _ in self.groups)
        self.act = nn.ModuleList(nn.Linear(d, max(1, len(acts))) for *_, acts in self.groups)
        self.own = nn.Parameter(torch.randn(sum(k for _, k, _, _ in self.groups), d) * 0.5) if ids else None
        self.width = len(self.rest) + 2 * d * len(self.groups)      # what the trunk reads
        for lin in (self.ctx, self.mix, self.out, self.z, *self.read):
            nn.init.orthogonal_(lin.weight, gain=2 ** 0.5)
        for lin in self.act:
            nn.init.orthogonal_(lin.weight, gain=0.01)
        for lin in (self.ctx, self.mix, self.out, *self.read, *self.act):
            nn.init.zeros_(lin.bias)

    def enter(self, obs):
        rest = obs[:, self.rest]
        about, parts, things, at = self.ctx(rest), [rest], [], 0
        for (s, k, w, _), read in zip(self.groups, self.read):
            x = obs[:, s:s + k * w].reshape(-1, k, w)
            if self.own is None:
                x = torch.relu(self.mix(torch.relu(read(x) + about[:, None])))
            else:
                x = x.reshape(-1, w)
                here = x.any(1).nonzero().squeeze(1)
                y = read(x.index_select(0, here)) + about.index_select(0, here // k) + self.own.index_select(0, at + here % k)
                y = torch.relu(self.mix(torch.relu(y)))
                at += k
                # side by side without the gaps; what is left over is 0, as a thing that is left out counts
                row = here // k
                many = torch.bincount(row, minlength=len(obs))
                most = max(1, int(many.max()))
                slot = torch.arange(len(here), device=here.device) - (many.cumsum(0) - many).index_select(0, row)
                close = y.new_zeros(len(obs) * most, y.shape[1]).index_copy(0, row * most + slot, y).view(-1, most, y.shape[1])
                things.append((y, here))
                parts += [close.sum(1) / k, close.amax(1)]
                continue
            things.append(x)
            parts += [x.sum(1) / k, x.amax(1)]
        return torch.cat(parts, 1), things

    def leave(self, h, things, logits, mask):
        view, at, new = self.z(h), [], []
        for (_, k, _, acts), x, act in zip(self.groups, things, self.act):
            if acts:
                # only the things that something can be done with
                here = torch.stack([mask[:, a:a + k] for a in acts]).any(0).view(-1).nonzero().squeeze(1)
                if self.own is None:
                    x = x.flatten(0, 1).index_select(0, here)
                else:
                    x, seen = x
                    # where each of them is in x; for one that was left out, a row of 0
                    place = here.new_full((len(h) * k,), len(x)).index_copy(0, seen, torch.arange(len(x), device=here.device))
                    x = torch.cat([x, x.new_zeros(1, x.shape[1])]).index_select(0, place.index_select(0, here))
                y = act(torch.relu(self.out(x) + view.index_select(0, here // k)))
                y = y.new_zeros(len(h) * k, len(acts)).index_copy(0, here, y).view(-1, k, len(acts))
                at += [a + i for a in acts for i in range(k)]
                new.append(y.transpose(1, 2).flatten(1))
        return logits.index_copy(1, torch.tensor(at, device=h.device), torch.cat(new, 1)) if at else logits


def make_net(net: dict) -> "PolicyNet":
    """The network that a checkpoint's ``net`` describes."""
    return PolicyNet(net["obs_dim"], net["action_dim"], net["hidden"], net.get("blocks", 0), net.get("items"),
                     net.get("item_width", 64), net.get("item_ids", False))


class PolicyNet(nn.Module):
    def __init__(self, obs_dim: int, action_dim: int, hidden: Sequence[int] = (512, 512), blocks: int = 0,
                 items: Sequence | None = None, item_width: int = 64, item_ids: bool = False):
        super().__init__()
        self.obs_dim, self.action_dim, self.hidden = obs_dim, action_dim, tuple(hidden)
        self.items = ItemLayers(obs_dim, items, item_width, hidden[-1], item_ids) if items else None
        layers, d = [], self.items.width if items else obs_dim
        for h in hidden:
            layers.append(nn.Linear(d, h))
            d = h
        self.trunk = nn.ModuleList(layers)
        self.blocks = nn.ModuleList(Block(d) for _ in range(blocks))
        self.norm = nn.LayerNorm(d) if blocks else None
        self.pi = nn.Linear(d, action_dim)
        self.v = nn.Linear(d, 1)
        for lin in self.trunk:
            nn.init.orthogonal_(lin.weight, gain=2 ** 0.5)
            nn.init.zeros_(lin.bias)
        nn.init.orthogonal_(self.pi.weight, gain=0.01)
        nn.init.zeros_(self.pi.bias)
        nn.init.orthogonal_(self.v.weight, gain=1.0)
        nn.init.zeros_(self.v.bias)

    def forward(self, obs: torch.Tensor, mask: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor]:
        h = obs
        if self.items:
            h, things = self.items.enter(obs)
        for i, lin in enumerate(self.trunk):
            h = lin(h)
            if not self.blocks or i < len(self.trunk) - 1:
                h = torch.relu(h)
        if self.blocks:
            for b in self.blocks:
                h = b(h)
            h = torch.relu(self.norm(h))
        logits = self.pi(h)
        if self.items:
            logits = self.items.leave(h, things, logits, mask)
        logits = logits.masked_fill(~mask, MASK_VALUE)
        return logits, self.v(h).squeeze(-1)

    @torch.no_grad()
    def numpy_params(self) -> dict:
        from .agents import state_dict_to_params
        return state_dict_to_params(self.state_dict())
