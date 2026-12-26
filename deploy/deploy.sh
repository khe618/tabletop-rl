#!/bin/bash
# Runs on the server as /srv/tabletop-rl/deploy.sh. That is a copy of this file,
# so a push can't change what the deploy key runs. Any failure exits non-zero.
# Its output is public in GitHub Actions: don't print the site's logs here.
#
# Deploys the commit it is given (by hand: ./deploy.sh [commit]; over the deploy
# key: the "command" sent, which sshd puts in SSH_ORIGINAL_COMMAND), so that only
# a commit whose container was tested goes live. Without one: the tip of main.
set -euo pipefail

REPO=/srv/tabletop-rl/repo
COMPOSE="docker compose -p tabletop-rl -f $REPO/deploy/docker-compose.yml"
IMAGE=tabletop-rl-site   # the `image:` name in docker-compose.yml

want=${SSH_ORIGINAL_COMMAND:-${1:-}}
git -C "$REPO" fetch -q origin main
[ -n "$want" ] || want=$(git -C "$REPO" rev-parse origin/main)
if ! [[ $want =~ ^[0-9a-f]{40}$ ]] || ! git -C "$REPO" merge-base --is-ancestor "$want" origin/main; then
  echo "not a full commit id on main" >&2
  exit 1
fi
have=$(git -C "$REPO" rev-parse HEAD)
if [ "$want" != "$have" ] && git -C "$REPO" merge-base --is-ancestor "$want" "$have"; then
  echo "nothing to do: the server already has ${have:0:7}, which is newer than ${want:0:7}"
  exit 0
fi
git -C "$REPO" merge -q --ff-only "$want"

# Build before stopping anything.
docker tag "$IMAGE:latest" "$IMAGE:previous" 2>/dev/null || true
$COMPOSE build
$COMPOSE up -d --no-build

for _ in $(seq 1 45); do
  if curl -fsS --max-time 5 http://127.0.0.1:3200/robots.txt >/dev/null 2>&1; then
    docker image prune -f >/dev/null || true   # untagged only: :previous stays
    echo "deployed ${want:0:7}"
    exit 0
  fi
  sleep 2
done

echo "the site did not answer within 90 s; its log is in /srv/tabletop-rl/failed.log on the server" >&2
$COMPOSE logs --tail=200 site > /srv/tabletop-rl/failed.log 2>&1 || true
if docker image inspect "$IMAGE:previous" >/dev/null 2>&1; then
  docker tag "$IMAGE:previous" "$IMAGE:latest"
  $COMPOSE up -d --no-build >&2 || true
  echo "ROLLED BACK to the previous image. The checkout is still on the new commit: revert it and push." >&2
fi
exit 1
