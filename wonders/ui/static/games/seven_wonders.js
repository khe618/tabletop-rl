// 7 Wonders renderer for the generic replay viewer.
// render(container, view, ctx): view = one decision point from the plugin
// (wonders/games/seven_wonders/replay_plugin.py), ctx = static per-log data
// (card catalog, wonder boards, seat labels).

const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => (
  { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

const COLOR_NAMES = {
  brown: "Raw materials", grey: "Manufactured goods", blue: "Civilian",
  yellow: "Commercial", red: "Military", green: "Science", purple: "Guilds",
};
const ROMAN = ["I", "II", "III", "IV", "V"];
const ACTION_TAG = {
  build: "build", build_free: "free · Olympia", wonder: "→ wonder", discard: "discard +3",
};
const PENDING_TAG = {
  pick: null, pay: "choosing payment", discard_build: "building from discard",
  seventh: "seventh card",
};

let discardOpen = false;   // keep the discard list open across steps

function chip(ctx, id, extra = "", tag = "") {
  const c = ctx.cards[id] || { name: id, color: "grey", tip: id };
  return `<span class="sw-chip sw-${c.color} ${extra}" title="${esc(c.tip)}">${esc(c.name)}${
    tag ? `<em class="sw-tag">${esc(tag)}</em>` : ""}</span>`;
}

function passOrder(view, n) {
  // passing left gives seat p's hand to p+1; right to p-1
  const seq = [0];
  for (let k = 1; k <= n; k++) seq.push(view.pass === "left" ? k % n : (n - k) % n);
  return seq.map((p) => `P${p + 1}`).join(" → ");
}

function centerBar(view, ctx) {
  const n = view.players.length;
  const acting = view.decision.players.map((p) => `P${p + 1}`).join(", ");
  const arrow = view.pass === "left" ? "↻" : "↺";
  const discard = view.discard.length
    ? `<details class="sw-discard" ${discardOpen ? "open" : ""}>
         <summary>Discard pile <b>${view.discard.length}</b></summary>
         <div class="sw-chips">${view.discard.map((id) => chip(ctx, id)).join("")}</div>
       </details>`
    : `<span class="sw-discard-empty">Discard pile <b>0</b></span>`;
  const done = view.decision.kind === "done";
  return `<div class="sw-center">
    <span class="sw-age sw-age-${view.age}">Age ${ROMAN[view.age - 1]}</span>
    ${done ? `<span class="sw-turn">Final position</span>` : `<span class="sw-turn">Turn <b>${view.turn}</b>/6</span>`}
    ${done ? "" : `<span class="sw-decision">${esc(view.decision.label)}${
      view.decision.kind !== "pick" ? ` <span class="muted">(${esc(acting)})</span>` : ""}</span>`}
    <span class="sw-pass" title="Hands pass ${view.pass} this Age">${arrow} pass ${view.pass}: ${passOrder(view, n)}</span>
    ${discard}
  </div>`;
}

function wonderBlock(pl, seat) {
  const stages = seat.stages.map((st, i) => {
    const built = i < pl.stages_built;
    return `<div class="sw-stage${built ? " built" : ""}" title="Stage ${ROMAN[i]}: costs ${esc(st.cost)} — ${esc(st.effect)}">
      <span class="sw-stage-n">${built ? "✓" : ROMAN[i]}</span>
      <span class="sw-stage-cost">${esc(st.cost)}</span>
      <span class="sw-stage-eff">${esc(st.effect)}</span>
    </div>`;
  }).join("");
  return `<div class="sw-wonder">
    <div class="sw-wonder-head">
      <span class="sw-wonder-name">${esc(seat.wonder)}</span>
      <span class="sw-side sw-side-${seat.side}">${esc(seat.side)}</span>
      <span class="sw-res" title="Starting resource (tradable)">starts with ${esc(seat.resource)}</span>
      <span class="sw-stage-count">${pl.stages_built}/${seat.stages.length} stages</span>
    </div>
    <div class="sw-stages">${stages}</div>
  </div>`;
}

function stats(pl) {
  const sci = pl.science;
  const toks = pl.military.length
    ? pl.military.map((t) => `<span class="sw-tok ${t > 0 ? "win" : "loss"}">${t > 0 ? "+" : ""}${t}</span>`).join("")
    : `<span class="muted">none</span>`;
  return `<div class="sw-stats">
    <span class="sw-stat" title="Coins"><i class="sw-ico coin"></i><b>${pl.coins}</b></span>
    <span class="sw-stat" title="Shields"><i class="sw-ico shield"></i><b>${pl.shields}</b></span>
    <span class="sw-stat" title="Military tokens (sum ${pl.military_points})">⚔ ${toks}</span>
    <span class="sw-stat sw-sci" title="Science symbols">
      <span title="compass">◬ ${sci.compass}</span>
      <span title="gear">⚙ ${sci.gear}</span>
      <span title="tablet">▭ ${sci.tablet}</span>
      ${sci.wild ? `<span title="any symbol">✱ ${sci.wild}</span>` : ""}
    </span>
  </div>
  ${pl.production ? `<div class="sw-prod" title="Everything this city produces (own use)"><span class="muted">Produces</span> ${esc(pl.production)}</div>` : ""}`;
}

function city(pl, ctx) {
  const rows = ctx.colors.filter((c) => pl.city[c]?.length).map((c) => `
    <div class="sw-city-row">
      <span class="sw-color-dot sw-${c}" title="${esc(COLOR_NAMES[c] || c)}"></span>
      <div class="sw-chips">${pl.city[c].map((id) => chip(ctx, id)).join("")}</div>
    </div>`).join("");
  return `<div class="sw-city">${rows || `<span class="muted">No buildings yet.</span>`}</div>`;
}

function hand(pl, ctx) {
  const next = pl.next;
  // the card this seat is about to use: its logged pick, or its pick held
  // for a payment decision
  const mark = pl.pending === "discard_build" ? null : (pl.held_card || next);
  let marked = false;
  const chips = pl.hand.map((id) => {
    if (mark && !marked && mark.card === id) {
      marked = true;
      return chip(ctx, id, `chosen act-${mark.card_kind}`, ACTION_TAG[mark.card_kind] || mark.card_kind);
    }
    return chip(ctx, id, pl.pending && pl.pending !== "pay" ? "" : "dim");
  }).join("");
  const tag = pl.pending && PENDING_TAG[pl.pending]
    ? `<span class="sw-pending sw-pending-${pl.pending}">${esc(PENDING_TAG[pl.pending])}</span>` : "";
  let detail = "";
  if (pl.held) {
    detail += `<div class="sw-detail"><span class="muted">Picked:</span> ${esc(pl.held)}</div>`;
  }
  if (pl.pay_options) {
    detail += `<div class="sw-detail"><span class="muted">Ways to pay:</span> ${pl.pay_options.map((o) =>
      `<span class="sw-pay${o.chosen ? " chosen" : ""}">L ${o.left} · R ${o.right}${o.bank ? ` · bank ${o.bank}` : ""}</span>`).join("")}</div>`;
  }
  if (pl.discard_options) {
    detail += `<div class="sw-detail"><span class="muted">Can build from discard:</span>
      <div class="sw-chips">${pl.discard_options.map((id) => chip(ctx, id,
        next && next.card === id ? "chosen act-build" : "", next && next.card === id ? "build free" : "")).join("")}</div></div>`;
  }
  if (next) {
    detail += `<div class="sw-next">Plays: <b>${esc(next.label)}</b></div>`;
  }
  return `<div class="sw-hand">
    <div class="sw-sub">Hand <span class="muted">(${pl.hand.length})</span> ${tag}</div>
    <div class="sw-chips">${chips || `<span class="muted">empty</span>`}</div>
    ${detail}
  </div>`;
}

function playerPanel(pl, p, view, ctx) {
  const seat = ctx.seats[p];
  const n = view.players.length;
  const acting = view.decision.players.includes(p);
  const left = `P${((p + 1) % n) + 1}`;
  const right = `P${((p - 1 + n) % n) + 1}`;
  const happened = pl.events.length
    ? `<ul class="sw-events">${pl.events.map((e) => `<li>${esc(e)}</li>`).join("")}</ul>` : "";
  return `<section class="sw-player${acting ? " acting" : ""}">
    <header class="sw-player-head">
      <span class="sw-seat">${esc(seat.label)}</span>
      <span class="sw-bot">${esc(seat.bot)}</span>
      <span class="sw-nb muted" title="Neighbours">L ${left} · R ${right}</span>
      <span class="sw-vp" title="Points if the game ended now">${pl.vp} VP</span>
    </header>
    ${happened ? `<div class="sw-happened"><div class="sw-sub">This step</div>${happened}</div>` : ""}
    ${wonderBlock(pl, seat)}
    ${stats(pl)}
    ${city(pl, ctx)}
    ${hand(pl, ctx)}
  </section>`;
}

export function render(container, view, ctx) {
  container.innerHTML = `<div class="sw">
    ${centerBar(view, ctx)}
    <div class="sw-table">${view.players.map((pl, p) => playerPanel(pl, p, view, ctx)).join("")}</div>
  </div>`;
  const d = container.querySelector(".sw-discard");
  if (d) d.addEventListener("toggle", () => { discardOpen = d.open; });
}
