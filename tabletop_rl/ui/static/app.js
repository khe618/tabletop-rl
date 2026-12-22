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
// Play mode (play.js) shares the bar, board and drawer: "#play" (or no
// hash) is the new-game form, "#new=<game>" deals a game with the usual seats
// at once, "#friends=<game>" the online-room form, "#play=<id>" a hot-seat game in progress, "#room=<id>" an
// online room (room.js), "#log=<path>" a replay ("&review=<seat>": go over that
// player's game with the bot, review.js).

import { $, esc, finalTableHtml, loadGame, myLogs } from "./common.js";
import { legendHtml, Outlook, outlookOf, seatName, signed, swings } from "./outlook.js";
import { initPlay, isPlaying, leave as leavePlay, quickStart, resumeGame, showFriends, showSetup } from "./play.js";
import { Review } from "./review.js";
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
  wasAtEnd: false,
  review: null,      // the bot's review of a person's game, when the log has one
  outlook: null,     // graph of the bots' estimates, when the log has them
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
async function openLog(path, step = 0, seat = null) {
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
  renderFinal();
  drawOutlook();
  drawReview(seat);
  renderList();
  setDrawer(drawerDefault(!!ui.outlook));
  go(Math.min(Math.max(step, 0), data.views.length - 1));
}

// Go over a person's game with the bot (the log says whose moves it looked at).
function drawReview(seat) {
  closeReview();
  if (!ui.data.review) return;
  ui.review = new Review({ section: $("review-section"), box: $("review"), strip: $("review-strip") }, ui.data, seat, {
    onStep: (step) => { stopPlay(); if (phone()) setDrawer(false); go(step); },
    onSeat: () => go(ui.step, ui.review.me.seat),
  });
  ui.sitAt = ui.review.me.seat;
}
function closeReview() {
  ui.review?.close();
  ui.review = null;
  ui.sitAt = null;
}

// The bots' estimates over the whole game, and where they moved most.
function drawOutlook() {
  ui.outlook?.close();
  ui.outlook = null;
  const names = (ui.data.meta?.players || []).map(seatName);
  const values = outlookOf(ui.data.annotations, names.length, ui.data.views.length);
  const any = values.some((l) => l.some((v) => v != null));
  $("outlook-section").hidden = !any;
  if (!any) return;
  $("outlook-names").innerHTML = legendHtml(names);
  ui.outlook = new Outlook($("outlook"), {
    values, at: 0, ghost: true, legend: $("outlook-names"), label: "Each bot's estimate of its result, over the game",
    onSeek: (step) => { stopPlay(); go(step); },
  });
  $("swings").innerHTML = swings(values).map((s) => `<li><button data-step="${s.at}" style="--c:var(--seat-${(s.seat % 6) + 1})">
    <span><i></i>${esc(names[s.seat])}, ${esc(String(ui.data.views[s.at].title || `step ${s.at}`).split(" · ").slice(0, 2).join(", "))}</span><b>${signed(s.by)}</b></button></li>`).join("");
}
$("swings").addEventListener("click", (e) => {
  const b = e.target.closest("button");
  if (b) { stopPlay(); go(Number(b.dataset.step)); }
});

// seat: also move to that player's place at the table
function go(step, seat = ui.sitAt) {
  if (!ui.data) return;
  const n = ui.data.views.length;
  ui.step = Math.min(Math.max(step, 0), n - 1);
  const view = ui.data.views[ui.step];
  try {
    ui.renderer.render($("board"), view, ui.data.context || {}, seat == null ? {} : { seat });
    ui.sitAt = null;       // after that the viewer may sit anywhere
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
  ui.outlook?.go(ui.step);
  ui.review?.go(ui.step);
  const atEnd = ui.step === n - 1;
  document.querySelector(".final-wrap")?.classList.toggle("at-end", atEnd);
  if (atEnd && !ui.wasAtEnd) $("final-section").open = true;
  ui.wasAtEnd = atEnd;
  history.replaceState(null, "", `#log=${encodeURIComponent(ui.data.path)}&step=${ui.step}${ui.review ? `&review=${ui.review.me.seat}` : ""}`);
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
      value = `<span class="ann-value">chances ${signed(r.value)}
        <span class="vbar"><span style="left:${left}%;width:${width}%;background:${col}"></span></span></span>`;
    }
    html += `<div class="ann-player"><div class="ann-head"><span><i style="--c:var(--seat-${(r.seat % 6) + 1})"></i>${esc(seatName(ui.data.meta?.players?.[r.seat] || r.player))}</span>${value}</div>`;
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
  window.dispatchEvent(new Event("resize"));
}
function setDrawer(open) {
  $("drawer").hidden = !open;
  $("toggle-drawer").setAttribute("aria-expanded", String(open));
  $("toggle-drawer").querySelector(".drawer-arrow").textContent = open ? "◂" : "▸";
  window.dispatchEvent(new Event("resize"));
}
// Open by default beside an annotated replay, where it holds the bots' view of
// the game; elsewhere only on wide screens. Opening or closing it by hand wins.
function drawerDefault(annotated) {
  if (window.innerWidth < 720) return false;    // a full-screen overlay there
  let pref = null;
  try { pref = localStorage.getItem("replay.details"); } catch { /* private mode */ }
  return pref ? pref === "1" : window.innerWidth >= (annotated ? 1100 : 1600);
}
function toggleDrawer(open) {
  setDrawer(open);
  if (window.innerWidth >= 720) try { localStorage.setItem("replay.details", open ? "1" : "0"); } catch { /* private mode */ }
}
$("toggle-sidebar").addEventListener("click", () => setSidebar($("sidebar").classList.contains("hidden")));
// phone overlays: the close buttons, and picking a log closes the log list
for (const b of document.querySelectorAll(".overlay-close")) {
  b.addEventListener("click", () => (b.dataset.close === "drawer" ? toggleDrawer(false) : setSidebar(false)));
}
const phone = () => window.innerWidth < 720;
$("toggle-drawer").addEventListener("click", () => toggleDrawer($("drawer").hidden));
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
    toggleDrawer($("drawer").hidden);
  } else if (e.key === "l" || e.key === "L") {
    setSidebar($("sidebar").classList.contains("hidden"));
  }
});

function fromHash() {
  const h = new URLSearchParams(location.hash.slice(1));
  return { log: h.get("log"), step: Number(h.get("step") || 0), play: h.has("play"), game: h.get("play"), room: h.get("room"),
    quick: h.get("new"), review: h.has("review") ? Number(h.get("review")) : null, auto: h.has("auto"), friends: h.has("friends") ? h.get("friends") : null };
}

// ------------------------------------------------------------------ play mode
function enterPlay() {
  stopPlay();
  ui.data = null;
  closeReview();
  $("controls").hidden = true;
  $("timeline").hidden = true;
  if (window.innerWidth < 1400) setSidebar(false);
  $("outlook-section").hidden = true;
  setDrawer(drawerDefault(false));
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
  if (h.quick) return quickStart(h.quick);
  if (h.friends !== null) return showFriends(h.friends);
  if (!h.log) return h.game ? resumeGame(h.game) : showSetup();
  if (ui.data && ui.data.path === h.log) return go(h.step);
  return openLog(h.log, h.step, h.review).then(() => { if (h.auto) startPlay(); });
}

// Follow hand-edited or pasted deep links. Our own replaceState calls don't fire hashchange.
window.addEventListener("hashchange", () => route(fromHash()));

setDrawer(drawerDefault(false));

await Promise.all([loadList(), loadRules()]);
setSidebar(false);
route(fromHash());
