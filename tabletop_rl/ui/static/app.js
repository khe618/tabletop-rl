// Generic replay-viewer shell. Knows nothing about any game: it loads the
// game's renderer module (named by the server) and calls
// render(container, view, context) for the current step.
//
// View fields used here: title, marker (optional), events (list of strings).
//
// Layout: a thin bar (transport + step title), a timeline with jump-to
// markers, and the board, which the game renderer owns edge to edge. The log
// list (left) and the details drawer (right: events, bot thinking, final
// score) collapse so the board can take the whole window.
//
// Play mode (play.js) shares the bar, board and drawer: "#play" is the
// new-game form, "#play=<id>" a hot-seat game in progress, "#room=<id>" an
// online room (room.js), "#log=<path>" a replay.

import { $, esc, finalTableHtml, loadGame, myLogs } from "./common.js";
import { initPlay, isPlaying, leave as leavePlay, resumeGame, showSetup } from "./play.js";
import { initRoom, inRoom, leaveRoom, openRoom } from "./room.js";

const ui = {
  logs: [],
  data: null,        // current log detail from the API
  renderer: null,    // the game's renderer module
  step: 0,
  timer: null,
  playing: false,    // autoplay on (it may be waiting for the renderer: see schedule())
  playGen: 0,
  showAllMoves: false,
  sidebarAuto: false,  // the log list was opened for lack of a log: fold it on first pick
  wasAtEnd: false,
};

// ------------------------------------------------------------------ logs list
async function loadList() {
  try {
    // a public server lists only its samples plus the games this browser played
    const mine = myLogs();
    const res = await fetch(mine.length ? `/api/logs?mine=${encodeURIComponent(mine.join(","))}` : "/api/logs");
    ui.logs = await res.json();
  } catch (e) {
    $("log-list").innerHTML = `<p class="error-box">Could not load logs: ${esc(e)}</p>`;
    return;
  }
  renderList();
}

function renderList() {
  const q = $("log-filter").value.trim().toLowerCase();
  const groups = new Map();
  for (const l of ui.logs) {
    const hay = [l.path, l.title, (l.players || []).join(" "), l.winner, l.seed].join(" ").toLowerCase();
    if (q && !hay.includes(q)) continue;
    if (!groups.has(l.dir)) groups.set(l.dir, []);
    groups.get(l.dir).push(l);
  }
  if (!groups.size) {
    $("log-list").innerHTML = `<p class="muted">${ui.logs.length ? "No match." : "No logs found."}</p>`;
    return;
  }
  const current = ui.data?.path;
  let html = "";
  for (const [dir, logs] of groups) {
    html += `<div class="log-group"><h3>${esc(dir === "." ? "logs" : dir)}</h3>`;
    for (const l of logs) {
      const file = l.path.split("/").pop();
      html += `<button class="log-item${l.path === current ? " active" : ""}" data-path="${esc(l.path)}">
        <div class="name">${esc(l.title || file)}${l.annotated ? '<span class="badge">annotated</span>' : ""}</div>
        <div class="sub">${esc(file)}${l.seed !== undefined ? ` · seed ${esc(l.seed)}` : ""}${l.decisions ? ` · ${l.decisions} steps` : ""}</div>
        ${l.error ? `<div class="err">${esc(l.error)}</div>` : (l.winner ? `<div class="sub">winner: ${esc(l.winner)}</div>` : "")}
      </button>`;
    }
    html += "</div>";
  }
  $("log-list").innerHTML = html;
}

// ------------------------------------------------------------------ rules link
// A game plugin may ship a rules page (GET /api/games -> rules URL). The bar
// links to the current game's page, else the first game that has one.
const rules = { byGame: new Map(), first: null };
async function loadRules() {
  try {
    const games = await (await fetch("/api/games")).json();
    for (const g of games) if (g.rules) { rules.byGame.set(g.name, g.rules); rules.first ??= g.rules; }
  } catch { /* no link */ }
  setRulesGame(null);
}
function setRulesGame(game) {
  const href = (game && rules.byGame.get(game)) || rules.first;
  const a = $("rules-link");
  a.hidden = !href;
  if (href) a.href = href;
}

// ------------------------------------------------------------------ one log
async function openLog(path, step = 0) {
  stopPlay();
  if (isPlaying()) leavePlay();
  if (inRoom()) leaveRoom();
  $("board").innerHTML = `<p class="muted">Loading ${esc(path)}…</p>`;
  let data;
  try {
    const res = await fetch(`/api/logs/${path.split("/").map(encodeURIComponent).join("/")}`);
    data = await res.json();
    if (!res.ok) throw new Error(data.detail || res.statusText);
  } catch (e) {
    $("board").innerHTML = `<div class="error-box">Could not open ${esc(path)}: ${esc(e.message || e)}</div>`;
    return;
  }
  ui.renderer = await loadGame(data);
  ui.data = data;
  setRulesGame(data.game);
  const m = data.meta || {};
  $("log-meta").innerHTML = `<b>${esc(data.game_title)}</b> · ${esc(m.title || path)}`
    + (m.seed !== undefined ? ` · seed ${esc(m.seed)}` : "")
    + (m.winner ? ` · winner <b>${esc(m.winner)}</b>` : "");
  $("controls").hidden = false;
  $("timeline").hidden = false;
  $("scrubber").max = data.views.length - 1;
  const last = Math.max(1, data.views.length - 1);
  $("markers").innerHTML = data.views
    .map((v, i) => (v.marker ? `<button data-step="${i}" style="left:${(i / last) * 100}%"
      title="Jump to ${esc(v.marker)}">${esc(v.marker)}</button>` : ""))
    .join("");
  if (ui.sidebarAuto) setSidebar(false);
  renderFinal();
  renderList();
  go(Math.min(Math.max(step, 0), data.views.length - 1));
}

function go(step) {
  if (!ui.data) return;
  const n = ui.data.views.length;
  ui.step = Math.min(Math.max(step, 0), n - 1);
  const view = ui.data.views[ui.step];
  try {
    ui.renderer.render($("board"), view, ui.data.context || {});
  } catch (e) {
    console.error(e);
    $("board").innerHTML = `<div class="error-box">Renderer error: ${esc(e.message || e)}</div>`;
  }
  $("scrubber").value = ui.step;
  $("step-counter").innerHTML = `Step <b>${ui.step}</b> / ${n - 1}`;
  $("step-title").textContent = view.title || "";
  // the marker at or before the current step is "active"
  let active = -1;
  ui.data.views.forEach((v, i) => { if (v.marker && i <= ui.step) active = i; });
  for (const b of $("markers").querySelectorAll("button")) {
    b.classList.toggle("active", Number(b.dataset.step) === active);
  }
  const ev = view.events || [];
  $("events").innerHTML = ev.length ? ev.map((e) => `<li>${esc(e)}</li>`).join("")
    : `<li class="muted">Nothing yet.</li>`;
  renderAnnotations();
  const atEnd = ui.step === n - 1;
  document.querySelector(".final-wrap")?.classList.toggle("at-end", atEnd);
  if (atEnd && !ui.wasAtEnd) $("final-section").open = true;
  ui.wasAtEnd = atEnd;
  history.replaceState(null, "", `#log=${encodeURIComponent(ui.data.path)}&step=${ui.step}`);
}

function renderAnnotations() {
  const rows = ui.data.annotations?.[String(ui.step)];
  const el = $("annotations");
  if (!rows || !rows.length) {
    const any = ui.data.annotations && Object.keys(ui.data.annotations).length;
    el.innerHTML = `<p class="muted">${any ? "No annotations for this decision." : "This log has no annotations (bots that report move probabilities add them)."}</p>`;
    return;
  }
  const K = ui.showAllMoves ? Infinity : 5;
  let html = "";
  for (const r of rows) {
    let value = "";
    if (typeof r.value === "number") {
      const v = Math.max(-1, Math.min(1, r.value));
      const left = v < 0 ? 50 + v * 50 : 50;
      const width = Math.abs(v) * 50;
      const col = v >= 0 ? "var(--good)" : "var(--bad)";
      value = `<span class="ann-value">value ${r.value >= 0 ? "+" : ""}${r.value.toFixed(2)}
        <span class="vbar"><span style="left:${left}%;width:${width}%;background:${col}"></span></span></span>`;
    }
    html += `<div class="ann-player"><div class="ann-head"><span>${esc(r.player)}</span>${value}</div>`;
    const moves = r.moves || [];
    for (const mv of moves.slice(0, K)) {
      html += `<div class="move${mv.chosen ? " chosen" : ""}" title="${esc(mv.label)}">
        <span class="lbl">${mv.chosen ? "✓ " : ""}${esc(mv.label)}</span>
        <span class="bar"><span style="width:${(mv.p * 100).toFixed(1)}%"></span></span>
        <span class="pct">${(mv.p * 100).toFixed(1)}%</span></div>`;
    }
    const chosenHidden = moves.slice(K).find((m) => m.chosen);
    if (chosenHidden) {
      html += `<div class="move chosen"><span class="lbl">✓ ${esc(chosenHidden.label)}</span>
        <span class="bar"><span style="width:${(chosenHidden.p * 100).toFixed(1)}%"></span></span>
        <span class="pct">${(chosenHidden.p * 100).toFixed(1)}%</span></div>`;
    }
    html += "</div>";
  }
  const longest = Math.max(...rows.map((r) => (r.moves || []).length));
  if (longest > 5) {
    html += `<button class="link-btn" id="toggle-moves">${ui.showAllMoves ? "Show top 5" : `Show all moves (${longest})`}</button>`;
  }
  el.innerHTML = html;
}

function renderFinal() {
  $("final").innerHTML = finalTableHtml(ui.data.final);
}

// ------------------------------------------------------------------ playback
// Autoplay shows the next step `speed` ms after the last one. A renderer may
// export whenIdle(): a promise for the end of the current step's must-see
// moment (e.g. a round summary); autoplay waits for it as well.
function startPlay() {
  if (!ui.data) return;
  if (ui.step >= ui.data.views.length - 1) go(0);
  ui.playing = true;
  $("btn-play").textContent = "❚❚";
  schedule();
}
function schedule() {
  const gen = ++ui.playGen;
  const t0 = performance.now();
  let idle;
  try { idle = ui.renderer?.whenIdle?.(); } catch { idle = null; }
  Promise.resolve(idle).catch(() => {}).then(() => {
    if (!ui.playing || gen !== ui.playGen) return;
    ui.timer = setTimeout(tick, Math.max(0, Number($("speed").value) - (performance.now() - t0)));
  });
}
function tick() {
  ui.timer = null;
  if (!ui.playing || !ui.data) return;
  if (ui.step >= ui.data.views.length - 1) { stopPlay(); return; }
  go(ui.step + 1);
  schedule();
}
function stopPlay() {
  if (ui.timer) clearTimeout(ui.timer);
  ui.timer = null;
  ui.playing = false;
  ui.playGen++;
  $("btn-play").textContent = "▶";
}
const togglePlay = () => (ui.playing ? stopPlay() : startPlay());

// ------------------------------------------------------------------ wiring
$("log-list").addEventListener("click", (e) => {
  const b = e.target.closest(".log-item");
  if (!b) return;
  if (phone()) setSidebar(false);
  if (location.hash.startsWith("#log=")) openLog(b.dataset.path);
  else location.hash = `log=${encodeURIComponent(b.dataset.path)}&step=0`;
});
$("log-filter").addEventListener("input", renderList);
function setSidebar(open) {
  $("sidebar").classList.toggle("hidden", !open);
  $("toggle-sidebar").setAttribute("aria-expanded", String(open));
  ui.sidebarAuto = false;
  window.dispatchEvent(new Event("resize"));
}
function setDrawer(open) {
  $("drawer").hidden = !open;
  $("toggle-drawer").setAttribute("aria-expanded", String(open));
  $("toggle-drawer").querySelector(".drawer-arrow").textContent = open ? "◂" : "▸";
  // on a phone the drawer is a full-screen overlay: don't let that decide the desktop default
  if (window.innerWidth >= 720) try { localStorage.setItem("replay.drawer", open ? "1" : "0"); } catch { /* private mode */ }
  window.dispatchEvent(new Event("resize"));
}
$("toggle-sidebar").addEventListener("click", () => setSidebar($("sidebar").classList.contains("hidden")));
// phone overlays: the close buttons, and picking a log closes the log list
for (const b of document.querySelectorAll(".overlay-close")) {
  b.addEventListener("click", () => (b.dataset.close === "drawer" ? setDrawer(false) : setSidebar(false)));
}
const phone = () => window.innerWidth < 720;
$("toggle-drawer").addEventListener("click", () => setDrawer($("drawer").hidden));
$("btn-first").addEventListener("click", () => { stopPlay(); go(0); });
$("btn-prev").addEventListener("click", () => { stopPlay(); go(ui.step - 1); });
$("btn-next").addEventListener("click", () => { stopPlay(); go(ui.step + 1); });
$("btn-last").addEventListener("click", () => { stopPlay(); go(Infinity); });
$("btn-play").addEventListener("click", togglePlay);
$("scrubber").addEventListener("input", (e) => { stopPlay(); go(Number(e.target.value)); });
$("markers").addEventListener("click", (e) => {
  const b = e.target.closest("button");
  if (b) { stopPlay(); go(Number(b.dataset.step)); }
});
$("annotations").addEventListener("click", (e) => {
  if (e.target.id === "toggle-moves") { ui.showAllMoves = !ui.showAllMoves; renderAnnotations(); }
});
document.addEventListener("keydown", (e) => {
  if (!ui.data || e.ctrlKey || e.metaKey || e.altKey) return;
  const tag = document.activeElement?.tagName;
  if (tag === "INPUT" && document.activeElement.type !== "range") return;
  if (tag === "SELECT" || tag === "TEXTAREA") return;
  const keys = {
    ArrowLeft: () => go(ui.step - 1), ArrowRight: () => go(ui.step + 1),
    Home: () => go(0), End: () => go(Infinity), " ": togglePlay,
  };
  if (keys[e.key]) {
    e.preventDefault();
    if (e.key !== " ") stopPlay();
    keys[e.key]();
  } else if (e.key === "d" || e.key === "D") {
    setDrawer($("drawer").hidden);
  } else if (e.key === "l" || e.key === "L") {
    setSidebar($("sidebar").classList.contains("hidden"));
  }
});

function fromHash() {
  const h = new URLSearchParams(location.hash.slice(1));
  return { log: h.get("log"), step: Number(h.get("step") || 0), play: h.has("play"), game: h.get("play"), room: h.get("room") };
}

// ------------------------------------------------------------------ play mode
function enterPlay() {
  stopPlay();
  ui.data = null;
  $("controls").hidden = true;
  $("timeline").hidden = true;
  if (ui.sidebarAuto || window.innerWidth < 1400) setSidebar(false);
  if (window.innerWidth < 720 && !$("drawer").hidden) setDrawer(false);
  renderList();
}
initPlay({ enterPlay, refreshLogs: loadList });
initRoom({ enterRoom: enterPlay, refreshLogs: loadList, setRulesGame });
$("btn-mode-play").addEventListener("click", () => {
  if (location.hash === "#play") showSetup();
  else location.hash = "play";
});

function route(h) {
  if (h.room) {
    if (isPlaying()) leavePlay();
    return openRoom(h.room);
  }
  leaveRoom();
  if (h.play) return h.game ? resumeGame(h.game) : showSetup();
  if (!h.log) return null;
  if (ui.data && ui.data.path === h.log) return go(h.step);
  return openLog(h.log, h.step);
}

// Follow hand-edited or pasted deep links. Our own replaceState calls don't fire hashchange.
window.addEventListener("hashchange", () => route(fromHash()));

let drawerPref = null;
try { drawerPref = localStorage.getItem("replay.drawer"); } catch { /* private mode */ }
setDrawer(window.innerWidth < 720 ? false : drawerPref === null ? window.innerWidth >= 1600 : drawerPref === "1");

await Promise.all([loadList(), loadRules()]);
const initial = fromHash();
// the log list starts open only when there is nothing to watch yet; picking a
// log then folds it away so the board gets the room
const nothing = !initial.log && !initial.play && !initial.room;
setSidebar(nothing && window.innerWidth >= 720);
ui.sidebarAuto = nothing;
route(initial);
