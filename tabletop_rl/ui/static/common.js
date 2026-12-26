// Small helpers shared by the generic shell modules (replay and play).

import { offerSound } from "./games/sound.js";

export const $ = (id) => document.getElementById(id);

export const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => (
  { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

// A finished game on the replay page. seat: go over that player's game with the bot.
// Without a step a review opens at the first difference, any other replay at the start.
export const replayHref = (path, { step = null, seat = null, auto = false } = {}) =>
  `/watch/game#log=${encodeURIComponent(path)}${step == null ? "" : `&step=${step}`}${seat == null ? "" : `&review=${seat}`}${auto ? "&auto" : ""}`;

// A bot from /api/play/bots in words, and grouped <option>s for a select.
export function botLabel(b) {
  if (b.kind === "agent") return `Self-taught bot ${b.run}${b.file === "latest" ? "" : ` (${b.file})`}`;
  return b.id[0].toUpperCase() + b.id.slice(1).replace(/_/g, " ");
}
export function botOptionsHtml(bots, selected) {
  const only = bots.filter((b) => b.kind === "agent").length === 1;     // then its version says nothing
  return [["Self-taught", bots.filter((b) => b.kind === "agent")], ["Scripted", bots.filter((b) => b.kind !== "agent")]]
    .filter(([, list]) => list.length).map(([group, list]) => `<optgroup label="${group}">${list.map((b) =>
      `<option value="${esc(b.id)}"${b.id === selected ? " selected" : ""}>${esc(only && b.kind === "agent" ? "Self-taught bot" : botLabel(b))}</option>`).join("")}</optgroup>`).join("");
}

// What the site says about each game (/api/games) by name; empty when that fails.
let infos = null;
export const gameInfos = () => (infos ??= fetch("/api/games").then((r) => (r.ok ? r.json() : Promise.reject(new Error(r.statusText))))
  .then((games) => new Map(games.map((g) => [g.name, g]))).catch(() => { infos = null; return new Map(); }));

// "3–7 players", for a game from /api/play/games or a room.
export function playersText({ n_players, player_counts: c = [n_players] }) {
  const last = c[c.length - 1];
  if (c.length < 2) return `${last} players`;
  return `${last - c[0] === c.length - 1 ? `${c[0]}–${last}` : `${c.slice(0, -1).join(", ")} or ${last}`} players`;
}

// Radio buttons "count" for how many play; nothing for a game with one number.
export const countPickerHtml = (counts, n) => (counts.length < 2 ? "" : `<div class="lob-count" role="radiogroup" aria-label="Number of players">
  <span class="lob-count-l" aria-hidden="true">Players</span><span class="lob-seg">${counts.map((k) =>
    `<label><input type="radio" name="count" value="${k}"${k === n ? " checked" : ""} aria-label="${k} players"><span>${k}</span></label>`).join("")}</span></div>`);

// "2 players · about 20 turns each · Rules", under a game's name in the lobby.
export function gameFactsHtml(info, game) {
  const a = info?.about || {};
  return [esc(playersText(game)), a.length && esc(a.length),
    info?.rules && `<a href="${esc(info.rules)}" target="_blank" rel="noopener">Rules</a>`].filter(Boolean).map((x) => `<span>${x}</span>`).join("");
}

// Who sits in a seat.
export const PERSON = `<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="8.2" r="3.7"/><path d="M4.8 19.5c.7-3.7 3.5-5.6 7.2-5.6s6.5 1.9 7.2 5.6"/></svg>`;
export const BOT = `<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="4.5" y="8" width="15" height="11" rx="3"/><path d="M12 8V4.5M9.2 12.8v1.4M14.8 12.8v1.4"/></svg>`;

// Final contract (plugins.py): {players, rows: [{label, values, total?}], placing}.
export function finalTableHtml(f) {
  if (!f || !f.rows?.length) return `<p class="muted">No final scores in this log.</p>`;
  const winner = f.placing?.[0];
  // five columns or more have room for "P1" only; the names are in the list below
  const many = f.players.length > 4;
  const short = (p) => p.split(" ")[0];
  const head = f.players.map((p, i) => `<th class="${i === winner ? "winner" : ""}"${many ? ` title="${esc(p)}"` : ""}>${esc(many ? short(p) : p)}${i === winner ? " 🏆" : ""}</th>`).join("");
  const body = f.rows.map((r) => `<tr class="${r.total ? "total" : ""}"><td>${esc(r.label)}</td>`
    + r.values.map((v, i) => `<td class="${r.total && i === winner ? "winner" : ""}">${esc(v)}</td>`).join("") + "</tr>").join("");
  const order = !f.placing?.length ? "" : many ? `<ol class="final-note">${f.placing.map((i) => `<li>${esc(f.players[i])}</li>`).join("")}</ol>`
    : `<div class="final-note">Placing: ${f.placing.map((i) => esc(short(f.players[i]))).join(" › ")}</div>`;
  return `<div class="final-wrap"><table class="final"><thead><tr><th></th>${head}</tr></thead><tbody>${body}</tbody></table>${order}</div>`;
}

const loaded = new Map();
// The game's renderer module and stylesheet (URLs from the server).
// Two kinds of number about a move, never written alike. Percentages are how often a
// bot plays it. Its cost is EV loss, a decimal: EV is the share of games won (ties
// split), and the loss is how much lower it is than after the best move.
export const evLoss = (x) => (x >= 0.0005 ? `−${x.toFixed(3)}` : "0.000");
export const EV_HELP = "EV is the share of games a player goes on to win. EV loss is how much lower it is than after the best move: −0.100 means one win fewer in every ten games.";

export async function loadGame({ renderer, stylesheet }) {
  if (stylesheet) {
    let link = document.querySelector("link[data-game-css]");
    if (!link) {
      link = document.createElement("link");
      link.rel = "stylesheet";
      link.dataset.gameCss = "";
      document.head.appendChild(link);
    }
    if (link.getAttribute("href") !== stylesheet) link.href = stylesheet;
  }
  if (!loaded.has(renderer)) loaded.set(renderer, await import(renderer));
  if ($("btn-sound")) offerSound($("btn-sound"), loaded.get(renderer).SOUNDS);
  return loaded.get(renderer);
}

// The same files, only fetched: the table then opens at once, whatever else is loading.
export const fetchGame = ({ renderer, stylesheet }) => Promise.allSettled([import(renderer), stylesheet && fetch(stylesheet).then((r) => r.blob())]);

// A short error/notice at the bottom of the screen.
export function toast(msg, kind = "error") {
  const t = document.createElement("div");
  t.className = `toast${kind === "info" ? " info" : ""}`;
  t.setAttribute("role", kind === "info" ? "status" : "alert");
  t.textContent = msg;
  document.body.appendChild(t);
  setTimeout(() => t.remove(), 4500);
}

// ------------------------------------------------------------------ a server that doesn't answer
export const BRIEF = 2500;          // ms: a shorter gap only says "Reconnecting…"
const SLOW = 6000;                  // ms until a request that hangs is explained
const GIVE_UP = 90000;              // ms until one is asked again
const LONG = 120000;                // ms: by now it isn't just a restart

// Whether a request failed because nobody answered (it may have arrived all the same).
export const unreachable = (e) => e.status === undefined || e.status >= 502;

// What people read meanwhile. since: when the trouble began; kept: how long an
// unfinished game is kept ("a week").
export function waitingHtml(since, kept, slow = false) {
  const say = (title, text) => `<div class="notice conn" role="status"><span class="conn-dot" aria-hidden="true"></span><span><b>${title}</b> ${text}</span></div>`;
  if (!navigator.onLine) return say("You're offline.", "Your game is saved. It carries on here when you're back online.");
  const ms = Date.now() - since;
  if (slow) return say("Waiting for the server…", "It may be waking up after a quiet spell, which can take about a minute.");
  if (ms < BRIEF) return `<div class="pill" role="status">Reconnecting…</div>`;
  if (ms < LONG) return say("The server isn't answering.", "It is probably restarting, which takes about a minute. Your game is saved and carries on here by itself.");
  return say("Still no answer from the server.", `This page keeps trying. You can also come back later: your game is kept for ${kept}.`);
}

// fetch() for the play pages: the JSON reply, or an Error with the HTTP status
// (none if nobody answered).
export async function fetchJson(path, headers, body) {
  if (body !== undefined) headers["Content-Type"] = "application/json";
  const stop = new AbortController();
  const timer = setTimeout(() => stop.abort(), GIVE_UP);
  try {
    const res = await fetch(path, body === undefined ? { headers, signal: stop.signal } : {
      method: "POST", headers, body: JSON.stringify(body), signal: stop.signal,
    });
    let data = null;
    try { data = await res.json(); } catch { /* empty body, or a proxy's own page */ }
    if (!res.ok) throw Object.assign(new Error((data && data.detail) || res.statusText || `HTTP ${res.status}`), { status: res.status });
    if (data === null) throw new Error("no answer from the server");
    return data;
  } finally {
    clearTimeout(timer);
  }
}

// Runs ask() until the server answers, whatever the answer. alive(): still
// wanted? tell(since | null, slow): the wait began, goes on, or is over.
// Asking twice must do no harm: a move carries the step it is for.
export async function untilAnswered(ask, { alive, tell }) {
  let since = null;
  for (let wait = 1000; ; wait = Math.min(wait * 1.5, 5000)) {
    const slow = since === null && setTimeout(() => { if (alive()) tell(Date.now(), true); }, SLOW);
    let failed = null, reply;
    try { reply = await ask(since !== null); } catch (e) { failed = e; }
    clearTimeout(slow);
    if (!alive() || !failed || !unreachable(failed)) {
      if (alive()) tell(null);
      if (failed) throw failed;
      return reply;
    }
    since ??= Date.now();
    tell(since);
    await new Promise((done) => {
      const t = setTimeout(go, wait);
      function go() { clearTimeout(t); removeEventListener("online", go); done(); }
      addEventListener("online", go);
    });
    if (!alive()) throw failed;
    tell(since);
  }
}

// After an answer to a move that had to be sent again, or was refused.
export const LOST_MOVE = "Your last move didn't reach the server before it restarted. Please play it again.";

// Shown wherever someone types a name.
export const SAVED_NOTE = "Anyone can watch your game, now or later, and sees the names you enter.";

// The replays to list. A game played as "You" (the name when none is typed) is
// a guest's to anyone else.
export async function fetchLogs() {
  const res = await fetch("/api/logs");
  if (!res.ok) throw new Error(`/api/logs: ${res.status}`);
  const guest = (s) => s && s.replace(/(^| vs |^P\d+ )You(?= vs | · |$)/g, "$1Guest");
  return (await res.json()).map((l) => (l.latest
    ? { ...l, title: guest(l.title), winner: guest(l.winner), players: l.players?.map(guest), review: l.review?.map((p) => ({ ...p, name: guest(p.name) })) } : l));
}

// The game-over dialog over the board. status: {final, log_path};
// newHref/newLabel: the "play again" link; onClose: "look at the table".
// Resolves once the renderer's must-see moment (whenIdle(), e.g. the final
// military summary) is over, including one started by a render that was
// waiting behind it. Renderers without whenIdle resolve at once.
export async function afterMoment(renderer) {
  for (let i = 0; i < 4; i++) {
    let idle;
    try { idle = renderer?.whenIdle?.(); } catch { idle = null; }
    if (!idle) return;
    await Promise.resolve(idle).catch(() => {});
    await new Promise((r) => setTimeout(r, 0));   // a deferred render draws now
  }
}

// seat: the player looking at it, offered a review of their game if it has one.
export function showOverDialog(container, { final, log_path, reviewed }, { seat = null, newHref = "#play", newLabel = "New game", onClose } = {}) {
  container.querySelector(":scope > .play-over")?.remove();
  const winner = final && final.placing?.length ? final.players[final.placing[0]] : null;
  const box = document.createElement("div");
  box.className = "play-over";
  box.setAttribute("role", "dialog");
  box.setAttribute("aria-label", "Game over");
  box.innerHTML = `<div class="over-card">
    <h2>Game over${winner ? `: ${esc(winner.split(" · ")[0])} wins` : ""}</h2>
    ${final ? finalTableHtml(final) : `<p class="muted">No score table.</p>`}
    <div class="over-actions">
      ${log_path ? `<a class="btn primary" href="${esc(replayHref(log_path, { seat: reviewed?.includes(seat) ? seat : null }))}">${reviewed?.includes(seat) ? "Review your game" : "Watch the replay"}</a>` : ""}
      <a class="btn" href="${esc(newHref)}">${esc(newLabel)}</a>
      <button class="btn" data-over-close>Look at the table</button>
    </div></div>`;
  container.appendChild(box);
  box.querySelector("[data-over-close]").addEventListener("click", () => { box.remove(); onClose?.(); });
  box.querySelector(".btn")?.focus({ preventScroll: true });     // a long table starts at its top
  return box;
}

// The drawer's way into a finished game's review (or its replay).
export function reviewLink({ log_path, reviewed }, seat) {
  const mine = reviewed?.includes(seat);
  return `<p class="muted">${mine ? "See each of your moves next to the one the bot would have made." : "See what the bots were thinking at every move."}</p>
    <a class="link-btn" href="${esc(replayHref(log_path, { seat: mine ? seat : null }))}">${mine ? "Review your game" : "Watch the replay"}</a>`;
}
