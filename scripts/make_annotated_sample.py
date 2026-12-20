"""Write an annotated sample log for checking the replay viewer's annotations panel.

    python scripts/make_annotated_sample.py [--seed 7] [--out logs/samples/annotated-greedy_seed7.json]

The probabilities are FAKE: a softmax over GreedyBot's own action values
(temperature in VP), and the "value" is tanh of the bot's public score lead
over the best opponent / 10. They only look plausible; no model made them.
"""

from __future__ import annotations

import argparse
import math
import random
import sys
from pathlib import Path
from typing import Sequence

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from tabletop_rl.games.seven_wonders.bots import GreedyBot, RandomBot  # noqa: E402
from tabletop_rl.games.seven_wonders.bots.greedy import _Evaluator, public_score_estimate  # noqa: E402
from tabletop_rl.games.seven_wonders.engine.game import action_index, priced_actions  # noqa: E402
from tabletop_rl.games.seven_wonders.engine.log import save  # noqa: E402
from tabletop_rl.games.seven_wonders.engine.state import CARDS, PAY, Action, State  # noqa: E402
from tabletop_rl.games.seven_wonders.sim import run_game  # noqa: E402


class AnnotatedGreedyBot(GreedyBot):
    """GreedyBot that also reports softmax(values / temp) and a value estimate."""

    def __init__(self, temp: float = 1.5, name: str = "greedy-annotated"):
        super().__init__(name=name)
        self.temp = temp

    def act_annotated(self, state: State, player: int, legal: Sequence[Action],
                      rng: random.Random):
        a = self.act(state, player, legal, rng)
        if state.pending.kind == PAY:
            vals = {x: -float(sum(x.split)) for x in legal}
        else:
            price = {x: pay.total for x, pay in priced_actions(state, player)}
            ev = _Evaluator(state, player, self.w)
            vals = {}
            for x in legal:
                if x.kind == "wonder":
                    vals[x] = ev.stage_value(price[x])
                elif x.kind == "discard":
                    vals[x] = ev.discard_value()
                else:
                    vals[x] = ev.build_value(CARDS[x.card_id], price[x])
        by_idx: dict[int, float] = {}
        for x, v in vals.items():
            k = action_index(x)
            by_idx[k] = max(by_idx.get(k, -math.inf), v)
        top = max(by_idx.values())
        w = {k: math.exp((v - top) / self.temp) for k, v in by_idx.items()}
        z = sum(w.values())
        probs = {k: round(x / z, 4) for k, x in w.items()}
        me = public_score_estimate(state, player)
        best_other = max(public_score_estimate(state, q)
                         for q in range(state.n_players) if q != player)
        value = round(math.tanh((me - best_other) / 10.0), 3)
        return a, {"probs": probs, "value": value}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--out", default="logs/samples/annotated-greedy_seed7.json")
    args = ap.parse_args()
    bots = [AnnotatedGreedyBot(), AnnotatedGreedyBot(), RandomBot()]
    log, _ = run_game(args.seed, bots)
    save(log, args.out)
    kinds = sum(1 for d in log.actions for a in d.values() if a.kind == PAY)
    print(f"wrote {args.out}: {len(log.actions)} decisions, {len(log.annotations)} annotated, "
          f"{kinds} pay actions, wonders {log.wonders} {log.sides}, placing {log.placing}")


if __name__ == "__main__":
    main()
