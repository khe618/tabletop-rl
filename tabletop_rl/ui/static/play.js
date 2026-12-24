// Play mode for the generic shell: a hot-seat game in one browser, each seat
// human or bot. Knows nothing about any game: the server runs the game and
// sends one seat's view at a time (hidden information already removed); the
// game's renderer draws it with renderPlay(container, view, ctx, {seat,
// onAct, locked}) and calls onAct(action_index) for a move.
//
// With two or more humans a "pass the device" screen comes between them, so
// nobody sees another human's hand. Bots move on the server as soon as they
// are pending. A finished game is saved as a log, to watch at /watch/game.
//
// The server gives each game a secret token when it is created; seat views
// and moves need it (header X-Play-Token). It is kept in localStorage under
// play.token.<id>, so only the browser that started a game can play it.

import { $, afterMoment, botOptionsHtml, esc, finalTableHtml, loadGame, reviewLink, SAVED_NOTE, showOverDialog, toast } from "./common.js";
import { accountName } from "./account.js";
import { createRoom, roomName } from "./room.js";

let shell = null;    // hooks into the shell (see initPlay)
const st = {
  active: false,
  id: null,
  token: null,       // this game's secret (from POST /api/play/new)
  info: null,        // renderer, stylesheet, game_title, context
  ctx: null,
  status: null,
  renderer: null,
  shown: null,       // seat whose view is on screen (null: pass screen / none)
  busy: false,
  overDismissed: false,
};

export function initPlay(hooks) { shell = hooks; }
export const isPlaying = () => st.active;

export function leave() {
  st.active = false;
  st.id = null;
  st.token = null;
  st.shown = null;
  document.body.classList.remove("mode-play", "mode-setup");
}

function enter() {
  st.active = true;
  document.body.classList.add("mode-play");
  shell.enterPlay();
}

const TOKEN_KEY = (id) => `play.token.${id}`;
function loadToken(id) {
  try { return localStorage.getItem(TOKEN_KEY(id)); } catch { return null; }
}
function saveToken(id, token) {
  try { localStorage.setItem(TOKEN_KEY(id), token); } catch { /* ignore */ }
}

async function api(path, body, token = null) {
  const headers = {};
  if (token) headers["X-Play-Token"] = token;
  if (body !== undefined) headers["Content-Type"] = "application/json";
  const res = await fetch(path, body === undefined ? { headers } : {
    method: "POST", headers, body: JSON.stringify(body),
  });
  let data = null;
  try { data = await res.json(); } catch { /* empty body */ }
  if (!res.ok) throw new Error((data && data.detail) || res.statusText);
  return data;
}

function setDrawer({ events = null, thinking = "", final = null } = {}) {
  $("events").innerHTML = events && events.length
    ? events.slice().reverse().map((e) => `<li>${esc(e)}</li>`).join("")
    : `<li class="muted">Nothing yet.</li>`;
  $("annotations").innerHTML = thinking;
  $("final").innerHTML = final ? finalTableHtml(final) : "";
  $("final-section").hidden = !final;
}

// ------------------------------------------------------------------ setup
const SETUP_KEY = "play.setup";

const short = (title) => title.replace(/\s*\(.*\)$/, "");

function savedSetup() {
  try { return JSON.parse(localStorage.getItem(SETUP_KEY) || "{}"); } catch { return {}; }
}

// The usual table: you in the first seat, the newest trained bot in the rest.
async function usualSeats(n, bots) {
  const name = (await accountName()) || "You";
  const bot = (bots.find((b) => b.kind === "agent") || bots[0] || {}).id;
  return Array.from({ length: n }, (_, i) => (i ? { kind: "bot", bot, name: "" } : { kind: "human", bot, name }));
}

const loadBots = (game) => api(`/api/play/bots?game=${encodeURIComponent(game.name)}`);

// Unnamed trained bots are called by their run; the server's own default is a file name.
async function deal(game, seats, bots, options = {}) {
  const body = seats.map((s) => {
    if (s.kind !== "bot") return { kind: s.kind, name: s.name };
    const b = bots.find((x) => x.id === s.bot);
    return { kind: "bot", bot: s.bot, name: s.name || (b?.kind === "agent" ? `Bot ${b.run}` : "") };
  });
  const data = await api("/api/play/new", { game: game.name, seats: body, options });
  saveToken(data.id, data.token);
  await startWith(data);
}

function openForm(title) {
  enter();
  leaveGameOnly();
  shell.setRulesGame(null);
  document.body.classList.add("mode-setup");
  $("step-title").textContent = title;
  $("log-meta").textContent = "";
  setDrawer();
  $("board").innerHTML = `<p class="muted">Loading…</p>`;
}

// The playable games, or null once the board says why there are none.
async function playable() {
  try {
    const games = await api("/api/play/games");
    if (games.length) return games;
    $("board").innerHTML = `<div class="error-box">No game here supports play mode.</div>`;
  } catch (e) {
    $("board").innerHTML = `<div class="error-box">Could not load games: ${esc(e.message)}. The server may be waking up; reload in a few seconds.</div>`;
  }
  return null;
}

// "#new=<game>": straight to the table with the usual seats.
export async function quickStart(name) {
  openForm("New game");
  $("board").innerHTML = `<p class="muted">Dealing…</p>`;
  const games = await playable();
  if (!games) return;
  const game = games.find((g) => g.name === name);
  if (!game) { showSetup(`There's no game called ${name} here.`); return; }
  try {
    const bots = await loadBots(game);
    await deal(game, await usualSeats(game.n_players, bots), bots);
  } catch (e) {
    showSetup(`Could not start: ${e.message}`);
  }
}

export async function showSetup(message = "") {
  openForm("New game");
  const games = await playable();
  if (!games) return;
  const saved = savedSetup();
  await drawSetup(games, games.find((g) => g.name === saved.game) || games[0], saved, message);
}

function leaveGameOnly() {
  st.id = null;
  st.shown = null;
  st.status = null;
}

const gamePicker = (games, game) => (games.length < 2 ? "" : `<label class="setup-row">Game <select name="game">${games.map((g) =>
  `<option value="${esc(g.name)}"${g.name === game.name ? " selected" : ""}>${esc(short(g.title))}</option>`).join("")}</select></label>`);

// What the players may switch on for this game (the plugin's play_choices).
const choicesHtml = (game, on = {}) => (game.choices || []).map((c) => `<label class="setup-choice">
  <input type="checkbox" name="opt-${esc(c.option)}"${on[c.option] ? " checked" : ""}>
  <span>${esc(c.label)}${c.hint ? `<small>${esc(c.hint)}</small>` : ""}</span></label>`).join("");
const readChoices = (game, form) => Object.fromEntries((game.choices || []).map((c) => [c.option, form.elements[`opt-${c.option}`].checked]));

// "You against 2 self-taught bots": the table in one line.
function tableLine(seats, bots) {
  const people = seats.filter((s) => s.kind === "human").length;
  const isAgent = (s) => bots.find((b) => b.id === s.bot)?.kind === "agent";
  const machines = seats.filter((s) => s.kind === "bot"), taught = machines.filter(isAgent).length, scripted = machines.length - taught;
  const count = (n, what) => (n ? `${n} ${what} bot${n > 1 ? "s" : ""}` : "");
  const others = [count(taught, "self-taught"), count(scripted, "scripted")].filter(Boolean).join(" and ");
  const who = people === 1 ? "You" : people ? `${people} people sharing this screen` : "";
  if (!who) return `${others}, with nobody to play against them. Give a person a seat.`;
  return others ? `${who} against ${others}.` : `${who}.`;
}

async function drawSetup(games, game, saved, message) {
  const board = $("board");
  let bots;
  try {
    bots = await loadBots(game);
  } catch (e) {
    board.innerHTML = `<div class="error-box">Could not load bots: ${esc(e.message)}</div>`;
    return;
  }
  const n = game.n_players;
  const usual = await usualSeats(n, bots);
  const prev = saved.game === game.name && Array.isArray(saved.seats) && saved.seats.length === n ? saved.seats : null;
  const mine = await accountName();
  const first = (prev || usual).findIndex((s) => s.kind === "human");
  const seats = usual.map((u, i) => {
    const s = prev?.[i];
    if (s && mine && i === first) return { ...u, kind: "human", name: mine };
    return s ? { kind: s.kind || u.kind, bot: bots.some((b) => b.id === s.bot) ? s.bot : u.bot, name: s.name === "You" ? u.name || "You" : s.name ?? u.name } : u;
  });
  const changed = seats.some((s, i) => s.kind !== usual[i].kind || (s.kind === "bot" && s.bot !== usual[i].bot));
  board.innerHTML = `<div class="play-setup"><div class="setup-page">
    <form id="play-form" autocomplete="off">
      ${message ? `<div class="error-box">${esc(message)}</div>` : ""}
      <h1>Play ${esc(short(game.title))}</h1>
      ${gamePicker(games, game)}
      <p class="setup-line" id="table-line"></p>
      ${choicesHtml(game, saved.game === game.name ? saved.options : {})}
      <button type="submit" class="primary setup-go">Start playing</button>
      <details class="setup-more"${changed ? " open" : ""}>
        <summary>Change players</summary>
        <div class="seats">
          ${seats.map((s, i) => `<fieldset class="seat-row" data-seat="${i}">
            <legend>Seat ${i + 1}</legend>
            <span class="kind-seg" role="radiogroup" aria-label="Seat ${i + 1} is">
              <label><input type="radio" name="kind${i}" value="human"${s.kind === "human" ? " checked" : ""}><span>Person</span></label>
              <label><input type="radio" name="kind${i}" value="bot"${s.kind === "bot" ? " checked" : ""}><span>Bot</span></label>
            </span>
            <select name="bot${i}" aria-label="Bot for seat ${i + 1}"${s.kind === "bot" ? "" : " hidden"}>${botOptionsHtml(bots, s.bot)}</select>
            <input name="name${i}" type="text" maxlength="40" placeholder="Name" value="${esc(s.kind === "human" ? s.name : "")}"
              aria-label="Name for seat ${i + 1}"${s.kind === "human" ? "" : " hidden"}>
          </fieldset>`).join("")}
        </div>
        <p class="hint">When several people share this screen, a "pass the device" step hides each hand from the others.</p>
      </details>
    </form>
    <p class="setup-alt">${SAVED_NOTE}</p>
    <p class="setup-alt">Friends on their own phones or computers? <a href="#friends=${encodeURIComponent(game.name)}">Play with friends online</a></p>
  </div></div>`;
  const form = $("play-form");
  const read = () => seats.map((_, i) => {
    const kind = form.elements[`kind${i}`].value;
    return { kind, bot: form.elements[`bot${i}`].value, name: kind === "human" ? form.elements[`name${i}`].value.trim() : "" };
  });
  const describe = () => { $("table-line").textContent = tableLine(read(), bots); };
  describe();
  form.addEventListener("change", (e) => {
    if (e.target.name === "game") {
      drawSetup(games, games.find((x) => x.name === e.target.value), {}, "");
      return;
    }
    const m = /^kind(\d+)$/.exec(e.target.name || "");
    if (m) {
      form.elements[`bot${m[1]}`].hidden = e.target.value !== "bot";
      form.elements[`name${m[1]}`].hidden = e.target.value === "bot";
    }
    describe();
  });
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const chosen = read(), options = readChoices(game, form);
    try { localStorage.setItem(SETUP_KEY, JSON.stringify({ game: game.name, seats: chosen, options })); } catch { /* ignore */ }
    const btn = form.querySelector("button[type=submit]");
    btn.disabled = true;
    btn.textContent = "Dealing…";
    try {
      await deal(game, chosen, bots, options);
    } catch (err) {
      btn.disabled = false;
      btn.textContent = "Start playing";
      toast(`Could not start: ${err.message}`);
    }
  });

}

// "#friends=<game>": open an online room.
export async function showFriends(name) {
  openForm("Play with friends");
  const games = await playable();
  if (!games) return;
  const game = games.find((g) => g.name === name) || games[0];
  $("board").innerHTML = `<div class="play-setup"><div class="setup-page">
    <form id="room-form" autocomplete="off">
      <h1>Play ${esc(short(game.title))} with friends</h1>
      ${gamePicker(games, game)}
      <p class="setup-line">Everyone plays on their own phone or computer.</p>
      <label class="setup-name">Your name <input name="name" type="text" maxlength="24" value="${esc(await accountName() || roomName())}" required></label>
      ${choicesHtml(game)}
      <button type="submit" class="primary setup-go">Create a room</button>
    </form>
    <p class="setup-alt">${SAVED_NOTE}</p>
    <p class="setup-alt">Just you? <a href="#play">Play against the bots</a></p>
  </div></div>`;
  const form = $("room-form");
  form.addEventListener("change", (e) => { if (e.target.name === "game") showFriends(e.target.value); });
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const who = form.elements.name.value.trim();
    if (!who) { form.elements.name.focus(); return; }
    const btn = form.querySelector("button[type=submit]");
    btn.disabled = true;
    btn.textContent = "Creating…";
    try {
      const id = await createRoom(game.name, who, readChoices(game, form));
      location.hash = `room=${encodeURIComponent(id)}`;
    } catch (err) {
      btn.disabled = false;
      btn.textContent = "Create a room";
      toast(`Could not create a room: ${err.message}`);
    }
  });
  form.elements.name.focus();
}

// ------------------------------------------------------------------ game
export async function resumeGame(id) {
  enter();
  if (!loadToken(id)) {
    showSetup("This game was started in another browser. Only that browser can play it; start a new game here.");
    return;
  }
  $("board").innerHTML = `<p class="muted">Loading game…</p>`;
  try {
    const data = await api(`/api/play/${encodeURIComponent(id)}`);
    await startWith(data, true);
  } catch (e) {
    showSetup(`That game is gone (${e.message}). The server keeps games in memory only.`);
  }
}

async function startWith(data, resumed = false) {
  st.id = data.id;
  // a new game's reply carries the token; a resumed one comes from storage
  // (if storage is blocked the game still plays here, it just can't be resumed)
  st.token = data.token || loadToken(data.id);
  st.info = data;
  st.ctx = data.context;
  st.status = data;
  st.shown = null;
  st.overDismissed = false;
  st.renderer = await loadGame(data);
  document.body.classList.remove("mode-setup");
  history.replaceState(null, "", `#play=${encodeURIComponent(data.id)}`);
  $("log-meta").textContent = data.game_title;
  shell.setRulesGame(data.game);
  // a resumed hot-seat game starts on the pass screen like any hand-over
  await next(resumed);
}

const humans = () => st.status.seats.map((s, i) => (s.kind === "human" ? i : -1)).filter((i) => i >= 0);
const seatName = (p) => st.status.seats[p].name;

async function next(forcePass = false) {
  const s = st.status;
  const hs = humans();
  let seat;
  if (s.done) seat = st.shown ?? hs[0] ?? 0;
  else if (s.waiting.length) seat = s.waiting.includes(st.shown) ? st.shown : s.waiting[0];
  else seat = st.shown ?? hs[0] ?? 0;
  if (!s.done && hs.length >= 2 && (seat !== st.shown || forcePass)) {
    st.shown = null;
    showPass(seat);
    return;
  }
  st.shown = seat;
  await showSeat(seat);
}

function showPass(seat) {
  // nothing of the previous human's view may stay on screen or in the drawer
  const name = seatName(seat);
  $("board").innerHTML = `<div class="pass-screen">
    <div class="pass-card">
      <p class="pass-l">Pass the device to</p>
      <h2>${esc(name)}</h2>
      <p class="muted">Seat P${seat + 1}. Everyone else, look away.</p>
      <button class="primary" id="pass-reveal">I'm ${esc(name)}: show my hand</button>
    </div></div>`;
  $("step-title").textContent = `Pass to ${name}`;
  setDrawer();
  $("pass-reveal").addEventListener("click", () => { st.shown = seat; showSeat(seat); });
  $("pass-reveal").focus();
}

async function showSeat(seat) {
  let data;
  try {
    data = await api(`/api/play/${encodeURIComponent(st.id)}/view?seat=${seat}`, undefined, st.token);
  } catch (e) {
    $("board").innerHTML = `<div class="error-box">Could not load the table: ${esc(e.message)}</div>`;
    return;
  }
  if (st.shown !== seat) return;   // a newer screen took over meanwhile
  st.status = data.status;
  const s = data.status;
  const mine = !s.done && s.waiting.includes(seat);
  try {
    st.renderer.renderPlay($("board"), data.view, st.ctx, { seat, onAct: (i, then) => act(seat, i, then), onUndo: s.undo === seat ? () => undo(seat) : null, locked: !mine, waiting: s.waiting, history: data.history, final: s.done ? s.final : null });
  } catch (e) {
    console.error(e);
    $("board").innerHTML = `<div class="error-box">Renderer error: ${esc(e.message || e)}</div>`;
    return;
  }
  const others = s.waiting.filter((p) => p !== seat).map(seatName);
  $("step-title").textContent = s.done ? "Game over"
    : mine ? `${data.view.title || ""} · your move, ${seatName(seat)}`
      : `Waiting for ${others.join(", ") || "the others"}`;
  setDrawer({ events: data.history, thinking: s.done && s.log_path ? reviewLink(s, seat) : "", final: s.done ? s.final : null });
  if (s.done) {
    if (!st.overDismissed) showOver();
  }
}

const act = (seat, index, then = []) => send(seat, "act", { seat, action_index: index, then }, "Move refused");
const undo = (seat) => send(seat, "undo", { seat }, "Could not take it back");

async function send(seat, what, body, failed) {
  if (st.busy) return;
  st.busy = true;
  document.body.classList.add("play-busy");
  try {
    st.status = await api(`/api/play/${encodeURIComponent(st.id)}/${what}`, body, st.token);
  } catch (e) {
    toast(`${failed}: ${e.message}`);
    st.busy = false;
    document.body.classList.remove("play-busy");
    await showSeat(seat);
    return;
  }
  st.busy = false;
  document.body.classList.remove("play-busy");
  await next();
}

// After the last step's must-see moment (the final military summary), if any.
function showOver() {
  const id = st.id;
  afterMoment(st.renderer).then(() => {
    if (st.id !== id || st.overDismissed) return;
    showOverDialog($("board"), st.status, { seat: st.shown, onClose: () => { st.overDismissed = true; } });
  });
}
