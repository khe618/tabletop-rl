// Charts for the public pages. Styles: "figures" in site.css.

import { esc, EV_HELP, evLoss } from "./common.js";

const COLORS = ["#0e7a5a", "#c9700a", "#5a55c9"];

// Lines over a shared x. series: [{name, values}] (null = no point).
export function lineChart(box, { x, series, y, ticks, xTicks, fmtY, fmtX, base, label, xLabel, rowHead, table = true, drawIn = false }) {
  const H = 270, L = 44, R = 12, T = 10, B = 44;
  box.className = "plot";
  box.innerHTML = `<div class="legend"${series.length < 2 ? " hidden" : ""}>${series.map((s, i) => `<span style="--c:${COLORS[i]}"><i></i>${esc(s.name)}</span>`).join("")}</div>
    <div class="plot"><svg role="img" tabindex="0" aria-label="${esc(label)}" height="${H}"></svg><div class="hover-tip" hidden></div></div>${table ? `<details><summary>Show the numbers</summary><div class="t-wrap"><table>
      <thead><tr><th>${esc(rowHead)}</th>${series.map((s) => `<th>${esc(s.name)}</th>`).join("")}</tr></thead>
      <tbody>${x.map((v, i) => `<tr><td>${esc(fmtX(v, i))}</td>${series.map((s) => `<td>${s.values[i] == null ? "" : fmtY(s.values[i])}</td>`).join("")}</tr>`).join("")}</tbody>
    </table></div></details>` : ""}`;
  const svg = box.querySelector("svg"), tip = box.querySelector(".hover-tip");
  const x0 = x[0], x1 = x[x.length - 1];
  let W = 0;
  const px = (v) => L + ((v - x0) / (x1 - x0 || 1)) * (W - L - R);
  const py = (v) => T + (1 - (v - y[0]) / (y[1] - y[0])) * (H - T - B);
  const draw = () => {
    W = Math.max(240, svg.parentNode.clientWidth);
    svg.setAttribute("viewBox", `0 0 ${W} ${H}`);
    svg.innerHTML = ticks.map((t) => `<line x1="${L}" x2="${W - R}" y1="${py(t)}" y2="${py(t)}" stroke="${t === base?.at ? "#8a9c93" : "#e3e9e5"}"/>
        <text x="${L - 10}" y="${py(t) + 4}" text-anchor="end">${esc(fmtY(t))}</text>`).join("")
      + (base && !ticks.includes(base.at) ? `<line x1="${L}" x2="${W - R}" y1="${py(base.at)}" y2="${py(base.at)}" stroke="#8a9c93"/>` : "")
      + (base ? `<text x="${W - R}" y="${py(base.at) + 18}" text-anchor="end">${esc(base.text)}</text>` : "")
      + xTicks.map((t) => `<text x="${px(t.at)}" y="${H - B + 20}" text-anchor="${t.at === x0 ? "start" : t.at === x1 ? "end" : "middle"}">${esc(t.text)}</text>`).join("")
      + `<text x="${L}" y="${H - 4}">${esc(xLabel)}</text>`
      + series.map((s, i) => `<path pathLength="1" fill="none" stroke="${COLORS[i]}" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"
          d="${s.values.map((v, k) => (v == null ? "" : `${px(x[k]).toFixed(1)},${py(v).toFixed(1)}`)).filter(Boolean).map((p, k) => (k ? "L" : "M") + p).join("")}"/>`).join("")
      + `<g class="cursor"></g>`;
  };
  let at = -1;
  const point = (i) => {
    at = i;
    const g = svg.querySelector(".cursor");
    tip.hidden = i < 0;
    if (i < 0) { g.innerHTML = ""; return; }
    const cx = px(x[i]);
    g.innerHTML = `<line x1="${cx}" x2="${cx}" y1="${T}" y2="${H - B}" stroke="#8a9c93"/>`
      + series.map((s, k) => (s.values[i] == null ? "" : `<circle cx="${cx}" cy="${py(s.values[i])}" r="5" fill="${COLORS[k]}" stroke="#fff" stroke-width="2"/>`)).join("");
    tip.innerHTML = `${esc(fmtX(x[i], i))}<br>${series.map((s, k) => (s.values[i] == null ? "" : `<span style="--c:${COLORS[k]}"><i></i>${esc(s.name)}: ${fmtY(s.values[i])}</span>`)).filter(Boolean).join("<br>")}`;
    tip.style.transform = `translate(${cx + 14 + tip.offsetWidth > W ? cx - 14 - tip.offsetWidth : cx + 14}px, ${T}px)`;
  };
  svg.addEventListener("pointermove", (e) => {
    const mx = e.clientX - svg.getBoundingClientRect().left;
    let best = 0;
    x.forEach((v, i) => { if (Math.abs(px(v) - mx) < Math.abs(px(x[best]) - mx)) best = i; });
    point(best);
  });
  svg.addEventListener("pointerleave", () => point(-1));
  svg.addEventListener("blur", () => point(-1));
  svg.addEventListener("keydown", (e) => {
    const d = { ArrowLeft: -1, ArrowRight: 1 }[e.key];
    if (!d) return;
    e.preventDefault();
    point(Math.min(x.length - 1, Math.max(0, at + d)));
  });
  if (drawIn && !matchMedia("(prefers-reduced-motion: reduce)").matches) {
    // the lines draw themselves once, when the chart first scrolls into view
    box.classList.add("plot-wait");
    const seen = new IntersectionObserver(([e]) => {
      if (!e.isIntersecting) return;
      seen.disconnect();
      box.classList.replace("plot-wait", "plot-draw");
      setTimeout(() => box.classList.remove("plot-draw"), 2600);
    }, { threshold: 0.4 });
    seen.observe(svg);
  }
  new ResizeObserver(() => { draw(); point(-1); }).observe(svg.parentNode);
}

// A game's training record (about.training): saved versions of the bot against each other.
export function trainingChart(box, t, opts = {}) {
  const x = t.games, top = x[x.length - 1];
  const short = (n) => (n >= 1e6 ? `${n / 1e6}M` : `${Math.round(n / 1000)}k`);
  const step = [5e6, 1e6, 5e5, 1e5, 5e4, 1e4].find((s) => top / s >= 2) || top;
  const xTicks = [];
  for (let v = step; v <= top; v += step) xTicks.push({ at: v, text: short(v) });
  lineChart(box, {
    x, series: t.series.map((s) => ({ name: s.name, values: s.rate })), xTicks,
    y: [0, 0.5], ticks: [0, 0.1, 0.2, 0.3, 0.4, 0.5],
    fmtY: (v) => `${Math.round(v * 100)}%`, fmtX: (v) => `After ${v.toLocaleString("en")} games`,
    label: "Share of games won against other versions of the bot, by training games played",
    xLabel: "Training games played", rowHead: "Training games", ...opts,
  });
}

// What a game's bot does from different starting points (about.strategy): one
// stacked bar per row, and the picked row's details beside them.
export function strategyChart(box, s) {
  const total = (r) => r.parts.reduce((a, v) => a + Math.max(0, v), 0);
  const top = Math.max(...s.rows.map(total));
  box.className = "st";
  box.innerHTML = `<div>
      <div class="legend st-key">${s.parts.map((p) => `<span style="--c:${p.color}"><i></i>${esc(p.name)}</span>`).join("")}</div>
      <div class="st-rows"><div class="st-head" aria-hidden="true"><span></span><span>Wins</span><span>Points</span></div>${s.rows.map((r, i) => `<button type="button" data-row="${i}" aria-label="${esc(`${r.name}: wins ${pct(r.won)}, ${s.parts.map((p, k) => `${p.name} ${r.parts[k]}`).join(", ")}`)}">
        <span>${esc(r.name)}</span><span class="st-won">${pct(r.won)}</span><span class="st-bar" style="width:${((total(r) / top) * 100).toFixed(1)}%">${r.parts.map((v, k) => (v <= 0 ? "" :
          `<i style="flex-grow:${v};background:${s.parts[k].color}">${v >= 5 ? Math.round(v) : ""}</i>`)).join("")}</span></button>`).join("")}</div>
    </div>
    <div class="st-more" aria-live="polite"></div>`;
  const buttons = [...box.querySelectorAll("button")], more = box.querySelector(".st-more");
  const pick = (i) => {
    const r = s.rows[i];
    buttons.forEach((b, k) => b.setAttribute("aria-pressed", String(k === i)));
    // the part this row does most above the usual
    const k = r.parts.reduce((best, v, j) => (v - s.average[j] > r.parts[best] - s.average[best] ? j : best), 0);
    more.innerHTML = `<h4>${esc(r.name)}</h4>
      <p>${esc(s.parts[k].name)}: <b>${r.parts[k].toFixed(1)}</b> points a game, against ${s.average[k].toFixed(1)} on average.</p>
      <p class="st-sub">${esc(s.more)}</p>
      <ul>${r.more.map((m) => `<li><span>${esc(m.name)}</span><b>${pct(m.here)}</b><span>vs ${pct(m.elsewhere)}</span></li>`).join("")}</ul>
      <p>Wins ${pct(r.won)} of games, where ${pct(1 / s.seats)} is even.</p>`;
  };
  buttons.forEach((b, i) => { for (const ev of ["pointerenter", "focus", "click"]) b.addEventListener(ev, () => pick(i)); });
  pick(0);
}

const pct = (p) => (p > 0.99 && p < 1 ? ">99%" : p > 0 && p < 0.01 ? "<1%" : `${Math.round(p * 100)}%`);
// The moves a bot plays most often in one position; `reveal` marks the one it made.
// Where they are known, what each costs stands beside it.
export function movesHtml(moves, { count = 4, reveal = true } = {}) {
  const list = moves.slice().sort((a, b) => b.p - a.p || (a.loss ?? 9) - (b.loss ?? 9)).slice(0, count);
  const known = moves.some((m) => m.loss != null);
  return `${known ? `<div class="mv-head" title="${esc(EV_HELP)}"><span>Frequency</span><span>EV loss</span></div>` : ""}<ol class="mv${known ? " mv-ev" : ""}">${list.map((m) => `<li${reveal && m.chosen ? ' class="mv-on"' : ""}><span>${esc(m.label.split(" · ")[0])}</span>
    <i><i style="width:${(m.p * 100).toFixed(1)}%"></i></i><b>${pct(m.p)}</b>${known ? `<b>${m.loss == null ? "" : `${m.loss > 0 && !m.clear ? "≈ " : ""}${evLoss(m.loss)}`}</b>` : ""}</li>`).join("")}</ol>`;
}
