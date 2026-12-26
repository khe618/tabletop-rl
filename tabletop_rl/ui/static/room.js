// Online rooms for the generic shell: one game shared by link, each player on
// their own device. Knows nothing about any game: the server runs it and
// sends this browser its own seat's view (or the public spectator view); the
// game's renderer draws it with renderPlay(container, view, ctx, {seat,
// onAct, locked}), where seat is null for a spectator.
//
// "#room=<id>" shows the lobby (seats, host controls, Start) and then the
// table. The secrets the server hands out (seat token, host token) live in
// localStorage under "room.<id>" = {seat, seat_token, host_token}, so
// reopening the link in the same browser puts the player back in their
// seat. Tokens travel in headers (X-Seat-Token / X-Host-Token), never in a
// URL; the WebSocket gets the seat token in its first message
// ({type: "auth", token}).
//
// Live updates: a WebSocket (/ws/rooms/<id>) pushes {type: "state",
// version, state, seats: [presence]}. A new version means "refetch": the
// room (GET /api/rooms/<id>) and, in a game, this seat's view. While the
// socket is down the page polls every 3 s and reconnects with backoff
// (1 s doubling to 15 s), showing a "Reconnecting…" pill.

import { $, afterMoment, BOT, botOptionsHtml, BRIEF, countPickerHtml, esc, fetchJson, finalTableHtml, gameFactsHtml, gameInfos, loadGame, LOST_MOVE, PERSON, reviewLink, SAVED_NOTE, showOverDialog, toast, untilAnswered, waitingHtml } from "./common.js";
import { canReview, played } from "./python.js";
import { accountName } from "./account.js";
let signedInAs = "";
accountName().then((name) => { signedInAs = name; });

const KEY = (id) => `room.${id}`;
const NAME_KEY = "room.name";
const AWAY_REPLACE = 120;   // seconds away before the host may hand a seat to a bot (server rule)
const POLL_MS = 3000;
const PING_MS = 30000;
const WS_MIN = 1000;
const WS_MAX = 15000;

// ------------------------------------------------------------------ storage
export function roomName() {
  try { return localStorage.getItem(NAME_KEY) || ""; } catch { return ""; }
}
function saveName(name) {
  try { localStorage.setItem(NAME_KEY, name); } catch { /* ignore */ }
}
// this page's copy of every room's credentials: storage may be blocked or
// fail, which should only cost recovery after a reload, not the seat itself
const memCreds = new Map();
function loadCreds(id) {
  if (memCreds.has(id)) return { ...memCreds.get(id) };
  try {
    const v = JSON.parse(localStorage.getItem(KEY(id)) || "null");
    return v && typeof v === "object" ? v : {};
  } catch { return {}; }
}
function saveCreds(id, c) {
  const keep = {};
  for (const k of ["seat", "seat_token", "host_token"]) if (c[k] !== undefined && c[k] !== null) keep[k] = c[k];
  memCreds.set(id, { ...keep });
  try {
    if (Object.keys(keep).length) localStorage.setItem(KEY(id), JSON.stringify(keep));
    else localStorage.removeItem(KEY(id));
  } catch { /* ignore */ }
}

function api(path, { body, seat, host } = {}) {
  const headers = {};
  if (seat) headers["X-Seat-Token"] = seat;
  if (host) headers["X-Host-Token"] = host;
  return fetchJson(path, headers, body);
}

// A new room with this browser as host; returns its id. seats: {kind: "you" | "bot" | "open", bot?} each.
export async function createRoom(game, name, options, seats) {
  const d = await api("/api/rooms", { body: { game, name, options, seats } });
  saveName(name);
  saveCreds(d.room.id, { seat: d.seat, seat_token: d.seat_token, host_token: d.host_token });
  return d.room.id;
}

// ------------------------------------------------------------------ state
let shell = null;   // hooks into the shell: enterRoom(), setRulesGame(game)
let gen = 0;        // bumped on every open/leave: late async results of an old room are dropped
const fresh = () => ({
  active: false, id: null, creds: {}, room: null, at: 0, bots: null, botsFor: 0,
  ws: null, wsDelay: WS_MIN, wsTimer: null, pollTimer: null, pingTimer: null, tickTimer: null,
  down: false, downAt: 0, stuck: null, briefTimer: null, syncing: false, again: false, gone: false,
  mode: null,          // what the board shows: "lobby" | "game" | "gone"
  renderer: null, ctx: null, ctxKey: "", view: null, viewVersion: null, answered: null,
  busy: false, overDismissed: false, overWaiting: false,
  confirm: null,       // seat whose "remove / free" is awaiting its confirm click
  floatHtml: "",
});
let R = fresh();
const PAGE_TITLE = document.title;

export function initRoom(hooks) { shell = hooks; }
export const inRoom = () => R.active;

const rid = () => encodeURIComponent(R.id);
// an opened seat has no room name, but the game still knows who played it
const seatName = (p) => R.room?.seats[p]?.name || R.view?.status?.seats?.[p]?.name || `P${p + 1}`;

function awaySeconds(s) {
  if (s.kind !== "human" || s.connected || s.away_seconds == null) return null;
  return s.away_seconds + Math.floor((Date.now() - R.at) / 1000);
}
const fmtAway = (sec) => (sec < 60 ? `${sec} s` : `${Math.floor(sec / 60)} min`);

function stopLive() {
  clearTimeout(R.wsTimer);
  clearInterval(R.pollTimer);
  clearInterval(R.pingTimer);
  clearInterval(R.tickTimer);
  clearTimeout(R.retryTimer);
  clearTimeout(R.briefTimer);
  R.wsTimer = R.pollTimer = R.pingTimer = R.tickTimer = null;
  if (R.ws) {
    const ws = R.ws;
    R.ws = null;
    ws.onopen = ws.onmessage = ws.onclose = ws.onerror = null;
    try { ws.close(); } catch { /* ignore */ }
  }
}

export function leaveRoom() {
  if (!R.active) return;
  gen++;
  stopLive();
  R = fresh();
  document.title = PAGE_TITLE;
  document.body.classList.remove("mode-play", "mode-setup", "mode-room", "play-busy");
  if ($("room-section")) $("room-section").hidden = true;
  if ($("room-players")) $("room-players").innerHTML = "";
  const f = $("room-float");
  if (f) { f.hidden = true; f.innerHTML = ""; }
}

export async function openRoom(id) {
  if (R.active && R.id === id && !R.gone) return;
  leaveRoom();
  gen++;
  R = fresh();
  R.active = true;
  R.id = id;
  R.creds = loadCreds(id);
  document.body.classList.add("mode-play", "mode-room");
  shell.enterRoom();
  $("step-title").textContent = "Room";
  $("log-meta").textContent = "Loading room…";
  $("board").innerHTML = `<p class="muted">Loading room…</p>`;
  setDrawer({});
  const g = gen;   // captured before awaiting: leaving / reopening meanwhile bumps it
  const ok = await sync();
  if (!ok || g !== gen || !R.active || R.id !== id) return;
  connect();
  // presence ages ("away 3 min") and the 2-minute replace rule tick on the client
  R.tickTimer = setInterval(() => { if (g === gen && R.room) renderChrome(); }, 10000);
}

const CHANGED = "An update to the site changed this game, so it can't be continued.";

function gone(message) {
  stopLive();
  R.gone = true;
  R.mode = "gone";
  saveCreds(R.id, {});   // the room no longer exists: its tokens are useless
  setDrawer({});
  document.body.classList.remove("play-busy", "mode-setup");
  $("room-section").hidden = true;
  $("room-float").hidden = true;
  $("step-title").textContent = "Room closed";
  $("log-meta").textContent = "";
  $("board").innerHTML = `<div class="play-setup"><div class="setup-card">
    <h2>This room is gone</h2>
    <p>${esc(message)}</p>
    <div class="setup-actions"><a class="btn primary" href="#play">New game</a></div>
  </div></div>`;
}

function dropSeat(message) {
  if (!R.creds.seat_token) return;
  delete R.creds.seat_token;
  delete R.creds.seat;
  saveCreds(R.id, R.creds);
  toast(message, "info");
}

// ------------------------------------------------------------------ sync
// Fetch the room (and in a game this seat's view) and redraw. Calls that
// arrive while one is running fold into one more pass.
async function sync() {
  if (!R.active || R.gone) return false;
  if (R.syncing) { R.again = true; return true; }
  const g = gen;
  R.syncing = true;
  try {
    do {
      R.again = false;
      let room;
      const tok = R.creds.seat_token;
      try {
        room = await api(`/api/rooms/${rid()}`, { seat: R.creds.seat_token, host: R.creds.host_token });
      } catch (e) {
        if (g !== gen) return false;
        if (e.status === 404 || e.status === 410) {
          gone(e.status === 410 ? CHANGED : "A room ends a while after its last activity, and sooner once its game is over.");
          return false;
        }
        if (!R.room) $("board").innerHTML = `<div class="error-box">Could not load the room: ${esc(e.message)}</div>`;
        retrySoon(g);   // a network blip: a healthy socket won't announce this version again
        return true;
      }
      if (g !== gen) return false;
      // the seat token changed meanwhile (sat down / lost the seat): that reply is about someone else
      if (tok !== R.creds.seat_token) { R.again = true; continue; }
      checkCreds(room);
      R.room = room;
      R.at = Date.now();
      await draw(g);
      if (g !== gen) return false;
    } while (R.again);
  } finally {
    if (g === gen) R.syncing = false;
  }
  return true;
}

function checkCreds(room) {
  let changed = false;
  if (R.creds.seat_token && room.you == null) {
    dropSeat("You no longer hold a seat in this room (the host freed it or gave it to a bot). You can sit down again in an open seat.");
    reconnectSoon();
  } else if (room.you != null && R.creds.seat !== room.you) {
    R.creds.seat = room.you;
    changed = true;
  }
  if (R.creds.host_token && !room.host) {
    delete R.creds.host_token;
    changed = true;
  }
  if (changed) saveCreds(R.id, R.creds);
}

async function draw(g) {
  const room = R.room;
  shell.setRulesGame?.(room.game);
  $("log-meta").textContent = room.game_title;
  if (room.state === "lobby") {
    await renderLobby(g);
  } else {
    await renderGame(g);
  }
  if (g === gen) renderChrome();
}

// ------------------------------------------------------------------ socket
function wsUrl() {
  const proto = location.protocol === "https:" ? "wss" : "ws";
  return `${proto}://${location.host}/ws/rooms/${rid()}`;
}

function connect() {
  if (!R.active || R.gone) return;
  const g = gen;
  clearTimeout(R.wsTimer);
  R.wsTimer = null;
  let ws;
  try { ws = new WebSocket(wsUrl()); } catch { setDown(true); retry(); return; }
  R.ws = ws;
  const live = () => g === gen && R.ws === ws;
  ws.onopen = () => {
    if (!live()) return;
    // the seat token goes in the first message, not the URL (URLs end up in proxy logs)
    try { ws.send(JSON.stringify({ type: "auth", token: R.creds.seat_token || null })); } catch { /* closing */ }
    R.wsDelay = WS_MIN;
    setDown(false);
    clearInterval(R.pingTimer);
    R.pingTimer = setInterval(() => { try { ws.send(JSON.stringify({ type: "ping" })); } catch { /* closing */ } }, PING_MS);
  };
  ws.onmessage = (ev) => {
    if (!live()) return;
    let msg;
    try { msg = JSON.parse(ev.data); } catch { return; }
    if (msg.type !== "state") return;
    if (!R.room || msg.version !== R.room.version || msg.state !== R.room.state || viewStale()) { sync(); return; }
    // presence only: who is connected / away
    msg.seats.forEach((p, i) => { if (R.room.seats[i]) Object.assign(R.room.seats[i], p); });
    R.at = Date.now();
    if (R.mode === "lobby") updateLobby();
    renderChrome();
  };
  ws.onclose = (ev) => {
    if (!live()) return;
    R.ws = null;
    clearInterval(R.pingTimer);
    if ((ev.code === 4404 || ev.code === 4410) && R.room?.state === "over") {
      // a finished game's room is dropped after a while: keep its final table on screen
      stopLive();
      R.gone = true;
      saveCreds(R.id, {});
      R.down = false;
      clearInterval(R.pollTimer);
      if ($("room-float")) $("room-float").hidden = true;
      return;
    }
    if (ev.code === 4404) { gone("A room ends a while after its last activity, and sooner once its game is over."); return; }
    if (ev.code === 4410) { gone("It was closed after a while without activity."); return; }
    if (ev.code === 4411) { gone(CHANGED); return; }
    if (ev.code === 4403) {
      // our seat token stopped working: carry on as a spectator
      dropSeat("Your seat in this room was freed by the host. You can sit down again in an open seat.");
      setDown(false);
      connect();
      sync();
      return;
    }
    setDown(true);
    retry();
  };
}

function retry() {
  clearTimeout(R.wsTimer);
  R.wsTimer = setTimeout(connect, R.wsDelay);
  R.wsDelay = Math.min(R.wsDelay * 2, WS_MAX);
}

// The seat token changed (sat down, or lost the seat): reopen the socket with it.
function reconnectSoon() {
  if (!R.ws) return;   // not connected yet, or retrying: the next connect() uses the new token
  const ws = R.ws;
  R.ws = null;
  ws.onopen = ws.onmessage = ws.onclose = ws.onerror = null;
  try { ws.close(); } catch { /* ignore */ }
  clearInterval(R.pingTimer);
  R.wsDelay = WS_MIN;
  setTimeout(() => { if (R.active && !R.ws) connect(); }, 0);
}

function setDown(down) {
  if (R.down === down) return;
  R.down = down;
  clearInterval(R.pollTimer);
  R.pollTimer = null;
  if (down) {
    const g = gen;
    R.pollTimer = setInterval(() => { if (g === gen) sync(); }, POLL_MS);
    R.downAt = Date.now();
    R.briefTimer = setTimeout(() => { if (g === gen) renderChrome(); }, BRIEF + 50);     // now it says more
  } else {
    clearTimeout(R.briefTimer);
    if (Date.now() - R.downAt > BRIEF) toast("The server is back. Your room carries on.", "info");
    sync();
  }
  renderChrome();
}

// ------------------------------------------------------------------ lobby
async function loadBots() {
  const n = R.room.n_players;     // the host can change it in the lobby
  if (R.bots && R.botsFor === n) return R.bots;
  const g = gen;
  try {
    const bots = await api(`/api/play/bots?game=${encodeURIComponent(R.room.game)}&players=${n}`);
    if (g === gen) { R.bots = bots; R.botsFor = n; }
    return bots;
  } catch {
    // not cached: a blip must not leave the host without bots for good
    if (g === gen) retrySoon(g);
    return [];
  }
}
const defaultBot = () => (R.bots?.find((b) => b.kind === "agent") || R.bots?.[0] || {}).id;

function roomUrl() {
  return `${location.origin}${location.pathname}#room=${encodeURIComponent(R.id)}`;
}

async function renderLobby(g) {
  if (R.room.host) await loadBots();
  const mine = await accountName() || roomName();
  const info = (await gameInfos()).get(R.room.game);
  if (g !== gen) return;
  if (R.mode !== "lobby" || !$("lobby")) {
    R.mode = "lobby";
    const about = info?.about || {}, title = R.room.game_title.replace(/\s*\(.*\)$/, "");
    document.body.classList.add("mode-setup");
    $("board").innerHTML = `<div class="lob lob-room" id="lobby">
      <section class="lob-about">
        <h1>${esc(title)}</h1>
        ${about.tagline ? `<p class="lob-tag">${esc(about.tagline)}</p>` : ""}
        <p class="lob-facts">${gameFactsHtml(info, R.room)}<span><a href="#play">Choose another game</a></span></p>
        ${about.image ? `<img src="${esc(about.image)}" alt="">` : ""}
      </section>
      <section class="lob-table" aria-labelledby="lobby-title">
        <h2 id="lobby-title"></h2>
        ${(R.room.chosen || []).map((x) => `<p class="lob-hint lob-chosen">${esc(x)}.</p>`).join("")}
        <div class="room-link">
          <input id="room-url" type="text" readonly value="${esc(roomUrl())}" aria-label="Room link">
          <button class="btn" type="button" data-copy-link>Copy link</button>
        </div>
        <div id="lobby-join" hidden>
          <label class="lob-field">Your name
            <input id="join-name" type="text" maxlength="24" autocomplete="off" value="${esc(mine)}"></label>
          <p class="lob-hint">${SAVED_NOTE}</p>
        </div>
        <div id="lobby-count"></div>
        <ul id="lobby-seats" class="lobby-seats"></ul>
        <div id="lobby-actions" class="lobby-actions"></div>
      </section></div>`;
    const box = $("lobby");
    box.addEventListener("click", onLobbyClick);
    box.addEventListener("change", onLobbyChange);
    $("join-name").addEventListener("keydown", (e) => {
      if (e.key !== "Enter") return;
      e.preventDefault();
      const open = R.room.seats.findIndex((s) => s.kind === "open");
      if (open >= 0) sit(open, e.target.value);
    });
    $("step-title").textContent = "Lobby";
    setDrawer({});
  }
  updateLobby();
}

function updateLobby() {
  const room = R.room;
  if (!$("lobby")) return;
  const you = room.you;
  const host = room.host;
  const hasOpen = room.seats.some((s) => s.kind === "open");
  $("lobby-title").textContent = you == null ? "Join the game" : "Invite your friends";
  $("lobby").querySelector(".room-link").hidden = you == null && !host;
  $("lobby-join").hidden = !(you == null && hasOpen);
  const count = host ? countPickerHtml(room.player_counts, room.n_players) : "";
  if ($("lobby-count").dataset.for !== String(host && room.n_players)) {      // keeps the focus on it otherwise
    const focus = $("lobby-count").contains(document.activeElement);
    $("lobby-count").innerHTML = count;
    $("lobby-count").dataset.for = String(host && room.n_players);
    if (focus) $("lobby-count").querySelector(":checked")?.focus();
  }
  $("lobby-seats").innerHTML = room.seats.map((s, i) => seatRow(s, i, you, host)).join("");
  const filled = !hasOpen;
  let actions;
  if (host) {
    actions = `<button class="primary lob-go" type="button" data-start${filled ? "" : " disabled"}>${filled ? "Start game" : "Fill every seat to start"}</button>`;
  } else if (you != null) {
    actions = `<p class="muted">Waiting for the host to start</p>`;
  } else if (hasOpen) {
    actions = "";
  } else {
    actions = `<p class="muted">The room is full. You can watch once the game starts.</p>`;
  }
  $("lobby-actions").innerHTML = actions;
}

function dot(s) {
  if (s.kind === "bot") return `<span class="dot bot" title="Bot"></span>`;
  if (s.kind === "open") return `<span class="dot open" title="Open seat"></span>`;
  if (s.connected) return `<span class="dot on" title="Connected"></span>`;
  const a = awaySeconds(s);
  return `<span class="dot off" title="Away${a != null ? ` for ${fmtAway(a)}` : ""}"></span>`;
}

function botOptions(selected, withOpen) {
  return (withOpen ? `<option value=""${selected ? "" : " selected"}>Add a bot</option>` : "") + botOptionsHtml(R.bots || [], selected);
}

function seatRow(s, i, you, host) {
  const tags = [];
  if (i === you) tags.push(`<span class="tag you">you</span>`);
  let name;
  if (s.kind === "open") name = `<span class="muted">Open seat</span>`;
  else name = esc(s.name);
  let sub = "";
  if (s.kind === "human") {
    const a = awaySeconds(s);
    if (!s.connected) sub = `away${a != null ? ` ${fmtAway(a)}` : ""}`;
  }
  let ctl = "";
  if (s.kind === "open" && you == null) ctl += `<button class="btn primary" type="button" data-sit="${i}">Sit here</button>`;
  if (host && i !== you) {
    if (s.kind === "human") {
      ctl += R.confirm === i
        ? `<button class="btn danger" type="button" data-remove-yes="${i}">Remove ${esc(s.name)}?</button>
           <button class="btn" type="button" data-cancel>Cancel</button>`
        : `<button class="btn" type="button" data-remove="${i}">Remove</button>`;
    } else if (s.kind === "bot") {
      ctl += `<button class="btn" type="button" data-remove-yes="${i}">Remove</button>`;
    } else {
      ctl += `<select class="seat-select" data-seat-kind="${i}" aria-label="Add a bot to seat P${i + 1}">${botOptions("", true)}</select>`;
    }
  }
  return `<li class="lobby-seat kind-${s.kind}${sub ? " away" : ""}">
    <span class="lob-who">${s.kind === "human" ? PERSON : s.kind === "bot" ? BOT : ""}</span>
    <span class="seat-name">${name} ${tags.join("")}${sub ? `<span class="seat-sub">${esc(sub)}</span>` : ""}</span>
    <span class="seat-ctl">${ctl}</span></li>`;
}

async function hostCall(path, body) {
  const g = gen;   // a late reply must not touch a page that left this room
  try {
    await api(path, { body, host: R.creds.host_token });
  } catch (e) {
    if (g === gen) toast(e.message);
  }
  if (g === gen) await sync();
}

function onLobbyClick(e) {
  const b = e.target.closest("button");
  if (!b) return;
  const d = b.dataset;
  if (d.copyLink !== undefined) return copyLink(b);
  if (d.sit !== undefined) return sit(Number(d.sit), $("join-name").value);
  if (d.remove !== undefined) { R.confirm = Number(d.remove); updateLobby(); return; }
  if (d.cancel !== undefined) { R.confirm = null; updateLobby(); return; }
  if (d.removeYes !== undefined) {
    R.confirm = null;
    return hostCall(`/api/rooms/${rid()}/seats/${Number(d.removeYes)}`, { kind: "open" });
  }
  if (d.start !== undefined) {
    b.disabled = true;
    b.textContent = "Dealing…";
    return hostCall(`/api/rooms/${rid()}/start`, {});
  }
}

function onLobbyChange(e) {
  const t = e.target;
  if (t.name === "count") {
    $("lobby-count").dataset.for = "";      // drawn again from the room, also when the server refuses
    R.confirm = null;
    hostCall(`/api/rooms/${rid()}/options`, { options: { ...R.room.options, n_players: Number(t.value) } });
    return;
  }
  if (t.dataset.seatKind !== undefined) {
    const seat = Number(t.dataset.seatKind);
    const body = t.value ? { kind: "bot", bot: t.value } : { kind: "open" };
    hostCall(`/api/rooms/${rid()}/seats/${seat}`, body);
  }
}

async function copyLink(btn) {
  const url = roomUrl();
  let ok = false;
  try { await navigator.clipboard.writeText(url); ok = true; } catch { /* insecure origin or denied */ }
  if (!ok) {
    const input = $("room-url") || $("float-url");
    if (input) {
      input.focus();
      input.select();
      try { ok = document.execCommand("copy"); } catch { /* ignore */ }
    }
  }
  const was = btn.textContent;
  btn.textContent = ok ? "Copied ✓" : "Select and copy";
  setTimeout(() => { btn.textContent = was; }, 1600);
}

async function sit(seat, rawName) {
  const name = String(rawName || "").trim();
  if (!name) {
    toast("Type your name first.");
    ($("join-name") || $("float-name"))?.focus();
    return;
  }
  // one join at a time: a second "Sit here" before the first answers would take
  // two seats with only one token kept
  if (R.joining || R.creds.seat_token) return;
  R.joining = true;
  document.querySelectorAll("[data-sit]").forEach((el) => { el.disabled = true; });
  // bind the reply to the room that asked: the user may open another room meanwhile
  const id = R.id;
  const g = gen;
  const r = R;
  try {
    const d = await api(`/api/rooms/${encodeURIComponent(id)}/join`, { body: { seat, name } });
    saveName(name);
    const creds = { ...loadCreds(id), seat: d.seat, seat_token: d.seat_token };
    saveCreds(id, creds);
    if (g !== gen || R.id !== id) return;   // saved for that room; this page moved on
    R.creds = creds;
    R.viewVersion = null;   // the table changes from spectator to this seat's view
  } catch (e) {
    if (g !== gen || R.id !== id) return;
    toast(`Could not sit down: ${e.message}`);
  } finally {
    r.joining = false;
    if (g === gen) document.querySelectorAll("[data-sit]").forEach((el) => { el.disabled = false; });
  }
  if (g !== gen || R.id !== id) return;
  reconnectSoon();
  await sync();
}

// ------------------------------------------------------------------ game
async function renderGame(g) {
  const room = R.room;
  if (!R.renderer) {
    try {
      R.renderer = await loadGame(room);
    } catch (e) {
      $("board").innerHTML = `<div class="error-box">Could not load the game's renderer: ${esc(e.message || e)}</div>`;
      return;
    }
    if (g !== gen) return;
  }
  // the renderer keys its state on the context object: keep it while it is the same
  const key = JSON.stringify(room.context);
  if (key !== R.ctxKey) { R.ctx = room.context; R.ctxKey = key; }
  if (R.mode !== "game") {
    R.mode = "game";
    document.body.classList.remove("mode-setup");
    R.viewVersion = null;
    $("board").innerHTML = "";
  }
  if (R.viewVersion !== room.version || R.view?.you !== (room.you ?? null)) {
    let data;
    const tok = R.creds.seat_token;
    // what happened since the table on screen, if it is this seat's
    const since = R.view && R.view.you === (room.you ?? null) ? `?since=${R.view.status.step}` : "";
    try {
      data = await api(`/api/rooms/${rid()}/view${since}`, { seat: tok });
    } catch (e) {
      if (g !== gen) return;
      if (tok !== R.creds.seat_token) { R.again = true; return; }
      if (e.status === 403 && tok) {
        dropSeat("Your seat in this room was freed by the host. You can sit down again in an open seat.");
        reconnectSoon();
        R.again = true;
        return;
      }
      if (!R.view) $("board").innerHTML = `<div class="error-box">Could not load the table: ${esc(e.message)}</div>`;
      retrySoon(g);
      return;
    }
    if (g !== gen) return;
    if (tok !== R.creds.seat_token) { R.again = true; return; }
    R.view = data;
    R.viewVersion = room.version;
  }
  paintGame();
}

// the table is older than the room (a /view fetch failed): the version will
// not move again on its own, so retry until it catches up
const viewStale = () => R.mode === "game" && R.room && R.viewVersion !== R.room.version;
// a failed room or view fetch: a healthy socket only speaks on the next change,
// so try again shortly (each failure schedules the next try)
function retrySoon(g) {
  clearTimeout(R.retryTimer);
  R.retryTimer = setTimeout(() => { if (g === gen && R.active && !R.gone) sync(); }, 3000);
}

function paintGame() {
  const d = R.view;
  const s = d.status;
  const you = d.you ?? null;
  // a table already answered may be drawn again before the next one arrives
  const mine = you != null && !s.done && s.waiting.includes(you) && s.step !== R.answered;
  const board = $("board");
  try {
    R.renderer.renderPlay(board, d.view, R.ctx, { seat: you, onAct: (i, then) => act(i, then), onUndo: you != null && s.undo === you && s.step !== R.answered ? undo : null, locked: !mine, waiting: s.waiting, history: d.history, final: s.done ? s.final : null, steps: d.steps || [] });
  } catch (e) {
    console.error(e);
    board.innerHTML = `<div class="error-box">${you == null
      ? "This game's table cannot be shown to spectators yet."
      : `Renderer error: ${esc(e.message || e)}`}</div>`;
  }
  const others = s.waiting.filter((p) => p !== you).map(seatName);
  let title;
  if (s.done) title = "Game over";
  else if (mine) title = `${d.view.title || ""} · your move`;
  else if (others.length) title = `${you == null ? "Watching · " : ""}Waiting for ${others.join(", ")}`;
  else title = you == null ? `Watching · ${d.view.title || ""}` : "Waiting for the bots";
  $("step-title").textContent = title;
  document.title = mine ? `Your move · ${PAGE_TITLE}` : PAGE_TITLE;
  setDrawer({ events: d.history, final: s.done ? s.final : null, done: s.done, logPath: s.log_path, reviewed: s.reviewed, seat: you });
  if (s.done) {
    if (!R.overDismissed && !R.overWaiting && !board.querySelector(":scope > .play-over")) {
      // let the last step's must-see moment (the final military summary) play
      // out before the dialog covers the table
      R.overWaiting = true;
      const g = gen;
      afterMoment(R.renderer).then(() => {
        if (g !== gen) return;
        R.overWaiting = false;
        if (R.overDismissed || board.querySelector(":scope > .play-over")) return;
        showOverDialog(board, s, { seat: you, newHref: "#play", newLabel: "New game", onClose: () => { R.overDismissed = true; } });
      });
    }
  }
}

const act = (index, then = []) => send("act", { action_index: index, then }, "Move refused");
const undo = () => send("undo", {}, "Could not take it back");

async function send(what, body, failed) {
  if (R.busy || !R.creds.seat_token) return;
  const g = gen;   // a late reply must not touch a page that left this room
  const r = R;
  const step = R.view?.status?.step, token = R.creds.seat_token, path = `/api/rooms/${rid()}/${what}`;
  let asked = 0, refused = false;
  r.busy = true;
  r.answered = r.view?.status.step ?? null;
  document.body.classList.add("play-busy");
  try {
    await untilAnswered(() => { asked++; return api(path, { body: { ...body, step, reviews: canReview() }, seat: token }); },
      { alive: () => g === gen && !r.gone, tell: (since, slow) => { r.stuck = since === null ? null : { since, slow }; renderChrome(); } });
  } catch (e) {
    if (g === gen) {
      refused = true;
      // sent more than once: the first may have arrived, so look at the table before complaining
      if (asked === 1 && e.status !== 409 && !r.gone) toast(`${failed}: ${e.message}`);
      R.viewVersion = null;   // redraw the table as the server has it
      R.answered = null;
    }
  } finally {
    r.busy = false;
    document.body.classList.remove("play-busy");
  }
  if (g !== gen) return;
  await sync();
  if (g === gen && refused && R.view?.status?.step < step) toast(LOST_MOVE);
}

function setDrawer({ events = null, final = null, done = false, logPath = null, reviewed = [], seat = null } = {}) {
  $("events").innerHTML = events && events.length
    ? events.slice().reverse().map((e) => `<li>${esc(e)}</li>`).join("")
    : `<li class="muted">Nothing yet.</li>`;
  if (done && logPath && R.creds.seat_token) played(logPath, { room: R.id, token: R.creds.seat_token });
  $("annotations").innerHTML = done && logPath ? reviewLink({ log_path: logPath, reviewed }, seat) : "";
  $("final").innerHTML = final ? finalTableHtml(final) : "";
  $("final-section").hidden = !final;
}

// ------------------------------------------------------------------ chrome
// The drawer's Players section and the floating notices over the board:
// the reconnecting pill, "take the open seat" for spectators, and the host's
// "replace with bot" for players away for 2+ minutes.
function renderChrome() {
  if (!R.room || R.gone) return;
  const room = R.room;
  const inGame = room.state !== "lobby";
  const host = room.host;
  const you = room.you;

  $("room-section").hidden = !inGame;
  if (inGame) {
    $("room-players").innerHTML = `<div class="room-link small">
        <input id="float-url" type="text" readonly value="${esc(roomUrl())}" aria-label="Room link">
        <button class="btn" type="button" data-copy-link>Copy link</button></div>
      <ul class="lobby-seats compact">${room.seats.map((s, i) => playerRow(s, i, you, host, room.state)).join("")}</ul>`;
  }

  const parts = [];
  if (R.down) parts.push(waitingHtml(R.downAt, "a day"));
  else if (R.stuck) parts.push(waitingHtml(R.stuck.since, "a day", R.stuck.slow));
  if (room.state === "playing") {
    if (host) {
      room.seats.forEach((s, i) => {
        const a = awaySeconds(s);
        if (i !== you && a != null && a >= AWAY_REPLACE) {
          parts.push(`<div class="notice">${esc(s.name)} has been away for ${fmtAway(a)}.
            <button class="btn" type="button" data-replace="${i}">Replace with bot</button></div>`);
        }
      });
    }
    const open = room.seats.map((s, i) => (s.kind === "open" ? i : -1)).filter((i) => i >= 0);
    if (you == null && open.length) {
      parts.push(`<div class="notice join">Seat${open.length > 1 ? "s" : ""} ${open.map((i) => `P${i + 1}`).join(", ")} ${open.length > 1 ? "are" : "is"} open.
        <input id="float-name" type="text" maxlength="24" placeholder="Your name" aria-label="Your name" value="${esc(signedInAs || roomName())}">
        ${open.map((i) => `<button class="btn primary" type="button" data-sit="${i}">Sit in P${i + 1}</button>`).join("")}</div>`);
    }
  }
  const html = parts.join("");
  const f = $("room-float");
  if (html !== R.floatHtml) {
    // keep a half-typed name across redraws
    const typed = $("float-name");
    const value = typed?.value;
    const focused = document.activeElement === typed;
    f.innerHTML = html;
    R.floatHtml = html;
    const again = $("float-name");
    if (again && value !== undefined) { again.value = value; if (focused) again.focus(); }
  }
  f.hidden = !html;
}

function playerRow(s, i, you, host, state) {
  let sub;
  if (s.kind === "open") sub = state === "playing" ? "open: the game waits for someone to sit here" : "open";
  else if (s.kind === "bot") sub = s.replaced_by_bot ? "bot (took over)" : "bot";
  else {
    const a = awaySeconds(s);
    sub = s.connected ? "connected" : `away${a != null ? ` ${fmtAway(a)}` : ""}`;
  }
  let ctl = "";
  if (host && state === "playing" && i !== you) {
    if (s.kind === "human") {
      const a = awaySeconds(s);
      if (a != null && a >= AWAY_REPLACE) ctl += `<button class="btn" type="button" data-replace="${i}">Replace with bot</button>`;
      ctl += R.confirm === i
        ? `<button class="btn danger" type="button" data-free-yes="${i}">Free ${esc(s.name)}'s seat?</button>
           <button class="btn" type="button" data-cancel>Cancel</button>`
        : `<button class="btn" type="button" data-free="${i}" title="Let them (or someone else) sit down again, e.g. from another device">Free seat</button>`;
    } else if (s.kind === "bot") {
      ctl += `<button class="btn" type="button" data-free-yes="${i}" title="Let a person take this seat back">Open seat</button>`;
    } else {
      ctl += `<button class="btn" type="button" data-replace="${i}">Give to a bot</button>`;
    }
  }
  return `<li class="lobby-seat kind-${s.kind}${i === you ? " mine" : ""}">
    ${dot(s)}<span class="seat-num">P${i + 1}</span>
    <span class="seat-name">${s.kind === "open" ? `<span class="muted">Open</span>` : esc(s.name)}
      ${i === you ? `<span class="tag you">you</span>` : ""}<span class="seat-sub">${esc(sub)}</span></span>
    <span class="seat-ctl">${ctl}</span></li>`;
}

async function onChromeClick(e) {
  if (!R.active) return;
  const b = e.target.closest("button");
  if (!b) return;
  const d = b.dataset;
  if (d.copyLink !== undefined) return copyLink(b);
  if (d.sit !== undefined) return sit(Number(d.sit), $("float-name")?.value);
  if (d.free !== undefined) { R.confirm = Number(d.free); renderChrome(); return; }
  if (d.cancel !== undefined) { R.confirm = null; renderChrome(); return; }
  if (d.freeYes !== undefined) {
    R.confirm = null;
    return hostCall(`/api/rooms/${rid()}/seats/${Number(d.freeYes)}`, { kind: "open" });
  }
  if (d.replace !== undefined) {
    await loadBots();
    const bot = defaultBot();
    if (!bot) { toast("No bot is available for this game."); return; }
    b.disabled = true;
    return hostCall(`/api/rooms/${rid()}/replace/${Number(d.replace)}`, { bot });
  }
}
$("room-players")?.addEventListener("click", onChromeClick);
// a page put in the back/forward cache must not keep its seat "connected"
window.addEventListener("pagehide", () => {
  if (!R.active || !R.ws) return;
  const ws = R.ws;
  R.ws = null;
  ws.onopen = ws.onmessage = ws.onclose = ws.onerror = null;
  clearInterval(R.pingTimer);
  try { ws.close(); } catch { /* ignore */ }
});
window.addEventListener("pageshow", (e) => {
  if (e.persisted && R.active && !R.gone && !R.ws) { connect(); sync(); }
});
$("room-float")?.addEventListener("click", onChromeClick);
$("room-float")?.addEventListener("keydown", (e) => {
  if (e.target.id !== "float-name" || e.key !== "Enter") return;
  e.preventDefault();
  const b = $("room-float").querySelector("[data-sit]");
  if (b) sit(Number(b.dataset.sit), e.target.value);
});
