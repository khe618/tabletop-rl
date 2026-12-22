"""Learner-side value network that also sees what a player can't (torch).

Training only: the policy that plays never gets these inputs, so it can't learn
to rely on them; a better value estimate just gives it less noisy advantages
(an asymmetric critic, as in PerfectDou). It also predicts the final score by
category for every seat, relative to the player, as an auxiliary task.
"""

from __future__ import annotations

import torch
from torch import nn


class Block(nn.Module):
    def __init__(self, d: int):
        super().__init__()
        self.norm, self.a, self.b = nn.LayerNorm(d), nn.Linear(d, d), nn.Linear(d, d)
        nn.init.zeros_(self.b.weight)
        nn.init.zeros_(self.b.bias)

    def forward(self, x):
        return x + self.b(torch.relu(self.a(self.norm(x))))


class Critic(nn.Module):
    def __init__(self, in_dim: int, out_dim: int, width: int = 768, blocks: int = 2):
        super().__init__()
        self.inp = nn.Linear(in_dim, width)
        self.blocks = nn.ModuleList(Block(width) for _ in range(blocks))
        self.norm = nn.LayerNorm(width)
        self.v = nn.Linear(width, 1)
        self.outcome = nn.Linear(width, out_dim)
        nn.init.zeros_(self.v.weight)
        nn.init.zeros_(self.v.bias)

    def forward(self, x: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor]:
        h = self.inp(x)
        for b in self.blocks:
            h = b(h)
        h = torch.relu(self.norm(h))
        return self.v(h).squeeze(-1), self.outcome(h)

    @torch.no_grad()
    def values(self, obs, priv, device, chunk: int = 32768):
        import numpy as np
        out = [self(torch.cat([torch.from_numpy(obs[i:i + chunk]).to(device).float(),
                               torch.from_numpy(priv[i:i + chunk]).to(device).float()], 1))[0].float().cpu().numpy()
               for i in range(0, len(obs), chunk)]
        return np.concatenate(out) if out else np.zeros(0, np.float32)
