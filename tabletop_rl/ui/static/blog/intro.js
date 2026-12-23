// Figures of "Introducing tabletop-rl": a learner that trains in the page, one
// real decision, and the 7 Wonders bot's training record.

import { trainingChart } from "../chart.js";
import { esc } from "../common.js";
import { getJSON, listedGames, logHref, percent, sampleLog, stepName } from "../site.js";
import { bars, figure, MUTED, UP } from "./figures.js";

// ------------------------------------------------------------------ the counting game
// Take one, two or three stones; whoever takes the last one wins. The learner
// keeps a running average of how each move in each position turned out.
const N = 21;
class Learner {
  constructor() {
    this.q = Array.from({ length: N + 1 }, () => [0, .5, .5, .5]);
    this.seen = Array.from({ length: N + 1 }, () => [0, 0, 0, 0]);
    this.games = 0;
  }
  best(n) {
    let b = 1;
    for (let a = 2; a <= Math.min(3, n); a++) if (this.q[n][a] > this.q[n][b]) b = a;
    return b;
  }
  play() {
    const explore = Math.max(.05, .6 / Math.sqrt(1 + this.games / 200)), moves = [];
    this.games++;
    for (let n = 1 + Math.floor(Math.random() * N); n > 0;) {
      const a = Math.random() < explore ? 1 + Math.floor(Math.random() * Math.min(3, n)) : this.best(n);
      moves.push([n, a]);
      n -= a;
    }
    moves.reverse().forEach(([n, a], i) => {     // the last move won, the one before it lost, and so on
      const k = ++this.seen[n][a];
      this.q[n][a] += Math.max(.01, k ** -.7) * ((i % 2 ? 0 : 1) - this.q[n][a]);
    });
  }
  right() { let r = 0; for (let n = 1; n <= N; n++) if (n % 4 && this.best(n) === n % 4) r++; return r; }
}

figure("stones", (box) => {
  let bot = new Learner(), left = N, note = "", busy = 0;
  box.innerHTML = `<div class="b-ctl"><button type="button" class="s-act" data-n="1">Play 1 game</button><button type="button" class="s-act" data-n="100">Play 100</button><button type="button" class="s-act main" data-n="5000">Play 5,000</button><button type="button" class="s-act" data-n="0">Forget everything</button></div>
    <p class="b-say" style="min-height:3.2em" aria-live="polite"></p><div class="b-piles"></div>
    <p class="note" style="margin:10px 0 0">Stones left (small number), and how many the learner would take. Greener means it expects to win from there, more orange that it expects to lose.</p>
    <div class="b-vs"><h4 class="b-h4">Play against it</h4><div class="b-stones"></div><div class="b-ctl" style="margin:0"></div><p class="note" style="margin:12px 0 0" aria-live="polite"></p></div>`;
  const [say, piles] = [box.querySelector(".b-say"), box.querySelector(".b-piles")];
  const [stones, take, told] = [box.querySelector(".b-stones"), box.querySelector(".b-vs .b-ctl"), box.querySelector(".b-vs .note")];
  const shade = (v) => {
    const t = Math.min(1, Math.abs(v - .5) * 2), c = v < .5 ? [201, 112, 10] : [14, 122, 90];
    return `--bg:rgb(${c.map((x, i) => Math.round([232, 237, 234][i] + (x - [232, 237, 234][i]) * t)).join()});--fg:${t > .62 ? "#fff" : "#10231d"}`;
  };
  const drawBot = () => {
    const r = bot.right();
    say.innerHTML = !bot.games ? "It hasn’t played yet. Every move looks the same to it."
      : `<b>${bot.games.toLocaleString("en")} ${bot.games === 1 ? "game" : "games"} played.</b> It has the right move in ${r} of the 16 positions that can be won.${r === 16 ? " It has solved the game: always leave your opponent a multiple of four." : ""}`;
    piles.innerHTML = Array.from({ length: N }, (_, i) => i + 1).map((n) => {
      const a = bot.best(n), known = bot.games > 0;
      return `<div><i style="${shade(known ? bot.q[n][a] : .5)}">${known ? a : ""}</i><span>${n}</span></div>`;
    }).join("");
  };
  const drawGame = () => {
    stones.innerHTML = "<i></i>".repeat(left);
    take.innerHTML = left ? [1, 2, 3].filter((a) => a <= left).map((a) => `<button type="button" class="s-act" data-a="${a}">Take ${a}</button>`).join("") : `<button type="button" class="s-act" data-new>New game</button>`;
    told.textContent = note || `${left} stones. You start. Whoever takes the last stone wins.`;
    take.querySelectorAll("[data-a]").forEach((b) => b.addEventListener("click", () => {
      left -= +b.dataset.a;
      if (!left) note = "You took the last stone. You win.";
      else {
        const a = bot.best(left);
        left -= a;
        note = left ? `It took ${a}. ${left} left.` : `It took the last ${a === 1 ? "stone" : a}. It wins.`;
      }
      drawGame();
      take.querySelector("button").focus();
    }));
    take.querySelector("[data-new]")?.addEventListener("click", () => { left = N; note = ""; drawGame(); take.querySelector("button").focus(); });
  };
  const train = (n) => {
    const run = ++busy;
    if (!n) { bot = new Learner(); drawBot(); return; }
    if (matchMedia("(prefers-reduced-motion: reduce)").matches || n < 1000) { for (let i = 0; i < n; i++) bot.play(); drawBot(); return; }
    let todo = n;       // a long run is shown as it goes
    const step = () => {
      if (run !== busy) return;
      for (let i = 0; i < 50 && todo; i++, todo--) bot.play();
      drawBot();
      if (todo) requestAnimationFrame(step);
    };
    step();
  };
  box.querySelectorAll("[data-n]").forEach((b) => b.addEventListener("click", () => train(+b.dataset.n)));
  drawBot();
  drawGame();
});

// ------------------------------------------------------------------ one real decision
const game = listedGames().then((all) => all.find((g) => g.about.sample));
figure("decision", async (box) => {
  const g = await game, log = await sampleLog(g);
  let best = null;      // the front seat's pick nearest even odds
  log.views.forEach((view, v) => {
    const row = (log.annotations?.[v] || []).find((r) => r.seat === 0), p = row?.moves.find((m) => m.chosen)?.p;
    if (p && row.moves.length >= 4 && (!best || Math.abs(p - .5) < Math.abs(best.p - .5))) best = { view, row, p };
  });
  const moves = best.row.moves.slice().sort((a, b) => b.p - a.p).slice(0, 5);
  box.innerHTML = `<p class="note">${esc(stepName(best.view))}, from a recorded game.</p>${bars(moves.map((m) => ({ name: m.label.split(" · ")[0], v: m.p * 100, text: percent(m.p).replace("under 1%", "<1%"), color: m.chosen ? UP : MUTED })), { max: 100 })}
    <p class="note" style="margin:14px 0 0">It chose ${esc(moves.find((m) => m.chosen)?.label.split(" · ")[0] ?? "another move")}. <a href="${esc(logHref(g.about.sample))}">See every decision in the replay</a></p>`;
});
figure("curve", async (box) => trainingChart(box, await getJSON((await game).about.training), { drawIn: true }));

// First places against two copies of the same older bot (docs/experiments 01, 02, 08, 12 and 13).
figure("gains", (box) => {
  box.innerHTML = bars([["Where training stalled", 33.5], ["Smaller, steadier updates", 38.6], ["More of the same training", 41.0], ["Learning from its own search", 42.9], ["Thinking ahead during play", 51.6]]
    .map(([name, v]) => ({ name, v, text: `${Math.round(v)}%` })), { max: 60 });
});
