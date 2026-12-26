// Splendor: the table for replays (render) and play (renderPlay). The views come from
// tabletop_rl/games/splendor/plugin.py; ctx is its static data (cards, nobles, seats).
// Everything is drawn here as SVG, no image files.
//
// Only moves in view.legal can be made. Gems are picked one by one from the bank and then
// taken together; a click on a card asks whether to buy or reserve it. On the cards, a
// cost that the seat's own cards already cover is ticked off.
//
// What happened between two tables is shown by splendor_motion.js, the others' turns one step at a
// time (film.js). Its flights go between the things that have a data-at name.

import { makeTable, tellHtml } from "./film.js";
import { motion, SOUNDS } from "./splendor_motion.js";

export { SOUNDS };

const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const cap = (s) => s[0].toUpperCase() + s.slice(1);
const many = (n, what) => `${n} ${what}${n === 1 ? "" : "s"}`;
const list = (xs) => (xs.length > 1 ? `${xs.slice(0, -1).join(", ")} and ${xs[xs.length - 1]}` : xs[0] || "");
const GOLD = 5, BOARD = 12, ROW = 4;
const COLORS = [0, 1, 2, 3, 4];

// A cut of its own for every gem, so that none is told by its color alone: outline and table (24 x 24).
const CUTS = [
  [[8, 2], [16, 2], [22, 8], [22, 16], [16, 22], [8, 22], [2, 16], [2, 8]],        // white: brilliant (octagon)
  [[6, 1], [18, 1], [20, 4], [20, 20], [18, 23], [6, 23], [4, 20], [4, 4]],        // blue: emerald cut (tall)
  [[12, 1], [22, 7], [22, 17], [12, 23], [2, 17], [2, 7]],                         // green: hexagon
  [[12, 1], [18, 8], [21, 15], [17, 21], [12, 23], [7, 21], [3, 15], [6, 8]],      // red: drop
  [[12, 0.5], [23, 12], [12, 23.5], [1, 12]],                                  // black: lozenge
];
const inner = (cut) => cut.map(([x, y]) => [12 + (x - 12) * .52, 12.5 + (y - 12.5) * .52]);
const path = (ps) => `M${ps.map((p) => p.map((v) => +v.toFixed(1)).join(" ")).join("L")}Z`;
const GEMS = CUTS.map((cut) => {
  const mid = inner(cut), n = cut.length;
  const facets = cut.map((p, i) => {
    const j = (i + 1) % n, up = (p[1] + cut[j][1]) / 2, left = (p[0] + cut[j][0]) / 2;
    const light = (24 - up - left * .5) / 24;                 // lit from the top left
    return `<path d="${path([p, cut[j], mid[j], mid[i]])}" fill="${light > .5 ? "#fff" : "#000"}" opacity="${(Math.abs(light - .5) * .55).toFixed(2)}"/>`;
  }).join("");
  return `<path class="spl-cut" d="${path(cut)}"/>${facets}<path d="${path(mid)}" fill="#fff" opacity=".16"/>`;
});
GEMS.push(`<circle class="spl-cut" cx="12" cy="12" r="11"/><circle cx="12" cy="12" r="7.5" fill="none" stroke="#6b4300" stroke-opacity=".55" stroke-width="1.5"/><path d="M12 7.5l1.3 3.2 3.2 1.3-3.2 1.300L12 16.5l-1.3-3.200L7.5 12l3.2-1.300z" fill="#6b4300" fill-opacity=".6"/>`);
const gem = (c, cls = "") => `<svg class="spl-gem spl-c${c} ${cls}" viewBox="0 0 24 24" aria-hidden="true">${GEMS[c]}</svg>`;

const ui = { box: null, ctx: null, view: null, me: 0, play: false, spectator: false, onAct: null, told: false, legal: [], gems: [], card: null, step: null, opts: {} };

const costText = (ctx, cost) => list(COLORS.filter((c) => cost[c]).map((c) => `${cost[c]} ${ctx.tokens[c]}`));
const payGems = (ctx, pay) => pay.map((n, c) => (n ? `<span class="spl-sum" title="${n} ${ctx.tokens[c]}">${n}${gem(c)}</span>` : "")).join("");
const cardName = (ctx, id) => { const k = ctx.cards[id]; return `${ctx.tokens[k.color]} card, ${k.points ? many(k.points, "point") : "no points"}, costs ${costText(ctx, k.cost)}`; };

// ------------------------------------------------------------------ pieces
const named = (at) => (at ? ` data-at="${at}"` : "");
function cardHtml(ctx, id, me, { can = false, buy = false, sel = false, next = "", place = null, at = "", tag = "" } = {}) {
  if (id == null) return `<div class="spl-card spl-gap" aria-hidden="true"></div>`;
  const k = ctx.cards[id];
  const cost = COLORS.filter((c) => k.cost[c]).map((c) => {
    const left = me ? Math.max(0, k.cost[c] - me.bonus[c]) : k.cost[c];
    const state = !me ? "" : left === 0 ? "spl-covered" : left <= me.tokens[c] ? "spl-have" : "";
    return `<span class="spl-cost spl-c${c} ${state}">${gem(c)}<b>${k.cost[c]}</b></span>`;
  }).join("");
  const cls = `spl-card spl-c${k.color}${can ? " spl-can" : ""}${buy ? " spl-buy" : ""}${sel ? " spl-sel" : ""}${next ? " spl-next" : ""}`;
  const label = `${cap(cardName(ctx, id))}${buy ? ". You can buy it" : ""}`;
  const body = `<span class="spl-top"><b class="spl-points">${k.points || ""}</b>${gem(k.color)}</span>${gem(k.color, "spl-art")}
    <span class="spl-costs">${cost}</span>${next || tag ? `<span class="spl-tag">${next || tag}</span>` : ""}`;
  return can ? `<button type="button" class="${cls}" data-card="${place}"${named(at)} aria-pressed="${sel}" aria-label="${esc(label)}" title="${esc(label)}">${body}</button>`
    : `<div class="${cls}"${named(at)} role="img" aria-label="${esc(label)}" title="${esc(label)}">${body}</div>`;
}

function backHtml(level, { count = null, can = false, sel = false, next = false, title = "", at = "" } = {}) {
  const inside = `<span class="spl-dots">${"<i></i>".repeat(level + 1)}</span>${count == null ? "" : `<b>${count}</b>`}`;
  const cls = `spl-back spl-l${level}${sel ? " spl-sel" : ""}${next ? " spl-next" : ""}`;
  return can ? `<button type="button" class="${cls}" data-deck="${level}"${named(at)} aria-pressed="${sel}" title="${esc(title)}" aria-label="${esc(title)}">${inside}</button>`
    : `<div class="${cls}"${named(at)} title="${esc(title)}" role="img" aria-label="${esc(title)}">${inside}</div>`;
}

function nobleHtml(ctx, k, me, { act = null, next = false, at = "" } = {}) {
  if (k == null) return `<div class="spl-noble spl-gap" aria-hidden="true"></div>`;
  const need = ctx.nobles[k];
  const label = `Noble, ${ctx.noble_points} points, for ${costText(ctx, need)} cards`;
  const inside = `<span class="spl-crown"><svg viewBox="0 0 24 18" aria-hidden="true"><path d="M2 16 1 4l6 5 5-8 5 8 6-5-1 12z"/></svg><b>${ctx.noble_points}</b></span>
    <span class="spl-needs">${COLORS.filter((c) => need[c]).map((c) => `<span class="spl-need spl-c${c}${me && me.bonus[c] >= need[c] ? " spl-covered" : ""}">${need[c]}${gem(c)}</span>`).join("")}</span>`;
  const cls = `spl-noble${next ? " spl-next" : ""}`;
  return act != null ? `<button type="button" class="${cls} spl-can" data-act="${act}"${named(at)} aria-label="Take the ${esc(label.toLowerCase())}">${inside}</button>`
    : `<div class="${cls}"${named(at)} role="img" aria-label="${esc(label)}" title="${esc(label)}">${inside}</div>`;
}

function chips(ctx, p, tokens, bonus) {
  return `<span class="spl-chips">${[...COLORS, GOLD].map((c) => {
    const n = tokens[c], b = c < GOLD ? bonus[c] : 0;
    const title = c < GOLD ? `${ctx.tokens[c]}: ${many(n, "gem")}, ${many(b, "card")}` : `${n} gold`;
    return `<span class="spl-chip spl-c${c}${n || b ? "" : " spl-zero"}" data-at="chip-${p}-${c}" title="${title}" aria-label="${title}">${c < GOLD ? `<i class="spl-owned">${b}</i>` : "<i></i>"}<span>${gem(c)}${n}</span></span>`;
  }).join("")}</span>`;
}

function seatHtml(ctx, view, p, meSeat) {
  const pl = view.players[p], acting = view.to_act.includes(p), tag = ui.play ? "div" : "button";
  const hand = pl.hand.map((h) => (h.card == null ? backHtml(h.level, { title: `A reserved level ${h.level + 1} card` })
    : `<span class="spl-mini spl-c${ctx.cards[h.card].color}" title="Reserved: ${esc(cardName(ctx, h.card))}">${ctx.cards[h.card].points || ""}${gem(ctx.cards[h.card].color)}</span>`)).join("");
  return `<${tag} class="spl-seat${acting ? " spl-acting" : ""}${p === meSeat ? " spl-me" : ""}" data-at="seat-${p}"${ui.play ? "" : ` type="button" data-seat="${p}" title="Look from this seat"`}>
    <span class="spl-name">${esc(ctx.seats[p].name)}</span><span class="spl-total" data-at="points-${p}"><b>${pl.points}</b> ${pl.points === 1 ? "point" : "points"}</span>
    ${chips(ctx, p, pl.tokens, pl.bonus)}
    <span class="spl-extra">${many(pl.bought, "card")}${pl.nobles.length ? `, ${many(pl.nobles.length, "noble")}` : ""}${pl.hand.length ? `, ${pl.hand.length} reserved ${hand}` : ""}</span>
    <span class="spl-recent">${pl.recent.length ? esc(cap(pl.recent.join(", then "))) : ""}</span>
  </${tag}>`;
}

// ------------------------------------------------------------------ what to do now
const same = (a, b) => a.length === b.length && a.every((x, i) => x === b[i]);
const taking = () => ui.legal.find((m) => m.kind === "take" && same(m.gems, [...ui.gems].sort()));
// Whether gem c can join the gems picked so far.
const fits = (c) => ui.legal.some((m) => {
  if (m.kind !== "take") return false;
  const rest = [...m.gems];
  return [...ui.gems, c].every((x) => { const i = rest.indexOf(x); if (i < 0) return false; rest.splice(i, 1); return true; });
});

function promptHtml(ctx, view, legal) {
  const last = view.last_round && view.phase !== "over" ? "<em>Last round.</em> " : "";
  const go = (m, label, cls = "spl-go") => `<button type="button" class="${cls}" data-act="${m.index}">${label}</button>`;
  const cancel = `<button type="button" class="spl-quiet" data-cancel>Cancel</button>`;
  if (view.phase === "over" && !ui.told) return "<span>The game is over.</span>";
  if (ui.told) return tellHtml(view, ctx, "spl-quiet");
  if (!legal.length) {
    const who = view.to_act.map((p) => ctx.seats[p].name);
    return `<span>${last}${ui.play ? `Waiting for ${esc(list(who))}.` : esc(cap(view.title.split(" · ").pop()))}</span>`;
  }
  if (view.phase === "return") {
    const over = view.players[ui.me].tokens.reduce((a, b) => a + b, 0) - ctx.limit;
    return `<span>${last}You can keep ${ctx.limit} gems. Give back ${over}:</span>${legal.map((m) => go(m, `${gem(m.token)}${esc(ctx.tokens[m.token])}`, "spl-pick")).join("")}`;
  }
  if (view.phase === "noble") return `<span>${last}More than one noble would visit you. Choose one of the outlined nobles.</span>`;
  if (view.phase === "pay") {
    return `<span>${last}Paying</span><span class="spl-pay">${payGems(ctx, view.paying.pay)}</span>${legal.filter((m) => m.kind === "swap").map((m) =>
      go(m, `${gem(GOLD)} instead of ${gem(m.token)}${esc(ctx.tokens[m.token])}`, "spl-pick")).join("")}${go(legal.find((m) => m.kind === "paid"), "Pay")}`;
  }
  if (ui.card) {
    const { place, level } = ui.card;
    const at = (kind) => legal.find((m) => m.kind === kind && (place == null ? m.level === level : m.place === place));
    const buy = at("buy"), more = at("choose"), keep = at(place == null ? "deck" : "reserve");
    const gold = view.bank[GOLD] ? ` and take a gold` : "";
    const what = place == null ? `The top level ${level + 1} card, unseen` : cap(cardName(ctx, cardAt(view, place)).split(",").slice(0, 2).join(","));
    return `<span>${last}${esc(what)}.</span>${buy ? go(buy, buy.pay.some(Boolean) ? `Buy for ${payGems(ctx, buy.pay)}` : "Take it for free") : ""}${more ? go(more, "Pay with more gold", "spl-quiet") : ""}
      ${keep ? go(keep, `Reserve it${gold}`, buy ? "spl-pick" : "spl-go") : ""}${cancel}`;
  }
  if (ui.gems.length) {
    const m = taking(), pair = ui.gems.length === 1 && fits(ui.gems[0]);
    const more = m ? "" : `<span>Pick ${COLORS.some((c) => !ui.gems.includes(c) && fits(c)) ? "gems of other colors" : ""}${pair ? `${COLORS.some((c) => c !== ui.gems[0] && fits(c)) ? ", or " : ""}this one again for two` : ""}.</span>`;
    return `<span>${last}Take</span>${ui.gems.map((c) => gem(c)).join("")}${more}<button type="button" class="spl-go" ${m ? `data-act="${m.index}"` : "disabled"}>Take ${many(ui.gems.length, "gem")}</button>${cancel}`;
  }
  if (legal[0].kind === "pass") return `<span>${last}There is nothing you can do this turn.</span>${go(legal[0], "Pass")}`;
  const buys = legal.filter((m) => m.kind === "buy").length;
  return `<span>${last}Your turn: ${[legal.some((m) => m.kind === "take") && "pick gems from the bank", buys && `buy ${buys === 1 ? "the outlined card" : `one of the ${buys} outlined cards`}`,
    legal.some((m) => m.kind === "reserve") && "reserve a card"].filter(Boolean).join(", ").replace(/, (?!.*, )/, " or ")}.</span>`;
}

const cardAt = (view, place) => (place < BOARD ? view.board[place] : view.players[ui.me].hand[place - BOARD]?.card);

function draw() {
  const { box, ctx, view, opts, legal } = ui;
  const meSeat = ui.spectator ? null : ui.me, me = meSeat == null ? null : view.players[meSeat], demo = opts.demo;
  // the move about to be made, in a replay
  const upcoming = ui.play || (demo && !demo.reveal) ? [] : Object.entries(view.next || {});
  const next = upcoming[0]?.[1] || {}, actor = upcoming.length ? +upcoming[0][0] : null;
  const places = (kind) => new Set(legal.filter((m) => m.kind === kind).map((m) => m.place));
  const buys = places("buy"), keeps = places("reserve");
  const nextWord = (place) => (next.place !== place || (place >= BOARD && actor !== meSeat) ? ""
    : { buy: "Buys", choose: "Buys", reserve: "Reserves" }[next.kind] || "");
  const face = (id, place) => cardHtml(ctx, id, me, { place, at: `card-${place}`, can: buys.has(place) || keeps.has(place), buy: buys.has(place), sel: ui.card?.place === place, next: nextWord(place) });

  const rows = [2, 1, 0].map((lv) => {
    const can = legal.some((m) => m.kind === "deck" && m.level === lv);
    const title = `Level ${lv + 1} deck, ${many(view.decks[lv], "card")} left${can ? ". Reserve its top card" : ""}`;
    return `<div class="spl-row">${backHtml(lv, { count: view.decks[lv], can, sel: ui.card?.level === lv, next: next.kind === "deck" && next.level === lv, title, at: `deck-${lv}` })}
      ${view.board.slice(lv * ROW, lv * ROW + ROW).map((id, i) => face(id, lv * ROW + i)).join("")}</div>`;
  }).join("");

  const canTake = legal.some((m) => m.kind === "take");
  const marked = next.kind === "take" ? next.gems : [];
  const bank = [...COLORS, GOLD].map((c) => {
    const picked = (canTake ? ui.gems : marked).filter((x) => x === c).length, open = c < GOLD && canTake && (picked || fits(c));
    const inside = `${gem(c)}<b>${view.bank[c] - (canTake ? picked : 0)}</b>${picked ? `<i class="spl-picked">${canTake ? "" : "−"}${picked}</i>` : ""}`;
    const cls = `spl-token spl-c${c}${picked ? " spl-sel" : ""}${view.bank[c] ? "" : " spl-zero"}`;
    return open ? `<button type="button" class="${cls} spl-can" data-gem="${c}" data-at="bank-${c}" aria-label="${esc(cap(ctx.tokens[c]))} gem, ${view.bank[c]} left${picked ? `, ${picked} picked` : ""}">${inside}</button>`
      : `<div class="${cls}" data-at="bank-${c}" title="${view.bank[c]} ${ctx.tokens[c]}">${inside}</div>`;
  }).join("");

  const nobles = view.nobles.map((k, i) => nobleHtml(ctx, k, me, { at: `noble-${i}`, act: legal.find((m) => m.kind === "noble" && m.place === i)?.index ?? null,
    next: next.kind === "noble" && next.place === i })).join("");

  const mine = me ? `<div class="spl-mine"><section class="spl-own" aria-label="${ui.play ? "Your gems and cards" : `Gems and cards of ${esc(ctx.seats[meSeat].name)}`}">
      <h3>${ui.play ? "You have" : esc(ctx.seats[meSeat].name)}</h3>
      <div class="spl-stock">${[...COLORS, GOLD].map((c) => `<div class="spl-pile spl-c${c}${me.tokens[c] || me.bonus[c] ? "" : " spl-zero"}" data-at="pile-${c}">
        ${c < GOLD ? `<span class="spl-owned" title="${many(me.bonus[c], `${ctx.tokens[c]} card`)}">${me.bonus[c]}<small>${me.bonus[c] === 1 ? "card" : "cards"}</small></span>` : ""}
        <span class="spl-held" title="${me.tokens[c]} ${ctx.tokens[c]}">${gem(c)}<b>${me.tokens[c]}</b></span></div>`).join("")}</div>
      <p class="spl-count">${me.tokens.reduce((a, b) => a + b, 0)} of ${ctx.limit} gems</p>
    </section>
    <section class="spl-hand" aria-label="Reserved cards"><h3>Reserved</h3><div>${me.hand.length ? me.hand.map((h, i) =>
      (h.card == null ? backHtml(h.level, { at: `hand-${i}` }) : cardHtml(ctx, h.card, me, { place: BOARD + i, at: `hand-${i}`, can: buys.has(BOARD + i), buy: buys.has(BOARD + i), sel: ui.card?.place === BOARD + i, next: nextWord(BOARD + i) }))).join("")
      : `<p class="spl-none">None</p>`}</div></section></div>` : "";

  const root = document.createElement("div");
  root.className = `game-splendor spl spl-n${view.players.length}${ui.spectator ? " spl-watching" : ""}${demo ? " spl-demo" : ""}`;
  root.innerHTML = `<div class="spl-grid">
    <section class="spl-nobles" aria-label="Nobles">${nobles}</section>
    <section class="spl-board" data-at="board" aria-label="Cards for sale">${rows}</section>
    <section class="spl-bank" aria-label="Bank">${bank}</section>
    <div class="spl-prompt${legal.length ? " spl-yours" : ""}${ui.told ? " told spl-told" : ""}" aria-live="polite">${promptHtml(ctx, view, legal)}</div>
    ${mine}
    <div class="spl-seats">${view.players.map((_, p) => seatHtml(ctx, view, p, meSeat)).join("")}</div>
  </div>`;
  const old = box.querySelector(":scope > .game-splendor");
  const scroll = old?.scrollTop || 0;
  if (old) old.replaceWith(root); else box.replaceChildren(root);
  root.scrollTop = scroll;
  root.addEventListener("click", click);
  root.addEventListener("keydown", (e) => { if (e.key === "Escape" && (ui.card || ui.gems.length)) { clear(); draw(); } });
}

const clear = () => { ui.card = null; ui.gems = []; };
function redraw(focus) { draw(); ui.box.querySelector(focus)?.focus({ preventScroll: true }); }

function click(e) {
  const el = e.target.closest("[data-act], [data-gem], [data-card], [data-deck], [data-cancel], [data-seat]");
  if (!el) return;
  const d = el.dataset;
  if (d.act != null) {
    const act = ui.onAct;
    ui.onAct = null;                    // one move at a time; the next view brings it back
    act?.(+d.act);
  } else if (d.gem != null) {
    const c = +d.gem;
    ui.card = null;
    if (fits(c) && !(ui.gems.length > 1 && ui.gems.includes(c))) ui.gems.push(c);
    else ui.gems = ui.gems.filter((x) => x !== c);
    redraw(`[data-gem="${c}"]`);
  } else if (d.card != null || d.deck != null) {
    const key = d.card != null ? { place: +d.card } : { level: +d.deck };
    const again = ui.card && ui.card.place === key.place && ui.card.level === key.level;
    clear();
    if (!again) ui.card = key;
    redraw(again ? (d.card != null ? `[data-card="${d.card}"]` : `[data-deck="${d.deck}"]`) : ".spl-prompt [data-act]");
  } else if (d.cancel != null) { clear(); draw(); }
  else { ui.me = +d.seat; draw(); }
}

function show(box, view, ctx, state) {
  if (ui.ctx !== ctx || ui.step !== view.step || ui.play !== state.play || state.me !== ui.me) clear();
  Object.assign(ui, { box, view, ctx, step: view.step }, state);
  draw();
}

const over = (view) => view.phase === "over";
const { render, renderPlay, whenIdle } = makeTable({
  cls: "game-splendor", show,
  motion: (a, b, was, root, o) => motion(a, b, was, root, { ...o, art: {
    gem, back: (level) => backHtml(level), card: (id) => cardHtml(o.ctx, id, null), noble: (k) => nobleHtml(o.ctx, k, null), colorOf: (id) => o.ctx.cards[id].color } }),
  // the most points, then the fewest cards
  winners(view) {
    const worth = view.players.map((q) => 1000 * q.points - q.bought), best = Math.max(...worth);
    return over(view) ? worth.flatMap((w, p) => (w === best ? [p] : [])) : null;
  },
  home: (ctx) => (ui.ctx === ctx ? ui.me : 0),
});
export { render, renderPlay, whenIdle };
