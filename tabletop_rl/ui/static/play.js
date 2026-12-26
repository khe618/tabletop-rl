// Play mode for the generic shell: the table where every new game is set up, and
// a game against bots in one browser. Knows nothing about any game: the server runs
// the game and sends one seat's view at a time (hidden information already removed);
// the game's renderer draws it with renderPlay(container, view, ctx, {seat,
// onAct, locked}) and calls onAct(action_index) for a move.
//
// A table with friends becomes an online room (room.js). Games that several people
// share on one screen can't be started here any more, but those begun earlier, or over
// the API, still open: a "pass the device" screen comes between their players, so
// nobody sees another's hand. Bots move on the server as soon as they are pending, or
// think in this browser if they can (thinker.js, python.js). A finished game is saved as a log, to
// watch at /watch/game.
//
// The server gives each game a secret token when it is created; seat views
// and moves need it (header X-Play-Token). It is kept in localStorage under
// play.token.<id>, so only the browser that started a game can play it.

import { $, afterMoment, BOT, botOptionsHtml, countPickerHtml, esc, fetchGame, fetchJson, finalTableHtml, gameFactsHtml, gameInfos, loadGame, LOST_MOVE, PERSON, playersText, reviewLink, SAVED_NOTE, showOverDialog, toast, untilAnswered, waitingHtml } from "./common.js";
import { accountName } from "./account.js";
import { botsReady, canReview, played, playOn, prepareBots, reviewSoon } from "./python.js";
import { createRoom, roomName } from "./room.js";
import { prepare, ready, think } from "./thinker.js";

let shell = null;    // hooks into the shell (see initPlay)
const st = {
  active: false,
  id: null,
  token: null,       // this game's secret (from POST /api/play/new)
  info: null,        // renderer, stylesheet, game_title, context
  ctx: null,
  status: null,
  renderer: null,
  seen: new Map(),   // seat -> the last step it was shown
  shown: null,       // seat whose view is on screen (null: pass screen / none)
  busy: false,
  overDismissed: false,
};

export function initPlay(hooks) { shell = hooks; }
export const isPlaying = () => st.active;

// a request that nobody answers must not hold up, or show on, the next page
function stopWaiting() {
  st.busy = false;
  document.body.classList.remove("play-busy");
  $("room-float").hidden = true;
  $("room-float").innerHTML = "";
}

export function leave() {
  if (st.active) stopWaiting();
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

const api = (path, body, token = null) => fetchJson(path, token ? { "X-Play-Token": token } : {}, body);

// A request of the game on screen: while the server doesn't answer, the table
// stays, a notice says so, and it is asked again.
function ask(id, path, body) {
  return untilAnswered(() => api(`/api/play/${encodeURIComponent(id)}${path}`, body, st.token),
    { alive: () => st.active && st.id === id, tell });
}

function tell(since, slow = false) {
  const f = $("room-float");
  const back = since === null && f.querySelector(".conn");
  f.innerHTML = since === null ? "" : waitingHtml(since, "a week", slow);
  f.hidden = since === null;
  if (back) toast("The server is back. Your game carries on.", "info");
}

// The server has answered, but not with a game to play.
function noGame(e) {
  if (e.status === 404) showSetup({ message: "That game is gone. An unfinished game is kept for about a week after its last move." });
  else if (e.status === 410) showSetup({ message: `That game is gone: ${e.message}.` });
  else return false;
  return true;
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

// The table for ``n``, as ``kept`` from the last time where that fits: you in the first
// seat and the newest trained bot in the rest, unless it says otherwise.
function seatsFor(kept, n, bots) {
  const usual = (bots.find((b) => b.kind === "agent") || bots[0] || {}).id;
  const others = kept.filter((s) => s.kind !== "you");
  const seats = Array.from({ length: n - 1 }, (_, i) => ({
    kind: others[i]?.kind === "friend" ? "friend" : "bot",
    bot: bots.some((b) => b.id === others[i]?.bot) ? others[i].bot : usual,
  }));
  seats.splice(Math.max(0, kept.findIndex((s) => s.kind === "you")), 0, { kind: "you" });
  return seats;
}

const loadBots = (game, n) => api(`/api/play/bots?game=${encodeURIComponent(game.name)}&players=${n}`);

// While someone is still choosing: load what this table's bots need to think in this browser
// (python.js), so that they are ready sooner. Waits a moment, for people who look around.
const warm = { key: null, timer: 0 };
const warmKey = (game, seats) => {
  const bots = new Set(seats.filter((s) => s.kind !== "you").map((s) => (s.kind === "bot" ? s.bot : null)));
  return bots.size === 1 && !bots.has(null) ? `game=${encodeURIComponent(game.name)}&players=${seats.length}&bot=${encodeURIComponent([...bots][0])}` : null;
};
function warmUp(game, seats, current) {
  clearTimeout(warm.timer);
  const key = warmKey(game, seats);
  if (!key || key === warm.key || navigator.connection?.saveData) return;
  warm.timer = setTimeout(async () => {
    try {
      if (!current()) return;
      const got = await api(`/api/play/ahead?${key}`);
      if (!current()) return;
      await fetchGame(got.table);       // the bots' files are large: the table goes first
      if (!current()) return;
      warm.key = key;
      prepare(got.brains);
      prepareBots(got.python);
    } catch { /* the game asks again */ }
  }, 800);
}

// Seats of kind "you", "bot" or "friend". Unnamed trained bots are called by their run, or just "Bot" when there is only one kind
// (the server numbers those with the same name); the server's own default is a file name.
async function deal(game, seats, bots, name, options = {}) {
  const only = bots.filter((x) => x.kind === "agent").length === 1;
  const body = seats.map((s) => {
    if (s.kind === "you") return { kind: "human", name };
    const b = bots.find((x) => x.id === s.bot);
    return { kind: "bot", bot: s.bot, name: b?.kind === "agent" ? only ? "Bot" : `Bot ${b.run}` : "" };
  });
  const here = warm.key === warmKey(game, seats) && botsHere();
  if (!botsReady()) {       // the table goes first; what has already arrived stays in the browser's cache
    prepareBots(null);
    warm.key = null;
  }
  const data = await api("/api/play/new", { game: game.name, seats: body, options, browser: here });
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

// "#new=<game>" (links in articles): straight to the table with the usual seats.
export async function quickStart(name) {
  openForm("New game");
  $("board").innerHTML = `<p class="muted">Dealing…</p>`;
  const games = await playable();
  if (!games) return;
  const game = games.find((g) => g.name === name);
  if (!game) { showSetup({ message: `There's no game called ${name} here.` }); return; }
  try {
    const bots = await loadBots(game, game.n_players);
    await deal(game, seatsFor([], game.n_players, bots), bots, (await accountName()) || "You");
  } catch (e) {
    showSetup({ message: `Could not start: ${e.message}` });
  }
}

function leaveGameOnly() {
  stopWaiting();
  st.id = null;
  st.shown = null;
  clearTimeout(warm.timer);
  warm.key = null;
  prepareBots(null);
  st.status = null;
}

// What the players may switch on for this game (the plugin's play_choices).
const choicesHtml = (game, on = {}) => (game.choices || []).map((c) => `<label class="lob-choice">
  <input type="checkbox" name="opt-${esc(c.option)}"${on[c.option] ? " checked" : ""}>
  <span>${esc(c.label)}${c.hint ? `<small>${esc(c.hint)}</small>` : ""}</span></label>`).join("");
const readChoices = (game, form) => Object.fromEntries((game.choices || []).map((c) => [c.option, form.elements[`opt-${c.option}`].checked]));

// The lobby: the games on one side, the chosen game's table on the other, where every
// seat but yours takes a bot or a friend. "#play", or "#setup=<game>" for that game.
let lobby = 0;       // bumped on every open: a slow reply must not draw over a newer page

export async function showSetup({ name = "", message = "" } = {}) {
  const turn = ++lobby;
  openForm("New game");
  const [games, infos, mine] = await Promise.all([playable(), gameInfos(), accountName()]);
  if (!games || turn !== lobby || !document.body.classList.contains("mode-setup")) return;
  const saved = savedSetup();
  const L = {
    games, infos, turn,
    game: games.find((g) => g.name === (name || saved.game)) || games[0],
    bots: new Map(),                                      // "game/players" -> its bots at that table
    seats: new Map(Array.isArray(saved.seats) ? [[saved.game, saved.seats]] : []),       // game -> who sits where
    counts: new Map(saved.game ? [[saved.game, saved.seats?.length]] : []),   // game -> how many play
    options: new Map(saved.game ? [[saved.game, saved.options]] : []),   // game -> what is switched on
    who: mine || saved.name || roomName(),
  };
  $("board").innerHTML = `<div class="lob">
    <section class="lob-games">
      <h1 id="lob-title">Choose a game</h1>
      <div class="lob-tiles" role="radiogroup" aria-labelledby="lob-title">${games.map((g) => tileHtml(g, infos.get(g.name), g === L.game)).join("")}</div>
    </section>
    <section class="lob-table" aria-label="Your table">
      ${message ? `<div class="error-box" role="alert">${esc(message)}</div>` : ""}
      <div id="lob-table"></div>
    </section>
  </div>`;
  const tiles = $("board").querySelector(".lob-tiles");
  tiles.addEventListener("change", (e) => {
    L.game = games.find((g) => g.name === e.target.value);
    history.replaceState(null, "", `#setup=${encodeURIComponent(L.game.name)}`);
    drawTable(L);
  });
  const on = tiles.querySelector(":checked").closest("label");
  tiles.scrollLeft = on.offsetLeft - tiles.offsetLeft - (tiles.clientWidth - on.offsetWidth) / 2;     // a strip on phones
  await drawTable(L);
}

function tileHtml(g, info, on) {
  const pic = info?.about?.tile || info?.about?.image;
  return `<label class="lob-tile"><input type="radio" name="game" value="${esc(g.name)}"${on ? " checked" : ""}>
    <span class="lob-pic" aria-hidden="true">${pic ? `<img src="${esc(pic)}" alt="">` : esc(g.title[0])}</span>
    <span class="lob-name">${esc(short(g.title))}</span><span class="lob-n">${esc(playersText(g))}</span></label>`;
}

// How many play the chosen game: as last left, else its usual number.
const countFor = (L, game) => (game.player_counts.includes(L.counts.get(game.name)) ? L.counts.get(game.name) : game.n_players);

const seatHtml = (s, i, bots, n, who) => `<fieldset class="lob-seat kind-${s.kind}">
  <legend class="sr">Seat ${i + 1}</legend>
  <span class="lob-who">${s.kind === "bot" ? BOT : PERSON}</span>
  ${s.kind === "you" ? `<input name="name" type="text" maxlength="24" placeholder="Your name" value="${esc(who)}" aria-label="Your name">
  <select name="seat" class="lob-order" aria-label="Your seat">${Array.from({ length: n }, (_, k) => `<option value="${k}"${k === i ? " selected" : ""}>Seat ${k + 1}</option>`).join("")}</select>`
    : `${s.kind === "bot" ? `<select name="bot${i}" aria-label="Bot for seat ${i + 1}">${botOptionsHtml(bots, s.bot)}</select>` : `<span class="lob-open">Joins by link</span>`}
  <span class="lob-seg" role="radiogroup" aria-label="Seat ${i + 1} is for">
    <label><input type="radio" name="kind${i}" value="bot"${s.kind === "bot" ? " checked" : ""}><span>Bot</span></label>
    <label><input type="radio" name="kind${i}" value="friend"${s.kind === "friend" ? " checked" : ""}><span>Friend</span></label>
  </span>`}
</fieldset>`;

// The chosen game's side of the lobby. Drawn at once, and again when its bots are in
// and whenever who sits where changes.
async function drawTable(L) {
  const { game } = L, n = countFor(L, game), key = `${game.name}/${n}`;
  shell.setRulesGame?.(game.name);
  const current = () => L.turn === lobby && L.game === game && countFor(L, game) === n && $("lob-table");
  const info = L.infos.get(game.name), bots = L.bots.get(key);
  const seats = bots && seatsFor(L.seats.get(game.name) || [], n, bots);
  const friends = !!seats?.some((s) => s.kind === "friend");
  const at = document.activeElement?.closest("#lob-table") && document.activeElement;     // a choice just made here keeps the focus
  $("lob-table").innerHTML = `<form id="lob-form" autocomplete="off">
    <h2>${esc(short(game.title))}</h2>
    ${info?.about?.tagline ? `<p class="lob-tag">${esc(info.about.tagline)}</p>` : ""}
    <p class="lob-facts">${gameFactsHtml(info, game)}</p>
    ${countPickerHtml(game.player_counts, n)}
    <div class="lob-seats">${seats ? seats.map((s, i) => seatHtml(s, i, bots, n, L.who)).join("") : `<div class="lob-seat"></div>`.repeat(n)}</div>
    ${choicesHtml(game, L.options.get(game.name))}
    <button type="submit" class="primary lob-go"${seats ? "" : " disabled"}>${friends ? "Get the invite link" : "Start playing"}</button>
    ${friends ? `<p class="lob-hint">Send the link to your friends. Everyone plays on their own phone or computer.</p>` : ""}
    <p class="lob-note">${SAVED_NOTE}</p>
  </form>`;
  const form = $("lob-form");
  if (at?.name) (form.querySelector(`[name="${at.name}"]:checked`) || form.querySelector(`[name="${at.name}"]`))?.focus();
  form.addEventListener("input", (e) => { if (e.target.name === "name") L.who = e.target.value; });
  form.addEventListener("change", (e) => {
    const { name, value } = e.target, [, what, i] = /^(kind|bot)(\d+)$/.exec(name) || [];
    if (name.startsWith("opt-")) L.options.set(game.name, readChoices(game, form));
    if (name === "count") L.counts.set(game.name, Number(value));
    else if (what) {
      seats[i][what] = value;
      L.seats.set(game.name, seats);
    } else if (name === "seat") {
      const others = seats.filter((s) => s.kind !== "you");
      others.splice(Number(value), 0, { kind: "you" });
      L.seats.set(game.name, others);
    } else return;
    drawTable(L);
  });

  if (!seats) {
    try {
      L.bots.set(key, await loadBots(game, n));
    } catch (e) {
      if (current()) $("lob-table").querySelector(".lob-seats").innerHTML = `<div class="error-box">Could not load the bots: ${esc(e.message)}. Reload in a few seconds.</div>`;
      return;
    }
    if (current()) await drawTable(L);
    return;
  }
  warmUp(game, seats, () => current() && st.id === null);
  onSubmit(form, friends ? "Creating…" : "Dealing…", friends ? "Could not create the game" : "Could not start", async () => {
    const who = L.who.trim(), options = readChoices(game, form);
    if (friends && !who) {
      toast("Type your name first, so your friends know who invites them.");
      form.elements.name.focus();
      return false;
    }
    try { localStorage.setItem(SETUP_KEY, JSON.stringify({ game: game.name, name: who, seats, options })); } catch { /* ignore */ }
    if (friends) {
      const counts = game.player_counts.length > 1 ? { n_players: n } : {};
      const id = await createRoom(game.name, who, { ...options, ...counts }, seats.map((s) => (s.kind === "bot" ? s : { kind: s.kind === "you" ? "you" : "open" })));
      location.hash = `room=${encodeURIComponent(id)}`;
    } else await deal(game, seats, bots, who || "You", options);
    return true;
  });
}

// Runs the form's one action with its button busy; a failure, or false, gives the button back.
function onSubmit(form, busy, failed, run) {
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const btn = form.querySelector("button[type=submit]"), label = btn.textContent;
    btn.disabled = true;
    btn.textContent = busy;
    let done = false;
    try {
      done = await run();
    } catch (err) {
      toast(`${failed}: ${err.message}`);
    }
    if (!done) { btn.disabled = false; btn.textContent = label; }
  });
}

// ------------------------------------------------------------------ game
export async function resumeGame(id) {
  enter();
  if (!loadToken(id)) {
    showSetup({ message: "This game was started in another browser. Only that browser can play it; start a new game here." });
    return;
  }
  $("board").innerHTML = `<p class="muted">Loading game…</p>`;
  st.id = id;
  try {
    const data = await ask(id, "");
    if (st.id !== id) return;
    await startWith(data, true);
  } catch (e) {
    if (st.id !== id) return;       // left meanwhile
    if (!noGame(e)) {
      $("board").innerHTML = `<div class="error-box">Could not load the game: ${esc(e.message)} <button class="btn" id="load-again">Try again</button></div>`;
      $("load-again").addEventListener("click", () => resumeGame(id));
    }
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
  st.drawn = null;           // the step on screen
  st.seen = new Map();
  st.overDismissed = false;
  shell.setRulesGame?.(data.game);
  st.renderer = await loadGame(data);
  if (st.id !== data.id) return;       // left meanwhile
  document.body.classList.remove("mode-setup");
  history.replaceState(null, "", `#play=${encodeURIComponent(data.id)}`);
  $("log-meta").textContent = data.game_title;
  shell.setRulesGame(data.game);
  // Python's large files wait for the table, unless they are here since the lobby: the server thinks meanwhile
  prepare(data.brains);
  // (and never the bots of the game before; if those are here, only a little is missing for the new ones)
  prepareBots(!data.done && (warm.key || botsReady()) ? data.python : null);
  // a resumed hot-seat game starts on the pass screen like any hand-over
  await next(resumed);
  if (st.id === data.id && !st.status.done) prepareBots(data.python);
}

const humans = () => st.status.seats.map((s, i) => (s.kind === "human" ? i : -1)).filter((i) => i >= 0);
const seatName = (p) => st.status.seats[p].name;

async function next(forcePass = false) {
  const turn = st.turn = {}, shown = st.shown, step = st.drawn;
  if (st.status.thinking) {
    if (!(await botsThink()) || st.turn !== turn) return;       // a newer one has taken over
    // they chose at the same time as this person, who may be in the middle of it
    if (st.shown !== null && st.shown === shown && st.drawn === step && st.status.step === step && st.status.waiting.includes(shown)) return;
  }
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
  // two answers crossed on their way: the table waits for the bots after all
  if (st.turn === turn && st.status?.thinking && !st.thinkers) await next();
}

// Bots of this game can think in this browser: small ones (thinker.js) or in Python (python.js).
const botsHere = () => ready() || botsReady();

// The table waits for bots that think in this browser: show it, and send their
// moves. False if another game has taken over meanwhile.
async function botsThink() {
  const id = st.id, hs = humans();
  const seat = st.shown ?? (hs.length === 1 ? hs[0] : null);
  if (seat !== null && !(st.drawn === st.status.step && st.shown === seat && st.status.waiting.includes(seat))) {
    st.shown = seat;
    await showSeat(seat);
  }
  if (st.id !== id) return false;
  // people who choose at the same time may do so while the bots think: one loop for all
  if (st.thinkers?.id !== id) {
    const run = { id };
    st.thinkers = run;
    run.done = theyThink(id).finally(() => { if (st.thinkers === run) st.thinkers = null; });
  }
  await st.thinkers?.done;
  return st.id === id;
}

async function theyThink(id) {
  while (st.id === id && st.status.thinking) {
    const t = st.status.thinking;
    let moves = null;
    if (t.position) {
      const move = await think(t);
      moves = move && [{ seat: t.seat, ...move }];
    } else if (t.table) moves = await playOn(t.table);
    if (st.id !== id) return;
    if (st.status.step !== t.step) continue;         // taken back meanwhile
    try {
      st.status = await ask(id, "/bot", { step: t.step, moves });
    } catch (e) {
      if (st.id !== id || noGame(e)) return;
      // refused: let the server choose. Else it was sent twice, or taken back
      // meanwhile: go by the server's table
      st.status = await ask(id, "");
      if (e.status === 400 && st.status.thinking) st.status = await ask(id, "/bot", { step: st.status.step, moves: null });
    }
  }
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
  const id = st.id;
  const since = st.seen.get(seat);
  let data;
  try {
    data = await ask(id, `/view?seat=${seat}${since === undefined ? "" : `&since=${since}`}`);
  } catch (e) {
    if (st.id === id && !noGame(e)) $("board").innerHTML = `<div class="error-box">Could not load the table: ${esc(e.message)}</div>`;
    return;
  }
  if (st.id !== id || st.shown !== seat) return;   // a newer screen took over meanwhile
  st.status = data.status;
  st.seen.set(seat, data.status.step);
  st.drawn = data.status.step;
  const s = data.status;
  const mine = !s.done && s.waiting.includes(seat);
  try {
    st.renderer.renderPlay($("board"), data.view, st.ctx, { seat, onAct: (i, then) => act(seat, i, then), onUndo: s.undo === seat ? () => undo(seat) : null, locked: !mine, waiting: s.waiting, history: data.history, final: s.done ? s.final : null, steps: data.steps || [] });
  } catch (e) {
    console.error(e);
    $("board").innerHTML = `<div class="error-box">Renderer error: ${esc(e.message || e)}</div>`;
    return;
  }
  const others = s.waiting.filter((p) => p !== seat).map(seatName);
  $("step-title").textContent = s.done ? "Game over"
    : mine ? `${data.view.title || ""} · your move, ${seatName(seat)}`
      : s.thinking ? `${seatName(s.thinking.seat)} is thinking…`
        : `Waiting for ${others.join(", ") || "the others"}`;
  setDrawer({ events: data.history, thinking: s.done && s.log_path ? reviewLink(s, seat) : "", final: s.done ? s.final : null });
  if (s.done) {
    prepareBots(null);       // makes room for the review
    if (s.log_path && s.reviewed.length && st.reviewing !== id) {
      st.reviewing = id;
      played(s.log_path, { play: id, token: st.token });
      reviewSoon(s.log_path, () => st.active && st.id === id);
    }
    if (!st.overDismissed) showOver();
  }
}

const act = (seat, index, then = []) => send(seat, "act", { seat, action_index: index, then }, "Move refused");
const undo = (seat) => send(seat, "undo", { seat }, "Could not take it back");

async function send(seat, what, body, failed) {
  if (st.busy) return;
  const id = st.id, step = st.status.step;
  let asked = 0;
  st.busy = true;
  document.body.classList.add("play-busy");
  try {
    const status = await untilAnswered(() => {
      asked++;
      return api(`/api/play/${encodeURIComponent(id)}/${what}`, { ...body, step, ...(what === "act" ? { browser: botsHere(), reviews: canReview() } : {}) }, st.token);
    }, { alive: () => st.active && st.id === id, tell });
    if (st.id !== id) return;
    st.status = status;
  } catch (e) {
    if (st.id !== id) return;
    st.busy = false;
    document.body.classList.remove("play-busy");
    if (noGame(e)) return;
    // sent more than once: the first may have arrived, so look at the table before complaining
    if (asked === 1 && e.status !== 409) toast(`${failed}: ${e.message}`);
    await showSeat(seat);
    if (st.id !== id) return;
    if (st.status.step < step) toast(LOST_MOVE);
    else if (st.status.step > step || !st.status.waiting.includes(seat)) await next();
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
