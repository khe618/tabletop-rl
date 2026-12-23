// Shared by the blog's figures: tooltips, bars, columns. Styles in blog.css.
// Every value a tooltip shows is also printed or in the element's label.

import { esc } from "../common.js";

export const UP = "#0e7a5a", DOWN = "#c9700a", MUTED = "#9db3a8";
export const signed = (v, d = 0) => {
  const s = Math.abs(v).toFixed(d);
  return `${+s === 0 ? "" : v > 0 ? "+" : "−"}${s}`;
};

// Anything inside `box` with data-tip shows it on hover, tap and keyboard focus.
export function tips(box) {
  box.classList.add("b-tipbox");
  const tip = document.createElement("div");
  tip.className = "hover-tip";
  tip.hidden = true;
  box.append(tip);
  const show = (e) => {
    const el = e.target.closest?.("[data-tip]");
    if (!el) { tip.hidden = true; return; }
    tip.textContent = el.dataset.tip;
    tip.hidden = false;
    const a = el.getBoundingClientRect(), b = box.getBoundingClientRect();
    const x = Math.min(Math.max(0, a.left - b.left + a.width / 2 - tip.offsetWidth / 2), Math.max(0, b.width - tip.offsetWidth));
    const above = a.top - b.top - tip.offsetHeight - 6;
    tip.style.transform = `translate(${x}px, ${above < -40 ? a.bottom - b.top + 6 : above}px)`;
  };
  box.addEventListener("pointerover", show);
  box.addEventListener("focusin", show);
  for (const ev of ["pointerleave", "focusout"]) box.addEventListener(ev, () => { tip.hidden = true; });
}

// rows: [{name, v, ci, text, swatch, color, tip}], on one scale from `min` to `max`.
export function bars(rows, { min = 0, max }) {
  const at = (v) => ((Math.min(max, Math.max(min, v)) - min) / (max - min)) * 100;
  const span = (a, b) => `--l:${at(a).toFixed(2)}%;--w:${(at(b) - at(a)).toFixed(2)}%`;
  return `<div class="b-bars" role="list" style="--zero:${at(0).toFixed(2)}%">${rows.map((r) => `<div class="b-bar" role="listitem"${r.tip ? ` tabindex="0" data-tip="${esc(r.tip)}"` : ""}>
    <span>${r.swatch ? `<i class="b-dot" style="--c:${r.swatch}"></i>` : ""}${esc(r.name)}</span>
    <span class="b-track"><i class="${r.v < 0 ? "neg" : ""}" style="${span(Math.min(0, r.v), Math.max(0, r.v))};--c:${r.color || (r.v < 0 ? DOWN : UP)}"></i>${r.ci ? `<u style="${span(r.v - r.ci, r.v + r.ci)}"></u>` : ""}</span>
    <b>${esc(r.text)}</b></div>`).join("")}</div>`;
}

// cols: [{label, v, text, color, tip}]; `even`: where the reference line goes.
export function columns(cols, { max, even }) {
  const H = 172;
  return `<div class="b-cols" style="--even:${(even / max) * H}px">${cols.map((c) => `<div class="b-col"${c.tip ? ` tabindex="0" data-tip="${esc(c.tip)}"` : ""}>
    <b>${esc(c.text)}</b><i style="--h:${((c.v / max) * H).toFixed(1)}px;--c:${c.color || UP}"></i><span>${esc(c.label)}</span></div>`).join("")}</div>`;
}

// Draw one figure; if it can't be drawn, hide it: the text stands on its own.
export function figure(id, draw) {
  const box = document.getElementById(id);
  const fail = (e) => { console.error(id, e); box.closest("figure").hidden = true; };
  try { Promise.resolve(draw(box)).catch(fail); } catch (e) { fail(e); }
}
