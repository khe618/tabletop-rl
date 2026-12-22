// A finished game gone over with the bot: the summary at the top of the
// viewer's drawer and the strip above the board. Works on the `review` block
// of a log (tabletop_rl/ui/review.py); knows nothing about any game.

import { esc, logKey, toast } from "./common.js";
import { seatName } from "./outlook.js";

const SHOWN = 5;
const pct = (p) => (p < 0.01 ? "<1%" : `${Math.round(p * 100)}%`);
const when = (view, step) => String(view?.title || `Step ${step}`).split(" · ").slice(0, 2).join(", ");

export class Review {
  // els: {section, box, strip}; onStep(step); onSeat(seat): another player's review was picked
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
    els.section.hidden = els.strip.hidden = false;
  }
  close() { this.els.section.hidden = this.els.strip.hidden = true; }

  pick(seat) {
    this.me = this.players.find((p) => p.seat === seat) || this.players[0];
    this.order = this.me.apart.map((d) => d.step).sort((a, b) => a - b);
    this.summary();
    this.go(this.at);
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
      <p class="hint">The percentage is how likely the bot was to make that move. It can be wrong: a difference is worth a look, not always a mistake.</p>
      <div class="rv-share"></div>`;
    this.share();
  }

  // Whoever played this seat in this browser may let the site show the game.
  share() {
    const box = this.els.box.querySelector(".rv-share"), key = logKey(this.data.path, this.me.seat);
    const all = this.data.share || [], mine = all.filter((p) => p.seat === this.me.seat);
    if (!key || !mine.length) return;
    box.innerHTML = `<label><input type="checkbox"${mine.some((p) => p.yes) ? " checked" : ""}> <span>Let the site show this game as an example, without my name</span></label>
      ${all.length > 1 ? `<p class="hint">Only if everyone who played agrees: ${all.filter((p) => p.yes).length} of ${all.length} so far.</p>` : ""}`;
    box.querySelector("input").onchange = async (e) => {
      const yes = e.target.checked, seat = this.me.seat;
      e.target.disabled = true;
      try {
        const res = await fetch("/api/logs/share", { method: "POST", headers: { "Content-Type": "application/json", "X-Seat-Token": key },
          body: JSON.stringify({ path: this.data.path, seat, yes }) });
        const d = await res.json();
        if (!res.ok) throw new Error(d.detail || res.statusText);
        this.data.share = d.share;
      } catch (err) { toast(`Your answer wasn't saved: ${err.message}`); }
      if (this.me.seat === seat) this.share();
    };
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
    const prev = this.order.filter((s) => s < step).pop(), next = this.order.find((s) => s > step);
    const btn = (s, label) => `<button ${s === undefined ? "disabled" : `data-step="${s}"`}>${label}</button>`;
    this.els.strip.innerHTML = `<div class="rv-text">${text}</div>
      ${this.order.length ? `<div class="rv-nav">${btn(prev, "Previous difference")}${btn(next, "Next difference")}</div>` : ""}`;
  }
}
