"""Every trainer on tiny tasks whose right answer is known, to the number.

A mistake in a trainer (a reward for the wrong seat, a sign, a move's credit a step late)
often still gives a bot that beats weak ones, only a worse bot than it could have been. Here
each task has one new thing in it, so the first test that fails says where to look. The idea
is from https://andyljones.com/posts/rl-debugging.html.

- The shared trainer plays whole made-up games (``Tiny``), through both ways of collecting them.
- Azul, Carcassonne and Patchwork are played in Rust, so their trainers get made-up positions
  to learn from, and the Rust side is asked about real positions where the answer is certain."""

from __future__ import annotations

import json
import random
import sys
import types

import numpy as np
import pytest

torch = pytest.importorskip("torch")

from tabletop_rl.rl.agents import load_npz  # noqa: E402
from tabletop_rl.rl.env import EnvSpec  # noqa: E402
from tabletop_rl.rl.npolicy import forward  # noqa: E402
from tabletop_rl.rl.train import Trainer, TrainConfig  # noqa: E402


# ------------------------------------------------------------------ the shared trainer
class Tiny:
    """Three seats decide at the same time, once or twice, and each has its own coin, which
    shows one of two sides. A seat sees its number, the step and its coin. The third action is
    never allowed, and says so by paying 5. ``kind`` says what the game pays:

    always  1, whatever happens
    later   1 at the end of two steps
    coin    1 or -1, as the coin fell
    seat    -1, 0 and 1 to the three seats
    good    1 for the second action, -1 for the first
    match   1 for the action the coin shows, -1 for the other
    first   as ``match``, but only the first of two actions counts
    last    as ``match``, but only the second of two counts
    copy    1 for doing what the next seat does, else -1 (the bot ``one`` always takes action 1)
    trap    0.5 for the first action, less 0.75 for every other seat that took it: better for each
            seat than the second, whatever the others do, and worst for all when all take it"""

    scripted_names = ("one",)
    obs_layout = {"seat": slice(0, 3), "step": slice(3, 5), "coin": slice(5, 6)}

    def __init__(self, kind: str):
        self.kind, self.steps = kind, 2 if kind in ("first", "last", "later") else 1
        self.spec = EnvSpec("tiny", 6, 3, 3)

    def reset(self, seed: int) -> None:
        self.coins = np.random.default_rng(seed).integers(0, 2, 3)
        self.moves: list[list[int]] = []

    @property
    def done(self) -> bool:
        return len(self.moves) == self.steps

    def to_act(self) -> list[int]:
        return [] if self.done else [0, 1, 2]

    def observe(self, p: int) -> np.ndarray:
        x = np.zeros(6, np.float32)
        x[p] = x[3 + len(self.moves)] = 1
        x[5] = 2 * self.coins[p] - 1
        return x

    def legal_mask(self, p: int) -> np.ndarray:
        return np.array([True, True, False])

    def step(self, actions) -> None:
        self.moves.append([int(actions[p]) for p in range(3)])

    def rewards(self) -> np.ndarray:
        a, sign = np.array(self.moves), lambda x: 2.0 * x - 1
        r = {"always": lambda: np.ones(3), "later": lambda: np.ones(3), "coin": lambda: sign(self.coins),
             "seat": lambda: np.arange(3) - 1.0, "good": lambda: sign(a[0]), "match": lambda: sign(a[0] == self.coins),
             "first": lambda: sign(a[0] == self.coins), "last": lambda: sign(a[-1] == self.coins),
             "copy": lambda: sign(a[0] == np.roll(a[0], -1)),
             "trap": lambda: 0.5 * (a[0] == 0) - 0.75 * ((a[0] == 0).sum() - (a[0] == 0))}[self.kind]()
        return np.where((a == 2).any(0), 5.0, r).astype(np.float32)

    def scripted(self, name: str):
        return {"one": lambda env, p, rng: 1}[name]


class ManyTiny:
    """The same game through the batched protocol (``rl/vecenv.py``)."""

    scripted_names = Tiny.scripted_names

    def __init__(self, n_envs: int, seed: int = 0, **kw):
        self.envs, self.n_envs = [Tiny(**kw) for _ in range(n_envs)], n_envs
        self.spec = self.envs[0].spec
        for i in range(n_envs):
            self.reset(i, seed + i)

    def reset(self, e: int, seed: int) -> None:
        self.envs[e].reset(seed)

    def to_act(self):
        rows = np.array([(e, p) for e, x in enumerate(self.envs) for p in x.to_act()], np.int64).reshape(-1, 2)
        return rows[:, 0], rows[:, 1]

    def observe_into(self, out, ids, seats) -> None:
        for i, (e, p) in enumerate(zip(ids, seats)):
            out[i] = self.envs[e].observe(p)

    def masks_into(self, out, ids, seats) -> None:
        for i, (e, p) in enumerate(zip(ids, seats)):
            out[i] = self.envs[e].legal_mask(p)

    def step(self, ids, seats, actions):
        for e in np.unique(ids):
            self.envs[e].step(dict(zip(seats[ids == e].tolist(), actions[ids == e].tolist())))
        return np.array([e for e in np.unique(ids) if self.envs[e].done], np.int64)

    def done(self, ids=None):
        return np.array([x.done for x in self.envs])[slice(None) if ids is None else ids]

    def rewards(self, e: int):
        return self.envs[e].rewards()

    def scripted_act(self, name, ids, seats, seed):
        return np.ones(len(ids), np.int64)


@pytest.fixture(params=["one by one", "batched"])
def learn(request, tmp_path, monkeypatch):
    """``learn(kind, ...)`` trains on a game and gives ``ask(seat, coin, step)``: the odds of the
    three actions and the value there."""
    game = types.ModuleType("tabletop_rl.games.tiny")
    game.ENV_FACTORY, game.VEC_ENV_FACTORY = Tiny, ManyTiny
    monkeypatch.setitem(sys.modules, game.__name__, game)

    def run(kind: str, iters: int = 40, **kw):
        cfg = dict(game="tiny", env_kwargs={"kind": kind}, vec_env="on" if request.param == "batched" else "off", workers=0,
                   envs_per_worker=64, games_per_iter=128, hidden=[32], minibatch=128, lr=5e-3, device="cpu", ckpt_every=0,
                   seed=1, p_self=1.0, p_frozen=0.0, p_scripted=0.0, ent_coef=0.0)
        trainer = Trainer(TrainConfig.from_dict(cfg | kw), tmp_path / "run")
        trainer.run(iters=iters, log=None)
        params = trainer.model.numpy_params()

        def ask(seat: int, coin: int, step: int = 0):
            env = Tiny(kind)
            env.reset(0)
            env.coins[seat], env.moves = coin, [[0, 0, 0]] * step
            logits, value = forward(params, env.observe(seat)[None], env.legal_mask(seat)[None])
            odds = np.exp(logits[0] - logits[0].max())
            return odds / odds.sum(), float(value[0])
        return ask
    return run


PLACES = [(seat, coin) for seat in range(3) for coin in range(2)]


def test_a_constant_reward(learn):
    ask = learn("always")
    assert all(ask(*x)[1] == pytest.approx(1, abs=0.2) for x in PLACES)


def test_the_value_depends_on_what_is_seen(learn):
    ask = learn("coin")
    assert all(ask(s, c)[1] == pytest.approx(2 * c - 1, abs=0.2) for s, c in PLACES)


def test_each_seat_gets_its_own_reward(learn):
    ask = learn("seat")
    assert all(ask(s, c)[1] == pytest.approx(s - 1, abs=0.2) for s, c in PLACES)


@pytest.mark.parametrize("lam", [0.0, 0.95])
def test_a_later_reward_is_worth_less(learn, lam):
    ask = learn("later", iters=60, gamma=0.5, lam=lam)
    assert all(ask(*x, 1)[1] == pytest.approx(1, abs=0.2) and ask(*x, 0)[1] == pytest.approx(0.5, abs=0.2) for x in PLACES)


def test_the_better_action_is_found(learn):
    ask = learn("good")
    for x in PLACES:
        odds, value = ask(*x)
        assert odds[1] > 0.95 and odds[2] == 0 and value == pytest.approx(1, abs=0.15)


@pytest.mark.parametrize("kind,step", [("match", 0), ("first", 0), ("last", 1)])
def test_the_right_action_depends_on_what_is_seen(learn, kind, step):
    ask = learn(kind)
    for s, c in PLACES:
        odds, value = ask(s, c, step)
        assert odds[c] > 0.95 and value == pytest.approx(1, abs=0.15)


def test_the_best_answer_to_a_bot(learn):
    # nothing is learned from the bot's own moves, and the seat it answers to is the right one
    ask = learn("copy", p_self=0.0, p_scripted=1.0, min_opp_seats=2, max_opp_seats=2, games_per_iter=384)
    for x in PLACES:
        odds, value = ask(*x)
        assert odds[1] > 0.95 and value == pytest.approx(1, abs=0.15)


def test_each_seat_plays_for_itself(learn):
    # all three would do better with the second action, but nobody's own best move is that
    ask = learn("trap")
    for x in PLACES:
        odds, value = ask(*x)
        assert odds[0] > 0.95 and value == pytest.approx(-1, abs=0.15)


def test_the_entropy_bonus_has_its_known_optimum(learn):
    # PPO divides advantages by their spread, 2 * sqrt(p * q) here with p and q the odds of the two
    # actions, so with a bonus of b the odds settle where log(p / q) = 1 / (b * sqrt(p * q))
    ask = learn("good", ent_coef=2.0, lr=2e-3, games_per_iter=512, minibatch=1024)
    for x in PLACES:
        assert ask(*x)[0][1] == pytest.approx(0.764, abs=0.05)


def test_one_round_of_learning_moves_only_so_far(learn):
    # however often the same games are learned from, odds that start at 1/2 stop at 1/2 * (1 + clip)
    ask = learn("good", iters=1, epochs=800, clip=0.2, vf_coef=0.0, lr=1e-4, games_per_iter=512, minibatch=2048)
    for x in PLACES:
        assert ask(*x)[0][1] == pytest.approx(0.6, abs=0.05)


# ------------------------------------------------------------------ Azul and Patchwork
# Their trainers learn from what a search found. Made-up findings for made-up positions, on
# which a network of any size must end up at exactly the policy and the mix of values asked for.
MIX = 0.25
RESULT = np.array([1, -1, 0.5, 0, -0.5, 1], np.float32)
VALUE = np.array([-1, 0.6, 0.5, 0.8, 0, -0.2], np.float32)


def odds_over(rng, n: int, size: int, some: int) -> np.ndarray:
    """``n`` rows of odds over ``some`` of ``size`` actions."""
    out = np.zeros((n, size), np.float32)
    for row in out:
        row[rng.choice(size, some, replace=False)] = rng.dirichlet(np.full(some, 2.0))
    return out


def softmax(x: np.ndarray) -> np.ndarray:
    e = np.exp(x - x.max())
    return e / e.sum()


@pytest.mark.parametrize("players", [2, 3])
def test_azul_learns_what_the_search_found(tmp_path, monkeypatch, players):
    pytest.importorskip("azul_core")
    from tabletop_rl.games.azul import train
    from tabletop_rl.games.azul.env import AzulEnv
    spec, rng, n = AzulEnv(n_players=players).spec, np.random.default_rng(0), len(RESULT)
    policy = odds_over(rng, n, spec.action_dim, 3)
    mask = policy > 0
    mask[:, :2] = True                                     # allowed, but the search never wants them
    searched = np.array([True, True, True, True, False, False])
    policy[~searched], mask[5] = 0, False                  # a quick move, and a position between two rounds
    # every seat's number is another one
    seats = 1 if players == 2 else players
    value, result = (np.stack([np.roll(x, k) for k in range(seats)], 1) for x in (VALUE, RESULT))
    found = {"obs": rng.integers(0, 2, (n, spec.obs_dim)).astype(np.float32), "mask": mask, "policy": policy,
             "searched": searched, "value": value, "result": result}

    class Net:
        def selfplay(self, *_):
            return {k: np.tile(x, (50, 1) if x.ndim == 2 else 50) for k, x in found.items()} | {"rounds": 1, "points": 1}
    monkeypatch.setattr(train, "rust_net", lambda params: Net())
    for lr in ("0", "3e-3", "3e-4"):                       # looks first; learns; settles with small steps
        train.main(["--run-dir", str(tmp_path), "--players", str(players), "--hidden", "32", "--minutes", "1e-4", "--mix", str(MIX),
                    "--minibatch", "64", "--reuse", "100", "--lr", lr, "--threads", "1", "--eval-every", "1000"])
    # at first it finds all that is allowed about equally good: that is this far from the odds asked for
    far = [np.sum(x[x > 0] * np.log(x[x > 0] * m.sum())) for x, m in zip(policy[searched], mask[searched])]
    first = json.loads((tmp_path / "metrics.jsonl").read_text().splitlines()[0])
    assert first["policy_gap"] == pytest.approx(np.mean(far), abs=0.1)
    logits, _ = forward(load_npz(tmp_path / "latest.npz")[0], found["obs"], mask | ~mask.any(1, keepdims=True))
    for i in np.flatnonzero(searched):
        assert softmax(logits[i]) == pytest.approx(policy[i], abs=0.05)
    net = train.make_net(spec, [32])
    net.load_state_dict(torch.load(tmp_path / "latest.pt", weights_only=False)["model"])
    says = net(torch.from_numpy(found["obs"]), torch.ones(n, spec.action_dim, dtype=torch.bool))[1].detach().numpy()
    assert says.reshape(n, seats) == pytest.approx(MIX * result + (1 - MIX) * value, abs=0.1)


def test_patchwork_learns_what_the_search_found(tmp_path, monkeypatch):
    lc = pytest.importorskip("patchwork_core")
    from tabletop_rl.games.patchwork import train
    rng, n, first = np.random.default_rng(0), len(RESULT), lc.FIRST_PLACE
    # rows 0 and 1 choose a patch; 2 and 3 a place for it, among 4 and 3; 4 and 5 had only a quick search
    choice_policy = odds_over(rng, n, first, 2)
    choice_policy[2:] = 0
    choices = choice_policy > 0
    choices[:2, 0] = True
    of = np.array([2, 2, 2, 2, 3, 3, 3])
    place_policy = np.array([0.5, 0.3, 0.2, 0, 0.1, 0.1, 0.8], np.float32)
    places = rng.integers(0, 2, (7, lc.HEAD_DIM - first)).astype(np.float32)
    obs = rng.integers(0, 2, (n, lc.OBS_DIM)).astype(np.float32)
    circle = train.PatchworkEnv.obs_layout["circle"]       # which patch lies where: one for each place
    obs[:, circle] = np.stack([rng.permutation(np.eye(lc.PATCHES)).ravel() for _ in range(n)])
    drawn = {"obs": obs, "choices": choices, "choice_policy": choice_policy,
             "places": places, "of": of, "place_policy": place_policy, "value": VALUE, "result": RESULT}

    class Memory:
        def __init__(self, most):
            pass

        def __len__(self):
            return 10 ** 9

        def draw(self, n, seed):
            return drawn

    class Net:
        def selfplay(self, *_):
            return {"rows": 64, "surprise": 0} | dict.fromkeys(("points", "open", "starts", "squares"), 1)
    # a new network finds all that is allowed equally good: how far that is from the odds is a sum
    far = sum((x * np.log(x * len(x))).sum() for x in (choice_policy[0][choices[0]] + 1e-12, choice_policy[1][choices[1]] + 1e-12,
                                                       place_policy[:4] + 1e-12, place_policy[4:]))
    assert float(train.losses(train.make_net([8]), drawn, MIX)[0].detach()) == pytest.approx(far / 4, abs=1e-5)
    monkeypatch.setattr(train, "_lc", types.SimpleNamespace(**{k: getattr(lc, k) for k in dir(lc) if k[0] != "_"} | {"Memory": Memory}))
    monkeypatch.setattr(train, "rust_net", lambda params: Net())
    for lr in ("3e-3", "3e-4"):                            # then goes on with small steps, to settle
        train.main(["--run-dir", str(tmp_path), "--hidden", "32", "--minutes", "1e-4", "--mix", str(MIX), "--minibatch", "64",
                    "--reuse", "400", "--lr", lr, "--average", "0.9", "--threads", "1", "--eval-every", "1000"])
    head, says = forward(load_npz(tmp_path / "latest.npz")[0], drawn["obs"], np.ones((n, lc.HEAD_DIM), bool))
    for i in (0, 1):
        assert softmax(head[i, :first][choices[i]]) == pytest.approx(choice_policy[i][choices[i]], abs=0.05)
    for i in (2, 3):
        assert softmax(places[of == i] @ head[i, first:]) == pytest.approx(place_policy[of == i], abs=0.05)
    assert says == pytest.approx(MIX * RESULT + (1 - MIX) * VALUE, abs=0.1)


def replayed(game: str, seed: int, moves, **kw):
    from tabletop_rl.rl.env import make_env
    env = make_env(game, **kw)
    env.reset(seed)
    for p, a in moves:
        env.step({p: a})
    return env


def planned(game: str, seed: int, **kw) -> list[tuple[int, int]]:
    """The moves of a game between the scripted planners."""
    env, rng, moves = replayed(game, seed, [], **kw), random.Random(seed), []
    act = env.scripted("planner")
    while not env.done:
        p, = env.to_act()
        moves.append((p, act(env, p, rng)))
        env.step(dict(moves[-1:]))
    return moves


def network(dims: list[int], head: int, values: int) -> dict:
    """Any network, for the engines to play with."""
    rng = np.random.default_rng(0)
    f = lambda i, o: (rng.normal(0, i ** -0.5, (i, o)).astype(np.float32), rng.normal(0, 0.1, o).astype(np.float32))  # noqa: E731
    return {"trunk": [f(*x) for x in zip(dims, dims[1:])], "pi": f(dims[-1], head), "v": f(dims[-1], values)}


def engine(game: str, players: int):
    if game == "azul":
        pytest.importorskip("azul_core")
        from tabletop_rl.games.azul.env import AzulEnv
        from tabletop_rl.games.azul.lookahead import rust_net
        spec = AzulEnv(n_players=players).spec
        return rust_net(network([spec.obs_dim, 16, 16], spec.action_dim, 1 if players == 2 else players)), {"n_players": players}
    lc = pytest.importorskip("patchwork_core")
    from tabletop_rl.games.patchwork.agent import rust_net
    return rust_net(network([lc.OBS_DIM, 16, 16], lc.HEAD_DIM, 1)), {}


@pytest.mark.parametrize("game,players", [("azul", 2), ("azul", 3), ("azul", 4), ("patchwork", 2)])
def test_the_search_knows_how_a_last_move_ends(game, players):
    net, kw = engine(game, players)
    checked = certain = 0
    for seed in range(40):
        moves = planned(game, seed, **kw)
        env = replayed(game, seed, moves[:-1], **kw)
        p, = env.to_act()
        ends = {}
        for a in np.flatnonzero(env.legal_mask(p)).tolist():
            after = replayed(game, seed, [*moves[:-1], (p, a)], **kw)
            if after.done:
                ends[a] = float(after.rewards()[p])
        action, found, value, _ = net.search(env.game, 400, seed=1, top=1000)
        for a, _, result in found:
            if a in ends and result is not None:
                assert result == pytest.approx(ends[a], abs=1e-4)
                checked += 1
        if len(ends) == len(found) > 1:                     # the game ends whatever is played
            certain += 1
            assert min(ends.values()) - 1e-3 <= value <= max(ends.values()) + 1e-3
            assert ends[action] > max(ends.values()) - 0.1   # near ties go by the network's taste too
    assert checked > 20


@pytest.mark.parametrize("players", [2, 3, 4])
def test_azul_results_go_to_the_right_seats(players):
    net, _ = engine("azul", players)
    from tabletop_rl.games.azul.env import AzulEnv
    at = AzulEnv(n_players=players).obs_layout
    who = ["me", *(f"other{i}" for i in range(1, players))]
    seen, last = 0, []
    for seed in range(300 if players == 2 else 60):
        d = net.selfplay(1, 8, 4, 0.5, seed, 1)
        # everyone's points at the last move, the round's and the bonuses counted: only the mover's still change
        x = d["obs"][-1]
        points = [50 * x[at[f"{w}.points"]][3] + sum(b * (x[at[f"{w}.{k}"]] > 0.99).sum()
                                                     for k, b in (("rows", 2), ("columns", 7), ("colors", 10))) for w in who]
        result = d["result"][-1] if players > 2 else np.array([d["result"][-1, 0], -d["result"][-1, 0]])
        for i in range(players):
            for j in range(players):
                if points[i] > points[j] + (0.5 if i and j else 20):
                    seen += 1
                    assert result[i] > result[j]
        last.append((d["value"][-1], d["result"][-1]))
        # all of a game's positions have one result, seen from the seat to move
        ends = np.sort(d["result"], 1) if players > 2 else np.abs(d["result"])
        assert np.allclose(ends, ends[0])
    assert seen > 5
    # one move from the end the search finds each seat what it then gets, nearly always
    value, result = np.array(last).transpose(1, 2, 0)
    assert all(np.corrcoef(v, r)[0, 1] > 0.5 for v, r in zip(value, result))


def test_patchwork_results_go_to_the_right_seats():
    lc = pytest.importorskip("patchwork_core")
    from tabletop_rl.games.patchwork.env import PatchworkEnv
    net, _ = engine("patchwork", 2)
    at, memory = PatchworkEnv.obs_layout, lc.Memory(100_000)
    net.selfplay(memory, 60, 8, 4, 0.5, 1, 1)
    d = memory.draw(4000, 1)
    part = lambda k: d["obs"][:, at[k]]  # noqa: E731
    # points as they stand: buttons, less two for each open space
    points = [40 * part(k)[:, 1] - 2 * (81 - part(f"{q}_quilt").sum(1)) for k, q in (("me", "my"), ("other", "other"))]
    late = np.minimum(part("me")[:, 0], part("other")[:, 0]) > 0.9
    lead = points[0] - points[1]
    clear = late & (np.abs(lead) > 25)
    assert clear.sum() > 50 and (np.sign(d["result"]) == np.sign(lead))[clear].all()


# ------------------------------------------------------------------ Carcassonne
def places_of(scores: list[int]) -> list[float]:
    from tabletop_rl.rl.env import placement_rewards
    return placement_rewards(scores).tolist()


def margins_of(scores: list[int]) -> list[float]:
    return [float(np.clip((s - max(scores[:p] + scores[p + 1:])) / 50, -1, 1)) for p, s in enumerate(scores)]


@pytest.mark.parametrize("players", [2, 3, 5])
@pytest.mark.parametrize("lam", [None, 0.0, 0.5, 1.0])
def test_carcassonne_targets(players, lam):
    """A network that finds every position worth the same makes every target a known number."""
    tc = pytest.importorskip("carcassonne_core")
    says = (0.25, -0.125)
    dims = [(tc.TOKEN_DIM, 4), (4, 4), (tc.PLACE_DIM, 4), (4, 4), (tc.GLOBAL_DIM + 8, 4), (4, 4), (4, 2)]
    layers = [(np.zeros(d, np.float32), np.zeros(d[1], np.float32)) for d in dims]
    layers[-1][1][:] = says
    who, kw = ("planner", {}) if lam is None else (tc.Net(layers), {"explore": 0.0, "lam": lam})      # a bot has no opinion
    for seed in range(4):
        (*_, y), _, _, (scores,) = tc.lessons(who, 1, seed, players, **kw)
        n, at = len(y), 0
        for p, end in enumerate(zip(places_of(scores), margins_of(scores))):
            turns = (n - p + players - 1) // players
            later = np.arange(turns)[::-1, None] if lam is not None else np.zeros((turns, 1))
            want = says + (1.0 if lam is None else lam) ** later * (np.array(end) - says)
            # the last turn comes first
            assert y[at:at + turns] == pytest.approx(want[::-1], abs=1e-5)
            at += turns
        assert at == n


def test_carcassonne_learns_what_positions_are_worth(tmp_path, monkeypatch):
    tc = pytest.importorskip("carcassonne_core")
    from tabletop_rl.games.carcassonne import train

    def lessons(who, games, seed, *_, **kw):
        """Worth: the features less the empty places, of which every position has some; and the first global number."""
        rng, n = np.random.default_rng(seed), 4000
        count = rng.integers(0, 6, (2, n))
        glob = rng.integers(0, 2, (n, tc.GLOBAL_DIM)).astype(np.float32)
        items = [np.ones((c.sum(), d), np.float32) for c, d in zip(count, (tc.TOKEN_DIM, tc.PLACE_DIM))]
        y = np.stack([0.2 * (count[0] - count[1]), 0.5 * glob[:, 0]], 1).astype(np.float32)
        return (glob, items[0], count[0], items[1], count[1], y), None, [], [[10] * 3]
    monkeypatch.setattr(train.tc, "lessons", lessons)
    monkeypatch.setattr(train, "strength", lambda *a, **kw: {"first": 0.0})
    run = train.Run(tmp_path, train.Config(token=16, place=16, head=(32, 16), batch=256, start_games=1, games=1, threads=1, lr=3e-3,
                                           average=0.9, keep=2), resume=False)
    for _ in range(3):
        run.round()
    run.learn(4)
    zeros = lambda k: torch.zeros(k, dtype=torch.long)  # noqa: E731
    for a, b, g in [(0, 0, 0), (5, 0, 1), (0, 5, 0), (3, 1, 1), (2, 4, 0)]:
        glob = torch.full((1, tc.GLOBAL_DIM), 0.5)
        glob[0, 0] = g
        out = run.mean(glob, torch.ones(a, tc.TOKEN_DIM), zeros(a), torch.ones(b, tc.PLACE_DIM), zeros(b))[0]
        assert out.tolist() == pytest.approx([0.2 * (a - b), 0.5 * g], abs=0.1)


def test_carcassonne_compares_moves_by_their_differences():
    tc = pytest.importorskip("carcassonne_core")
    from tabletop_rl.games.carcassonne.train import Config, Games, Values, compare
    sizes, rng = [2, 4, 3], np.random.default_rng(0)
    net = Values(Config(token=4, place=4, head=(4, 4)))        # starts out saying 0 to everything
    y = np.repeat(rng.normal(size=(3, 2)), sizes, 0).astype(np.float32)      # a future's luck, the same for all its moves
    rows = lambda y: (np.zeros((9, tc.GLOBAL_DIM), np.float32), np.ones((9, tc.TOKEN_DIM), np.float32), np.ones(9, int),  # noqa: E731
                      np.ones((9, tc.PLACE_DIM), np.float32), np.ones(9, int), y)
    picks = np.array([2, 0, 1, 1])
    assert compare(net, Games(rows(y), rows(y), sizes), picks).tolist() == pytest.approx([0, 0], abs=1e-6)
    y[8, 0] += 3           # one of three moves is better by 3: 2 above their average, the others 1 below
    assert compare(net, Games(rows(y), rows(y), sizes), np.array([2])).tolist() == pytest.approx([(4 + 1 + 1) / 3, 0], abs=1e-5)
    assert compare(net, Games(rows(y), rows(y), sizes), np.array([0, 1])).tolist() == pytest.approx([0, 0], abs=1e-6)


@pytest.mark.parametrize("players", [2, 3])
def test_carcassonne_knows_how_a_last_turn_ends(players):
    tc = pytest.importorskip("carcassonne_core")
    rng = np.random.default_rng(0)
    dims = [(tc.TOKEN_DIM, 4), (4, 4), (tc.PLACE_DIM, 4), (4, 4), (tc.GLOBAL_DIM + 8, 4), (4, 4), (4, 2)]
    net = tc.Net([(rng.normal(0, 0.3, d).astype(np.float32), np.zeros(d[1], np.float32)) for d in dims])
    checked = 0
    for seed in range(3):
        moves = planned("carcassonne", seed, n_players=players)
        cut = len(moves) - 1
        while moves[cut - 1][0] == moves[-1][0]:            # laying the tile and what follows is one turn
            cut -= 1
        env = replayed("carcassonne", seed, moves[:cut], n_players=players)
        p, = env.to_act()

        def best(more):
            after = replayed("carcassonne", seed, [*moves[:cut], *more], n_players=players)
            if after.done:
                scores = [s["total"] for s in after.game.scores()]
                return places_of(scores)[p] + 0.3 * margins_of(scores)[p]
            return max(best([*more, (p, a)]) for a in after.game.legal())
        for a, value, _ in net.think(env.game):
            assert value == pytest.approx(best([(p, a)]), abs=1e-4)
            checked += 1
    assert checked > 5
