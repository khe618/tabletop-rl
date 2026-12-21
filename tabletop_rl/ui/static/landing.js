// Landing page: replays one annotated self-play game on the game's own
// board (the same renderer module the viewer uses), with the moves set beside
// it as a printed record (each pick with the bot's own odds) and a trace of
// each seat's estimate of its chances. Then lists the games.
//
// Everything here reads the generic log contract (views, annotations, final,
// renderer, stylesheet); the game's look comes from its renderer.

import { loadGame } from "./common.js";

const STEP_MS = 2600;
const END_PAUSE_MS = 9000;
const reduced = matchMedia("(prefers-reduced-motion: reduce)").matches;
const ROMAN = ["", "I", "II", "III", "IV"];
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);
const pct = (p) => (p >= 0.995 ? "1.00" : p.toFixed(2).replace(/^0/, ""));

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
    this.cards = this.ctx.cards || {};
    this.n = log.views[0]?.players?.length || 0;
    this.seats = (log.meta.players || []).map((s, i) => seatLabel(s, i));
    this.last = log.views.length - 1;
    this.values = [];      // [turn][seat] estimate, carried forward
    this.at = -1;          // the view on the board
    this.timer = null;
    this.paused = false;
    this.gen = 0;          // bumped by reset/pause: a stale wait does nothing
    $("rec-full").href = `/play#log=${encodeURIComponent(log.path)}&step=0`;
    $("rec-title").textContent = `${log.game_title}: ${this.seats.map((s) => s.wonder || s.name).join(", ")}`;
    this.list = $("moves");
    this.board = $("board");
    this.trace = $("trace");
  }

  start() {
    this.reset();
    if (reduced) {
      while (this.at < this.last) this.advance(false);
      this.finish(false);
      $("rec-toggle").hidden = true;
      return;
    }
    this.tick();
  }

  reset() {
    this.gen++;
    this.at = -1;
    this.values = [];
    this.list.innerHTML = "";
    this.lastTurn = null;
    this.drawTrace();
  }

  tick() {
    clearTimeout(this.timer);
    if (this.paused) return;
    if (this.at < this.last) {
      this.advance(true);
      this.wait(STEP_MS, () => this.tick());
    } else if (!this.done) {
      this.finish(true);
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

  // Put view at+1 on the board; the moves that led to it join the record.
  advance(animate) {
    this.at++;
    this.done = false;
    const view = this.log.views[this.at];
    try {
      this.renderer.render(this.board, view, this.ctx);
    } catch (e) {
      console.error(e);
    }
    if (this.at === 0) { this.drawTrace(); return; }
    const from = this.log.views[this.at - 1];
    const rows = this.log.annotations[this.at - 1] || [];
    const prev = this.values[this.values.length - 1] || Array(this.n).fill(null);
    const cur = prev.slice();
    for (const r of rows) if (typeof r.value === "number") cur[r.seat] = r.value;
    this.values.push(cur);

    const kind = from.decision?.kind;
    let block = this.lastTurn;
    if (kind !== "pay" || !block) {
      block = document.createElement("li");
      block.className = "r-turn" + (animate ? " r-in" : "");
      block.innerHTML = `<div class="r-turn-h">${esc(turnTitle(from))}</div>`;
      this.list.appendChild(block);
      this.lastTurn = block;
    }
    for (const r of rows) block.insertAdjacentHTML("beforeend", this.moveRow(r, from));
    this.list.scrollTo({ top: this.list.scrollHeight, behavior: animate ? "smooth" : "auto" });
    this.drawTrace();
  }

  moveRow(r, view) {
    const moves = [...r.moves].sort((a, b) => b.p - a.p);
    const chosen = moves.find((m) => m.chosen) || moves[0];
    const alt = moves.find((m) => !m.chosen);
    const next = view.players?.[r.seat]?.next;
    const what = describe(chosen.label, next, this.cards);
    const odd = chosen.p < 0.5;
    const altTxt = alt && alt.p >= 0.05
      ? `<div class="r-alt">over ${esc(plain(alt.label))}, ${pct(alt.p)}</div>` : "";
    return `<div class="r-mv">
      <span class="r-who">P${r.seat + 1}</span>
      <span class="r-what">${what}</span>
      <span class="r-odds"><span class="r-bar"><i style="width:${Math.round(chosen.p * 100)}%"></i></span>${pct(chosen.p)}</span>
      <span class="r-mk"${odd ? ' title="The bot gave its own pick under even odds"' : ""}>${odd ? "!?" : ""}</span>
      ${altTxt}
    </div>`;
  }

  finish(animate) {
    this.done = true;
    const f = this.log.final;
    if (!f) return;
    const total = f.rows.find((r) => r.total) || f.rows[f.rows.length - 1];
    const order = f.placing || f.players.map((_, i) => i);
    const li = document.createElement("li");
    li.className = "r-turn r-final" + (animate ? " r-in" : "");
    li.innerHTML = `<div class="r-turn-h">Final score</div><ol>${order.map((p) =>
      `<li><span>${esc(this.seats[p]?.wonder || f.players[p])}</span><span>${esc(total.values[p])}</span></li>`).join("")}</ol>`;
    this.list.appendChild(li);
    this.list.scrollTo({ top: this.list.scrollHeight, behavior: animate ? "smooth" : "auto" });
  }

  drawTrace() {
    const W = 300, H = 170, N = Math.max(this.last - 1, 1);
    const y = (val) => (H / 2) - Math.max(-1.2, Math.min(1.2, val)) / 1.2 * (H / 2 - 4);
    let svg = `<line class="axis" x1="0" y1="${H}" x2="${W}" y2="${H}"/><line class="mid" x1="0" y1="${H / 2}" x2="${W}" y2="${H / 2}"/>`;
    for (let s = 0; s < this.n; s++) {
      const pts = this.values.map((row, k) => (row[s] == null ? null : `${(k / N * W).toFixed(1)},${y(row[s]).toFixed(1)}`)).filter(Boolean);
      if (pts.length > 1) svg += `<polyline class="ln s${s}" points="${pts.join(" ")}"/>`;
    }
    this.trace.innerHTML = svg;
    const key = document.querySelector(".trace-key");
    if (!key) {
      const k = document.createElement("div");
      k.className = "trace-key";
      k.innerHTML = this.seats.map((s, i) =>
        `<span><svg viewBox="0 0 26 6"><line class="ln s${i}" x1="0" y1="3" x2="26" y2="3" style="stroke:var(--ink);fill:none;stroke-width:1.6"/></svg>${esc(s.wonder || s.name)}</span>`).join("");
      this.trace.after(k);
    }
  }
}

function seatLabel(s, i) {
  // "P1 Agent A · Olympia (night)" -> name, wonder, side
  const [name, rest] = String(s).split(" · ");
  const m = /^(.*?)\s*\((day|night)\)$/.exec(rest || "");
  return { name: name || `P${i + 1}`, wonder: m ? m[1] : rest, side: m ? `${m[2]} side` : "", stages: 3 };
}

function turnTitle(view) {
  if (view.decision?.kind === "pick" && view.age) return `Age ${ROMAN[view.age] || view.age}, turn ${view.turn}`;
  return String(view.title || "").replace(/ · /g, ", ");
}

function plain(label) {
  return String(label).split(" · ")[0].replace(/^Build /, "").replace(/^Wonder stage with (.*)$/, "$1 under the wonder");
}

function describe(label, next, cards) {
  const card = next?.card ? cards[next.card] : null;
  const k = card?.color || "none";
  const base = String(label).split(" · ");
  if (next?.kind === "pay") return `<i>pays neighbours: ${esc((base[1] || base[0]).replace(/^pay /, "").replace(" / ", " coins left, ").replace(/ right$/, " right"))}</i>`;
  if (/^Build /.test(base[0])) return `<span class="r-chip k-${k}"></span>${esc(base[0].slice(6))}`;
  const m = /^Wonder stage with (.*)$/.exec(base[0]);
  if (m) return `<span class="r-chip k-none"></span><i>wonder stage</i>, using ${esc(m[1])}`;
  const d = /^Discard (.*?) \((\+\d+)\)$/.exec(base[0]);
  if (d) return `<span class="r-chip k-none"></span><i>discards</i> ${esc(d[1])} <i>for ${esc(d[2])} coins</i>`;
  return esc(base[0]);
}

// ------------------------------------------------------------------ games
function renderGames(games) {
  const listed = games.filter((g) => g.about);
  $("game-list").innerHTML = listed.map((g) => {
    const a = g.about, b = a.bot || {};
    const watch = a.sample ? `/play#log=${encodeURIComponent(a.sample)}&step=0` : "/play";
    const wins = (b.wins || []).map((w) => `<li><span class="lbl">vs ${esc(w.vs)}<i><b style="width:${Math.round(w.rate * 100)}%"></b></i></span><span class="pct">${Math.round(w.rate * 100)}%</span></li>`).join("");
    return `<article class="entry grid">
      <div>
        <h3><a href="${esc(g.hub)}">${esc(g.title.replace(/\s*\(.*\)$/, ""))}</a></h3>
        <p class="tag">${esc(a.tagline)}</p>
        <p class="facts">${esc(a.players)}, ${esc(a.length)}. Play the bot alone or with friends in an online room.</p>
        <div class="s-acts">
          <a class="s-act main" href="/play#play">Play against the bot</a>
          <a class="s-act" href="${esc(watch)}">Watch a game</a>
          ${g.rules ? `<a class="s-act" href="${esc(g.rules)}">Rules</a>` : ""}
          <a class="s-act" href="${esc(g.hub)}">More</a>
        </div>
      </div>
      <div>
        ${wins ? `<p class="note">How often bot ${esc(b.name)} finishes first at a table of scripted bots:</p><ul class="wins">${wins}</ul>
        <p class="note entry-note">Trained on ${Number(b.trained_games).toLocaleString("en")} games against itself. It averages ${b.avg_score} points to its opponents' ${b.opp_avg_score}.</p>` : ""}
      </div>
    </article>`;
  }).join("") + `<div class="grid"><div></div><p class="note">More games will join this list. Each one is a small Python class; see <a href="#build">add a game</a>.</p></div>`;
}

// ------------------------------------------------------------------ boot
async function main() {
  let games = [];
  try {
    games = await getJSON("/api/games");
    renderGames(games);
  } catch (e) {
    $("game-list").innerHTML = `<p class="note">The game list didn't load (${esc(e.message)}). The server may be waking up; reload in a few seconds.</p>`;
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
    $("moves").innerHTML = `<li class="note">The sample game didn't load (${esc(e.message)}).</li>`;
  }
}
main();
