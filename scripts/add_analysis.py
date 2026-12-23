"""Work out what each move of saved games was worth and keep it in their logs.

    python scripts/add_analysis.py samples/seven_wonders/*.json

    python scripts/add_analysis.py --seat 0 samples/seven_wonders/v2-agent-selfplay_seed2044.json

``--seat`` measures that seat's moves in a game nobody asked to have reviewed (the home page's
demo): its four likeliest at each decision, however unlikely, on ``--deals`` deals each, played
out by ``--agent``. It leaves the rest of the log's analysis alone.

    python scripts/add_analysis.py --looks 200 samples/seven_wonders/v2-agent-selfplay_seed2044.json

``--looks`` replaces the frequencies in a game between bots, which come from the one quick
look-ahead behind each move, with how often the bot picks each move over that many of them.

The site does this by itself for games people play (``tabletop_rl/ui/analysis.py``);
the sample games carry theirs, so nobody waits for them.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    from tabletop_rl.ui.analysis import Analyses
    from tabletop_rl.ui.play import PlayManager
    from tabletop_rl.ui.plugins import Registry, discover
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("logs", nargs="+", type=Path)
    ap.add_argument("--models", type=Path, default=ROOT / "models")
    ap.add_argument("--seat", type=int)
    ap.add_argument("--agent", default="v2/latest.npz")
    ap.add_argument("--deals", type=int, default=600)
    ap.add_argument("--looks", type=int, default=0)
    ap.add_argument("--jobs", type=int, default=4, help="processes for --seat and --looks")
    a = ap.parse_args()
    if a.looks:
        return count_picks(a)
    if a.seat is not None:
        return measure_seat(a)
    registry = Registry(discover())
    analyses = Analyses(ROOT, PlayManager(registry, ROOT / "logs", a.models))
    for path in a.logs:
        raw = json.loads(path.read_text(encoding="utf-8"))
        raw.pop("analysis", None)
        raw["analysis"] = analyses.analyse(path.name, registry.for_raw(raw).name, raw)
        path.write_text(json.dumps(raw, separators=(",", ":")), encoding="utf-8")
        print(path)


def picks(job) -> dict[str, float]:
    import numpy as np
    from tabletop_rl.games.seven_wonders.analysis import N_ACT, OBS_DIM, Analyst
    from tabletop_rl.games.seven_wonders.engine.log import GameLog
    from tabletop_rl.games.seven_wonders.search import Searcher, forward
    from tabletop_rl.rl.agents import load_params
    path, agent, seat, step, looks = job
    params = load_params(agent)[0]
    v, _ = Analyst._positions(GameLog.from_dict(json.loads(path.read_text(encoding="utf-8"))))
    e, s = v.to_act()
    o, m = np.empty((len(e), OBS_DIM), np.float32), np.empty((len(e), N_ACT), bool)
    v.observe_into(o, e, s)
    v.masks_into(m, e, s)
    k = np.flatnonzero((np.asarray(e) == step) & (np.asarray(s) == seat))
    logits = forward(params, o[k], m[k])[0]
    look = Searcher(params, sims=8, top=5, eta=15.0, seed=step)      # ``Lookahead``'s settings
    count = np.zeros(N_ACT)
    for n in range(looks):
        better, info = look.improve(v, [step], [seat], o[k], logits)
        count[better[0].argmax()] += 1
        if info[0] is None:         # nothing to look into: it always plays this
            break
    print(step, seat, {int(i): round(float(count[i] / count.sum()), 3) for i in np.flatnonzero(count)}, flush=True)
    return {str(i): float(count[i] / count.sum()) for i in np.flatnonzero(m[k[0]])}


def count_picks(a) -> None:
    from concurrent.futures import ProcessPoolExecutor
    for path in a.logs:
        raw = json.loads(path.read_text(encoding="utf-8"))
        jobs = [(path, a.models / a.agent, int(p), int(i), a.looks) for i, seats in raw["annotations"].items() for p in seats]
        with ProcessPoolExecutor(a.jobs) as pool:
            for (_, _, p, i, _), probs in zip(jobs, pool.map(picks, jobs)):
                row = raw["annotations"][str(i)][str(p)]
                assert probs.keys() == row["probs"].keys()
                row["probs"] = probs
        path.write_text(json.dumps(raw, separators=(",", ":")), encoding="utf-8")
        print(path)


def one_step(job) -> dict:
    from tabletop_rl.games.seven_wonders import analysis
    from tabletop_rl.rl.agents import load_params
    path, agent, seat, step, deals = job
    raw = json.loads(path.read_text(encoding="utf-8"))
    analysis.MIN_PROB = 0.0
    analyst = analysis.Analyst(load_params(agent)[0], seed=step, few=deals, many=deals)
    block = {}
    # the win chances are there already: only the moves are worked out
    for _, block in analyst.run({**raw, "review": {"steps": {str(seat): [step]}}}, {"wins": raw["analysis"]["wins"]}):
        pass
    print(step, block["moves"], flush=True)
    return block["moves"]


def measure_seat(a) -> None:
    from concurrent.futures import ProcessPoolExecutor
    for path in a.logs:
        raw = json.loads(path.read_text(encoding="utf-8"))
        steps = [int(i) for i, seats in raw["annotations"].items() if str(a.seat) in seats]
        with ProcessPoolExecutor(a.jobs) as pool:
            parts = list(pool.map(one_step, [(path, a.models / a.agent, a.seat, i, a.deals) for i in steps]))
        moves = raw["analysis"].setdefault("moves", {})
        for seats in moves.values():        # this seat's old numbers go, the others' stay
            seats.pop(str(a.seat), None)
        for part in parts:
            for i, seats in part.items():
                moves.setdefault(i, {}).update(seats)
        raw["analysis"]["moves"] = {i: seats for i, seats in moves.items() if seats}
        path.write_text(json.dumps(raw, separators=(",", ":")), encoding="utf-8")
        print(path)


if __name__ == "__main__":
    main()
