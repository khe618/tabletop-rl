#!/bin/bash
# Runs on the server as /srv/tabletop-rl/deploy.sh. That is a copy of this file,
# so a push can't change what the deploy key runs. Any failure exits non-zero.
set -euo pipefail

COMPOSE="docker compose -p tabletop-rl -f /srv/tabletop-rl/repo/deploy/docker-compose.yml"
IMAGE=tabletop-rl-site   # the `image:` name in docker-compose.yml

git -C /srv/tabletop-rl/repo pull --ff-only

# Build before stopping anything. Low priority: the build shares one CPU with
# the sites that are running.
docker tag "$IMAGE:latest" "$IMAGE:previous" 2>/dev/null || true
nice -n 10 $COMPOSE build
$COMPOSE up -d --no-build

for _ in $(seq 1 45); do
  if curl -fsS --max-time 5 http://127.0.0.1:3200/robots.txt >/dev/null 2>&1; then
    docker image prune -f >/dev/null || true   # untagged only: :previous stays
    echo "deployed $(git -C /srv/tabletop-rl/repo rev-parse --short HEAD)"
    exit 0
  fi
  sleep 2
done

echo "the site did not answer within 90 s" >&2
$COMPOSE logs --tail=50 site >&2 || true
if docker image inspect "$IMAGE:previous" >/dev/null 2>&1; then
  docker tag "$IMAGE:previous" "$IMAGE:latest"
  $COMPOSE up -d --no-build >&2 || true
  echo "ROLLED BACK to the previous image. The checkout is still on the new commit: revert it and push." >&2
fi
exit 1
