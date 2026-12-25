// Home page. The board is a recorded game between bots, drawn by the game's
// own renderer: its demo mode puts how often the front seat plays each move on
// the pieces, then shows the choice. Under it, that bot's most frequent moves
// and what each costs. A few well-known games (about.highlight) take turns there: a row
// above the board switches between them, and the play buttons follow. Below, a
// reviewed game, and one finding from each game's bot.

import { $, esc, evLoss, loadGame } from "./common.js";
import { movesHtml } from "./chart.js";
import { drawInsight } from "./insights.js";
import { friendsHref, getJSON, getLog, listedGames, playHref, reviewHref, sampleLog, shortTitle, stepName } from "./site.js";

const reduced = matchMedia("(prefers-reduced-motion: reduce)").matches;
const THINK_MS = 2800;         // the odds are up, the choice isn't
const CHOSEN_MS = 1500;        // the choice is marked
const PASS_MS = 2000;          // a decision the seat in front has no part in
const END_MS = 9000;
const JOIN = 3;                // the first view joins the game a few turns in

class Showcase {
  constructor(log, renderer) {
    Object.assign(this, { log, renderer, box: $("board"), at: 0, reveal: false, paused: false, onScreen: true, closed: false });
    this.last = log.views.length - 1;
    if (reduced) { this.go(this.closeCall(), true); return; }
    this.seen = new IntersectionObserver(([e]) => { this.onScreen = e.isIntersecting; this.queue(); }, { threshold: 0.15 });
    this.seen.observe(this.box);
    this.wake = () => this.queue();
    document.addEventListener("visibilitychange", this.wake);
    this.go(Math.min(JOIN, this.last), false);
  }
  rows(v) { return this.log.annotations?.[v] || []; }
  chosen(v) { return this.rows(v).find((r) => r.seat === 0)?.moves.find((m) => m.chosen); }
  // Reduced motion shows one still: the front seat's closest decision.
  closeCall() {
    let best = 0, low = 2;
    this.log.views.forEach((_, v) => {
      const p = this.chosen(v)?.p ?? 2;
      if (p < low) { low = p; best = v; }
    });
    return best;
  }

  go(at, reveal) {
    this.at = at;
    this.reveal = reveal;
    const view = this.log.views[at];
    try {
      this.renderer.render(this.box, view, this.log.context || {}, { demo: { odds: this.rows(at), reveal } });
    } catch (e) { console.error(e); }
    this.think();
    this.queue();
  }

  // The front seat's likeliest moves. While others decide, its last ones stay, dimmed.
  think() {
    const row = this.rows(this.at).find((r) => r.seat === 0);
    $("moves").classList.toggle("h-idle", !row);
    $("who").textContent = this.at === this.last ? "Game over" : row ? "How often the bot in front plays each move" : "Another bot is deciding";
    if (row) $("moves").innerHTML = movesHtml(row.moves, { reveal: this.reveal })
      + (row.moves.some((m) => m.loss != null) ? `<p class="mv-note">EV loss: how much smaller its share of wins is than after the best move.</p>` : "");
  }

  queue() {
    clearTimeout(this.timer);
    if (reduced || this.idle()) return;
    const mine = !!this.chosen(this.at), over = this.at === this.last;
    const ms = over ? END_MS : !mine ? PASS_MS : this.reveal ? CHOSEN_MS : THINK_MS;
    this.timer = setTimeout(async () => {
      const at = this.at, reveal = this.reveal;
      try { await this.renderer.whenIdle?.(); } catch { /* the board's own moment failed: carry on */ }
      if (this.idle() || at !== this.at || reveal !== this.reveal) return;
      if (over) this.go(0, false);
      else if (!reveal && this.rows(at).length) this.go(at, true);
      else this.go(at + 1, false);
    }, ms);
  }
  idle() { return this.closed || this.paused || !this.onScreen || document.hidden; }
  setPaused(p) { this.paused = p; $("pause").textContent = p ? "Resume" : "Pause"; this.queue(); }

  close() {
    this.closed = true;
    clearTimeout(this.timer);
    this.seen?.disconnect();
    if (this.wake) document.removeEventListener("visibilitychange", this.wake);
  }
}

let show = null;
let showing = 0;     // bumped per switch, so a slow load can't replace a newer one

// Point the play buttons at a game.
function offer(g) {
  $("go").href = playHref(g);
  $("go").textContent = `Play ${shortTitle(g)}`;
  $("go-friends").href = friendsHref(g);
}

// Below the board: a reviewed game.
async function drawReview(g) {
  const log = await getLog(g.about.review), p = log.review?.players[0];
  if (!p) return;
  const costly = p.costly.length > 0;
  $("rv-score").textContent = costly ? `${p.costly.length} of ${p.decisions} moves clearly lost EV` : `The bot would have made the same choice ${p.agreed} of ${p.decisions} times`;
  $("rv-open").href = reviewHref(log.path, p.seat);
  $("rv-list").innerHTML = (costly ? p.costly : p.apart).slice(0, 3).map((d) => `<li><a href="${esc(reviewHref(log.path, p.seat, d.step))}">
    <span>${esc(stepName(log.views[d.step]))}</span>
    ${costly ? `<ol class="mv"><li><span>Played: ${esc(d.played.label)}</span><i><i style="width:${(100 * d.loss / p.costly[0].loss).toFixed(1)}%"></i></i><b>${evLoss(d.loss)}</b></li><li class="mv-on"><span>Better: ${esc(d.better.label)}</span></li></ol>`
      : movesHtml([{ ...d.best, label: `Bot: ${d.best.label}`, chosen: true }, { ...d.played, label: `Played: ${d.played.label}` }], { count: 2, reveal: true })}</a></li>`).join("");
  $("review").hidden = false;
}

// What each bot worked out, one figure a game. One that can't be read is left out.
async function drawInsights(games) {
  const all = await Promise.all(games.map((g) => getJSON(g.about.insight).then((d) => [g, d]).catch((e) => { console.error(e); return null; })));
  for (const [g, d] of all.filter(Boolean)) {
    const fig = document.createElement("figure");
    fig.className = "fig";
    $("insights").append(fig);
    $("found").hidden = false;       // before drawing: a chart measures its place
    try { drawInsight(fig, d, `<a class="h-game" href="${esc(g.hub)}">${esc(shortTitle(g))}</a>`); } catch (e) { console.error(e); fig.remove(); }
  }
}

async function showGame(g) {
  const turn = ++showing;
  offer(g);
  document.querySelectorAll("#game-names button").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.game === g.name)));
  try {
    const log = await sampleLog(g);
    const renderer = await loadGame(log);
    if (turn !== showing) return;
    show?.close();
    $("board").replaceChildren();
    $("moves").replaceChildren();     // the last game's moves
    $("board").setAttribute("aria-label", `Bots playing ${shortTitle(g)}`);
    show = new Showcase(log, renderer);
    show.setPaused(false);
  } catch (e) {
    console.error(e);          // the page reads fine without the board
    if (turn === showing && !show) $("show").hidden = true;
  }
}
$("pause").hidden = reduced;
$("pause").addEventListener("click", () => show?.setPaused(!show.paused));

const place = (g) => g.about.highlight ?? Infinity;

async function main() {
  let games = [];
  try { games = await listedGames(); } catch (e) { console.error(e); }
  games.sort((a, b) => (place(a) === place(b) ? 0 : place(a) - place(b)));
  const reviewed = games.find((g) => g.about.review);
  if (reviewed) drawReview(reviewed).catch((e) => console.error(e));
  drawInsights(games.filter((g) => g.about.insight));
  let shown = games.filter((g) => g.about.sample && place(g) < Infinity);
  if (!shown.length) shown = games.filter((g) => g.about.sample).slice(0, 5);      // a site with other games
  if (!shown.length) {
    if (games.length) offer(games[0]);
    $("show").hidden = true;
    return;
  }
  $("game-names").hidden = shown.length < 2;
  $("game-names").innerHTML = shown.map((g) => {
    const pic = g.about.tile || g.about.image;
    return `<button type="button" data-game="${esc(g.name)}">${pic ? `<img src="${esc(pic)}" alt="">` : ""}${esc(shortTitle(g))}</button>`;
  }).join("");
  if (games.length > shown.length) $("all-games").textContent = `See all ${games.length} games`;
  $("game-names").addEventListener("click", (e) => {
    const g = shown.find((x) => x.name === e.target.closest("button")?.dataset.game);
    if (g) showGame(g);
  });
  showGame(shown[0]);
}
main();
