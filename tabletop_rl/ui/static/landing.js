// Home page. The board is a recorded game between bots, drawn by the game's
// own renderer: its demo mode puts how often the front seat plays each move on
// the pieces, then shows the choice. Under it, that bot's most frequent moves
// and what each costs. A few well-known games (about.highlight) take turns there: a row
// above the board switches between them, and the play buttons follow. Below, a
// reviewed game, and a slideshow with one finding from each of those games' bots.

import { $, esc, evLoss, loadGame } from "./common.js";
import { movesHtml } from "./chart.js";
import { drawInsight } from "./insights.js";
import { getJSON, getLog, listedGames, playHref, reviewHref, sampleLog, shortTitle, stepName } from "./site.js";

const reduced = matchMedia("(prefers-reduced-motion: reduce)").matches;
const THINK_MS = 2800;         // the odds are up, the choice isn't
const CHOSEN_MS = 1500;        // the choice is marked
const PASS_MS = 2000;          // a decision the seat in front has no part in
const END_MS = 9000;
const JOIN = 0.3;              // how much of the game is over when we join: past the setup and opening
const OPEN = 0.8;              // a move played less often than this had real rivals

class Showcase {
  constructor(log, renderer, join) {
    Object.assign(this, { log, renderer, join, box: $("board"), at: 0, reveal: false, paused: false, onScreen: true, closed: false });
    this.last = log.views.length - 1;
    this.start = this.midGame();
    if (reduced) { this.go(this.closeCall(), true); return; }
    this.seen = new IntersectionObserver(([e]) => { this.onScreen = e.isIntersecting; this.queue(); }, { threshold: 0.15 });
    this.seen.observe(this.box);
    this.wake = () => this.queue();
    document.addEventListener("visibilitychange", this.wake);
    this.go(this.start, false);
  }
  rows(v) { return this.log.annotations?.[v] || []; }
  chosen(v) { return this.rows(v).find((r) => r.seat === 0)?.moves.find((m) => m.chosen); }
  // Where the show joins the game, and starts over: the front seat's first open decision in
  // the middle of it, so the board has something on it and the odds something to say. A game
  // can name the view itself (about.join).
  midGame() {
    if (this.join < this.last) return this.join;
    const from = Math.floor(this.last * JOIN), mine = [];
    for (let v = from; v < this.last; v++) if (this.chosen(v)) mine.push(v);
    return mine.find((v) => Math.max(...this.rows(v).find((r) => r.seat === 0).moves.map((m) => m.p)) < OPEN) ?? mine[0] ?? from;
  }
  // Reduced motion shows one still: the front seat's closest decision from there on.
  closeCall() {
    let best = this.start, low = 2;
    for (let v = this.start; v <= this.last; v++) {
      const p = this.chosen(v)?.p ?? 2;
      if (p < low) { low = p; best = v; }
    }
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
      if (over) this.go(this.start, false);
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

// Point the play button at a game.
function offer(g) {
  $("go").href = playHref(g);
  $("go").textContent = `Play ${shortTitle(g)}`;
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

const namesHtml = (games) => games.map((g) => {
  const pic = g.about.tile || g.about.image;
  return `<button type="button" data-game="${esc(g.name)}">${pic ? `<img src="${esc(pic)}" alt="">` : ""}${esc(shortTitle(g))}</button>`;
}).join("");
const press = (box, name) => box.querySelectorAll("button").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.game === name)));

// What the bots worked out, a slide per game. The slides are a row that scrolls sideways, so a
// phone can swipe them. They turn by themselves until someone picks one, here or at the top.
const SLIDE_MS = 9000;
class Slides {
  constructor(slides) {
    Object.assign(this, { slides, box: $("insights"), at: 0, paused: reduced, onScreen: false, held: false });
    const names = $("slide-names"), section = $("found");
    names.innerHTML = namesHtml(slides.map(([g]) => g));
    names.addEventListener("click", (e) => { const b = e.target.closest("button"); if (b) this.pick(b.dataset.game); });
    $("slide-turn").addEventListener("click", (e) => { const by = e.target.closest("[data-by]")?.dataset.by; if (by) { this.setPaused(true); this.go(this.at + Number(by)); } });
    $("slide-pause").hidden = reduced;
    $("slide-pause").addEventListener("click", () => this.setPaused(!this.paused));
    $("slide-turn").hidden = slides.length < 2;
    names.hidden = slides.length < 2;
    // a swipe, or the arrow keys
    for (const ev of ["pointerdown", "wheel", "keydown"]) this.box.addEventListener(ev, () => this.setPaused(true), { passive: true });
    this.box.addEventListener("scroll", () => this.mark(Math.round(this.box.scrollLeft / this.box.clientWidth)), { passive: true });
    new ResizeObserver(() => this.box.scrollTo({ left: this.at * this.box.clientWidth, behavior: "instant" })).observe(this.box);
    // nothing turns while someone reads or has the keyboard there
    section.addEventListener("pointerenter", (e) => { if (e.pointerType === "mouse") this.hold(true); });
    section.addEventListener("pointerleave", () => this.hold(false));
    section.addEventListener("focusin", (e) => { if (e.target.matches(":focus-visible")) this.hold(true); });
    section.addEventListener("focusout", () => this.hold(false));
    new IntersectionObserver(([e]) => { this.onScreen = e.isIntersecting; this.queue(); }, { threshold: 0.5 }).observe(this.box);
    document.addEventListener("visibilitychange", () => this.queue());
    this.mark(0);
  }
  mark(at) {
    this.at = at;
    const names = $("slide-names"), name = this.slides[at][0].name;
    press(names, name);
    const b = names.querySelector('[aria-pressed="true"]');
    if (names.scrollWidth > names.clientWidth) names.scrollTo({ left: b.offsetLeft - names.offsetLeft - 20, behavior: reduced ? "instant" : "smooth" });
    this.queue();
  }
  go(to) {
    const n = this.slides.length;
    this.box.scrollTo({ left: ((to + n) % n) * this.box.clientWidth, behavior: reduced ? "instant" : "smooth" });
  }
  pick(name) {
    const i = this.slides.findIndex(([g]) => g.name === name);
    if (i < 0) return;
    this.setPaused(true);
    this.go(i);
  }
  hold(h) { this.held = h; this.queue(); }
  setPaused(p) { this.paused = p; $("slide-pause").textContent = p ? "Resume" : "Pause"; this.queue(); }
  queue() {
    clearTimeout(this.timer);
    if (this.paused || this.held || !this.onScreen || document.hidden || this.slides.length < 2) return;
    this.timer = setTimeout(() => this.go(this.at + 1), SLIDE_MS);
  }
}
let slides = null;

// One that can't be read is left out.
async function drawInsights(games) {
  const all = await Promise.all(games.map((g) => getJSON(g.about.insight).then((d) => [g, d]).catch((e) => { console.error(e); return null; })));
  const drawn = [];
  for (const [g, d] of all.filter(Boolean)) {
    const fig = document.createElement("figure");
    fig.className = "fig";
    $("insights").append(fig);
    $("found").hidden = false;       // before drawing: a chart measures its place
    try {
      drawInsight(fig, d, `<a class="h-game" href="${esc(g.hub)}">${esc(shortTitle(g))}</a>`);
      drawn.push([g, d]);
    } catch (e) { console.error(e); fig.remove(); }
  }
  $("found").hidden = !drawn.length;
  if (drawn.length) slides = new Slides(drawn);
}

async function showGame(g) {
  const turn = ++showing;
  offer(g);
  press($("game-names"), g.name);
  try {
    const log = await sampleLog(g);
    const renderer = await loadGame(log);
    if (turn !== showing) return;
    show?.close();
    $("board").replaceChildren();
    $("moves").replaceChildren();     // the last game's moves
    $("board").setAttribute("aria-label", `Bots playing ${shortTitle(g)}`);
    show = new Showcase(log, renderer, g.about.join);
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
  let shown = games.filter((g) => g.about.sample && place(g) < Infinity);
  if (!shown.length) shown = games.filter((g) => g.about.sample).slice(0, 5);      // a site with other games
  if (!shown.length) {
    if (games.length) offer(games[0]);
    $("show").hidden = true;
    return;
  }
  $("game-names").hidden = shown.length < 2;
  $("game-names").innerHTML = namesHtml(shown);
  if (games.length > shown.length) $("all-games").textContent = `See all ${games.length} games`;
  $("game-names").addEventListener("click", (e) => {
    const g = shown.find((x) => x.name === e.target.closest("button")?.dataset.game);
    if (!g) return;
    showGame(g);
    slides?.pick(g.name);
  });
  showGame(shown[0]);
  drawInsights(shown.filter((g) => g.about.insight));
}
main();
