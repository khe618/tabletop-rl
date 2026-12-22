"""Clipped PPO update with action masking (learner side, torch).

The batch stays in host memory as numpy arrays; each minibatch is sliced,
copied to the device, used, and dropped, so device and host use stay modest.
Observations and masks may already be tensors on the device (``collect_parts``).
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import torch

from .policy import PolicyNet


@dataclass
class PPOConfig:
    clip: float = 0.2
    epochs: int = 4
    minibatch: int = 4096
    vf_coef: float = 0.5
    vf_clip: float = 0.0          # 0 = unclipped value loss
    max_grad_norm: float = 0.5
    target_kl: float = 0.0        # >0: stop the epoch loop once approx KL exceeds it
    norm_adv: bool = True


def ppo_update(model: PolicyNet, opt: torch.optim.Optimizer, batch: dict, cfg: PPOConfig,
               ent_coef: float, gen: torch.Generator, device: torch.device,
               critic=None, critic_opt=None, actor: bool = True, aux_coef: float = 0.1) -> dict:
    """``critic``: the training-only value network (``critic.py``), trained on the
    same minibatches; ``batch`` then has ``priv`` and its ``adv`` / ``ret``.
    ``actor`` False: train only that network."""
    n = len(batch["act"])
    if n == 0:
        return {}
    obs, mask = batch["obs"], batch["mask"]
    act, logp_old = batch["act"], batch["logp"]
    val_old, adv, ret = batch["val"], batch["adv"], batch["ret"]
    mb = min(cfg.minibatch, n)
    sums: dict[str, float] = {}
    count = 0
    stop = False

    def t(a, dtype=None):
        return torch.from_numpy(np.ascontiguousarray(a)).to(device, dtype=dtype, non_blocking=True)

    def rows(a, idx, dtype=None):
        if torch.is_tensor(a):
            return a[torch.from_numpy(idx).to(a.device)].to(device, dtype=dtype)
        return t(a[idx], dtype)

    model.train()
    for _epoch in range(cfg.epochs):
        perm = torch.randperm(n, generator=gen).numpy()
        for s in range(0, n, mb):
            idx = np.sort(perm[s:s + mb])
            if len(idx) < max(2, mb // 4) and s > 0:   # skip a tiny trailing minibatch
                continue
            o, m = rows(obs, idx, torch.float32), rows(mask, idx)
            a = t(act[idx], torch.long)
            lp_old, v_old = t(logp_old[idx]), t(val_old[idx])
            A, R = t(adv[idx]), t(ret[idx])
            if critic is not None:
                cv, pts = critic(torch.cat([o, t(batch["priv"][idx], torch.float32)], 1))
                target = t(batch["outcome"][batch["tid"][idx]])
                cl, al = 0.5 * ((cv - R) ** 2).mean(), ((pts - target) ** 2).mean()
                critic_opt.zero_grad(set_to_none=True)
                (cl + aux_coef * al).backward()
                torch.nn.utils.clip_grad_norm_(critic.parameters(), 1.0)
                critic_opt.step()
                sums["critic_loss"] = sums.get("critic_loss", 0.0) + cl.item()
                sums["outcome_loss"] = sums.get("outcome_loss", 0.0) + al.item()
                if not actor:
                    count += 1
                    continue
            if cfg.norm_adv and len(idx) > 1:
                A = (A - A.mean()) / (A.std() + 1e-8)
            logits, v = model(o, m)
            logp_all = torch.log_softmax(logits, dim=-1)
            lp = logp_all.gather(1, a[:, None]).squeeze(1)
            p_all = logp_all.exp()
            ent = -torch.where(m, p_all * logp_all, torch.zeros_like(p_all)).sum(-1).mean()
            log_ratio = lp - lp_old
            ratio = log_ratio.exp()
            pg = -torch.min(ratio * A, ratio.clamp(1 - cfg.clip, 1 + cfg.clip) * A).mean()
            if cfg.vf_clip > 0:
                v_cl = v_old + (v - v_old).clamp(-cfg.vf_clip, cfg.vf_clip)
                vl = 0.5 * torch.max((v - R) ** 2, (v_cl - R) ** 2).mean()
            else:
                vl = 0.5 * ((v - R) ** 2).mean()
            loss = pg + cfg.vf_coef * vl - ent_coef * ent
            opt.zero_grad(set_to_none=True)
            loss.backward()
            gn = torch.nn.utils.clip_grad_norm_(model.parameters(), cfg.max_grad_norm)
            opt.step()
            with torch.no_grad():
                kl = ((ratio - 1) - log_ratio).mean()
                cf = ((ratio - 1).abs() > cfg.clip).float().mean()
            vals = {"policy_loss": pg.item(), "value_loss": vl.item(), "entropy": ent.item(),
                    "approx_kl": kl.item(), "clip_frac": cf.item(), "grad_norm": float(gn)}
            for k, v_ in vals.items():
                sums[k] = sums.get(k, 0.0) + v_
            count += 1
            if cfg.target_kl > 0 and vals["approx_kl"] > cfg.target_kl:
                stop = True
                break
        if stop:
            break
    out = {k: v / max(count, 1) for k, v in sums.items()}
    out["minibatches"] = count
    ev = 1 - np.var(ret - val_old) / (np.var(ret) + 1e-8)
    out["explained_var"] = float(ev)
    return out
