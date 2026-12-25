// Chalkwater: the table for replays (render) and play (renderPlay). The views come from
// tabletop_rl/games/chalkwater/plugin.py; ctx.cards says what every card is. The pictures are
// in chalkwater_art.js.
//
// A card in hand or on the notice board is built with a click; one that is already built is used
// with its button. Only moves in view.legal can be made.

import { GOOD, SIGN, TAG, picture, quarry } from "./chalkwater_art.js";

const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const many = (n, what) => `${n} ${what}${n === 1 ? "" : "s"}`;
const pct = (p) => `${Math.round(100 * p)}%`;
const SHOWN = .005;                // odds below this aren't written on the table
const TRACK = ["Terraces", "Pond", "Meadow"];

const oddsTag = (p, next) => (p >= SHOWN ? `<b class="cw-odds">${pct(p)}</b>` : next ? `<b class="cw-odds">played</b>` : "");
const price = (cost) => cost.map((n, i) => (n || (i === 0 && !cost[1] && !cost[2]) ? `<span>${GOOD[i]}${n}</span>` : "")).join("");
const hint = (c) => `${c.name}${c.need ? ` (needs ${c.need})` : ""}: ${c.text}`;

// ------------------------------------------------------------------ cards
// Full size. act: the move that a click makes.
function card(ctx, k, { act = null, verb = "", cost, base, odds = 0, next = false, off = false, foot = "" } = {}) {
  const c = ctx.cards[k], now = cost || c.cost;
  const cheap = base && now[0] < base[0];
  const inside = `${picture(k)}<span class="cw-price${cheap ? " cw-cheap" : ""}">${price(now)}</span><span class="cw-tags">${c.tags.map((t) => TAG[t]).join("")}</span>
    <span class="cw-name">${esc(c.name)}</span>${c.need ? `<span class="cw-need">${esc(c.need)}</span>` : ""}<span class="cw-text">${esc(c.text)}${c.job ? " <i>Used once.</i>" : ""}</span>${oddsTag(odds, next)}`;
  const face = act ? `<button type="button" class="cw-face" data-act="${act.index}" aria-label="${esc(`${verb} ${hint(c)}`)}">${inside}</button>` : `<div class="cw-face">${inside}</div>`;
  return `<div class="cw-card cw-k${c.job ? "j" : c.tags[0]}${act ? " cw-can" : ""}${next ? " cw-next" : ""}${off ? " cw-dim" : ""}">${face}${foot}</div>`;
}

// What an ability does, in signs: "1 water, arrow, 4 stone".
function ability(u) {
  const goods = (x) => x.map((n, i) => (n ? `${n}${GOOD[i]}` : "")).join("");
  const get = goods(u.get) + u.raise.map((n, t) => (n ? `${SIGN.up}${TRACK[t]}` : "")).join("") + (u.draw ? SIGN.card : "") + (u.mark ? "+1" : "");
  return `${goods(u.pay)}${u.pay.some((n) => n) ? `<em>to</em>` : ""}${get}`;
}

// A card that has been built: its picture and name, how many markers, and its button.
function tile(s, p, k) {
  const { ctx, view } = s, c = ctx.cards[k], q = view.seats[p], n = q.markers[k], used = q.used.includes(k);
  const act = p === view.to_act[0] && s.legal.find((m) => m.kind === "use" && m.card === k);
  const odds = p === view.to_act[0] ? s.odds("use", k) : 0, next = p === view.to_act[0] && s.next("use", k);
  const use = !c.ability ? "" : act ? `<button type="button" class="cw-use" data-act="${act.index}" aria-label="Use ${esc(hint(c))}">${ability(c.ability)}</button>`
    : `<span class="cw-use${used ? " cw-used" : ""}${next ? " cw-next" : ""}">${ability(c.ability)}</span>`;
  return `<div class="cw-tile" tabindex="0" aria-label="${esc(hint(c))}">${picture(k)}<span class="cw-tname">${esc(c.name)}</span>${n ? `<b class="cw-mark" title="${esc(many(n, "marker"))}">${n}</b>` : ""}${use}${oddsTag(odds, next)}
    <div class="cw-pop">${c.tags.map((t) => TAG[t]).join("")}<b>${esc(c.name)}</b><p>${esc(c.text)}</p></div></div>`;
}

// ------------------------------------------------------------------ the quarry and its tracks
function quarryHtml(s) {
  const { ctx, view } = s;
  const track = (t) => {
    const at = view.tracks[t], act = s.legal.find((m) => m.kind === "work" && m.track === t), full = at === ctx.top;
    const dots = Array.from({ length: ctx.top }, (_, i) => {
      const n = i + 1, e = ctx.extra.indexOf(n);
      const sign = e === 0 ? GOOD[t] : e === 1 ? SIGN.card : e === 2 ? SIGN.star : "";
      const says = e === 0 ? `Step ${n}: 1 more ${ctx.goods[t]} every season` : e === 1 ? `Step ${n}: draw a card` : e === 2 ? `Step ${n}: 3 more points` : `Step ${n}`;
      return `<li class="${n <= at ? "cw-on" : ""}" title="${says}">${sign || n}</li>`;
    }).join("");
    const odds = s.odds("work", null, t), next = s.next("work", null, t);
    const inside = full ? "Finished" : `Raise for ${ctx.work[t]}${GOOD[t]}`;
    const button = act ? `<button type="button" class="cw-raise" data-act="${act.index}" aria-label="Raise the ${ctx.tracks[t]} for ${ctx.work[t]} ${ctx.goods[t]}">${inside}</button>` : `<span class="cw-raise${next ? " cw-next" : ""}">${inside}</span>`;
    return `<div class="cw-track cw-t${t}"><h3>${TRACK[t]}<b>${at}</b></h3><ol aria-label="${TRACK[t]} at ${at} of ${ctx.top}">${dots}</ol><div class="cw-do">${button}${oddsTag(odds, next)}</div></div>`;
  };
  return `<section class="cw-pit" aria-label="The quarry">${quarry(view.tracks)}<div class="cw-tracks">${[0, 1, 2].map(track).join("")}</div></section>`;
}

function boardHtml(s) {
  const { ctx, view } = s, p = s.seatFor();
  const list = view.board.map((k) => {
    const act = s.legal.find((m) => m.kind === "build" && m.card === k);
    return card(ctx, k, { act, verb: "Build", cost: view.seats[p].costs[k], odds: s.odds("build", k), next: s.next("build", k), off: s.legal.length > 0 && !view.keep && !act });
  });
  return `<section class="cw-board"><h3>Notice board <small>anyone can build these, for 2 stone more (included)</small></h3><div class="cw-cards">${list.join("") || `<p class="cw-empty">Nothing left this season</p>`}</div></section>`;
}

// ------------------------------------------------------------------ the players
function goodsHtml(ctx, q) {
  return `<span class="cw-goods">${q.goods.map((n, i) => `<span title="${n} ${ctx.goods[i]}, and ${q.yields[i]} more every season">${GOOD[i]}<b>${n}</b><small>+${q.yields[i]}</small></span>`).join("")}</span>`;
}

function seatHtml(s, p, mine) {
  const { ctx, view } = s, q = view.seats[p], acting = view.to_act[0] === p;
  const tags = q.tags.map((n, t) => (n ? `<span title="${n} with ${ctx.tags[t]}">${TAG[t]}${n}</span>` : "")).join("");
  const state = view.over ? "" : q.passed ? `<span class="cw-state">Passed</span>` : "";
  const first = !view.over && view.first === p ? `<span class="cw-state cw-light" title="Moves first this season">First this season</span>` : "";
  // what can be used comes first
  const built = [...q.built].sort((a, b) => !ctx.cards[a].ability - !ctx.cards[b].ability || a - b);
  return `<section class="cw-seat cw-p${p}${acting ? " cw-acting" : ""}${mine ? " cw-mine" : ""}" aria-label="${esc(ctx.seats[p].name)}">
    <div class="cw-who"><h3><i></i>${esc(ctx.seats[p].name)}</h3><span class="cw-points" title="Points so far">${SIGN.star}${q.points}</span>${goodsHtml(ctx, q)}<span class="cw-count">${tags}</span>${mine ? "" : `<span class="cw-state cw-light">${many(q.hand_size, "card")} in hand</span>`}${first}${state}</div>
    <div class="cw-built">${built.map((k) => tile(s, p, k)).join("") || `<p class="cw-empty">Nothing built yet</p>`}</div></section>`;
}

// ------------------------------------------------------------------ what now
function nowHtml(s) {
  const { ctx, view, legal } = s;
  if (view.over) {
    const w = view.leader, name = ctx.seats[w].name;
    return `<div class="cw-now"><p class="cw-ask">${name === "You" ? "You win" : `${esc(name)} wins`}, ${view.seats[w].points} points to ${view.seats[1 - w].points}.</p></div>`;
  }
  const p = view.to_act[0], who = esc(ctx.seats[p].name), mine = legal.length > 0;
  const words = mine ? (view.keep ? `Choose ${view.keep === 1 ? "a card" : `${view.keep} cards`} to keep. The rest are discarded.` : view.seats[1 - p].passed ? "The other player has passed. Go on until you pass too." : "Your move: build, use a card, raise a track, or pass.")
    : `${s.play && !s.spectator ? "Waiting. " : ""}${who} ${view.keep ? "is choosing cards to keep" : "is to move"}.`;
  const pass = legal.find((m) => m.kind === "pass"), swaps = legal.filter((m) => m.kind === "swap");
  const passOdds = s.odds("pass"), passNext = s.next("pass");
  const passHtml = pass ? `<button type="button" class="cw-pass" data-act="${pass.index}">Pass for the season</button>`
    : !s.play && (passOdds >= SHOWN || passNext) ? `<span class="cw-pass${passNext ? " cw-next" : ""}">Pass${oddsTag(passOdds, passNext)}</span>` : "";
  const swapText = (g) => `2${GOOD[g[0]]}<em>for</em>1${GOOD[g[1]]}`;
  const shown = s.play ? [] : s.moves("swap").filter((m) => m.next || m.p >= .1);
  const swapHtml = swaps.length ? `<details class="cw-swap" data-open="swap"><summary>Swap goods</summary><div>${swaps.map((m) => `<button type="button" data-act="${m.index}" aria-label="Swap 2 ${ctx.goods[m.goods[0]]} for 1 ${ctx.goods[m.goods[1]]}">${swapText(m.goods)}</button>`).join("")}</div></details>`
    : shown.map((m) => `<span class="cw-pass${m.next ? " cw-next" : ""}">${swapText(m.goods)}${oddsTag(m.p, m.next)}</span>`).join("");
  return `<div class="cw-now${mine ? " cw-yours" : ""}"><p class="cw-date"><b>Season ${view.season}</b> of ${ctx.seasons}</p>${goodsHtml(ctx, view.seats[s.me])}<p class="cw-ask" aria-live="polite">${words}</p>${swapHtml}${passHtml}</div>`;
}

function handHtml(s, p) {
  const { ctx, view, legal } = s, q = view.seats[p], acting = view.to_act[0] === p;
  const looking = q.look.length > 0 && view.keep > 0;
  const look = !looking ? "" : `<section class="cw-look"><h3>New plans</h3><div class="cw-cards">${q.look.map((k) => card(ctx, k, { act: legal.find((m) => m.kind === "keep" && m.card === k), verb: "Keep", cost: q.costs[k], base: ctx.cards[k].cost,
    odds: acting ? s.odds("keep", k) : 0, next: acting && s.next("keep", k) })).join("")}</div></section>`;
  const list = (q.hand || []).map((k) => {
    const act = acting && legal.find((m) => m.kind === "build" && m.card === k), sell = acting && legal.find((m) => m.kind === "sell" && m.card === k);
    const sellOdds = acting ? s.odds("sell", k) : 0, sellNext = acting && s.next("sell", k);
    const foot = sell ? `<button type="button" class="cw-sell" data-act="${sell.index}" aria-label="Sell ${esc(ctx.cards[k].name)} for 2 stone">Sell for 2${GOOD[0]}</button>`
      : sellOdds >= SHOWN || sellNext ? `<span class="cw-sell${sellNext ? " cw-next" : ""}">Sell ${sellOdds >= SHOWN ? pct(sellOdds) : ""}</span>` : "";
    return card(ctx, k, { act, verb: "Build", cost: q.costs[k], base: ctx.cards[k].cost, foot, odds: acting ? s.odds("build", k) : 0, next: acting && s.next("build", k), off: acting && legal.length > 0 && !view.keep && !act });
  });
  const hand = q.hand ? list.join("") || `<p class="cw-empty">No cards in hand</p>` : `<p class="cw-empty">${many(q.hand_size, "card")} in hand</p>`;
  return `${look}<section class="cw-hand"><h3>Hand</h3><div class="cw-cards">${hand}</div></section>`;
}

// ------------------------------------------------------------------ drawing
function draw(box, s) {
  const { view } = s, me = s.me;
  const root = document.createElement("div");
  root.className = `game-chalkwater cw${s.opts.demo ? " cw-demo" : ""}${view.keep && s.legal.length ? " cw-planning" : ""}`;
  root.innerHTML = `<div class="cw-table">${seatHtml(s, 1 - me, false)}<div class="cw-middle">${quarryHtml(s)}${boardHtml(s)}</div>${nowHtml(s)}${seatHtml(s, me, true)}<div class="cw-own">${handHtml(s, me)}</div></div>`;
  const old = box.querySelector(":scope > .game-chalkwater");
  const scroll = old?.scrollTop || 0, hadFocus = old?.contains(document.activeElement), open = old?.querySelector(".cw-swap[open]");
  if (old) old.replaceWith(root); else box.replaceChildren(root);
  if (open) root.querySelector(".cw-swap")?.setAttribute("open", "");
  root.scrollTop = scroll;
  if (hadFocus) root.querySelector("[data-act]")?.focus({ preventScroll: true });
  root.addEventListener("click", (e) => {
    const b = e.target.closest("[data-act]");
    if (!e.target.closest(".cw-swap")) root.querySelector(".cw-swap[open]")?.removeAttribute("open");
    if (!b || !s.onAct) return;
    const go = s.onAct;
    s.onAct = null;                  // one move at a time; the next view brings it back
    root.classList.add("cw-sent");
    go(+b.dataset.act);
  });
  root.addEventListener("keydown", (e) => {
    const swap = root.querySelector(".cw-swap[open]");
    if (e.key === "Escape" && swap) { swap.open = false; swap.firstElementChild.focus(); e.stopPropagation(); }
  });
}

function table(view, ctx, opts, more) {
  const next = more.play || (opts.demo && !opts.demo.reveal) ? null : Object.values(view.next || {})[0];
  const moves = (opts.demo?.odds || opts.odds || []).find((r) => r.seat === view.to_act[0])?.moves || [];
  const is = (m, kind, k, t) => m?.kind === kind && (k == null || m.card === k) && (t == null || m.track === t);
  return {
    view, ctx, opts, ...more,
    next: (kind, k, t) => is(next, kind, k, t),
    odds: (kind, k, t) => moves.find((m) => is(m, kind, k, t))?.p || 0,
    // every move of a kind that has odds or is played next
    moves: (kind) => {
      const all = moves.filter((m) => m.kind === kind && m.p >= SHOWN).map((m) => ({ ...m, next: m.index === next?.index }));
      return next?.kind === kind && !all.some((m) => m.next) ? [...all, { ...next, p: 0, next: true }] : all;
    },
    // whose prices the board shows: the player to act, or in play one's own
    seatFor: () => (more.play || !view.to_act.length ? more.me : view.to_act[0]),
  };
}

// opts: {seat, odds, final} from the replay viewer, {demo: {odds, reveal}} from the home page.
export function render(box, view, ctx, opts = {}) {
  draw(box, table(view, ctx, opts, { play: false, spectator: true, me: opts.demo ? 0 : opts.seat ?? 0, legal: [], onAct: null }));
}

// seat null: a spectator.
export function renderPlay(box, view, ctx, opts = {}) {
  const spectator = opts.seat == null;
  draw(box, table(view, ctx, opts, { play: true, spectator, me: spectator ? 0 : opts.seat, legal: opts.locked || spectator ? [] : view.legal || [], onAct: opts.onAct }));
}
