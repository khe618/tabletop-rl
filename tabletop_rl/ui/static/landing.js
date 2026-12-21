// Landing page: one self-play game on the game's own board (the same renderer
// module the viewer uses), and under it what the bot was thinking: for every
// seat, how it split its odds across its options that turn, and where each
// seat thought it stood (its value estimate) on a losing-to-winning track.
// Then the games.
//
// Everything here reads the generic log contract (views, annotations, final,
// renderer, stylesheet); the game's look comes from its renderer.

import { loadGame } from "./common.js";

const STEP_MS = 2600;
const END_PAUSE_MS = 9000;
const SEGMENTS = 4;          // options drawn per seat; the rest share one segment
const reduced = matchMedia("(prefers-reduced-motion: reduce)").matches;
const ROMAN = ["", "I", "II", "III", "IV"];
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);
const pctTxt = (p) => `${Math.round(p * 100)}%`;

const $ = (id) => document.getElementById(id);

async function getJSON(url) {
  const r = await fetch(url);
  if (!r.ok) throw new Error(`${url}: ${r.status}`);
  return r.json();
}

// ------------------------------------------------------------------ record
class Record {
  constructor(log, renderer) {
    this.log = log;
    this.renderer = renderer;
    this.ctx = log.context || {};
    this.n = log.views[0]?.players?.length || 0;
    this.seats = (log.meta.players || []).map((s, i) => seatLabel(s, i));
    this.last = log.views.length - 1;
    this.at = -1;          // the view on the board
    this.timer = null;
    this.paused = false;
    this.done = false;
    this.gen = 0;          // bumped by reset/pause: a stale wait does nothing
    $("rec-full").href = `/play#log=${encodeURIComponent(log.path)}&step=0`;
    this.board = $("board");
    this.odds = $("odds");
    this.track = $("track");
    this.odds.innerHTML = this.seats.map((s, i) => `<div class="orow" data-seat="${i}">
        <div class="oname"><b>${esc(s.wonder || s.name)}</b><span class="omove"></span></div>
        <div class="obar"></div>
      </div>`).join("");
    this.track.insertAdjacentHTML("beforeend", this.seats.map((s, i) =>
      `<span class="pin" data-seat="${i}" style="--x:50%"><span class="pin-lbl">${esc(s.wonder || s.name)}</span></span>`).join(""));
  }

  start() {
    this.reset();
    if (reduced) {
      while (this.at < this.last) this.advance();
      this.finish();
      $("rec-toggle").hidden = true;
      return;
    }
    this.tick();
  }

  reset() {
    this.gen++;
    this.at = -1;
    this.done = false;
    this.odds.querySelectorAll(".obar").forEach((b) => { b.innerHTML = ""; });
    this.odds.querySelectorAll(".omove").forEach((m) => { m.textContent = ""; });
    this.track.querySelectorAll(".pin").forEach((p) => { p.style.setProperty("--x", "50%"); p.classList.remove("won"); });
    this.track.classList.remove("over");
  }

  tick() {
    clearTimeout(this.timer);
    if (this.paused) return;
    if (this.at < this.last) {
      this.advance();
      this.wait(STEP_MS, () => this.tick());
    } else if (!this.done) {
      this.finish();
      this.timer = setTimeout(() => { this.reset(); this.tick(); }, END_PAUSE_MS);
    } else {
      // resumed after the final score (a pause or a hidden tab cancelled the restart)
      this.timer = setTimeout(() => { this.reset(); this.tick(); }, STEP_MS);
    }
  }

  // ms after the step, then however long the board's own moment runs
  // (whenIdle: e.g. the end-of-age military summary)
  wait(ms, fn) {
    const g = this.gen;
    this.timer = setTimeout(async () => {
      let idle;
      try { idle = this.renderer.whenIdle?.(); } catch { idle = null; }
      if (idle) await Promise.resolve(idle).catch(() => {});
      if (g === this.gen && !this.paused) fn();
    }, ms);
  }

  toggle() {
    this.paused = !this.paused;
    $("rec-toggle").textContent = this.paused ? "Play" : "Pause";
    $("rec-toggle").setAttribute("aria-pressed", String(this.paused));
    if (!this.paused) this.tick();
    else { this.gen++; clearTimeout(this.timer); }
  }

  // Put the next view on the board; show the decisions that led to it.
  advance() {
    this.at++;
    const view = this.log.views[this.at];
    try {
      this.renderer.render(this.board, view, this.ctx);
    } catch (e) {
      console.error(e);
    }
    if (this.at === 0) {
      $("rec-turn").textContent = `${turnTitle(view)}: the bot is choosing for all three seats`;
      return;
    }
    const from = this.log.views[this.at - 1];
    $("rec-turn").textContent = turnTitle(from);
    for (const r of this.log.annotations[this.at - 1] || []) this.showSeat(r, from);
  }

  showSeat(r, from) {
    const row = this.odds.querySelector(`.orow[data-seat="${r.seat}"]`);
    if (!row) return;
    const moves = [...r.moves].sort((a, b) => b.p - a.p);
    const shown = moves.slice(0, SEGMENTS);
    const rest = moves.slice(SEGMENTS).reduce((s, m) => s + m.p, 0);
    const chosen = moves.find((m) => m.chosen) || moves[0];
    const pay = from.decision?.kind === "pay";
    row.querySelector(".omove").textContent = `${pay ? "pays " : ""}${short(chosen.label)} · ${pctTxt(chosen.p)}`;
    row.querySelector(".obar").innerHTML = shown.map((m) =>
      `<span class="oseg${m.chosen ? " picked" : ""}" style="flex-grow:${Math.max(m.p, 0.001)}" title="${esc(short(m.label))}: ${pctTxt(m.p)}">${m.p >= 0.14 ? `<i>${esc(short(m.label))}</i>` : ""}</span>`).join("")
      + (rest > 0.004 ? `<span class="oseg rest" style="flex-grow:${rest}" title="${moves.length - SEGMENTS} other moves: ${pctTxt(rest)}"></span>` : "");
    if (typeof r.value === "number") {
      const x = (Math.max(-1, Math.min(1, r.value)) + 1) / 2;
      this.track.querySelector(`.pin[data-seat="${r.seat}"]`)?.style.setProperty("--x", `${(x * 100).toFixed(1)}%`);
    }
  }

  finish() {
    this.done = true;
    const f = this.log.final;
    if (!f) return;
    const total = f.rows.find((r) => r.total) || f.rows[f.rows.length - 1];
    const order = f.placing || f.players.map((_, i) => i);
    $("rec-turn").textContent = `Final score: ${order.map((p) => `${this.seats[p]?.wonder || f.players[p]} ${total.values[p]}`).join(", ")}`;
    // the real result: the winner to the right end, the last place to the left
    order.forEach((p, k) => {
      const pin = this.track.querySelector(`.pin[data-seat="${p}"]`);
      if (!pin) return;
      pin.style.setProperty("--x", `${(100 - k * (100 / Math.max(order.length - 1, 1))).toFixed(1)}%`);
      pin.classList.toggle("won", k === 0);
    });
    this.track.classList.add("over");
  }
}

function seatLabel(s, i) {
  // "P1 Agent A · Olympia (night)" -> name, wonder
  const [name, rest] = String(s).split(" · ");
  const m = /^(.*?)\s*\((day|night)\)$/.exec(rest || "");
  return { name: name || `P${i + 1}`, wonder: m ? m[1] : rest };
}

function turnTitle(view) {
  if (view.decision?.kind === "pick" && view.age) return `Age ${ROMAN[view.age] || view.age}, turn ${view.turn}`;
  return String(view.title || "").split(" · ").slice(0, 2).join(", ");
}

// "Build Barracks" -> "Barracks"; "Wonder stage with X" -> "wonder stage";
// "Discard X (+3)" -> "discard X"; "… · pay 2 left / 0 right" -> "2 left, 0 right"
function short(label) {
  const parts = String(label).split(" · ");
  const pay = parts.find((x) => /^pay /.test(x));
  if (pay && parts.length > 1 && !/^(Build|Wonder|Discard)/.test(parts[0])) return pay.slice(4).replace(" / ", ", ");
  const base = parts[0];
  if (/^Build /.test(base)) return base.slice(6);
  if (/^Wonder stage/.test(base)) return "wonder stage";
  const d = /^Discard (.*?) \(\+\d+\)$/.exec(base);
  if (d) return `discard ${d[1]}`;
  return pay ? pay.slice(4).replace(" / ", ", ") : base;
}

// ------------------------------------------------------------------ games
function renderGames(games) {
  const listed = games.filter((g) => g.about);
  $("game-list").innerHTML = listed.map((g) => {
    const a = g.about, b = a.bot || {};
    const watch = a.sample ? `/play#log=${encodeURIComponent(a.sample)}&step=0` : "/play";
    const mixed = (b.wins || []).find((w) => /mixed/.test(w.vs)) || (b.wins || [])[0];
    return `<article class="entry">
      <div class="entry-main">
        <h3><a href="${esc(g.hub)}">${esc(g.title.replace(/\s*\(.*\)$/, ""))}</a></h3>
        <p class="tag">${esc(a.tagline)} ${esc(a.players)}.</p>
        <div class="s-acts">
          <a class="s-act main" href="/play#play">Play</a>
          <a class="s-act" href="${esc(watch)}">Watch</a>
          ${g.rules ? `<a class="s-act" href="${esc(g.rules)}">Rules</a>` : ""}
        </div>
      </div>
      ${mixed ? `<a class="gstat" href="${esc(g.hub)}"><b>${Math.round(mixed.rate * 100)}%</b><span>of games won by bot ${esc(b.name)} against ${esc(mixed.vs)}</span></a>` : ""}
    </article>`;
  }).join("") + `<p class="sec-sub soon">More games will join. Each is a small Python class; see <a href="https://github.com/khe618/tabletop-rl/blob/main/docs/adding-a-game.md" rel="noopener">adding a game</a>.</p>`;
}

// ------------------------------------------------------------------ boot
async function main() {
  let games = [];
  try {
    games = await getJSON("/api/games");
    renderGames(games);
  } catch (e) {
    $("game-list").innerHTML = `<p class="sec-sub">The game list didn't load (${esc(e.message)}). The server may be waking up; reload in a few seconds.</p>`;
  }
  const featured = games.find((g) => g.about?.sample);
  if (!featured) { $("record").hidden = true; return; }
  try {
    const log = await getJSON(`/api/logs/${featured.about.sample.split("/").map(encodeURIComponent).join("/")}`);
    const renderer = await loadGame(log);
    const rec = new Record(log, renderer);
    $("rec-toggle").addEventListener("click", () => rec.toggle());
    document.addEventListener("visibilitychange", () => {
      if (document.hidden && !rec.paused) rec.toggle();
    });
    rec.start();
  } catch (e) {
    console.error(e);
    $("rec-turn").textContent = `The sample game didn't load (${e.message}).`;
  }
}
main();
