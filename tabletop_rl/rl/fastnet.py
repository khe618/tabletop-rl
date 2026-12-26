"""The site's networks in torch with 16-bit numbers (bfloat16), for long matches: 2 to 4 times
faster than numpy on processors with matrix units for them (AMX), such as our cloud machines'.

``use()`` puts it in place of ``npolicy.forward`` where matches and look-ahead call it. The numbers differ a
little from numpy's, so let all bots of a match play this way or none. Networks with
``items`` keep to numpy. Needs torch.
"""

from __future__ import annotations

import numpy as np

from . import npolicy

numpy_forward = npolicy.forward
KEEP = 6                                # networks at once
_ready: dict[int, tuple] = {}           # by id: (the numpy weights, kept so that the id stays theirs; torch's)


def _convert(p: dict) -> dict:
    import torch
    t = lambda x: torch.from_numpy(np.ascontiguousarray(x))  # noqa: E731
    layer = lambda w: (t(w[0]).T.contiguous().bfloat16(), t(w[1]))  # noqa: E731
    return {"trunk": [layer(w) for w in p["trunk"]], "pi": layer(p["pi"]), "v": layer(p["v"]),
            "blocks": [((t(g[0]), t(g[1])), layer(a), layer(b)) for g, a, b in p.get("blocks") or ()],
            "norm": tuple(map(t, p["norm"])) if p.get("blocks") else None}


def forward(params: dict, obs: np.ndarray, mask: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """As ``npolicy.forward``."""
    if params.get("items"):
        return numpy_forward(params, obs, mask)
    import torch
    from torch.nn import functional as F
    torch.set_num_threads(1)
    if id(params) not in _ready:
        if len(_ready) >= KEEP:
            _ready.clear()
        _ready[id(params)] = params, _convert(params)
    q = _ready[id(params)][1]

    def linear(x, w):
        return F.linear(x.bfloat16(), w[0]).float().add_(w[1])
    with torch.inference_mode():
        h, last = torch.from_numpy(np.asarray(obs, np.float32)), len(q["trunk"]) - 1
        for i, w in enumerate(q["trunk"]):
            h = linear(h, w)
            if not q["blocks"] or i < last:
                h.relu_()
        if q["blocks"]:
            for g, a, b in q["blocks"]:
                h = h + linear(linear(F.layer_norm(h, h.shape[1:], *g), a).relu_(), b)
            h = F.layer_norm(h, h.shape[1:], *q["norm"]).relu_()
        logits = linear(h, q["pi"]).masked_fill_(~torch.from_numpy(np.asarray(mask)), npolicy.MASK_VALUE)
        return logits.numpy(), linear(h, q["v"])[:, 0].numpy()


def use() -> None:
    """From now on in this process."""
    from . import ratings, search
    npolicy.forward = search.forward = ratings.forward = forward
