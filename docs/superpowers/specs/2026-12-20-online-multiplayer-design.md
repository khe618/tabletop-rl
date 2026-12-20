# Online multiplayer: design

Status: draft for owner approval (2026-12-20).
Builds on: `2026-12-19-seven-wonders-rl-design.md` §8 (play mode). The hot-seat play mode exists and is live at https://tabletop-rl.onrender.com.

## 1. Goal

Friends play 7 Wonders together, each on their own device, usually a phone, with any empty seats filled by the trained bot. Everything stays game-agnostic: rooms, seats, tokens and live updates live in the generic `tabletop_rl/ui` layer, and the game plugin only renders and validates moves, as it does today.

### Success criteria
1. A host creates a room and shares one link. Two friends open it on their phones, type a name, take a seat, and the three of them finish a full 3-player game, with or without bots. Nobody can see another player's hand.
2. A player who closes the tab or loses signal can reopen the link and get their seat back, mid-game.
3. The table is fully playable on a phone in portrait orientation, about 390 px wide.
4. The existing hot-seat mode and replay still work.

## 2. Owner decisions (2026-12-20)
- **Joining:** by room link plus a typed name. No accounts and no room codes.
- **Persistence:** rooms live in server memory. A room is lost if the free server sleeps (only after about 15 minutes with no traffic) or redeploys. No database.
- **Indexing:** the whole site is indexable under the real game name (the owner accepts the IP risk; the fallback is a reskin).

## 3. Design

### Rooms and seats
- `POST /api/rooms` {game, options} creates a room and returns its id and a host token. The host becomes seat 0 by default.
- The room URL `/#room=<id>` shows the lobby: the seats with their names or "open", a name box with a "Sit here" button, and host-only controls. The host can set a seat to a chosen bot, change the wonders/seed options, remove a player, and start the game.
- Taking a seat returns a **seat token**: a random secret, stored in the browser's `localStorage` under the room id. Every action and every view request sends the token. Reopening the link on the same device finds the token and puts the player back in their seat.
- A lost token (new phone, cleared browser) is recovered by the host using "free this seat", after which the player rejoins. No passwords.
- **Starting:** all seats must be filled by humans or bots. The game then runs on the existing `Session`/`PlayManager` machinery: same rules, same bot moves, same logs.

### Hidden information and security
The site is now public, so two gaps in today's play API are fixed first:

1. **Any player could read any seat's hand.** Today `GET /api/play/{id}/view?seat=s` returns that seat's view to anyone who has the game id. **Fix:** online rooms only serve a seat's view to the holder of that seat's token. Without a token you get the spectator view, which shows public information only, for everyone. Hot-seat games keep their single-device behaviour behind one session token.
2. **Every finished game is listed publicly in replay, including other people's names.** Today `/api/logs` lists every saved game, and replays show all hands. **Fix:** on the hosted site, the replay list shows only the bundled sample games plus the games your browser played (their ids are kept in `localStorage`). A finished game's replay opens from its link, so the people in a room can share it.

Limits for a public site: a maximum number of live rooms (e.g. 50) and players per room, a cap on name length, and a simple per-IP rate limit on room creation. Rooms idle for 2 hours are cleaned up.

### Live updates
- **Transport:** one WebSocket per open tab, `/ws/rooms/<id>?token=`. The server only pushes "changed, version N" and lobby presence (who is connected). The client then fetches its own view over the existing REST endpoints. Hidden-information filtering stays in one place, the per-seat view, and a missed message is harmless because the next fetch catches up.
- **Fallback:** if the WebSocket drops, the client polls every 3 seconds and keeps reconnecting with backoff. Render's free tier supports WebSockets.
- **Presence:** each seat shows connected or away. While waiting, the table says who it is waiting for, for example "Waiting for Ann, Bob".

### Turns and stalls
- **No turn timer in v1.** Simultaneous picks resolve when every human has chosen; bots choose instantly.
- **Stalls:** if a human is away for more than 2 minutes, the host can **replace them with a bot**, which plays the seat from then on. The player can take the seat back later from the lobby if the host frees it. This keeps a game moving when someone leaves.

### Phone layout
- **Board:** below about 720 px the table switches to a vertical layout:
  - your own city and hand at the bottom, as a horizontally scrollable fan of cards that grows when tapped;
  - the two neighbours as compact strips at the top (coins, military, wonder progress, built cards by colour), each expandable to the full city on tap;
  - the age, turn and discard area as a slim bar.
- **Your move:** the action panel (Build / Wonder stage / Discard / payment choices) becomes a bottom sheet.
- Tap targets are at least 44 px. Both replay and play use the same renderer, so replay also works on phones.

### Game-agnostic boundary
- **Generic code** (`tabletop_rl/ui`, under the existing AST boundary tests): rooms, tokens, the WebSocket hub, presence, the lobby UI, and the replay-list filtering.
- **The 7 Wonders plugin:** the phone layout of its board, plus a spectator view, i.e. the public-only view it already builds for non-acting seats.

## 4. Scope

**In:**
- rooms with links, names and seat tokens;
- a lobby with bot seats and host controls;
- WebSocket push with a polling fallback;
- reconnecting to a seat;
- replacing an away player with a bot;
- a spectator view;
- the two security fixes above;
- the phone layout for play and replay;
- tests and a real end-to-end check with three browser tabs (one per player), plus a phone-sized viewport.

**Out (later):**
- accounts, ratings and saved history;
- turn timers;
- chat;
- room codes;
- a database or resuming games after a sleep/redeploy;
- 4–7 players (the engine supports them but the bot is trained only for 3);
- a reskin with original names;
- a landing/about page.

## 5. Risks / open questions
- **Free-tier sleep:** a room is lost if nobody is connected for about 15 minutes. Open WebSockets count as traffic, so this shouldn't happen during play. If it does in practice, the fix is the $7/month plan or keeping state in a database.
- **One server process:** rooms live in one process, so Render must run a single instance, which the free plan does.
- **Bot strength with friends:** the bot is trained against copies of itself and scripted bots, not humans. Friends' games are the first real test.
