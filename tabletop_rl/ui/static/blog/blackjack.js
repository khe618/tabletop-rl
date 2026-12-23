// Blackjack in the introduction: a recording of a bot filling in the strategy
// card, square by square. Made by scripts/blackjack.rs; nothing is trained here.

import { esc } from "../common.js";
import { getJSON } from "../site.js";

const num = (n) => Math.round(n).toLocaleString("en");
const MOVE = { h: ["Hit", "#0e7a5a"], s: ["Stand", "#b86200"], d: ["Double", "#5a55c9"] }, ORDER = "shd";
const DEALER = ["2", "3", "4", "5", "6", "7", "8", "9", "10", "A"];
const rowName = (r) => (r < 17 ? `${r + 4}` : `A,${r === 17 ? "A" : r - 16}`);
const cellName = (i) => `${i < 170 ? `a total of ${rowName(Math.floor(i / 10))}` : `an ace and ${i < 180 ? "an ace" : `a ${rowName(Math.floor(i / 10)).slice(2)}`}`} against ${i % 10 === 9 ? "an ace" : `${i % 10 === 6 ? "an" : "a"} ${DEALER[i % 10]}`}`;
const cents = (v) => `${v < 0 ? "−" : "+"}${Math.abs(v * 100).toFixed(2)}`;

export async function practice(box) {
  const d = await getJSON("/static/blog/blackjack.json"), total = d.total, SECONDS = 40;
  const best = (v) => ORDER[v.indexOf(Math.max(...v))], answer = d.exact.map(best);
  const along = (g) => Math.log10(1 + g / 100) / Math.log10(1 + total / 100), handsAt = (t) => 100 * ((1 + total / 100) ** t - 1);
  const card = (from, to, corner) => `<div class="bj-card" role="group" aria-label="${corner}"><span class="bj-h">${corner}</span>${DEALER.map((c) => `<span class="bj-h">${c}</span>`).join("")}${Array.from({ length: to - from }, (_, k) => from + k).map((r) => `<span class="bj-r">${rowName(r)}</span>${DEALER.map((_, c) => `<button type="button" data-i="${r * 10 + c}"></button>`).join("")}`).join("")}</div>`;
  box.innerHTML = `<div class="b-ctl bj-ctl"><button type="button" class="s-act main"></button><input type="range" min="0" max="1000" value="0" aria-label="Practice hands played"><p class="bj-count"><b></b> hands</p></div>
    <div class="bj-hands" aria-hidden="true">${"<div></div>".repeat(6)}</div>
    <div class="bj-two"><div><h4 class="b-h4">Your total, against the dealer’s card</h4>${card(0, 17, "Total")}</div>
    <div><h4 class="b-h4">When you hold an ace</h4>${card(17, 26, "Ace")}
      <p class="bj-key">${Object.entries(MOVE).map(([k, [name, c]]) => `<span><i style="background:${c}">${k.toUpperCase()}</i>${name}</span>`).join("")}<span><i class="bj-pale">H</i>Pale: not the best move</span></p>
      <p class="bj-right"><b></b> of 260 squares right</p><p class="note bj-lost"></p>
      <div class="bj-why" aria-live="polite"></div></div></div>`;
  const [button, slider, count, right, lost, why] = [".s-act", "input", ".bj-count b", ".bj-right b", ".bj-lost", ".bj-why"].map((s) => box.querySelector(s));
  const cells = [...box.querySelectorAll("[data-i]")].sort((a, b) => a.dataset.i - b.dataset.i), tables = [...box.querySelectorAll(".bj-hands > div")];
  let t = 0, on = false, last = 0, shown = -1, picked = -1;

  const now = () => { const g = handsAt(t) + .5; let k = 0; while (k + 1 < d.steps.length && d.steps[k + 1].at <= g) k++; return t >= 1 ? d.steps.length - 1 : k; };
  const draw = () => {
    const k = now(), g = handsAt(t), step = d.steps[k];
    count.textContent = num(t >= 1 ? total : g < 1000 ? g : Number(g.toPrecision(2)));
    slider.value = Math.round(t * 1000);
    slider.setAttribute("aria-valuetext", `${count.textContent} hands, ${step.right} of 260 squares right`);
    if (k === shown) return;
    shown = k;
    cells.forEach((el, i) => {
      const m = step.card[i];
      el.className = `${m === "." ? "" : `bj-${m}`}${m === "." || m === answer[i] ? "" : " bj-wrong"}${i === picked ? " bj-pick" : ""}`;
      el.textContent = m === "." ? "" : m.toUpperCase();
      el.setAttribute("aria-label", `${cellName(i)}: ${m === "." ? "not seen yet" : `${MOVE[m][0]}${m === answer[i] ? "" : ", not the best move"}`}`);
    });
    right.textContent = step.right;
    lost.textContent = `Playing by this card would cost ${(-step.per100).toFixed(step.per100 < -10 ? 0 : 2)} bets per 100 hands. Perfect play costs ${(-d.perfect).toFixed(2)}.`;
  };

  // a few of the practice hands from this point, dealt a card at a time
  const chip = (c) => `<i>${c === "T" ? "10" : c}</i>`;
  const show = (el, text) => {
    const [, mine, up, played, dealer, end] = text.match(/^(..)(.)([a-z0-9A-Z]*)(?:\/([0-9A-Z]+))?([-+=])$/);
    const drawn = played.replace(/[a-z]/g, "");
    el.className = { "+": "bj-won", "-": "bj-lose", "=": "" }[end];
    el.innerHTML = `<p>${[...(dealer || up)].map(chip).join("")}</p><p>${[...mine + drawn].map(chip).join("")}</p><small>${[...played.replace(/[^a-z]/g, "")].map((m) => MOVE[m][0]).join(", ")}. ${{ "+": "Won", "-": "Lost", "=": "Tie" }[end]}</small>`;
  };
  const deal = (tick) => { const hands = d.steps[now()].hands; tables.forEach((el, i) => { if (tick < 0 || (tick + i) % 3 === 0) show(el, hands[(Math.max(0, tick) * 2 + i) % hands.length]); }); };

  const label = () => { button.textContent = on ? "Pause" : t >= 1 ? "Watch again" : t > 0 ? "Carry on" : "Watch it learn"; };
  let tick = -1;
  const frame = (ms) => {
    if (!on || !box.isConnected) return;
    t = Math.min(1, t + Math.min(1000, ms - last) / 1000 / SECONDS);
    last = ms;
    draw();
    if (Math.floor(ms / 160) !== tick) { tick = Math.floor(ms / 160); deal(tick); }
    if (t >= 1) { on = false; label(); return; }
    requestAnimationFrame(frame);
  };
  const go = (yes) => {
    on = yes;
    if (on) { if (t >= 1) t = 0; last = performance.now(); requestAnimationFrame(frame); }
    label();
  };
  button.addEventListener("click", () => go(!on));
  slider.addEventListener("input", () => { t = slider.value / 1000; draw(); if (!on) deal(-1); label(); });

  const explain = (i) => {
    picked = i;
    cells.forEach((el, k) => el.classList.toggle("bj-pick", k === i));
    const rows = [...ORDER].map((m, a) => ({ m, learned: d.learned[i][a], exact: d.exact[i][a] })).sort((a, b) => b.exact - a.exact);
    const name = cellName(i);
    why.innerHTML = `<h4 class="b-h4">${esc(name[0].toUpperCase() + name.slice(1))}</h4><table><thead><tr><th>Average result of a $1 bet, in cents</th><th>Bot, at the end</th><th>Exact</th></tr></thead><tbody>${rows.map((r) => `<tr><td>${MOVE[r.m][0]}</td><td>${cents(r.learned)}</td><td>${cents(r.exact)}</td></tr>`).join("")}</tbody></table>`;
  };
  box.addEventListener("click", (e) => { const i = e.target.closest("[data-i]")?.dataset.i; if (i != null) explain(+i); });
  draw(); deal(-1); label();
  explain(128);         // 16 against a 10
  if (!matchMedia("(prefers-reduced-motion: reduce)").matches) {        // starts by itself the first time it is in view
    const seen = new IntersectionObserver(([e]) => { if (e.isIntersecting) { seen.disconnect(); if (!on && t === 0) go(true); } }, { threshold: 1 });
    seen.observe(box.querySelector(".bj-hands"));
  } else { t = 1; draw(); deal(-1); label(); }
}
