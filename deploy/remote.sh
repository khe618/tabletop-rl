#!/bin/bash
# For GitHub Actions: sends one command to deploy/server.sh on the server.
# Needs DROPLET_HOST, DROPLET_SSH_KEY and DROPLET_KNOWN_HOSTS.
set -euo pipefail
umask 077
mkdir -p ~/.ssh
printf '%s\n' "$DROPLET_SSH_KEY" > ~/.ssh/deploy_key
printf '%s\n' "$DROPLET_KNOWN_HOSTS" > ~/.ssh/known_hosts
ssh -i ~/.ssh/deploy_key -o IdentitiesOnly=yes -o StrictHostKeyChecking=yes \
    -o ConnectTimeout=20 -o ServerAliveInterval=15 -o ServerAliveCountMax=8 \
    "root@${DROPLET_HOST}" "$*"
