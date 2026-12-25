# Continuing the Wingspan training on Linux, without a graphics card

This branch continues the best Wingspan bot so far: the one trained by look-ahead
(`tabletop_rl/rl/expert.py`) in the run called "Wingspan 2". Run everything from the
top folder of the repo.

| File in `training/wingspan/` | |
|---|---|
| `lookahead.pt` | Checkpoint of the best bot after 107 look-ahead rounds: network, optimiser state, round count, settings. Training continues from this one. |
| `lookahead.npz` | The same network, for matches. |
| `ordinary.npz` | The bot trained for the same 90 minutes the ordinary way (PPO), from the same start. |
| `three-hour.npz` | The start of both: three hours of ordinary training from nothing. |

## 1. Build the engine

Needs Python 3.12 or newer and a recent stable Rust (`rustup`). These are the steps
`.github/workflows/tests.yml` runs on Ubuntu 24.04.

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install "maturin>=1.5,<2"
maturin build --release --locked --compatibility linux -m rust/wingspan_core/Cargo.toml --out dist
pip install torch==2.6.0 --index-url https://download.pytorch.org/whl/cpu
pip install -e ".[dev,rl]" dist/wingspan_core-*.whl
python -m pytest -q tests/test_wingspan_env.py tests/test_wingspan_engine.py tests/test_search.py
```

## 2. Resume training

The look-ahead trainer has no `--resume` flag (that is `tabletop_rl.rl.train`, the
ordinary trainer). It continues whenever the run folder holds a `latest.pt`, so copy the
checkpoint there first. **Only passing it as `--start` is not the same:** that starts with a
fresh optimiser. `--start` is still required, but is not read once `latest.pt` exists.

```bash
mkdir -p runs/w3 && cp -n training/wingspan/lookahead.pt runs/w3/latest.pt

export OPENBLAS_NUM_THREADS=1
python -u -m tabletop_rl.rl.expert --start training/wingspan/lookahead.pt --run-dir runs/w3 \
  --minutes 30 --games 128 --buffer 32 --threads 4 --keep-buffer \
  --sims 4 --top 4 --eta 10 --horizon 8 --frac 0.5 --lr 1e-4 --seed 1 2>&1 | tee -a runs/w3.log
```

The first line it prints should be `round 108`. Run the same command again to go on.

- `latest.pt` and `latest.npz` are saved after every round, and `ckpt_NNNN.npz` every tenth.
- `--keep-buffer` also saves the recent games (`buffer.npy`, several GB) when the time is up,
  so the next run goes on as if it had never stopped. If a run was cut off, `latest.pt` is
  still good, but `buffer.npy` is older than it: delete `buffer.npy`.
- `runs/` is ignored by git. On a machine that is thrown away afterwards, copy
  `latest.pt` (36 MB) and `latest.npz` (12 MB) somewhere safe.

### What is not exactly as it was

- The recent games of the last run were not kept (several GB, too big for GitHub). The
  network, optimiser and round number continue exactly, but the first rounds learn from
  fewer games until the buffer has filled again.
- The original checkpoint is 149 MB, over GitHub's 100 MB limit, so it is not here.
  `lookahead.pt` is that file without three parts the look-ahead trainer never reads: the
  ordinary trainer's optimiser, old opponents and random state. What remains was
  compared with the original and is identical.
- So `tabletop_rl.rl.train --resume` can't use `lookahead.pt`. To go on in the ordinary way,
  start a new run from its network:
  `python -m tabletop_rl.rl.train --run-dir runs/w3-ordinary --minutes 30 --config FILE.json`
  with the ordinary settings below plus `"init_from": "training/wingspan/lookahead.pt"`.

## 3. Settings used last time

**Look-ahead** (made `lookahead.pt`): 90 minutes in nine 10-minute turns, 107 rounds, 54,784 games.

```
--minutes 10 --games 512 --threads 4 --sims 4 --top 4 --eta 10 --horizon 8 --frac 0.5 --buffer 8 --keep-buffer --lr 1e-4 --seed 1
```

The rest were defaults: `--epochs 2 --plain 1 --minibatch 4096`.

**Ordinary** (made `three-hour.npz`, iteration 436, 892,928 games):

```json
{"game":"wingspan","seed":1,"workers":8,"envs_per_worker":64,"games_per_iter":2048,"hidden":[512],"blocks":3,"lr":3e-4,"minibatch":8192,"collect_parts":8,"eval_every":25,"eval_games":400,"ckpt_every":50}
```

`ordinary.npz` went on from there for 90 minutes with `lr` 1e-4: iteration 635, 407,552 more games.

Both learning rates were chosen in 10-minute tries, 6,000 games each against the start (±1.3 points):
look-ahead 3e-5 won 52.9% and 1e-4 won 53.5%; ordinary 3e-4 won 50.0% and 1e-4 won 53.3%.

That machine had 20 logical processors and a graphics card, which played the simulated games.

## 4. Fewer CPU cores, no graphics card

The trainer uses the CPU by itself when there is no card. What to expect and change:

- **Speed.** Self-play limited to four desktop cores searched about 146 decisions a
  second, against about 930 with the graphics card: six times slower. A look-ahead
  run as long as the last one (90 minutes) would take roughly 9 to 10 hours, and longer on slower
  cloud cores. Only self-play was timed; the learning step was not timed on a CPU.
- **`--games 128`** instead of 512. A round then takes a couple of minutes instead of six or
  more, so less is lost if the machine stops. Learning steps per game stay the same.
- **`--buffer 32`** with it, so that the network still learns from the last 4,096 games.
- **Memory.** Stored games take about 1.1 MB each: 4,096 games are about 4.5 GB, plus about
  0.6 GB for the program. With 8 GB or less, use `--buffer 8` (about 1.1 GB).
- **`--threads`**: the number of cores, up to 4. In the test, four threads were a
  quarter faster than one. `--games` must be a multiple of it.
- **`OMP_NUM_THREADS`** set to the number of cores. Giving PyTorch one thread or four made no difference in the test.
- Keep `--sims`, `--top`, `--eta`, `--horizon`, `--frac` and `--lr`: they are what worked.
- **Ordinary trainer:** `--workers` one less than the cores, `--envs-per-worker 32`.
- **Matches:** `--workers` equal to the cores.

`--games 128 --buffer 32` has not been trained with yet. Compare the bot after the first few hours
with `lookahead.npz` before spending more time on it.

## 5. Comparison matches

Both bots play their likeliest move without look-ahead, on new deals, each deal once from each seat.

```bash
# the new bot against the best one so far, the ordinary one and the start
python -m tabletop_rl.rl.evaluate --agent runs/w3/latest.npz --no-mixed --games 10000 --workers 4 --seed 971000000 \
  --vs ckpt:training/wingspan/lookahead.npz,ckpt:training/wingspan/ordinary.npz,ckpt:training/wingspan/three-hour.npz \
  --out runs/w3/match.json

# against the two scripted bots
python -m tabletop_rl.rl.evaluate --agent runs/w3/latest.npz --no-mixed --games 10000 --workers 4 --seed 972000000 \
  --vs greedy,eggs --out runs/w3/scripted.json
```

50% means equally strong. The 95% error is about ±1 point for 10,000 games and ±0.7 for
20,000. Seeds already used for the results below: 951, 952, 953, 954, 961, 962, 981, 982, 991
and 992 million. Use others, so that a new bot is not judged on the same deals.

## 6. Results so far

Share of games won. "Best" is `lookahead.npz`, "ordinary" is `ordinary.npz`.

| Bot | Against | Won | Games |
|---|---|---|---|
| Best | ordinary, same training time | **51.8%** (±0.7) | 20,000 |
| Best | three-hour bot | 61.4% (±1.0) | 10,000 |
| Best | greedy (scripted) | 83.8% | 10,000 |
| Best | eggs (scripted) | 87.6% | 10,000 |
| Ordinary | three-hour bot | 59.5% (±1.0) | 10,000 |
| Ordinary | greedy | 83.4% | 10,000 |
| Ordinary | eggs | 86.9% | 10,000 |
| Best (54,784 games) | ordinary after 47,104 games | 59.0% (±1.0) | 10,000 |
| Best (54,784 games) | ordinary after 92,160 games | 56.6% (±1.0) | 10,000 |
| Three-hour bot | greedy | 76.4% | 10,000 |
| Three-hour bot | eggs | 81.4% | 10,000 |

Game counts in the "Bot" and "Against" columns are training games after the three-hour bot.

Look-ahead learns much more per game, but each game costs more, so in equal time its lead is small.
There was one run per method, so luck between runs is not measured. In
equal time on a CPU the balance may differ, because ordinary training depends less on the graphics card.
