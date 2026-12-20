// Play mode for the generic shell: a hot-seat game in one browser, each seat
// human or bot. Knows nothing about any game: the server runs the game and
// sends one seat's view at a time (hidden information already removed); the
// game's renderer draws it with renderPlay(container, view, ctx, {seat,
// onAct, locked}) and calls onAct(action_index) for a move.
//
// With two or more humans a "pass the device" screen comes between them, so
// nobody sees another human's hand. Bots move on the server as soon as they
// are pending. A finished game is saved as a log and opens in replay mode.
//
// The server gives each game a secret token when it is created; seat views
// and moves need it (header X-Play-Token). It is kept in localStorage under
// play.token.<id>, so only the browser that started a game can play it.
// Finished games' log paths go to localStorage "logs.mine", which the replay
// list asks the server for (a public server lists nothing else but samples).

import { $, esc, finalTableHtml, loadGame } from "./common.js";

let shell = null;    // hooks into the replay shell (see initPlay)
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
  document.body.classList.remove("mode-play");
}

function enter() {
  st.active = true;
  document.body.classList.add("mode-play");
  shell.enterPlay();
}

const TOKEN_KEY = (id) => `play.token.${id}`;
const MINE_KEY = "logs.mine";
const MINE_MAX = 50;

function loadToken(id) {
  try { return localStorage.getItem(TOKEN_KEY(id)); } catch { return null; }
}
function saveToken(id, token) {
  try { localStorage.setItem(TOKEN_KEY(id), token); } catch { /* ignore */ }
}

// Log paths of the finished games this browser played, newest first.
export function myLogs() {
  try {
    const v = JSON.parse(localStorage.getItem(MINE_KEY) || "[]");
    return Array.isArray(v) ? v.filter((x) => typeof x === "string") : [];
  } catch { return []; }
}
function rememberLog(path) {
  const list = [path, ...myLogs().filter((p) => p !== path)].slice(0, MINE_MAX);
  try { localStorage.setItem(MINE_KEY, JSON.stringify(list)); } catch { /* ignore */ }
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
  $("final").innerHTML = final ? finalTableHtml(final) : `<p class="muted">The score table appears when the game ends.</p>`;
  if (final) $("final-section").open = true;
}

// ------------------------------------------------------------------ setup
const SETUP_KEY = "play.setup";

export async function showSetup(message = "") {
  enter();
  leaveGameOnly();
  $("step-title").textContent = "New game";
  $("log-meta").textContent = "Play against the bots, or hot-seat with friends.";
  setDrawer({ thinking: `<p class="muted">Bot thinking is shown in replay after a game.</p>` });
  const board = $("board");
  board.innerHTML = `<p class="muted">Loading…</p>`;
  let games;
  try {
    games = await api("/api/play/games");
  } catch (e) {
    board.innerHTML = `<div class="error-box">Could not load games: ${esc(e.message)}</div>`;
    return;
  }
  if (!games.length) {
    board.innerHTML = `<div class="error-box">No game here supports play mode.</div>`;
    return;
  }
  let saved = {};
  try { saved = JSON.parse(localStorage.getItem(SETUP_KEY) || "{}"); } catch { /* ignore */ }
  const game = games.find((g) => g.name === saved.game) || games[0];
  await drawSetup(games, game, saved, message);
}

function leaveGameOnly() {
  st.id = null;
  st.shown = null;
  st.status = null;
}

async function drawSetup(games, game, saved, message) {
  const board = $("board");
  let bots;
  try {
    bots = await api(`/api/play/bots?game=${encodeURIComponent(game.name)}`);
  } catch (e) {
    board.innerHTML = `<div class="error-box">Could not load bots: ${esc(e.message)}</div>`;
    return;
  }
  const n = game.n_players;
  const agents = bots.filter((b) => b.kind === "agent");
  const defBot = (agents[0] || bots[0] || {}).id;
  const prev = saved.game === game.name && Array.isArray(saved.seats) && saved.seats.length === n ? saved.seats : null;
  const seats = Array.from({ length: n }, (_, i) => {
    const s = prev?.[i];
    const bot = s?.bot && bots.some((b) => b.id === s.bot) ? s.bot : defBot;
    return { kind: s?.kind || (i === 0 ? "human" : "bot"), bot, name: s?.name ?? (i === 0 ? "You" : "") };
  });
  const groups = [["Trained agents", agents], ["Scripted bots", bots.filter((b) => b.kind !== "agent")]];
  const botOptions = (sel) => groups.filter(([, list]) => list.length).map(([label, list]) =>
    `<optgroup label="${esc(label)}">${list.map((b) => `<option value="${esc(b.id)}"${b.id === sel ? " selected" : ""}>${esc(b.label)}</option>`).join("")}</optgroup>`).join("");
  board.innerHTML = `<div class="play-setup">
    <form id="play-form" class="setup-card" autocomplete="off">
      <h2>New game</h2>
      ${message ? `<div class="error-box">${esc(message)}</div>` : ""}
      ${games.length > 1 ? `<label class="setup-row">Game <select name="game">${games.map((g) =>
        `<option value="${esc(g.name)}"${g.name === game.name ? " selected" : ""}>${esc(g.title)}</option>`).join("")}</select></label>`
        : `<p class="setup-game">${esc(game.title)} · ${n} players</p>`}
      <div class="seats">
        ${seats.map((s, i) => `<fieldset class="seat-row" data-seat="${i}">
          <legend>Seat P${i + 1}</legend>
          <span class="kind-seg" role="radiogroup" aria-label="Seat P${i + 1} is">
            <label><input type="radio" name="kind${i}" value="human"${s.kind === "human" ? " checked" : ""}><span>Human</span></label>
            <label><input type="radio" name="kind${i}" value="bot"${s.kind === "bot" ? " checked" : ""}><span>Bot</span></label>
          </span>
          <select name="bot${i}" aria-label="Bot for seat P${i + 1}"${s.kind === "bot" ? "" : " disabled"}>${botOptions(s.bot)}</select>
          <input name="name${i}" type="text" maxlength="40" placeholder="${s.kind === "human" ? `Player ${i + 1}` : "bot name (optional)"}"
            value="${esc(s.name)}" aria-label="Name for seat P${i + 1}">
        </fieldset>`).join("")}
      </div>
      <label class="setup-row">Seed <input name="seed" type="number" min="0" step="1" placeholder="random"></label>
      <p class="hint">With two or more humans, a "pass the device" screen hides each hand from the others.</p>
      <div class="setup-actions"><button type="submit" class="primary">Start game</button></div>
    </form>
  </div>`;
  const form = $("play-form");
  form.addEventListener("change", (e) => {
    const m = /^kind(\d+)$/.exec(e.target.name || "");
    if (m) {
      const i = Number(m[1]);
      const isBot = e.target.value === "bot";
      form.elements[`bot${i}`].disabled = !isBot;
      const name = form.elements[`name${i}`];
      name.placeholder = isBot ? "bot name (optional)" : `Player ${i + 1}`;
    }
    if (e.target.name === "game") {
      const g = games.find((x) => x.name === e.target.value);
      drawSetup(games, g, {}, "");
    }
  });
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const body = { game: game.name, seats: [] };
    for (let i = 0; i < n; i++) {
      const kind = form.elements[`kind${i}`].value;
      const seat = { kind, name: form.elements[`name${i}`].value.trim() };
      if (kind === "bot") seat.bot = form.elements[`bot${i}`].value;
      body.seats.push(seat);
    }
    const seed = form.elements.seed.value.trim();
    if (seed !== "") body.seed = Number(seed);
    try { localStorage.setItem(SETUP_KEY, JSON.stringify({ game: game.name, seats: body.seats })); } catch { /* ignore */ }
    const btn = form.querySelector("button[type=submit]");
    btn.disabled = true;
    btn.textContent = "Dealing…";
    try {
      const data = await api("/api/play/new", body);
      saveToken(data.id, data.token);
      await startWith(data);
    } catch (err) {
      btn.disabled = false;
      btn.textContent = "Start game";
      toast(`Could not start: ${err.message}`);
    }
  });
  form.querySelector("input[type=radio]:checked")?.focus();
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
  st.token = loadToken(data.id);
  st.info = data;
  st.ctx = data.context;
  st.status = data;
  st.shown = null;
  st.overDismissed = false;
  st.renderer = await loadGame(data);
  history.replaceState(null, "", `#play=${encodeURIComponent(data.id)}`);
  const names = data.seats.map((s, i) => `P${i + 1} ${s.name}`).join(" · ");
  $("log-meta").innerHTML = `<b>${esc(data.game_title)}</b> · seed ${esc(data.seed)} · ${esc(names)}`;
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
  setDrawer({ thinking: thinkingNote() });
  $("pass-reveal").addEventListener("click", () => { st.shown = seat; showSeat(seat); });
  $("pass-reveal").focus();
}

function thinkingNote() {
  if (st.status?.done && st.status.log_path) {
    return `<p class="muted">The bots' move probabilities and value estimates are saved with this game.</p>
      <a class="link-btn" href="#log=${encodeURIComponent(st.status.log_path)}&step=0">Review in replay ›</a>`;
  }
  return `<p class="muted">Hidden while you play: the bots' thinking would show their hands. It is saved with the game and shown in replay afterwards.</p>`;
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
    st.renderer.renderPlay($("board"), data.view, st.ctx, { seat, onAct: (i) => act(seat, i), locked: !mine });
  } catch (e) {
    console.error(e);
    $("board").innerHTML = `<div class="error-box">Renderer error: ${esc(e.message || e)}</div>`;
    return;
  }
  const others = s.waiting.filter((p) => p !== seat).map(seatName);
  $("step-title").textContent = s.done ? "Game over"
    : mine ? `${data.view.title || ""} · your move, ${seatName(seat)}`
      : `Waiting for ${others.join(", ") || "the others"}`;
  setDrawer({ events: data.history, thinking: thinkingNote(), final: s.done ? s.final : null });
  if (s.done) {
    if (s.log_path) rememberLog(s.log_path);
    shell.refreshLogs();
    if (!st.overDismissed) showOver();
  }
}

async function act(seat, index) {
  if (st.busy) return;
  st.busy = true;
  document.body.classList.add("play-busy");
  try {
    st.status = await api(`/api/play/${encodeURIComponent(st.id)}/act`, { seat, action_index: index }, st.token);
  } catch (e) {
    toast(`Move refused: ${e.message}`);
    st.busy = false;
    document.body.classList.remove("play-busy");
    await showSeat(seat);
    return;
  }
  st.busy = false;
  document.body.classList.remove("play-busy");
  await next();
}

function showOver() {
  const s = st.status;
  const f = s.final;
  const winner = f && f.placing?.length ? f.players[f.placing[0]] : null;
  const box = document.createElement("div");
  box.className = "play-over";
  box.setAttribute("role", "dialog");
  box.setAttribute("aria-label", "Game over");
  box.innerHTML = `<div class="over-card">
    <h2>Game over${winner ? `: ${esc(winner.split(" · ")[0])} wins` : ""}</h2>
    ${f ? finalTableHtml(f) : `<p class="muted">No score table.</p>`}
    <p class="muted small">Saved as ${esc(s.log_path || "?")}</p>
    <div class="over-actions">
      ${s.log_path ? `<a class="btn primary" href="#log=${encodeURIComponent(s.log_path)}&step=0">Review in replay</a>` : ""}
      <a class="btn" href="#play">New game</a>
      <button class="btn" id="over-close">Look at the table</button>
    </div></div>`;
  $("board").appendChild(box);
  box.querySelector("#over-close").addEventListener("click", () => { st.overDismissed = true; box.remove(); });
  box.querySelector(".btn.primary, .btn")?.focus();
}

function toast(msg) {
  const t = document.createElement("div");
  t.className = "toast";
  t.setAttribute("role", "alert");
  t.textContent = msg;
  document.body.appendChild(t);
  setTimeout(() => t.remove(), 4500);
}
