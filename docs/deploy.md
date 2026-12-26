# Where the site runs

The site is moving from Render (https://tabletop-rl.onrender.com, `render.yaml`)
to https://tabletoprl.com, on a small server shared with other sites.

- Caddy on the server handles HTTPS, certificates included, and passes requests
  to the container on `127.0.0.1:3200` (`deploy/Caddyfile.snippet`).
- The container may use 320 MB of memory and 0.75 of the one CPU
  (`deploy/docker-compose.yml`), so bots thinking can't starve the other sites.
- A push to `main` builds the container in GitHub Actions, plays a game in it,
  and has the server build and start the same commit
  (`.github/workflows/deploy.yml`). If the new version doesn't answer, the server
  goes back to the last one.
- The database stays on Neon.

On the server:

```
/srv/tabletop-rl/
├── repo/        # a clone of this repository, on main
├── server.sh    # a copy of deploy/server.sh; the only thing the deploy key can run
├── public_log.py   # a copy of deploy/public_log.py
└── site.env     # secrets, readable by root only
```

## Looking after it

The "Server" workflow on GitHub (`.github/workflows/server.yml`) does these
without logging in to the server:

| Action | What it does |
|---|---|
| `status` | Is the site up; its memory and CPU; the server's free memory and disk |
| `logs` | The site's last 300 log lines |
| `failed-log` | The same for the last deploy that didn't start |
| `restart` | Restarts the site |

    gh workflow run server.yml -f action=logs

This repository is public, and so is what the workflow prints. `public_log.py`
therefore shows only when something happened, the site's own messages without
names and links, and where in the code an error arose, never the text of the
error. The full log is on the server:
`docker compose -p tabletop-rl -f /srv/tabletop-rl/repo/deploy/docker-compose.yml logs`.
A new log message in the code stays hidden until `public_log.py` knows it.

After changing `server.sh` or `public_log.py`, copy them to the server again
(the `install` line below); a deploy doesn't.

## Setting it up (once)

1. **Files**, as root on the server:

   ```bash
   mkdir -p /srv/tabletop-rl && cd /srv/tabletop-rl
   git clone https://github.com/khe618/tabletop-rl.git repo
   install -m 755 repo/deploy/server.sh repo/deploy/public_log.py .
   install -m 600 /dev/null site.env
   ./server.sh deploy
   ```

   `site.env` stays empty for now. Without `DATABASE_URL` the new copy keeps its
   games to itself, so it can be tested while the old one is in use.
   **Never run both with the same `DATABASE_URL`:** both would pick up the same
   unfinished games.
2. **DNS**, at Cloudflare: an `A` record for `tabletoprl.com` with the server's
   address and a `CNAME` from `www` to `tabletoprl.com`, both "DNS only", so that
   Caddy can get the certificates.
3. **Caddy**, when the names resolve: back up `/etc/caddy/Caddyfile`, put
   `deploy/Caddyfile.snippet` into it above Snaffle's part (its guide replaces
   everything from its first line to the end), run `caddy validate --config /etc/caddy/Caddyfile`,
   then `systemctl reload caddy`.
4. **Deploys from GitHub:** make a key (`ssh-keygen -t ed25519`), and add its
   public half to the server's `authorized_keys` behind
   `command="/srv/tabletop-rl/server.sh",no-port-forwarding,no-agent-forwarding,no-X11-forwarding,no-pty`.
   Set the repository secrets `DROPLET_HOST`, `DROPLET_SSH_KEY` and
   `DROPLET_KNOWN_HOSTS`, then the repository variable `DEPLOY_SERVER` to `true`.

## Switching over

1. In Google Cloud, add `https://tabletoprl.com/auth/google/callback` to the
   OAuth client's redirect addresses.
2. Put `DATABASE_URL`, `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET` in
   `site.env`, one `NAME=value` per line, without quotes.
3. In Render, set `MOVED_TO` to `https://tabletoprl.com`. That copy restarts,
   lets go of the database and from then on only redirects.
4. Run `docker compose -p tabletop-rl -f /srv/tabletop-rl/repo/deploy/docker-compose.yml up -d`
   on the server, so that the container starts with the secrets.
5. Check that `/api/storage` says the database works, sign in, and play a game
   in a room.
6. Change the address in `examples/play_vs_bot.py` and the README.

People have to sign in again and set their name again, because browsers keep
those per address. Accounts and finished games are in the database.

**Going back:** empty `site.env` and run the command in step 4, then remove
`MOVED_TO` in Render.
