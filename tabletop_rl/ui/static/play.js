// Play mode for the generic shell: a hot-seat game in one browser, each seat
// human or bot. Knows nothing about any game: the server runs the game and
// sends one seat's view at a time (hidden information already removed); the
// game's renderer draws it with renderPlay(container, view, ctx, {seat,
// onAct, locked}) and calls onAct(action_index) for a move.
//
// With two or more humans a "pass the device" screen comes between them, so
// nobody sees another human's hand. Bots move on the server as soon as they
// are pending, or think in this browser if they can (thinker.js). A finished game is saved as a log, to watch at /watch/game.
//
// The server gives each game a secret token when it is created; seat views
// and moves need it (header X-Play-Token). It is kept in localStorage under
// play.token.<id>, so only the browser that started a game can play it.

import { $, afterMoment, BOT, botOptionsHtml, countPickerHtml, esc, fetchJson, finalTableHtml, gameFactsHtml, gameInfos, loadGame, LOST_MOVE, PERSON, playersText, reviewLink, SAVED_NOTE, showOverDialog, toast, untilAnswered, waitingHtml } from "./common.js";
import { accountName } from "./account.js";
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
  if (e.status === 404) showSetup("That game is gone. An unfinished game is kept for about a week after its last move.");
  else if (e.status === 410) showSetup(`That game is gone: ${e.message}.`);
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

// The usual table: you in the first seat, the newest trained bot in the rest.
async function usualSeats(n, bots) {
  const name = (await accountName()) || "You";
  const bot = (bots.find((b) => b.kind === "agent") || bots[0] || {}).id;
  return Array.from({ length: n }, (_, i) => (i ? { kind: "bot", bot, name: "" } : { kind: "human", bot, name }));
}

const loadBots = (game, n) => api(`/api/play/bots?game=${encodeURIComponent(game.name)}&players=${n}`);

// Unnamed trained bots are called by their run, or just "Bot" when there is only one kind
// (the server numbers those with the same name); the server's own default is a file name.
async function deal(game, seats, bots, options = {}) {
  const only = bots.filter((x) => x.kind === "agent").length === 1;
  const body = seats.map((s) => {
    if (s.kind !== "bot") return { kind: s.kind, name: s.name };
    const b = bots.find((x) => x.id === s.bot);
    return { kind: "bot", bot: s.bot, name: s.name || (b?.kind === "agent" ? only ? "Bot" : `Bot ${b.run}` : "") };
  });
  const data = await api("/api/play/new", { game: game.name, seats: body, options, browser: ready() });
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
    const bots = await loadBots(game, game.n_players);
    await deal(game, await usualSeats(game.n_players, bots), bots);
  } catch (e) {
    showSetup(`Could not start: ${e.message}`);
  }
}

function leaveGameOnly() {
  stopWaiting();
  st.id = null;
  st.shown = null;
  st.status = null;
}

// What the players may switch on for this game (the plugin's play_choices).
const choicesHtml = (game, on = {}) => (game.choices || []).map((c) => `<label class="lob-choice">
  <input type="checkbox" name="opt-${esc(c.option)}"${on[c.option] ? " checked" : ""}>
  <span>${esc(c.label)}${c.hint ? `<small>${esc(c.hint)}</small>` : ""}</span></label>`).join("");
const readChoices = (game, form) => Object.fromEntries((game.choices || []).map((c) => [c.option, form.elements[`opt-${c.option}`].checked]));

// The lobby: the games on one side, the chosen game's table on the other.
// "#play" seats people and bots at this screen, "#friends=<game>" opens an online room.
export const showSetup = (message = "") => showLobby({ message });
export const showFriends = (name) => showLobby({ online: true, name });

let lobby = 0;       // bumped on every open: a slow reply must not draw over a newer page

async function showLobby({ online = false, name = "", message = "" }) {
  const turn = ++lobby;
  openForm(online ? "Play with friends" : "New game");
  const [games, infos, mine] = await Promise.all([playable(), gameInfos(), accountName()]);
  if (!games || turn !== lobby || !document.body.classList.contains("mode-setup")) return;
  const saved = savedSetup();
  const L = {
    games, infos, mine, online, turn,
    game: games.find((g) => g.name === (name || saved.game)) || games[0],
    bots: new Map(),                                      // "game/players" -> its bots at that table
    seats: new Map(saved.game ? [[saved.game, saved.seats]] : []),       // game -> who sits where, also beyond the table's size
    counts: new Map(saved.game ? [[saved.game, saved.seats?.length]] : []),   // game -> how many play
    options: new Map(saved.game ? [[saved.game, saved.options]] : []),   // game -> what is switched on
    who: mine || roomName(),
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

// The seats to offer: as last left for this game, else the usual ones.
async function seatsFor(L, game, bots) {
  const usual = await usualSeats(countFor(L, game), bots);
  const kept = L.seats.get(game.name);
  if (!Array.isArray(kept)) return usual;
  const first = kept.findIndex((s) => s.kind === "human");
  return usual.map((u, i) => {
    const s = kept[i];
    if (!s) return u;
    if (L.mine && i === first) return { ...u, kind: "human", name: L.mine };
    return { kind: s.kind || u.kind, bot: bots.some((b) => b.id === s.bot) ? s.bot : u.bot, name: s.name === "You" ? u.name || "You" : s.name ?? u.name };
  });
}

const seatHtml = (s, i, bots) => `<fieldset class="lob-seat">
  <legend class="sr">Seat ${i + 1}</legend>
  <span class="lob-who">${PERSON}${BOT}</span>
  <input name="name${i}" type="text" maxlength="40" placeholder="Name" value="${esc(s.kind === "human" ? s.name : "")}"
    aria-label="Name for seat ${i + 1}"${s.kind === "human" ? "" : " hidden"}>
  <select name="bot${i}" aria-label="Bot for seat ${i + 1}"${s.kind === "bot" ? "" : " hidden"}>${botOptionsHtml(bots, s.bot)}</select>
  <span class="lob-seg" role="radiogroup" aria-label="Seat ${i + 1} is">
    <label><input type="radio" name="kind${i}" value="human"${s.kind === "human" ? " checked" : ""}><span>Person</span></label>
    <label><input type="radio" name="kind${i}" value="bot"${s.kind === "bot" ? " checked" : ""}><span>Bot</span></label>
  </span>
</fieldset>`;

// What the seats don't say by themselves.
function seatsHint(seats) {
  const people = seats.filter((s) => s.kind === "human").length;
  if (!people) return "Nobody is playing yet. Give a person a seat.";
  return people > 1 ? "You share this screen. Hands stay hidden while you pass the device." : "";
}

// The chosen game's side of the lobby. Drawn at once, and again when its bots are in.
async function drawTable(L) {
  const { game, online } = L, n = countFor(L, game), key = `${game.name}/${n}`;
  shell.setRulesGame?.(game.name);
  const current = () => L.turn === lobby && L.game === game && L.online === online && countFor(L, game) === n && $("lob-table");
  const info = L.infos.get(game.name);
  let bots = L.bots.get(key) || null;
  const draw = (body) => {
    const at = document.activeElement?.closest("#lob-table") && document.activeElement;     // a choice just made here keeps the focus
    $("lob-table").innerHTML = `<form id="lob-form" autocomplete="off">
      <h2>${esc(short(game.title))}</h2>
      ${info?.about?.tagline ? `<p class="lob-tag">${esc(info.about.tagline)}</p>` : ""}
      <p class="lob-facts">${gameFactsHtml(info, game)}</p>
      ${countPickerHtml(game.player_counts, n)}
      <div class="lob-seg wide" role="radiogroup" aria-label="Who with">
        <label><input type="radio" name="online" value=""${online ? "" : " checked"}><span>Against bots</span></label>
        <label><input type="radio" name="online" value="1"${online ? " checked" : ""}><span>With friends online</span></label>
      </div>
      ${body}
      <p class="lob-note">${SAVED_NOTE}</p>
    </form>`;
    const form = $("lob-form");
    if (at?.name === "count" || at?.name === "online") form.querySelector(`[name=${at.name}]:checked`)?.focus();
    form.addEventListener("change", (e) => {
      const { name, value } = e.target;
      if (name.startsWith("opt-")) L.options.set(game.name, readChoices(game, form));
      if (name === "count") L.counts.set(game.name, Number(value));
      else if (name === "online") {
        L.online = !!value;
        history.replaceState(null, "", L.online ? `#friends=${encodeURIComponent(game.name)}` : "#play");
      } else return;
      drawTable(L);
    });
    return form;
  };

  if (online) {
    history.replaceState(null, "", `#friends=${encodeURIComponent(game.name)}`);
    const form = draw(`<label class="lob-field">Your name<input name="name" type="text" maxlength="24" value="${esc(L.who)}" required></label>
      ${choicesHtml(game, L.options.get(game.name))}
      <button type="submit" class="primary lob-go">Create a room</button>
      <p class="lob-hint">You get a link to send. Everyone plays on their own phone or computer, and bots can take the empty seats.</p>`);
    form.elements.name.addEventListener("input", (e) => { L.who = e.target.value; });
    onSubmit(form, "Creating…", "Could not create a room", async () => {
      const who = form.elements.name.value.trim();
      if (!who) { form.elements.name.focus(); return false; }
      const counts = game.player_counts.length > 1 ? { n_players: n } : {};
      const id = await createRoom(game.name, who, { ...readChoices(game, form), ...counts });
      location.hash = `room=${encodeURIComponent(id)}`;
      return true;
    });
    return;
  }

  if (!bots) {
    draw(`<div class="lob-seats">${`<div class="lob-seat"></div>`.repeat(n)}</div>
      <p class="lob-hint"></p><button type="submit" class="primary lob-go" disabled>Start playing</button>`);
    try {
      bots = await loadBots(game, n);
      L.bots.set(key, bots);
    } catch (e) {
      if (current()) $("lob-table").querySelector(".lob-seats").innerHTML = `<div class="error-box">Could not load the bots: ${esc(e.message)}. Reload in a few seconds.</div>`;
      return;
    }
  }
  const seats = await seatsFor(L, game, bots);
  if (!current()) return;
  const form = draw(`<div class="lob-seats">${seats.map((s, i) => seatHtml(s, i, bots)).join("")}</div>
    <p class="lob-hint" aria-live="polite"></p>
    ${choicesHtml(game, L.options.get(game.name))}
    <button type="submit" class="primary lob-go">Start playing</button>`);
  const read = () => seats.map((_, i) => {
    const kind = form.elements[`kind${i}`].value;
    return { kind, bot: form.elements[`bot${i}`].value, name: kind === "human" ? form.elements[`name${i}`].value.trim() : "" };
  });
  const describe = () => {
    L.seats.set(game.name, [...read(), ...(L.seats.get(game.name) || []).slice(n)]);
    form.querySelector(".lob-hint").textContent = seatsHint(read());
  };
  describe();
  form.addEventListener("input", (e) => {
    const m = /^kind(\d+)$/.exec(e.target.name || "");
    if (m) {
      form.elements[`bot${m[1]}`].hidden = e.target.value !== "bot";
      form.elements[`name${m[1]}`].hidden = e.target.value === "bot";
    }
    if (e.target.name !== "online" && e.target.name !== "count") describe();
  });
  onSubmit(form, "Dealing…", "Could not start", async () => {
    const chosen = read(), options = readChoices(game, form);
    try { localStorage.setItem(SETUP_KEY, JSON.stringify({ game: game.name, seats: chosen, options })); } catch { /* ignore */ }
    await deal(game, chosen, bots, options);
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
    showSetup("This game was started in another browser. Only that browser can play it; start a new game here.");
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
  st.seen = new Map();
  st.overDismissed = false;
  shell.setRulesGame?.(data.game);
  prepare(data.brains);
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
  if (st.status.thinking && !(await botsThink())) return;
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

// The table waits for bots that think in this browser: show it, and send their
// moves. False if another game or another move has taken over meanwhile.
async function botsThink() {
  const id = st.id, hs = humans();
  const seat = st.shown ?? (hs.length === 1 ? hs[0] : null);
  if (seat !== null) {
    st.shown = seat;
    await showSeat(seat);
  }
  while (st.id === id && st.status.thinking) {
    const t = st.status.thinking;
    const move = await think(t);
    if (st.id !== id || st.status.step !== t.step) return false;
    try {
      st.status = await ask(id, "/bot", { step: t.step, move });
    } catch (e) {
      if (st.id !== id || noGame(e)) return false;
      // refused: let the server choose. Else it was sent twice, or taken back
      // meanwhile: go by the server's table
      st.status = await (e.status === 400 ? ask(id, "/bot", { step: t.step, move: null }) : ask(id, ""));
    }
  }
  return st.id === id;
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
      return api(`/api/play/${encodeURIComponent(id)}/${what}`, { ...body, step, ...(what === "act" ? { browser: ready() } : {}) }, st.token);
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
