// Figures of "Introducing tabletop-rl": a small bot learning blackjack, one
// real decision, and the 7 Wonders bot's training record.

import { trainingChart } from "../chart.js";
import { esc } from "../common.js";
import { getJSON, listedGames, logHref, percent, sampleLog, stepName } from "../site.js";
import { practice } from "./blackjack.js";
import { bars, figure, MUTED, UP } from "./figures.js";

figure("practice", practice);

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
