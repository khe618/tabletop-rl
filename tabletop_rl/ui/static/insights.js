// One finding per game from its bot's own games, as a small figure (about.insight).
// scripts/game_insights.py makes the files and says what each kind holds.

import { esc } from "./common.js";
import { lineChart } from "./chart.js";

const PAIR = ["#c9700a", "#5a55c9"];
const pct = (p) => (p > 0 && p < 0.01 ? "<1%" : p > 0.99 && p < 1 ? ">99%" : `${Math.round(p * 100)}%`);
const at = (v) => `${(v * 100).toFixed(1)}%`;
const evenText = (v) => `An even share is ${pct(v)}`;

const shape = (rows) => `<svg class="in-shape" viewBox="0 0 5 5" aria-hidden="true">${rows.map((r, y) => [...r].map((c, x) =>
  (c === "#" ? `<rect x="${(5 - r.length) / 2 + x + .04}" y="${(5 - rows.length) / 2 + y + .04}" width=".92" height=".92" rx=".12"/>` : "")).join("")).join("")}</svg>`;

// Names, bars and their values; a thin line marks an even share.
function bars(box, d) {
  const top = d.percent ? 1 : Math.max(...d.rows.map((r) => r.value)) * 1.05;
  const pictured = d.rows.some((r) => r.pic || r.shape);
  box.innerHTML = `<ol class="in-bars${pictured ? " in-pics" : ""}">${d.rows.map((r) => `<li>
      ${r.pic ? `<img src="${esc(r.pic)}" alt="" loading="lazy">` : r.shape ? shape(r.shape) : ""}
      <span class="in-name">${esc(r.name)}${r.sub ? ` <small>${esc(r.sub)}</small>` : ""}</span>
      <span class="in-track"><i style="width:${at(Math.max(r.value / top, .004))}"></i>${d.even ? `<u style="left:${at(d.even / top)}"></u>` : ""}</span>
      <b>${d.percent ? pct(r.value) : r.value.toFixed(1)}</b></li>`).join("")}</ol>${d.even ? `<p class="in-key"><u></u>${evenText(d.even)}</p>` : ""}`;
}

// Two values a row on one scale.
function pairs(box, d) {
  const max = Math.ceil(Math.max(...d.rows.flatMap((r) => r.values)) * 10 + .3) / 10;
  box.innerHTML = `<div class="legend in-legend">${d.series.map((s, i) => `<span style="--c:${PAIR[i]}"><i></i>${esc(s)}</span>`).join("")}</div>
    <ol class="in-pairs">${d.rows.map((r) => {
      const [a, b] = r.values, lo = Math.min(a, b), hi = Math.max(a, b);
      // the values stand outside the two dots
      return `<li aria-label="${esc(`${r.name}: ${d.series.map((s, i) => `${s} ${pct(r.values[i])}`).join(", ")}`)}"><span class="in-name">${esc(r.name)}</span><span class="in-track">
        <u style="left:${at(d.even / max)}"></u><s style="left:${at(lo / max)};width:${at((hi - lo) / max)}"></s>
        ${r.values.map((v, i) => `<i style="left:${at(v / max)};background:${PAIR[i]}"></i>`).join("")}
        <em class="in-lo" style="left:${at(lo / max)}">${pct(lo)}</em><em style="left:${at(hi / max)}">${pct(hi)}</em></span></li>`;
    }).join("")}</ol><p class="in-key"><u></u>${evenText(d.even)}</p>`;
}

// Shares on a board of squares, darker for more.
function grid(box, d) {
  box.innerHTML = `<table class="in-grid"><tbody>${d.rows.map((r, y) => `<tr><th scope="row">${esc(d.row_label)} ${y + 1}</th>${r.map((v) =>
    `<td style="--v:${at(v)}"${v > .5 ? ' class="on"' : ""}>${pct(v)}</td>`).join("")}</tr>`).join("")}</tbody></table>`;
}

// Places and the links between them, thicker and darker for more. The links point out their
// numbers under the pointer; all of them are in the table.
function map(box, d) {
  const [w, h] = d.size, P = d.places, name = (l) => `${P[l.from].name} to ${P[l.to].name}`;
  const line = (l) => `x1="${P[l.from].x}" y1="${P[l.from].y}" x2="${P[l.to].x}" y2="${P[l.to].y}"`;
  box.innerHTML = `<div class="plot in-map"><svg viewBox="0 0 ${w} ${h}" role="img" aria-label="${esc(`Map: ${d.measure}`)}">
      ${d.links.map((l) => `<line ${line(l)} style="--v:${at(l.share)}" stroke-width="${(1.5 + 11 * l.share ** 1.5).toFixed(1)}"/>`).join("")}
      ${P.map((p) => `<circle cx="${p.x}" cy="${p.y}" r="6"/>`).join("")}
      ${P.filter((p) => p.label).map((p) => {
        const end = p.x > w * .8;
        return `<text x="${p.x + (end ? -12 : 12)}" y="${p.y - 12}" text-anchor="${end ? "end" : "start"}">${esc(p.name)}</text>`;
      }).join("")}
      ${d.links.map((l, i) => `<line class="hit" data-i="${i}" ${line(l)}/>`).join("")}</svg><div class="hover-tip" hidden></div></div>
    <details><summary>Show the numbers</summary><div class="t-wrap"><table><thead><tr><th>Route</th><th>Claimed</th></tr></thead>
      <tbody>${d.links.toReversed().map((l) => `<tr><td>${esc(name(l))}</td><td>${pct(l.share)}</td></tr>`).join("")}</tbody></table></div></details>`;
  const svg = box.querySelector("svg"), tip = box.querySelector(".hover-tip");
  svg.addEventListener("pointermove", (e) => {
    const l = d.links[e.target.dataset?.i];
    tip.hidden = !l;
    if (!l) return;
    tip.textContent = `${name(l)}: ${pct(l.share)}`;
    const r = svg.getBoundingClientRect(), x = e.clientX - r.left;
    tip.style.transform = `translate(${Math.max(0, Math.min(x + 14, r.width - tip.offsetWidth))}px, ${Math.max(0, e.clientY - r.top - 48)}px)`;
  });
  svg.addEventListener("pointerleave", () => { tip.hidden = true; });
}

function line(box, d) {
  const top = Math.ceil(Math.max(...d.values) * 5) / 5, ticks = [];
  for (let t = 0; t <= top + 1e-9; t += .2) ticks.push(t);
  lineChart(box, {
    x: d.x, series: [{ name: "Wins", values: d.values }], y: [0, top], ticks, fmtY: pct, fmtX: (v) => `${v} ${d.row_label.toLowerCase()}`,
    xTicks: d.x.map((v) => ({ at: v, text: String(v) })), base: { at: d.even, text: evenText(d.even) },
    label: d.measure, xLabel: d.x_label, rowHead: d.row_label,
  });
}

const KINDS = { bars, pairs, grid, map, line };

// The figure's inside: what was found, the drawing, and what it was measured on.
export function drawInsight(fig, d, before = "") {
  fig.innerHTML = `${before}<h3>${esc(d.title)}</h3><p class="note">${esc(d.note)}</p><div class="in-draw"></div>
    <figcaption>${esc(d.measure)}. ${d.games.toLocaleString("en")} games between ${d.players} copies of the bot.</figcaption>`;
  KINDS[d.kind](fig.querySelector(".in-draw"), d);
}
