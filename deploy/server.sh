#!/bin/bash
# What GitHub Actions may do on the server, and nothing else:
#
#   deploy [commit]   build and start a commit of main (default: its tip)
#   status            is the site up, and how much memory and disk is left
#   logs              the site's recent log, without private details
#   failed-log        the same for the last deploy that didn't start
#   restart           restart the site
#
# It runs there as /srv/tabletop-rl/server.sh, a copy of this file, so a push
# can't change what the deploy key runs. sshd puts the command that came with
# the key in SSH_ORIGINAL_COMMAND; by hand: ./server.sh status.
# The output is public in GitHub Actions: show logs only through public_log.py.
set -euo pipefail

HOME_DIR=/srv/tabletop-rl
REPO=$HOME_DIR/repo
COMPOSE="docker compose -p tabletop-rl -f $REPO/deploy/docker-compose.yml"
IMAGE=tabletop-rl-site   # the `image:` name in docker-compose.yml

one_at_a_time() {        # a restart must not land in the middle of a deploy
  exec 9>"$HOME_DIR/lock"
  flock -w 600 9 || { echo "another deploy or restart is still running" >&2; exit 1; }
}

wait_until_up() {
  for _ in $(seq 1 45); do
    if curl -fsS --max-time 5 http://127.0.0.1:3200/robots.txt >/dev/null 2>&1; then return 0; fi
    sleep 2
  done
  return 1
}

deploy() {
  local want=$1 have
  one_at_a_time
  git -C "$REPO" fetch -q origin main
  [ -n "$want" ] || want=$(git -C "$REPO" rev-parse origin/main)
  if ! [[ $want =~ ^[0-9a-f]{40}$ ]] || ! git -C "$REPO" merge-base --is-ancestor "$want" origin/main 2>/dev/null; then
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
  if $COMPOSE up -d --no-build && wait_until_up; then
    docker image prune -f >/dev/null || true   # untagged only: :previous stays
    echo "deployed ${want:0:7}"
    exit 0
  fi

  echo "the new version did not start, or did not answer within 90 s (see failed-log)" >&2
  $COMPOSE logs -t --no-log-prefix --tail=300 site > "$HOME_DIR/failed.log" 2>&1 || true
  if docker image inspect "$IMAGE:previous" >/dev/null 2>&1; then
    docker tag "$IMAGE:previous" "$IMAGE:latest"
    $COMPOSE up -d --no-build >&2 || true
    echo "ROLLED BACK to the previous image. The checkout is still on the new commit: revert it and push." >&2
  fi
  exit 1
}

status() {
  echo "checkout: $(git -C "$REPO" log -1 --format='%h %cs')"
  $COMPOSE ps --format 'site: {{.Status}}'
  docker stats --no-stream --format 'site uses: {{.MemUsage}} memory, {{.CPUPerc}} CPU' "$($COMPOSE ps -q site)" || true
  echo "server memory (MB):"; free -m
  echo "server disk:"; df -h /
  echo "server load:$(uptime | sed 's/.*load average://')"
}

read -r action arg extra <<< "${SSH_ORIGINAL_COMMAND:-$*}" || true
if [ -n "${extra:-}" ] || { [ -n "${arg:-}" ] && [ "$action" != deploy ]; }; then action=; fi
case "${action:-}" in
  deploy) deploy "${arg:-}" ;;
  status) status ;;
  logs) $COMPOSE logs -t --no-log-prefix --tail=300 site 2>&1 | python3 -I "$HOME_DIR/public_log.py" ;;
  failed-log)
    if [ -f "$HOME_DIR/failed.log" ]; then python3 -I "$HOME_DIR/public_log.py" < "$HOME_DIR/failed.log"
    else echo "no deploy has failed to start"; fi ;;
  restart)
    one_at_a_time
    $COMPOSE restart site
    if wait_until_up; then echo "restarted"; else echo "the site did not answer within 90 s" >&2; exit 1; fi ;;
  *) echo "use: deploy [commit] | status | logs | failed-log | restart" >&2; exit 2 ;;
esac
