# Accounts: sign in with Google

Status: proposed, 2026-12-22

## Goal

A player can sign in with Google so their finished games follow them to any
device and they can see how they are doing. Playing never requires an account.

## In scope

- Sign in and out with Google; no other method, no passwords.
- A "Your games" page (`/me`): the account's games, newest first, with games
  played, games won, and how often their moves matched the bot's.
- Adding the games already in this browser at first sign-in.
- Choosing a display name; deleting the account; a privacy page (`/privacy`).

## Out of scope

Email or other sign-in methods, emails to players, ratings, leaderboards,
friends, public profiles, restoring games in progress, admin tools.

## What we store

Google is asked for the `openid` and `profile` scopes. We use `sub`, an
identifier that is stable and never reused, and the first name, which fills in
the name box of a new account. Names are public, so it is only a suggestion: it
is kept in memory and saved only if the player saves it. The full name and
picture that come with it are ignored, and we never receive an email address. There is therefore no way to contact a player, and a
person who loses their Google account loses access to theirs.

Tables, in the existing database, created at start like `saved_games`:

    users       id bigint identity PK, google_sub text UNIQUE NOT NULL,
                name text NOT NULL, created_at timestamptz
    sessions    token_hash bytea PK, user_id -> users ON DELETE CASCADE,
                expires_at timestamptz
    user_games  user_id -> users ON DELETE CASCADE, path text, seat int NULL,
                players int NULL, place int NULL, agreed int NULL,
                decisions int NULL, played boolean NOT NULL,
                PRIMARY KEY (user_id, path)

`user_games.path` has no foreign key: the game itself is written by the
background queue and may arrive later. `played` is true when the server saw
the account play the game, false when the game was added from a browser's list.
Place and match counts come from the game's `final` and `review` blocks, so
they work for any game that provides them and stay NULL for one that doesn't.

## Sign-in flow

Server-side authorization code flow with PKCE, standard library only.

1. `GET /auth/google?next=/me` makes a random `state`, `nonce` and PKCE
   verifier, puts them in a 10-minute HttpOnly cookie, and redirects to Google.
   `next` must be a path on this site (starts with one `/`, no `//`, no `\`);
   anything else becomes `/me`.
2. `GET /auth/google/callback` checks `state` against the cookie in constant
   time, clears the cookie, and exchanges the code at Google's token endpoint
   over HTTPS. The redirect address is built from `SITE_URL`, never from the
   request's host.
3. The ID token comes straight from Google over verified TLS, so OpenID Connect
   Core 3.1.3.7 lets us rely on that instead of checking its signature. We
   check `iss`, `aud`, `exp` and `nonce`.
4. The user is found by `sub`, or created. A new session token (32 random
   bytes) goes in the cookie; only its SHA-256 is stored.

Session cookie: `__Host-session`, `HttpOnly`, `Secure`, `SameSite=Lax`,
`Path=/`, 90 days. Each sign-in makes a new token. Signing out deletes the row.
`onrender.com` is on the public suffix list, so other Render sites cannot set
or read our cookies.

Every endpoint that changes an account is a POST with a JSON body and requires
the `Origin` header to match `SITE_URL`. Answers about the account are
`Cache-Control: no-store`. Tokens, codes and `sub` are never logged. Sign-in
attempts are limited per address with the existing limiter approach.

Sign-in is offered only when `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`,
`DATABASE_URL` and `SITE_URL` are all set. Otherwise the site is as it is today.

## Linking games to accounts

- **Against the bot:** `POST /api/play/new` with a session cookie links the
  game to the account's seat. With several people on one device, the account
  gets the first person's seat.
- **Rooms:** creating or joining with a session cookie links that seat. A seat
  handed to someone else or to a bot loses the link.
- When the game ends, a `user_games` row is queued beside the game itself, with
  the same retries.
- **From the browser:** at first sign-in the page offers "Add the N games in
  this browser". Finished games are public, so a path proves nothing about who
  played. Added games are therefore marked `played = false`: they are listed in
  that account only and are left out of its numbers. Any future ranking must
  use `played = true` only.

## Names

The first sign-in asks for a display name, through the same `clean_name` rules
as rooms. It is filled in wherever a name is asked for and replaces "You" in
games against the bot, so it is public in the same way typed names are.

New game links stop containing the players' names (`play/<time>_<game>_seed…`),
because a name in a link cannot be removed later. Old links keep working.

## Deleting an account

Deletes the user, sessions and `user_games` rows at once, after a confirmation.
In games with `played = true`, the player's name is replaced with "Guest"; the
games stay public, since others may have played in them. This needs a
`rename(raw, names)` method on game plugins. Links made before this change keep
the name that is in them; the confirmation says so when it applies.

## When things fail

- Database down: playing continues as a guest would; the header shows signed
  out; `/me` says accounts can't be reached. Sessions are cached in memory for
  5 minutes so that ordinary requests don't query the database.
- Google refuses or the person cancels: `/me` says so in a short message, with
  a link back to where they were; nothing is created.

## What the owner does

Create an OAuth client in Google Cloud (web application, redirect address
`https://tabletop-rl.onrender.com/auth/google/callback`), publish the consent
screen, and put the client ID and secret in Render. With `openid` and `profile` only,
Google's full verification isn't required; until the lighter brand check is
done, the consent screen shows the site's address instead of its name.

## Testing

A fake Google token endpoint and the throwaway Postgres already used by
`tests/test_saved.py`. Cases: a full sign-in; wrong or missing state; replayed
callback; wrong `aud`, `iss`, `nonce`; expired token; unsafe `next`; missing or
foreign `Origin`; expired session; sign-out; one account cannot read or change
another's data; linking in solo games and rooms, including a replaced seat;
added games left out of the numbers; deletion and renaming; database down;
nothing offered when unconfigured. Then a real sign-in on the live site.

## Order of work

1. Tables, sessions, sign-in, sign-out, account header, privacy page.
2. Linking games, names, `/me`, adding this browser's games.
3. Deleting an account.

Shipped together: sign-in without deletion should not go live.
