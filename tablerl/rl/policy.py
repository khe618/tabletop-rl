"""Shared policy/value network (torch, learner side only).

MLP trunk ``obs -> hidden... (ReLU)`` with a policy head over the fixed action
space and a scalar value head. Illegal actions get logit ``MASK_VALUE``.
``numpy_params()`` exports the weights for the torch-free numpy forward in
``npolicy`` that rollout workers run.
"""

from __future__ import annotations

from typing import Sequence

import numpy as np
import torch
from torch import nn

from .npolicy import MASK_VALUE


class PolicyNet(nn.Module):
    def __init__(self, obs_dim: int, action_dim: int, hidden: Sequence[int] = (512, 512)):
        super().__init__()
        self.obs_dim, self.action_dim, self.hidden = obs_dim, action_dim, tuple(hidden)
        layers, d = [], obs_dim
        for h in hidden:
            layers.append(nn.Linear(d, h))
            d = h
        self.trunk = nn.ModuleList(layers)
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
        for lin in self.trunk:
            h = torch.relu(lin(h))
        logits = self.pi(h).masked_fill(~mask, MASK_VALUE)
        return logits, self.v(h).squeeze(-1)

    @torch.no_grad()
    def numpy_params(self) -> dict:
        def wb(lin: nn.Linear):
            return (np.ascontiguousarray(lin.weight.detach().float().cpu().numpy().T),
                    lin.bias.detach().float().cpu().numpy().copy())
        return {"trunk": [wb(lin) for lin in self.trunk], "pi": wb(self.pi), "v": wb(self.v)}
