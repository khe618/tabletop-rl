// A finished game gone over with the bot: the summary at the top of the
// viewer's drawer, the strip above the board and the marks on the timeline. Works on the `review` block
// of a log (tabletop_rl/ui/review.py); knows nothing about any game.

import { esc } from "./common.js";
import { seatName } from "./outlook.js";

const SHOWN = 5;
const BIG = 0.5;      // a big difference: the bot preferred its own move by this much
const pct = (p) => (p < 0.01 ? "<1%" : `${Math.round(p * 100)}%`);
const when = (view, step) => String(view?.title || `Step ${step}`).split(" · ").slice(0, 2).join(", ");

export class Review {
  // els: {section, box, strip, marks}; onStep(step); onSeat(seat): another player's review was picked
  constructor(els, data, seat, { onStep, onSeat }) {
    Object.assign(this, { els, data, onStep, at: 0 });
    this.players = data.review.players;
    this.pick(seat);
    els.box.onclick = (e) => {
      const b = e.target.closest("button");
      if (!b) return;
      if (b.dataset.seat) { this.pick(Number(b.dataset.seat)); onSeat(this.me.seat); } else onStep(Number(b.dataset.step));
    };
    els.strip.onclick = (e) => {
      const b = e.target.closest("button");
      if (b) onStep(Number(b.dataset.step));
    };
    els.marks.onclick = els.strip.onclick;
    els.section.hidden = els.strip.hidden = els.marks.hidden = false;
  }
  close() { this.els.section.hidden = this.els.strip.hidden = this.els.marks.hidden = true; }

  pick(seat) {
    this.me = this.players.find((p) => p.seat === seat) || this.players[0];
    this.order = this.me.apart.map((d) => d.step).sort((a, b) => a - b);
    this.summary();
    this.marks();
    this.go(this.at);
  }

  // A dot on the timeline per difference, large where the bot was much surer of its own move.
  marks() {
    const last = Math.max(1, this.data.views.length - 1);
    this.els.marks.innerHTML = [...this.me.apart].sort((a, b) => a.step - b.step).map((d) => {
      const at = d.step / last, big = d.best.p - d.played.p >= BIG;
      return `<button data-step="${d.step}" class="${big ? "big" : ""}${at < 0.2 ? " l" : at > 0.8 ? " r" : ""}" style="--at:${at}"><i></i>
        <span class="df-tip"><small>${big ? "Big difference: " : ""}${esc(when(this.data.views[d.step], d.step))}</small>
        <span>Played: ${esc(d.played.label)}</span> <b>${pct(d.played.p)}</b> <span>Bot: ${esc(d.best.label)}</span> <b>${pct(d.best.p)}</b></span></button>`;
    }).join("");
  }

  item(d) {
    const where = when(this.data.views[d.step], d.step);
    return `<li><button data-step="${d.step}"><span class="rv-when">${esc(where)}</span>
      ${d.same ? "" : `<span>Played: ${esc(d.played.label)}</span><b>${pct(d.played.p)}</b>`}
      <span>${d.same ? "Played" : "Bot"}: ${esc(d.best.label)}</span><b>${pct(d.best.p)}</b></button></li>`;
  }
  summary() {
    const m = this.me, many = this.players.length > 1;
    this.els.box.innerHTML = `${many ? `<div class="rv-who" role="group" aria-label="Whose game">${this.players.map((p) =>
        `<button data-seat="${p.seat}" aria-pressed="${p === m}">${esc(seatName(p.name))}</button>`).join("")}</div>` : ""}
      <p class="rv-sum">The bot would have made the same choice <b>${m.agreed} of ${m.decisions}</b> times.</p>
      ${m.apart.length ? `<h4>Where the bot was surest of another move</h4><ol class="rv-list">${m.apart.slice(0, SHOWN).map((d) => this.item(d)).join("")}</ol>` : ""}
      ${m.close.length ? `<h4>Hard choices, even for the bot</h4><ol class="rv-list">${m.close.map((d) => this.item(d)).join("")}</ol>` : ""}
      ${m.apart.length ? `<p class="hint">Each dot on the timeline is a difference. A large dot means the bot was much surer of its own move.</p>` : ""}
      <p class="hint">The percentage is how likely the bot was to make that move. It can be wrong: a difference is worth a look, not always a mistake.</p>`;
  }

  go(step) {
    this.at = step;
    const row = (this.data.annotations?.[String(step)] || []).find((r) => r.seat === this.me.seat && r.review);
    const moves = row?.moves || [], played = moves.find((m) => m.chosen);
    let text;
    if (step === this.data.views.length - 1) text = `<span>Game over. The bot would have made the same choice <b>${this.me.agreed} of ${this.me.decisions}</b> times.</span>`;
    else if (!played) text = `<span>${esc(seatName(this.me.name))} had nothing to decide here.</span>`;
    else if (moves.length < 2) text = `<span>${esc(played.label)} was the only move.</span>`;
    else {
      const best = moves.reduce((a, m) => (m.p > a.p ? m : a), played);
      text = best === played ? `<span>Played <b>${esc(played.label)}</b>, the bot's choice too (${pct(played.p)})</span>`
        : `<span>Played <b>${esc(played.label)}</b> (${pct(played.p)})</span><span>The bot's choice: <b>${esc(best.label)}</b> (${pct(best.p)})</span>`;
    }
    const prev = this.prev = this.order.filter((s) => s < step).pop();
    const next = this.next = this.order.find((s) => s > step);
    const nth = this.order.indexOf(step) + 1, n = this.order.length;
    for (const b of this.els.marks.children) b.toggleAttribute("aria-current", Number(b.dataset.step) === step);
    const btn = (s, label, key) => `<button title="${label} (${key})" ${s === undefined ? "disabled" : `data-step="${s}"`}>${label}</button>`;
    this.els.strip.innerHTML = `<div class="rv-text">${text}</div>
      ${this.order.length ? `<div class="rv-nav"><span class="rv-n">${nth ? `Difference <b>${nth}</b> of ${n}` : `${n} difference${n > 1 ? "s" : ""}`}</span>${btn(prev, "Previous difference", "P")}${btn(next, "Next difference", "N")}</div>` : ""}`;
  }
}
