// The replay viewer (/watch/game). Knows nothing about any game: it loads the
// game's renderer module (named by the server) and calls
// render(container, view, context, {seat, odds, final}) for the current step:
// odds are the step's annotation rows and final the score table on the last
// step, for a renderer that can show them on its table.
//
// View fields used here: title, marker (optional), events (list of strings).
//
// Layout: a thin bar (transport + step title), a timeline with jump-to
// markers, the board, which the game renderer owns edge to edge, and the
// details drawer (win chances, this move, the review, events, final score).
//
// "#log=<path>&step=<n>" opens a replay; "&review=<seat>" goes over that
// player's game with the bot (review.js), from the first costly move unless a
// step is given; "&auto" starts playing it.

import { EV_HELP, evLoss, $, esc, finalTableHtml, loadGame } from "./common.js";
import { legendHtml, Outlook, outlookOf, seatName } from "./outlook.js";
import { analysis, review } from "./python.js";
import { Review } from "./review.js";
import { percent, WinChart } from "./winchart.js";

const ui = {
  data: null,        // current log detail from the API
  renderer: null,    // the game's renderer module
  step: 0,
  timer: null,
  playing: false,    // autoplay on (it may be waiting for the renderer: see schedule())
  playGen: 0,
  showAllMoves: false,
  wasAtEnd: false,
  review: null,      // the bot's review of a person's game, when the log has one
  analysis: null,    // how far the server is with what each move was worth
  wins: null,        // graph of the win chances
  outlook: null,     // graph of the bots' estimates, when there are no win chances
  showOthers: false,
};

// ------------------------------------------------------------------ one log
async function openLog(path, step = null, seat = null) {
  stopPlay();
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
  const m = data.meta || {};
  $("log-meta").textContent = m.title || path;
  $("log-meta").title = [data.game_title, m.seed !== undefined && `seed ${m.seed}`, m.winner && `won by ${m.winner}`].filter(Boolean).join(", ");
  $("controls").hidden = false;
  $("timeline").hidden = false;
  $("scrubber").max = data.views.length - 1;
  const last = Math.max(1, data.views.length - 1);
  $("markers").innerHTML = data.views
    .map((v, i) => (v.marker ? `<button data-step="${i}" style="--at:${i / last}"
      title="Jump to ${esc(v.marker)}">${esc(v.marker)}</button>` : ""))
    .join("");
  renderFinal();
  ui.wins?.close();
  ui.wins = null;
  ui.step = 0;
  ui.analysis = { state: data.wins ? "done" : "working", progress: 0 };
  drawReview(seat);
  setDrawer(drawerDefault(!!(data.wins || Object.keys(data.annotations || {}).length)));
  drawChart();
  go(step ?? ui.review?.order[0] ?? 0);
  if (!data.wins) followAnalysis(data);
  linkProfiles(data);
}

// The people in it who have a public profile.
async function linkProfiles(data) {
  $("profiles").hidden = true;
  let players = [];
  try { ({ players } = await (await fetch(`/api/players?${new URLSearchParams({ log: data.path })}`)).json()); } catch { /* no links, then */ }
  if (ui.data !== data || !players?.length) return;
  $("profiles").innerHTML = `Player profiles: ${players.map((p) => `<a href="/players/${esc(p.id)}">${esc(seatName(data.meta?.players?.[p.seat] ?? "Player"))}</a>`).join(", ")}`;
  $("profiles").hidden = false;
}

// Go over a person's game with the bot (the log says whose moves it looked at).
function drawReview(seat) {
  closeReview();
  if (!ui.data.review) return;
  ui.review = new Review({ section: $("review-section"), box: $("review"), strip: $("review-strip"), marks: $("diffs") }, ui.data, seat, {
    onStep: (step) => { stopPlay(); if (phone()) setDrawer(false); go(step); },
    onSeat: () => { drawChart(); go(ui.step, ui.review.me.seat); },
  });
  ui.review.update(ui.analysis.state, ui.analysis.progress);
  ui.sitAt = ui.review.me.seat;
}
function closeReview() {
  ui.review?.close();
  ui.review = null;
  ui.sitAt = null;
}

// Each player's chance to win over the whole game; the bots' own estimates
// where the server can't work that out.
function drawChart() {
  const names = (ui.data.meta?.players || []).map(seatName);
  const seek = (step) => { stopPlay(); go(step); };
  const wins = ui.data.wins;
  const working = ui.analysis?.state === "working";
  const values = wins || working ? [] : outlookOf(ui.data.annotations, names.length, ui.data.views.length);
  const any = values.some((l) => l.some((v) => v != null));
  $("wins-section").hidden = !wins && !working;
  $("wins-wait").hidden = !working;
  if (working) {
    $("wins-wait").querySelector("span").textContent = wins ? "Checking each move" : "Playing the game out";
    $("wins-wait").querySelector("i i").style.width = `${Math.max(3, ui.analysis.progress * 100)}%`;
  }
  if (wins && ui.wins) ui.wins.update(wins);
  else if (wins) ui.wins = new WinChart($("wins"), { wins, names, views: ui.data.views, onSeek: seek });
  else { ui.wins?.close(); ui.wins = null; }
  ui.wins?.mark(ui.review ? ui.review.me.seat : null, ui.review ? ui.review.found : []);
  ui.wins?.go(ui.step);
  ui.outlook?.close();
  ui.outlook = null;
  $("outlook-section").hidden = !any;
  if (!any) return;
  $("outlook-names").innerHTML = legendHtml(names);
  ui.outlook = new Outlook($("outlook"), {
    values, at: ui.step, ghost: true, legend: $("outlook-names"), label: "Each bot's estimate of its result, over the game", onSeek: seek,
  });
}
$("wins-how").addEventListener("click", () => {
  const open = $("wins-note").hidden;
  $("wins-note").hidden = !open;
  $("wins-how").setAttribute("aria-expanded", String(open));
});

// What each move was worth. If nobody has worked it out yet, this browser does when a
// game is opened, or else the server: ask it until it is done, showing what is there so far.
async function followAnalysis(data) {
  let wait = 1000, misses = 0;
  const show = (got) => {
    ui.analysis = got;
    if (got.wins) Object.assign(data, { wins: got.wins, annotations: got.annotations, review: got.review });
    ui.review?.update(got.state, got.progress);
    drawChart();
    renderAnnotations();
  };
  const page = { rows: data.annotations, names: data.meta?.players || [] };
  while (ui.data === data) {
    let got = null;
    try { got = await analysis(data.path); } catch { /* try again */ }
    if (ui.data !== data) return;
    if (!got && ++misses < 4) { await new Promise((r) => setTimeout(r, 3000)); continue; }
    if (got?.job) {
      const step = ({ progress, ...x }) => show({ state: progress < 1 ? "working" : "done", progress, ...x });
      if (await review(data.path, got.job, { page, onStep: step, alive: () => ui.data === data })) return;
      continue;       // it can't, and now says so: the server's turn
    }
    got ??= { state: "off", progress: 0 };
    show(got);
    if (got.state !== "working") return;
    await new Promise((r) => setTimeout(r, wait));
    wait = Math.min(4000, wait + 500);
  }
}

// seat: also move to that player's place at the table
function go(step, seat = ui.sitAt) {
  if (!ui.data) return;
  const n = ui.data.views.length;
  ui.step = Math.min(Math.max(step, 0), n - 1);
  const view = ui.data.views[ui.step];
  try {
    ui.renderer.render($("board"), view, ui.data.context || {}, { seat, odds: ui.data.annotations?.[String(ui.step)] || null, final: ui.step === n - 1 ? ui.data.final : null });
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
    const on = Number(b.dataset.step) === active, row = b.parentElement;
    if (on && !b.classList.contains("active")) row.scrollLeft = b.offsetLeft - (row.clientWidth - b.offsetWidth) / 2;     // a strip on phones
    b.classList.toggle("active", on);
  }
  const ev = view.events || [];
  $("events").innerHTML = ev.length ? ev.map((e) => `<li>${esc(e)}</li>`).join("")
    : `<li class="muted">Nothing yet.</li>`;
  renderAnnotations();
  ui.wins?.go(ui.step);
  ui.outlook?.go(ui.step);
  ui.review?.go(ui.step);
  const atEnd = ui.step === n - 1;
  document.querySelector(".final-wrap")?.classList.toggle("at-end", atEnd);
  if (atEnd && !ui.wasAtEnd) $("final-section").open = true;
  ui.wasAtEnd = atEnd;
  history.replaceState(null, "", `#log=${encodeURIComponent(ui.data.path)}&step=${ui.step}${ui.review ? `&review=${ui.review.me.seat}` : ""}`);
}

// This decision: what each move was worth where that is known (a review), and
// how often the bot makes it.
function renderAnnotations() {
  const rows = ui.data.annotations?.[String(ui.step)];
  const el = $("annotations");
  if (!rows || !rows.length) {
    el.innerHTML = `<p class="muted">${ui.step === ui.data.views.length - 1 ? "The game is over." : "Nothing recorded for this decision."}</p>`;
    return;
  }
  const mine = ui.review ? rows.filter((r) => r.seat === ui.review.me.seat) : rows;
  const rest = rows.filter((r) => !mine.includes(r));
  const longest = Math.max(0, ...mine.map((r) => r.moves.filter((m) => r.moves.every((x) => x.win == null) || m.win == null).length));
  const costs = rows.some((r) => r.moves.some((m) => m.win != null));
  el.innerHTML = (mine.map((r) => movesTable(r, ui.showAllMoves)).join("") || `<p class="muted">Nothing to decide here.</p>`)
    + (longest > 5 || (longest && mine.some((r) => r.moves.some((m) => m.win != null))) ? `<button class="link-btn" id="toggle-moves">${ui.showAllMoves ? "Show fewer moves" : "Show every move"}</button>` : "")
    + `<p class="hint">${mine.some((r) => r.review) ? "Frequency is how often the bot's network would play the move, before looking ahead." : "Frequency is roughly how often the bot plays the move."}</p>`
    + (costs ? `<p class="hint">${EV_HELP}${rows.some((r) => r.moves.some((m) => m.win != null && !m.clear && m.loss > 0)) ? " ≈ marks a loss that could be down to chance." : ""}</p>` : "")
    + (rest.length ? `<details class="others" ${ui.showOthers ? "open" : ""}><summary>The other players</summary>${rest.map((r) => movesTable(r, false)).join("")}</details>` : "");
}
function movesTable(r, all) {
  const known = r.moves.some((m) => m.win != null);
  const best = known && r.moves.reduce((a, m) => ((m.win ?? -1) > (a.win ?? -1) ? m : a));
  const moves = known ? r.moves.filter((m) => m.win != null || all).sort((a, b) => (b.win ?? -1) - (a.win ?? -1) || b.p - a.p)
    : r.moves.filter((m, i) => all || i < 5 || m.chosen);
  const cost = (m) => (m.win == null ? "" : m === best ? evLoss(0) : m.clear ? `<b class="rv-loss">${evLoss(m.loss)}</b>` : `<span title="Too close to the best move to be sure">≈ ${evLoss(m.loss)}</span>`);
  return `<div class="ann-player"><div class="mt${known ? " ev" : ""}">
    <div class="mt-head"><span class="mt-who" style="--c:var(--seat-${(r.seat % 7) + 1})"><i></i>${esc(seatName(ui.data.meta?.players?.[r.seat] || r.player))}</span>${known ? `<span title="${esc(EV_HELP)}">EV loss</span>` : ""}<span title="How often the bot plays the move">Frequency</span></div>
    ${moves.map((m) => `<div class="mt-row${m.chosen ? " chosen" : ""}"><span class="lbl" title="${esc(m.label)}">${esc(m.label)}${m.chosen ? " <em>played</em>" : ""}</span>
      ${known ? `<span class="mt-cost">${cost(m)}</span>` : ""}<span class="mt-p">${percent(m.p)}</span>
      <i class="mt-bar"><i style="width:${(m.p * 100).toFixed(1)}%"></i></i></div>`).join("")}</div></div>`;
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
$("close-drawer").addEventListener("click", () => toggleDrawer(false));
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
$("annotations").addEventListener("toggle", (e) => { if (e.target.isConnected) ui.showOthers = e.target.open; }, true);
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
  } else if (e.key === "n" || e.key === "p") {
    const s = e.key === "n" ? ui.review?.next : ui.review?.prev;
    if (s !== undefined) { stopPlay(); go(s); }
  } else if (e.key === "d" || e.key === "D") {
    toggleDrawer($("drawer").hidden);
  }
});

function route() {
  const h = new URLSearchParams(location.hash.slice(1));
  const log = h.get("log");
  if (!log) { location.replace("/watch"); return; }
  const step = h.has("step") ? Number(h.get("step")) || 0 : null;
  if (ui.data?.path === log) { go(step ?? 0); return; }
  openLog(log, step, h.has("review") ? Number(h.get("review")) : null).then(() => { if (h.has("auto") && ui.data) startPlay(); });
}

// Follow hand-edited or pasted deep links. Our own replaceState calls don't fire hashchange.
window.addEventListener("hashchange", route);
setDrawer(drawerDefault(false));
route();
