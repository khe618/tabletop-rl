// A finished game gone over with the bot: the list of costly moves in the
// viewer's drawer, the strip above the board and the marks on the timeline.
// Works on the `review` block of a log (tabletop_rl/ui/review.py); knows
// nothing about any game.
//
// A move is marked for what it cost: how much less often the player wins after
// it than after the best move tried. Where the server can't work that out, the
// marks are the moves the bot was surest it wouldn't have played.

import { esc } from "./common.js";
import { seatName } from "./outlook.js";
import { percent } from "./winchart.js";

const SHOWN = 6;
const BIG_LOSS = 0.15, BIG_GAP = 0.5;      // a large dot
const when = (view, step) => String(view?.title || `Step ${step}`).split(" · ").slice(0, 2).join(", ");
export const lost = (p) => `−${Math.max(1, Math.round(p * 100))}%`;

export class Review {
  // els: {section, box, strip, marks}; onStep(step); onSeat(seat): another player's review was picked
  constructor(els, data, seat, { onStep, onSeat }) {
    Object.assign(this, { els, data, onStep, at: 0, state: "working", progress: 0 });
    this.pick(seat);
    const click = (e) => {
      const b = e.target.closest("button");
      if (!b) return;
      if (b.dataset.seat) { this.pick(Number(b.dataset.seat)); onSeat(this.me.seat); } else if (b.dataset.step) onStep(Number(b.dataset.step));
    };
    els.box.onclick = els.strip.onclick = els.marks.onclick = click;
    els.section.hidden = els.strip.hidden = els.marks.hidden = false;
  }
  close() { this.els.section.hidden = this.els.strip.hidden = this.els.marks.hidden = true; }

  // The analysis got further (state: working, done or off); `data` holds what is known.
  update(state, progress) {
    Object.assign(this, { state, progress });
    this.pick(this.me.seat);
  }
  pick(seat) {
    const players = this.data.review.players;
    this.me = players.find((p) => p.seat === seat) || players[0];
    this.byCost = this.state !== "off";
    // {step, big, from, to, value}: from the move played to the one to compare it with
    this.found = this.byCost
      ? this.me.costly.map((d) => ({ step: d.step, big: d.loss >= BIG_LOSS, from: d.played.label, to: d.better.label, value: lost(d.loss), size: d.loss }))
      : this.me.apart.map((d) => ({ step: d.step, big: d.best.p - d.played.p >= BIG_GAP, from: d.played.label, to: d.best.label,
        value: `${percent(d.played.p)} vs ${percent(d.best.p)}`, size: 0 }));
    this.order = this.found.map((d) => d.step).sort((a, b) => a - b);
    this.summary();
    this.marks();
    this.go(this.at);
  }

  marks() {
    const last = Math.max(1, this.data.views.length - 1);
    this.els.marks.innerHTML = [...this.found].sort((a, b) => a.step - b.step).map((d) => {
      const at = d.step / last;
      return `<button data-step="${d.step}" class="${d.big ? "big" : ""}${at < 0.2 ? " l" : at > 0.8 ? " r" : ""}" style="--at:${at}"><i></i>
        <span class="df-tip"><small>${esc(when(this.data.views[d.step], d.step))}</small>
        <span>Played ${esc(d.from)}</span> <b class="rv-loss">${esc(d.value)}</b> <span>${this.byCost ? "Better" : "Bot"}: ${esc(d.to)}</span></span></button>`;
    }).join("");
  }

  summary() {
    const m = this.me, players = this.data.review.players, working = this.state === "working";
    const worst = Math.max(...this.found.map((d) => d.size), 0.01);
    const n = this.found.length;
    this.els.box.innerHTML = `${players.length > 1 ? `<div class="rv-who" role="group" aria-label="Whose game">${players.map((p) =>
        `<button data-seat="${p.seat}" aria-pressed="${p === m}">${esc(seatName(p.name))}</button>`).join("")}</div>` : ""}
      <div class="rv-tiles"><div><b>${this.byCost ? (working ? `${n}…` : n) : n}</b><span>${this.byCost ? "costly" : "different"} ${n === 1 ? "move" : "moves"}</span></div>
        <div><b>${m.agreed}<small>/${m.decisions}</small></b><span>matched the bot</span></div></div>
      ${n ? `<ol class="rv-list">${this.found.slice(0, SHOWN).map((d) => `<li><button data-step="${d.step}">
        <span class="rv-when">${esc(when(this.data.views[d.step], d.step))}</span><b class="${this.byCost ? "rv-loss" : ""}">${esc(d.value)}</b>
        ${this.byCost ? `<i class="rv-cost"><i style="width:${((d.size / worst) * 100).toFixed(1)}%"></i></i>` : ""}
        <span class="rv-swap">${esc(d.from)} <em aria-label="better:">→</em> ${esc(d.to)}</span></button></li>`).join("")}</ol>`
        : working ? "" : `<p class="hint">${this.byCost ? "No move clearly lowered the chance to win." : "Every move was one the bot might have made."}</p>`}`;
  }

  go(step) {
    this.at = step;
    const row = (this.data.annotations?.[String(step)] || []).find((r) => r.seat === this.me.seat && r.review);
    const moves = row?.moves || [], played = moves.find((m) => m.chosen);
    let text;
    if (step === this.data.views.length - 1) text = "<span>Game over</span>";
    else if (!played) text = `<span>${esc(seatName(this.me.name))} had nothing to decide here</span>`;
    else if (moves.length < 2) text = `<span><b>${esc(played.label)}</b> was the only move</span>`;
    else {
      const bot = moves.reduce((a, m) => (m.p > a.p ? m : a), played);
      const best = moves.filter((m) => m.win != null).reduce((a, m) => (m.win > a.win ? m : a), played);
      const costly = this.me.costly.find((d) => d.step === step);
      text = `<span>Played <b>${esc(played.label)}</b></span>`;
      if (costly) text += `<span><b class="rv-loss">${lost(costly.loss)}</b> win chance</span><span>Better: <b>${esc(best.label)}</b></span>`;
      else if (played.win != null) text += `<span class="rv-ok">${played === best || !played.clear ? "As good as any move" : "Close to the best move"}</span>`;
      if (bot === played) text += "<span>The bot's choice too</span>";
      else if (!costly || bot !== best) text += `<span>The bot's choice: <b>${esc(bot.label)}</b></span>`;
    }
    const prev = this.prev = this.order.filter((s) => s < step).pop();
    const next = this.next = this.order.find((s) => s > step);
    const nth = this.order.indexOf(step) + 1, n = this.order.length, what = this.byCost ? "costly move" : "difference";
    for (const b of this.els.marks.children) b.toggleAttribute("aria-current", Number(b.dataset.step) === step);
    const btn = (s, label, key) => `<button title="${label} ${what} (${key})" aria-label="${label} ${what}" ${s === undefined ? "disabled" : `data-step="${s}"`}>${label}</button>`;
    this.els.strip.innerHTML = `<div class="rv-text">${text}</div>
      ${n ? `<div class="rv-nav"><span class="rv-n">${nth ? `${what[0].toUpperCase()}${what.slice(1)} <b>${nth}</b> of ${n}` : `${n} ${what}${n > 1 ? "s" : ""}`}</span>${btn(prev, "Previous", "P")}${btn(next, "Next", "N")}</div>` : ""}`;
  }
}
