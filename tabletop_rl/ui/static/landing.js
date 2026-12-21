// Landing page: replays one annotated self-play game as a printed record
// (moves with the bot's own odds), grows each seat's city as it goes, and
// traces each seat's estimate of its chances. Then lists the games.
//
// The record reads only the generic log contract (views, annotations,
// final); the city strips use the view's `players[i].city` (cards by colour)
// when a game has one, and are left out otherwise.

const STEP_MS = 1700;
const END_PAUSE_MS = 9000;
const reduced = matchMedia("(prefers-reduced-motion: reduce)").matches;
const COLORS = ["brown", "grey", "blue", "yellow", "red", "green", "purple"];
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
  constructor(log, gameName) {
    this.log = log;
    this.cards = log.context?.cards || {};
    this.n = log.views[0]?.players?.length || 0;
    this.hasCity = !!log.views[0]?.players?.[0]?.city;
    this.seats = (log.meta.players || []).map((s, i) => seatLabel(s, i));
    this.steps = Object.keys(log.annotations || {}).map(Number).sort((a, b) => a - b);
    this.values = [];      // [step][seat] estimate, carried forward
    this.at = -1;
    this.timer = null;
    this.paused = false;
    $("rec-full").href = `/play#log=${encodeURIComponent(log.path)}&step=0`;
    $("rec-title").textContent = `${log.game_title}: ${this.seats.map((s) => s.wonder || s.name).join(", ")}`;
    this.list = $("moves");
    this.table = $("table");
    this.trace = $("trace");
    this.table.hidden = !this.hasCity;
  }

  start() {
    this.reset();
    if (reduced) {
      for (let i = 0; i < this.steps.length; i++) this.advance(false);
      this.finish(false);
      $("rec-toggle").hidden = true;
      return;
    }
    this.tick();
  }

  reset() {
    this.at = -1;
    this.values = [];
    this.list.innerHTML = "";
    this.lastTurn = null;
    this.drawTable(0, null);
    this.drawTrace();
  }

  tick() {
    clearTimeout(this.timer);
    if (this.paused) return;
    if (this.at + 1 < this.steps.length) {
      this.advance(true);
      this.timer = setTimeout(() => this.tick(), STEP_MS);
    } else if (this.at + 1 === this.steps.length) {
      this.finish(true);
      this.at++;
      this.timer = setTimeout(() => { this.reset(); this.tick(); }, END_PAUSE_MS);
    } else {
      // resumed after the final score (a pause or a hidden tab cancelled the restart)
      this.timer = setTimeout(() => { this.reset(); this.tick(); }, STEP_MS);
    }
  }

  toggle() {
    this.paused = !this.paused;
    $("rec-toggle").textContent = this.paused ? "Play" : "Pause";
    $("rec-toggle").setAttribute("aria-pressed", String(this.paused));
    if (!this.paused) this.tick();
    else clearTimeout(this.timer);
  }

  advance(animate) {
    this.at++;
    const v = this.steps[this.at];
    const view = this.log.views[v];
    const rows = this.log.annotations[v] || [];
    const prev = this.values[this.values.length - 1] || Array(this.n).fill(null);
    const cur = prev.slice();
    for (const r of rows) if (typeof r.value === "number") cur[r.seat] = r.value;
    this.values.push(cur);

    const kind = view.decision?.kind;
    let block = this.lastTurn;
    if (kind !== "pay" || !block) {
      block = document.createElement("li");
      block.className = "turn" + (animate ? " in" : "");
      block.innerHTML = `<div class="turn-h">${esc(turnTitle(view))}</div>`;
      this.list.appendChild(block);
      this.lastTurn = block;
    }
    for (const r of rows) block.insertAdjacentHTML("beforeend", this.moveRow(r, view));
    this.list.scrollTo({ top: this.list.scrollHeight, behavior: animate ? "smooth" : "auto" });
    this.drawTable(v + 1, animate ? view : null);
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
      ? `<div class="alt">over ${esc(plain(alt.label))}, ${pct(alt.p)}</div>` : "";
    return `<div class="mv">
      <span class="who">P${r.seat + 1}</span>
      <span class="what">${what}</span>
      <span class="odds"><span class="bar"><i style="width:${Math.round(chosen.p * 100)}%"></i></span>${pct(chosen.p)}</span>
      <span class="mk"${odd ? ' title="The bot gave its own pick under even odds"' : ""}>${odd ? "!?" : ""}</span>
      ${altTxt}
    </div>`;
  }

  finish(animate) {
    const f = this.log.final;
    if (!f) return;
    const total = f.rows.find((r) => r.total) || f.rows[f.rows.length - 1];
    const order = f.placing || f.players.map((_, i) => i);
    const li = document.createElement("li");
    li.className = "turn final" + (animate ? " in" : "");
    li.innerHTML = `<div class="turn-h">Final score</div><ol>${order.map((p) =>
      `<li><span>${esc(this.seats[p]?.wonder || f.players[p])}</span><span>${esc(total.values[p])}</span></li>`).join("")}</ol>`;
    this.list.appendChild(li);
    this.list.scrollTo({ top: this.list.scrollHeight, behavior: animate ? "smooth" : "auto" });
    this.drawTable(this.log.views.length - 1, null);
  }

  drawTable(vi, changed) {
    if (!this.hasCity) return;
    const view = this.log.views[Math.min(vi, this.log.views.length - 1)];
    const before = changed ? this.log.views[vi - 1] : null;
    this.table.innerHTML = view.players.map((pl, i) => {
      const had = new Set(before ? Object.values(before.players[i].city).flat() : []);
      const grps = COLORS.map((c) => {
        const ids = pl.city[c] || [];
        if (!ids.length) return "";
        return `<span class="grp">${ids.map((id) =>
          `<span class="crd k-${c}${before && !had.has(id) ? " new" : ""}" title="${esc(this.cards[id]?.name || id)}"></span>`).join("")}</span>`;
      }).join("");
      const total = this.seats[i]?.stages ?? 3;
      const stages = Array.from({ length: total }, (_, s) => `<span class="stg${s < pl.stages_built ? " on" : ""}"></span>`).join("");
      return `<div class="seat">
        <div class="seat-name">${esc(this.seats[i]?.wonder || `Seat ${i + 1}`)}<small>P${i + 1}, ${esc(this.seats[i]?.side || "")}</small></div>
        <div class="strip">${grps}<span class="stages" title="Wonder stages built">${stages}</span></div>
        <div class="vp">${pl.vp ?? ""}<small>points</small></div>
      </div>`;
    }).join("");
  }

  drawTrace() {
    const W = 300, H = 170, N = Math.max(this.steps.length - 1, 1);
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
  if (/^Build /.test(base[0])) return `<span class="chip k-${k}"></span>${esc(base[0].slice(6))}`;
  const m = /^Wonder stage with (.*)$/.exec(base[0]);
  if (m) return `<span class="chip k-none"></span><i>wonder stage</i>, using ${esc(m[1])}`;
  const d = /^Discard (.*?) \((\+\d+)\)$/.exec(base[0]);
  if (d) return `<span class="chip k-none"></span><i>discards</i> ${esc(d[1])} <i>for ${esc(d[2])} coins</i>`;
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
        <div class="acts">
          <a class="act main" href="/play#play">Play against the bot</a>
          <a class="act" href="${esc(watch)}">Watch a game</a>
          ${g.rules ? `<a class="act" href="${esc(g.rules)}">Rules</a>` : ""}
          <a class="act" href="${esc(g.hub)}">More</a>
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
    const rec = new Record(log, featured.name);
    $("rec-toggle").addEventListener("click", () => rec.toggle());
    document.addEventListener("visibilitychange", () => {
      if (document.hidden && !rec.paused) rec.toggle();
    });
    rec.start();
  } catch (e) {
    $("moves").innerHTML = `<li class="note">The sample game didn't load (${esc(e.message)}).</li>`;
  }
}
main();
