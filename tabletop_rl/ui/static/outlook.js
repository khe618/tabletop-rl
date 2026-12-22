// The bots' own view of a game: for every seat, its estimate of how the game
// will end for it (the network's value: near +1 it expects to finish first,
// near -1 last), drawn as lines over the steps. Used by the home page, the
// replay lists and the replay viewer. Colours: --seat-1..3 of the page.

import { esc } from "./common.js";

export const seatName = (s) => String(s).split(" · ")[0].replace(/^P\d+\s*/, "");
export const signed = (v) => `${v < 0 ? "−" : "+"}${Math.abs(v).toFixed(2)}`;
const color = (i) => `var(--seat-${(i % 6) + 1})`;

// {step: [{seat, value}]} (a log's annotations) -> [[value or null per step] per seat]
export function outlookOf(annotations, seats, steps) {
  const out = Array.from({ length: seats }, () => Array(steps).fill(null));
  for (const [i, rows] of Object.entries(annotations || {})) {
    for (const r of rows) if (typeof r.value === "number" && out[r.seat]) out[r.seat][i] = r.value;
  }
  return out;
}

// The steps where some bot's estimate moved most: [{seat, at, by}] in game order.
export function swings(values, count = 3) {
  const all = [];
  values.forEach((line, seat) => {
    let prev = null;
    line.forEach((v, at) => {
      if (v == null) return;
      if (prev != null) all.push({ seat, at, by: v - prev });
      prev = v;
    });
  });
  return all.sort((a, b) => Math.abs(b.by) - Math.abs(a.by)).slice(0, count).sort((a, b) => a.at - b.at);
}

export const legendHtml = (names) => `<ul class="ol-names">${names.map((n, i) =>
  `<li style="--c:${color(i)}"><i></i>${esc(n)} <b></b></li>`).join("")}</ul>`;

// Draw into `box`. at: the current step (null: the whole game, no cursor);
// ghost: also show the steps after it, faintly; onSeek(step): click or drag.
export class Outlook {
  constructor(box, { values, label, at = null, ghost = false, onSeek = null, legend = null }) {
    Object.assign(this, { box, values, at, ghost, legend });
    this.steps = Math.max(2, values[0]?.length || 0);
    this.top = Math.max(1, ...values.flat().map((v) => Math.abs(v ?? 0)));
    box.classList.add("ol");
    box.innerHTML = `<svg role="img" aria-label="${esc(label)}"></svg>`;
    this.svg = box.firstChild;
    this.ro = new ResizeObserver(() => this.draw());
    this.ro.observe(box);
    if (onSeek) {
      box.classList.add("ol-seek");
      const seek = (e) => {
        const r = box.getBoundingClientRect();
        onSeek(Math.round(((e.clientX - r.left - 6) / (r.width - 12)) * (this.steps - 1)));
      };
      box.addEventListener("pointerdown", (e) => { box.setPointerCapture(e.pointerId); seek(e); });
      box.addEventListener("pointermove", (e) => { if (e.buttons) seek(e); });
    }
    this.draw();
  }
  go(at) { this.at = at; this.draw(); }
  close() { this.ro.disconnect(); }
  path(line, from, to, x, y) {
    let d = "";
    for (let i = from; i <= to; i++) if (line[i] != null) d += `${d ? "L" : "M"}${x(i).toFixed(1)},${y(line[i]).toFixed(1)}`;
    return d;
  }
  draw() {
    const W = this.box.clientWidth, H = this.box.clientHeight, last = this.steps - 1;
    if (!W || !H) return;
    const x = (i) => 6 + (i / last) * (W - 12), y = (v) => 6 + (1 - (v + this.top) / (2 * this.top)) * (H - 12);
    const now = this.at ?? last;
    let html = `<line class="ol-zero" x1="0" x2="${W}" y1="${y(0)}" y2="${y(0)}"/>`;
    if (this.ghost) this.values.forEach((l, i) => { html += `<path class="ol-ghost" stroke="${color(i)}" d="${this.path(l, 0, last, x, y)}"/>`; });
    if (this.at != null) html += `<line class="ol-now" x1="${x(now)}" x2="${x(now)}" y1="0" y2="${H}"/>`;
    this.values.forEach((l, i) => {
      html += `<path stroke="${color(i)}" d="${this.path(l, 0, now, x, y)}"/>`;
      let k = Math.min(now, l.length - 1);
      while (k > 0 && l[k] == null) k--;
      if (l[k] != null) html += `<circle cx="${x(k)}" cy="${y(l[k])}" r="4" fill="${color(i)}"/>`;
      const out = this.legend?.querySelectorAll("b")[i];
      if (out) out.textContent = l[k] == null ? "" : signed(l[k]);
    });
    this.svg.setAttribute("viewBox", `0 0 ${W} ${H}`);
    this.svg.innerHTML = html;
  }
}
