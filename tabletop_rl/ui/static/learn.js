// Figures for "How the bots learn": one decision and one game from the
// featured game's sample replay, and its training record (about.training).

import { lineChart, trainingChart } from "./chart.js";
import { $, esc } from "./common.js";
import { getJSON, listedGames, logHref, percent, sampleLog, shortTitle, stepName } from "./site.js";

const seatName = (s) => String(s).split(" · ")[0].replace(/^P\d+\s*/, "");

// ------------------------------------------------------------------ figures
// A real choice between good options: the front seat's pick nearest even odds.
function decision(log, g) {
  let best = null;
  log.views.forEach((view, v) => {
    const row = (log.annotations?.[v] || []).find((r) => r.seat === 0);
    const p = row?.moves.find((m) => m.chosen)?.p;
    if (p && row.moves.length >= 4 && (!best || Math.abs(p - 0.5) < Math.abs(best.p - 0.5))) best = { view, row, p };
  });
  if (!best) return;
  const moves = best.row.moves.slice().sort((a, b) => b.p - a.p);
  $("d-title").textContent = `${seatName(log.meta.players[0])}, ${stepName(best.view)}`;
  $("d-note").textContent = "A move from a recorded game, with the odds the bot gave each option.";
  $("d-odds").innerHTML = moves.slice(0, 5).map((m) => `<li class="${m.chosen ? "picked" : ""}">
    <span>${esc(m.label.split(" · ")[0])}${m.chosen ? " (chosen)" : ""}</span><span class="pct">${percent(m.p)}</span>
    <span class="bar"><i style="width:${(m.p * 100).toFixed(1)}%"></i></span></li>`).join("");
  const place = (log.final?.placing || []).indexOf(0);
  $("d-cap").textContent = (place >= 0 ? `This bot finished ${["first", "second", "third", "fourth", "fifth", "sixth"][place]}. ` : "")
    + "";
  $("d-cap").insertAdjacentHTML("beforeend", `<a href="${esc(logHref(g.about.sample))}">See every decision in the replay</a>`);
}

function expectations(log) {
  const steps = log.views.map((_, v) => v).filter((v) => (log.annotations?.[v] || []).length);
  const series = log.meta.players.map((p, seat) => ({
    name: seatName(p), values: steps.map((v) => log.annotations[v].find((r) => r.seat === seat)?.value ?? null),
  }));
  const max = Math.max(1, ...series.flatMap((s) => s.values).map((v) => Math.abs(v ?? 0)));
  const names = steps.map((v) => stepName(log.views[v]));
  const first = [];      // a tick where the first part of the step name changes (an age, a round)
  names.forEach((n, i) => { const part = n.split(",")[0]; if (!first.some((t) => t.text === part)) first.push({ at: i, text: part }); });
  const order = (log.final?.placing || []).map((s) => seatName(log.meta.players[s]));
  $("v-note").textContent = order.length ? `One recorded game. It finished ${order.join(", then ")}.` : "One recorded game.";
  lineChart($("v-plot"), {
    x: steps.map((_, i) => i), series, y: [-max, max], ticks: [-1, -0.5, 0, 0.5, 1], base: { at: 0, text: "" },
    xTicks: first.length <= 6 ? first : [], fmtY: (v) => `${v > 0 ? "+" : v < 0 ? "−" : ""}${Math.abs(v).toFixed(1)}`,
    fmtX: (_, i) => names[i], label: "Each bot's predicted result at every turn", xLabel: "", rowHead: "Turn",
  });
}

const hide = (id) => { $(id).closest("figure").hidden = true; };
try {
  const g = (await listedGames()).find((x) => x.about.sample);
  $("game-name").textContent = shortTitle(g);
  const log = await sampleLog(g);
  decision(log, g);
  expectations(log);
  if (g.about.training) trainingChart($("c-plot"), await getJSON(g.about.training));
  else hide("c-plot");
} catch (e) {
  console.error(e);       // the text stands on its own
  for (const id of ["d-odds", "v-plot", "c-plot"]) if (!$(id).childElementCount) hide(id);
}
