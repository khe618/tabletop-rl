"""Shared policy/value network (torch, learner side only).

MLP trunk ``obs -> hidden... (ReLU)`` with a policy head over the fixed action
space and a scalar value head. Illegal actions get logit ``MASK_VALUE``.
With ``blocks`` > 0 the last trunk layer is followed by that many residual
blocks (``x + B relu(A norm(x))``) and a final norm + ReLU, instead of a ReLU.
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


class PolicyNet(nn.Module):
    def __init__(self, obs_dim: int, action_dim: int, hidden: Sequence[int] = (512, 512), blocks: int = 0):
        super().__init__()
        self.obs_dim, self.action_dim, self.hidden = obs_dim, action_dim, tuple(hidden)
        layers, d = [], obs_dim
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
        for i, lin in enumerate(self.trunk):
            h = lin(h)
            if not self.blocks or i < len(self.trunk) - 1:
                h = torch.relu(h)
        if self.blocks:
            for b in self.blocks:
                h = b(h)
            h = torch.relu(self.norm(h))
        logits = self.pi(h).masked_fill(~mask, MASK_VALUE)
        return logits, self.v(h).squeeze(-1)

    @torch.no_grad()
    def numpy_params(self) -> dict:
        from .agents import state_dict_to_params
        return state_dict_to_params(self.state_dict())
