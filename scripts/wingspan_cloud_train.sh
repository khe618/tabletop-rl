#!/usr/bin/env bash
# Look-ahead training on a machine that may vanish: turns of MINUTES, each followed by a push.
#   scripts/wingspan_cloud_train.sh TURNS [MINUTES]      (touch runs/w3/STOP: end after this turn)
# The newest checkpoint is one commit on top of BASE (the tip when this starts) that every push
# replaces, so the 48 MB files don't pile up in the history.
set -uo pipefail
cd "$(dirname "$0")/.." && . .venv/bin/activate
TURNS=$1 MINUTES=${2:-40} RUN=runs/w3 OUT=training/wingspan/cloud
BRANCH=$(git branch --show-current)
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1    # one PyTorch thread per self-play thread: 100 searches/s against 70
mkdir -p $RUN
[ -e $RUN/latest.pt ] || cp training/wingspan/lookahead.pt $RUN/latest.pt

save() {
  local idx tree commit f base
  # below any earlier checkpoint commit
  base=$(git log -1 --format=%H --invert-grep --grep='^Wingspan checkpoint: round' HEAD)
  idx=$(mktemp -u) && export GIT_INDEX_FILE=$idx
  git read-tree "$base"
  # and the networks scored so far (m*.npz) with their match results
  for f in latest.pt latest.npz metrics.jsonl $(cd $RUN && ls m[0-9]*.npz match_*.json curve_*.json scripted_*.json 2>/dev/null); do
    git update-index --add --cacheinfo "100644,$(git hash-object -w $RUN/$f),$OUT/$f"
  done
  tree=$(git write-tree); unset GIT_INDEX_FILE; rm -f "$idx"
  commit=$(printf 'Wingspan checkpoint: round %s\n\n%s\n%s\n' "$(tail -1 $RUN/metrics.jsonl | python -c 'import json,sys;print(json.loads(sys.stdin.read())["round"])')" \
    'Co-Authored-By: Claude Opus 5.6 <noreply@anthropic.com>' \
    'Claude-Session: https://claude.ai/code/session_01C9hLtNuqSNhRPBATdqFvmG' | git commit-tree "$tree" -p "$base")
  for f in 1 2 3 4; do
    # the lease refuses to replace anything but the last push from here
    git push -q --force-with-lease="$BRANCH:$(git rev-parse -q --verify "refs/remotes/origin/$BRANCH")" \
      origin "$commit:refs/heads/$BRANCH" && { echo "PUSHED $commit"; return; }
    sleep $((2 ** f * 5))
  done
  echo "PUSH FAILED"
}

for t in $(seq "$TURNS"); do
  python -u -m tabletop_rl.rl.expert --start training/wingspan/lookahead.pt --run-dir $RUN \
    --minutes "$MINUTES" --games 128 --buffer 32 --threads 4 --keep-buffer \
    --sims 4 --top 4 --eta 10 --horizon 8 --frac 0.5 --lr 1e-4 --seed 1 || { echo "TRAINER FAILED"; exit 1; }
  save
  [ -e $RUN/STOP ] && { rm $RUN/STOP; break; }
done
echo "LOOP DONE"
