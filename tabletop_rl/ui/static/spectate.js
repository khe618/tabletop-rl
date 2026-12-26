// Watching somebody else's game while it is played ("#watch=<id>"; the games
// page lists them). Knows nothing about any game: the server sends the public
// view (GET /api/live/<id>) and the game's renderer draws it with seat null.
//
// The page asks for news every few seconds, less often when nothing happens,
// and not at all while its tab is hidden or once the game has stood still for
// long: a forgotten tab must not keep the server awake.

import { $, afterMoment, esc, finalTableHtml, loadGame, reviewLink, showOverDialog } from "./common.js";

const EVERY = [[60, 2], [600, 10]];     // up to this many seconds without a move: ask every ... seconds
let W = null;                           // the game on screen; a new object for every visit

export function stopWatching() {
  if (!W) return;
  clearTimeout(W.timer);
  W = null;
  document.body.classList.remove("mode-play", "play-busy");
  notice("");
}

export async function watchLive(id, { setRulesGame }) {
  const w = W = { id, setRulesGame, version: null, step: null, ctx: null, ctxKey: "", timer: null, asking: false, changed: Date.now(), over: false };
  document.body.classList.remove("mode-setup");
  document.body.classList.add("mode-play");
  $("step-title").textContent = "Watching";
  $("log-meta").textContent = "";
  $("events").innerHTML = $("annotations").innerHTML = $("final").innerHTML = "";
  $("final-section").hidden = true;
  $("board").innerHTML = `<p class="muted">Loading the game…</p>`;
  await ask(w);
}

function notice(html) {
  $("room-float").innerHTML = html;
  $("room-float").hidden = !html;
}

function next(w) {
  clearTimeout(w.timer);
  if (w !== W || w.over || document.hidden) return;
  const still = (Date.now() - w.changed) / 1000;
  const pace = EVERY.find(([until]) => still < until);
  if (pace) { w.timer = setTimeout(() => ask(w), pace[1] * 1000); return; }
  notice(`<div class="notice">Nothing has happened for a while. <button class="btn" type="button" id="watch-again">Keep watching</button></div>`);
  $("watch-again").addEventListener("click", () => { w.changed = Date.now(); notice(""); ask(w); });
}

async function ask(w) {
  if (w !== W || w.asking) return;
  w.asking = true;
  try {
    const res = await fetch(`/api/live/${encodeURIComponent(w.id)}${w.version ? `?since=${encodeURIComponent(w.version)}` : ""}`);
    if (w !== W) return;
    if (res.status === 404 && !w.version) { gone(w); return; }
    // the site restarted: the game is back once its player's page has asked for it
    if (res.status === 404) { w.lost = true; notice(`<div class="pill" role="status">Waiting for the game to go on…</div>`); return; }
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const d = await res.json();
    if (w !== W) return;
    if (w.lost) { w.lost = false; notice(""); }
    if (d.version !== w.version) await draw(w, d);
  } catch (e) {
    if (w !== W) return;
    console.error(e);
    w.lost = true;
    notice(`<div class="pill" role="status">Reconnecting…</div>`);
  } finally {
    w.asking = false;
    next(w);
  }
}

function gone(w) {
  w.over = true;
  $("board").innerHTML = `<div class="play-setup"><div class="setup-card">
    <h2>This game isn't being played any more</h2>
    <p>If it was finished, it may be among the <a href="/watch">latest games</a>.</p>
    <div class="setup-actions"><a class="btn primary" href="/games">All games</a></div>
  </div></div>`;
}

async function draw(w, d) {
  const renderer = await loadGame(d);
  if (w !== W) return;
  if (!w.version) $("board").innerHTML = "";
  // the renderer keys its state on the context object: keep it while it is the same
  const key = JSON.stringify(d.context);
  if (key !== w.ctxKey) { w.ctx = d.context; w.ctxKey = key; }
  const s = d.status;
  renderer.renderPlay($("board"), d.view, w.ctx, { seat: null, onAct: null, locked: true, waiting: s.waiting, history: d.history,
    steps: w.step === null ? [] : d.steps.filter((v) => v.step >= w.step), final: s.done ? s.final : null });
  w.version = d.version;
  w.step = s.step;
  w.changed = Date.now();
  w.setRulesGame(s.game);
  $("log-meta").textContent = d.game_title;
  $("step-title").textContent = s.done ? "Game over"
    : `Watching · ${s.waiting.length ? `Waiting for ${s.waiting.map((p) => s.seats[p].name).join(", ")}` : d.view.title || ""}`;
  $("events").innerHTML = d.history.length ? d.history.slice().reverse().map((e) => `<li>${esc(e)}</li>`).join("") : `<li class="muted">Nothing yet.</li>`;
  if (!s.done) return;
  w.over = true;
  $("final").innerHTML = finalTableHtml(s.final);
  $("annotations").innerHTML = s.log_path ? reviewLink(s, null) : "";
  $("final-section").hidden = false;
  await afterMoment(renderer);
  if (w === W) showOverDialog($("board"), s, { newHref: "/games", newLabel: "All games" });
}

document.addEventListener("visibilitychange", () => {
  if (!W || W.over) return;
  if (document.hidden) clearTimeout(W.timer);
  else ask(W);
});
