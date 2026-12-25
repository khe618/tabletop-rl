// Every player's chance to win over a finished game (the analysis' `wins`,
// tabletop_rl/ui/analysis.py): one line per seat, a cursor at the current step
// and a mark on the reviewed player's line for each costly move. Hover to
// read a step, click or drag to go there.

import { esc } from "./common.js";

const color = (i) => `var(--seat-${(i % 7) + 1})`;
export const percent = (p) => (p > 0 && p < 0.01 ? "<1%" : p < 1 && p > 0.99 ? ">99%" : `${Math.round(p * 100)}%`);
const L = 34, R = 8, T = 8, B = 20;

export class WinChart {
  // names: a label per seat; views: the log's (their markers divide the graph);
  // onSeek(step)
  constructor(box, { wins, names, views, onSeek }) {
    Object.assign(this, { box, names, views, at: 0, marks: [], seat: null });
    this.last = Math.max(1, views.length - 1);
    box.className = "wc";
    box.innerHTML = `<ul class="wc-names">${names.map((n, i) => `<li data-seat="${i}" style="--c:${color(i)}"><i></i><span>${esc(n)}</span><b></b></li>`).join("")}</ul>
      <div class="wc-plot"><svg role="img" aria-label="Each player's chance to win, over the game"></svg><div class="wc-tip" hidden></div></div>`;
    this.svg = box.querySelector("svg");
    this.plot = box.querySelector(".wc-plot");
    this.tip = box.querySelector(".wc-tip");
    this.update(wins);
    this.ro = new ResizeObserver(() => this.draw());
    this.ro.observe(this.plot);
    const stepAt = (e) => {
      const r = this.plot.getBoundingClientRect();
      return Math.min(this.last, Math.max(0, Math.round(((e.clientX - r.left - L) / (r.width - L - R)) * this.last)));
    };
    this.plot.addEventListener("pointerdown", (e) => { this.plot.setPointerCapture(e.pointerId); onSeek(stepAt(e)); });
    this.plot.addEventListener("pointermove", (e) => { this.hover(stepAt(e)); if (e.buttons) onSeek(stepAt(e)); });
    this.plot.addEventListener("pointerleave", () => this.hover(null));
  }
  close() { this.ro.disconnect(); this.box.replaceChildren(); }

  update(wins) {
    this.points = Object.entries(wins).map(([i, w]) => [Number(i), w]).sort((a, b) => a[0] - b[0]);
    this.draw();
  }
  // marks: [{step, big}] on `seat`'s line
  mark(seat, marks) {
    this.seat = seat;
    this.marks = marks;
    this.draw();
  }
  go(step) { this.at = step; this.draw(); }

  // The chances at a step; a step without its own (a payment) has the last one's.
  worth(step) {
    let hit = null;
    for (const [i, w] of this.points) if (i <= step) hit = w; else break;
    return hit;
  }
  x(i) { return L + (i / this.last) * (this.W - L - R); }
  y(p) { return T + (1 - p) * (this.H - T - B); }

  draw() {
    if (!this.plot) return;
    this.W = this.plot.clientWidth;
    this.H = this.plot.clientHeight;
    const now = this.worth(this.at);
    this.box.querySelectorAll(".wc-names li").forEach((li, i) => {
      li.querySelector("b").textContent = now ? percent(now[i]) : "";
      li.classList.toggle("on", i === this.seat);
    });
    if (!this.W || !this.H) return;
    const { W, H } = this;
    let html = [0, 0.5, 1].map((p) => `<line class="wc-grid" x1="${L}" x2="${W - R}" y1="${this.y(p)}" y2="${this.y(p)}"/>
      <text x="${L - 6}" y="${this.y(p) + 4}" text-anchor="end">${p * 100}%</text>`).join("");
    const parts = this.views.map((v, i) => i).filter((i) => this.views[i].marker && i < this.last);
    parts.forEach((i, k) => {
      const v = this.views[i], room = this.x(parts[k + 1] ?? this.last) - this.x(i);
      if (i) html += `<line class="wc-grid" x1="${this.x(i)}" x2="${this.x(i)}" y1="${T}" y2="${H - B}"/>`;
      if (room > 6 * v.marker.length) html += `<text x="${this.x(i) + (i ? 3 : 0)}" y="${H - 5}">${esc(v.marker)}</text>`;
    });
    html += `<line class="wc-now" x1="${this.x(this.at)}" x2="${this.x(this.at)}" y1="${T}" y2="${H - B}"/>`;
    // the reviewed player's line last, on top
    const order = this.names.map((_, i) => i).sort((a, b) => (a === this.seat) - (b === this.seat));
    for (const s of order) {
      html += `<path class="${s === this.seat ? "me" : ""}" stroke="${color(s)}" d="${this.points.map(([i, w], k) =>
        `${k ? "L" : "M"}${this.x(i).toFixed(1)},${this.y(w[s]).toFixed(1)}`).join("")}"/>`;
    }
    for (const m of this.marks) {
      const w = this.worth(m.step);
      if (w) html += `<circle class="wc-mark" cx="${this.x(m.step)}" cy="${this.y(w[this.seat])}" r="${m.big ? 6.5 : 4.5}"/>`;
    }
    if (now) for (const s of order) html += `<circle cx="${this.x(this.at)}" cy="${this.y(now[s])}" r="4" fill="${color(s)}"/>`;
    this.svg.setAttribute("viewBox", `0 0 ${W} ${H}`);
    this.svg.innerHTML = html + `<line class="wc-hover" y1="${T}" y2="${H - B}" visibility="hidden"/>`;
  }
  hover(step) {
    const w = step == null ? null : this.worth(step), line = this.svg.querySelector(".wc-hover");
    this.tip.hidden = !w;
    line?.setAttribute("visibility", w ? "visible" : "hidden");
    if (!w) return;
    const x = this.x(step);
    line?.setAttribute("x1", x);
    line?.setAttribute("x2", x);
    this.tip.innerHTML = `<small>${esc(String(this.views[step]?.title || "").split(" · ").slice(0, 2).join(", "))}</small>${this.names.map((n, i) => [n, i]).sort((a, b) => w[b[1]] - w[a[1]])
      .map(([n, i]) => `<span style="--c:${color(i)}"><i></i>${esc(n)}</span><b>${percent(w[i])}</b>`).join("")}`;
    this.tip.style.left = `${Math.min(this.W - this.tip.offsetWidth, Math.max(0, x > this.W / 2 ? x - 12 - this.tip.offsetWidth : x + 12))}px`;
  }
}
