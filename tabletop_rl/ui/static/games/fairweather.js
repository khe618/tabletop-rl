// Fairweather: the table for replays (render) and play (renderPlay). The views come from
// tabletop_rl/games/fairweather/plugin.py; ctx has the chart, the costs and the orders. The drawings
// are in fairweather_art.js.
//
// Building: click a marked island or lane, then confirm (or click it again). Trading: pick what
// to give and what to get, then who to ask. Only moves in view.legal can be made. On a narrow
// screen the chart is turned on its side.

import { boat, coast, GOOD, goodArt, goodIcon, house, lighthouse, seatIcon, signArt, signIcon } from "./fairweather_art.js";

const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const many = (n, what) => `${n} ${what}${n === 1 ? "" : "s"}`;
const pct = (p) => (p >= .995 ? "100%" : p < .01 ? "<1%" : `${Math.round(100 * p)}%`);
const f1 = (v) => +v.toFixed(1);
const [W, H, R] = [1200, 760, 57];
const NARROW = 700;
const SHOWN = .03;                 // odds below this aren't drawn

const ui = { box: null, view: null, ctx: null, opts: {}, play: false, me: null, legal: [], onAct: null, step: null, pick: null, give: null, get: null, wide: true };

const at = (i) => { const [, x, y] = ui.ctx.isles[i]; return ui.wide ? [x, y] : [y, x]; };
const nameOf = (p) => esc(ui.ctx.seats[p].name);
// with the seat's colour, as two bots can have the same name
const called = (p) => `<span class="fw-who">${seatIcon(p, "house")}${nameOf(p)}</span>`;
const named = (text) => esc(text).replace(/\bP([1-3])\b/g, (_, p) => (nameOf(p - 1) === "You" ? "you" : nameOf(p - 1)));
const isleName = (i) => esc(ui.ctx.isles[i][0]);
const goodName = (g, n = 2) => (ui.ctx.goods[g] === "Pearls" && n === 1 ? "pearl" : ui.ctx.goods[g].toLowerCase());
const amounts = (cost) => cost.map((n, g) => (n ? `<span class="fw-n" title="${n} ${goodName(g, n)}">${n}${goodIcon(g, goodName(g, n))}</span>` : "")).join("");
const find = (kind, more = {}) => ui.legal.find((m) => m.kind === kind && Object.entries(more).every(([k, v]) => m[k] === v));
const key = (m) => (m.lane != null ? `lane${m.lane}` : `isle${m.isle}`);
const word = (m) => (m.kind === "ferry" ? `a ferry between ${ui.ctx.lanes[m.lane].map(isleName).join(" and ")}` : `a ${m.kind === "light" ? "lighthouse" : "house"} on ${isleName(m.isle)}`);

// the move that was made next, and the bot's odds; neither while playing
const nextMove = () => (ui.play || (ui.opts.demo && !ui.opts.demo.reveal) ? null : Object.values(ui.view.next || {})[0]);
const oddsRows = () => (ui.play ? [] : ui.opts.demo?.odds || ui.opts.odds || []);
const oddsNow = () => oddsRows().find((r) => r.seat === ui.view.actor)?.moves || [];

// ------------------------------------------------------------------ the chart
function chartSvg() {
  const { view, ctx, pick } = ui, next = nextMove(), odds = oddsNow();
  const onMap = ui.legal.filter((m) => m.isle != null || m.lane != null);
  const [w, h] = ui.wide ? [W, H] : [H, W];
  let s = "";
  ctx.lanes.forEach(([a, b], l) => {
    const [p, q] = [at(a), at(b)], owner = view.ferries[l], d = `M${p.join(" ")}L${q.join(" ")}`;
    const mid = [(p[0] + q[0]) / 2, (p[1] + q[1]) / 2];
    const can = onMap.find((m) => m.lane === l), chosen = pick && can && pick.index === can.index, was = next?.kind === "ferry" && next.lane === l;
    s += owner == null ? `<path class="fw-lane" d="${d}"/>` : `<path class="fw-line" d="${d}"/><path class="fw-line fw-s${owner}" d="${d}"/>`;
    if (can) s += `<g class="fw-can${chosen ? " fw-chosen" : ""}" data-pick="${can.index}" role="button" tabindex="0" aria-label="Start ${word(can)}"><path class="fw-hit" d="${d}"/><path class="fw-mark" d="${d}"/></g>`;
    if (was) s += `<path class="fw-was" d="${d}"/>`;
    if (owner != null) s += `<g class="fw-boat" transform="translate(${f1(mid[0])} ${f1(mid[1] + 3)})"><title>${nameOf(owner)}’s ferry</title>${boat(owner)}</g>`;
  });
  ctx.isles.forEach((_, i) => {
    const isle = view.isles[i], [x, y] = at(i);
    const can = onMap.find((m) => m.isle === i), chosen = pick && can && pick.index === can.index, was = next && next.isle === i;
    const plots = [-27, 27].map((dx, k) => {
      const p = isle.houses[k];
      if (p == null) return `<path class="fw-plot" d="M${dx - 9} 14v-10h18v10z"/>`;
      return `<g transform="translate(${dx} 17)${isle.light === p ? " scale(.95)" : " scale(1.12)"}">${isle.light === p ? lighthouse(p) : house(p)}</g>`;
    }).join("");
    const lit = (sign) => view.day > 0 && !view.over && view.weather.includes(sign);
    const signs = isle.signs.map((sg, k) => `<g transform="translate(${k ? 17 : -17} 38)"><circle class="fw-sign${lit(sg) ? " fw-lit" : ""}" r="15"/>${signArt(sg, .72)}</g>`).join("");
    const who = isle.houses.map((p) => nameOf(p) + (isle.light === p ? " (lighthouse)" : "")).join(", ");
    const about = `${isleName(i)}: ${goodName(isle.good)}, in ${isle.signs.map((k) => ctx.signs[k].toLowerCase()).join(" and ")}. ${who || "Nobody lives here yet"}`;
    const label = can ? `Build ${word(can)}. ${about}` : about;
    s += `<g class="fw-isle${can ? " fw-can" : ""}${chosen ? " fw-chosen" : ""}${was ? " fw-next" : ""}" transform="translate(${x} ${y})" ${can ? `data-pick="${can.index}" role="button" tabindex="0"` : `role="img"`} aria-label="${label}"><title>${label}</title>
      <path class="fw-shoal" d="${coast(i, R + 9)}"/><path class="fw-land" d="${coast(i, R)}" fill="${GOOD[isle.good]}"/>${goodArt(isle.good, 1.05, 0, -30)}${plots}${signs}
      <text class="fw-name" y="${R + 19}">${isleName(i)}</text></g>`;
  });
  const spots = new Map();
  odds.filter((m) => (m.isle != null || m.lane != null) && m.p >= SHOWN).forEach((m) => spots.set(key(m), { ...m, p: (spots.get(key(m))?.p || 0) + m.p }));
  for (const m of spots.values()) {
    const [x, y] = m.isle != null ? at(m.isle).map((v, i) => v - (i ? 62 : 0)) : [0, 1].map((k) => ctx.lanes[m.lane].reduce((t, i) => t + at(i)[k] / 2, 0));
    s += `<g class="fw-odds" transform="translate(${f1(x)} ${f1(y)})"><rect x="-27" y="-14" width="54" height="28" rx="14"/><text y="7">${pct(m.p)}</text></g>`;
  }
  const box = ui.wide ? [85, 52, w - 160, h - 95] : [52, 85, w - 95, h - 155];
  return `<svg class="fw-chart" viewBox="${box.join(" ")}" role="group" aria-label="The islands"><defs><pattern id="fw-sea" width="64" height="30" patternUnits="userSpaceOnUse"><path d="M4 9q7-7 14 0t14 0M38 24q6-6 12 0t12 0" fill="none" stroke="#8fc0cf" stroke-width="2" stroke-linecap="round"/></pattern></defs><rect width="${w}" height="${h}" fill="url(#fw-sea)"/>${s}</svg>`;
}

// ------------------------------------------------------------------ the weather
function skyHtml() {
  const { view, ctx } = ui;
  const today = view.weather.map((k) => `<span class="fw-card">${signIcon(k)}<b>${ctx.signs[k]}</b></span>`).join("");
  const deck = view.deck.map((n, k) => `<span class="${n ? "" : "fw-none"}" title="${ctx.signs[k]}: ${many(n, "card")} of ${ctx.sign_cards[k]} left">${signIcon(k)}${n}</span>`).join("");
  return `<section class="fw-sky"><div class="fw-today" aria-label="Weather today">${today || `<p>The weather begins once everyone has two houses.</p>`}</div>
    <div class="fw-deck"><em>Cards left</em>${deck}</div></section>`;
}

// ------------------------------------------------------------------ what now
function promptHtml() {
  const { view, ctx, pick, me } = ui, who = called(view.turn), mine = ui.legal.length > 0, day = view.day ? `<em>Round ${view.round}</em>` : `<em>Setting out</em>`;
  const say = (words, more = "") => `<div class="fw-prompt${mine ? " fw-yours" : ""}" aria-live="polite">${day}<p>${words}</p>${more}${oddsHtml()}</div>`;
  const act = (m, label, cls = "") => `<button type="button" class="${cls}" data-act="${m.index}">${label}</button>`;
  if (view.over) return say(`${called(view.placing[0])} ${ctx.seats[view.placing[0]].name === "You" ? "win" : "wins"} with ${view.seats[view.placing[0]].renown} renown.`);
  const o = view.offer, deal = o && `${o[1]} ${goodName(o[0], o[1])} for ${o[3]} ${goodName(o[2], o[3])}`;
  if (!mine) {
    const actor = called(view.actor);
    const what = { place: `${actor} is choosing an island.`, day: `It is ${who}’s day.`, answer: `${who} offers ${deal}. ${actor} is thinking about it.`,
      pick: `${who} is choosing who to swap with.`, toll: `${who} is paying ${view.toll == null ? "" : called(view.toll)} for the ferry.`, store: `${who} is throwing out what doesn’t fit.` }[view.phase];
    return say(what);
  }
  const confirm = pick && `<p class="fw-go">${act(pick, "Build", "fw-main")}<button type="button" data-cancel>Cancel</button></p>`;
  if (view.phase === "place") {
    return pick ? say(`Build ${word(pick)}?`, confirm) : say(`Pick an island for your ${view.seats[me].houses ? "second" : "first"} house. You get ${me === 2 && !view.seats[me].houses ? "two" : "one"} of its goods right away.`);
  }
  if (view.phase === "answer") {
    const [give, gives, get, gets] = o;
    return say(`${who} offers you <b class="fw-deal">${amounts(ctx.goods.map((_, g) => (g === give ? gives : 0)))} for ${amounts(ctx.goods.map((_, g) => (g === get ? gets : 0)))}</b>`,
      `<p class="fw-go">${act(find("yes"), "Accept", "fw-main")}${act(find("no"), "Refuse")}</p>`);
  }
  if (view.phase === "pick") return say("Both said yes. Who do you swap with?", `<p class="fw-go">${ui.legal.map((m) => act(m, called(m.seat), "fw-main")).join("")}</p>`);
  if (view.phase === "toll" || view.phase === "store") {
    const n = view.seats[me].goods.reduce((a, b) => a + b, 0) - ctx.store;
    return say(view.phase === "toll" ? `You used ${called(view.toll)}’s ferry. Pay with one good:` : `You can store ${ctx.store} goods. Throw out ${n} more:`,
      `<p class="fw-go">${ui.legal.map((m) => act(m, `${goodIcon(m.good)}${ctx.goods[m.good]}`)).join("")}</p>`);
  }
  if (pick) {
    const isle = pick.isle != null && view.isles[pick.isle], cost = ctx[pick.kind];
    const toll = pick.kind === "house" && !ctx.lanes.some(([a, b], l) => view.ferries[l] === me && ((a === pick.isle && view.isles[b].houses.includes(me)) || (b === pick.isle && view.isles[a].houses.includes(me))));
    return say(`Build ${word(pick)} for ${amounts(cost)}?${toll ? " You go by someone else’s ferry, so its owner gets one more good from you." : ""}${isle && pick.kind === "house" ? ` ${isle.houses.length ? 1 : 2} renown.` : ""}`, confirm);
  }
  const build = ui.legal.some((m) => m.isle != null || m.lane != null);
  return say(`Your day.${build ? " Click a yellow island or lane to build." : " Nothing you can build yet."}`, `<p class="fw-go">${act(find("end"), "End the day", build ? "" : "fw-main")}</p>`);
}

// In a replay: the moves that aren't on the chart or on an order.
function oddsHtml() {
  const next = nextMove(), rows = oddsNow().filter((m) => m.isle == null && m.lane == null && m.slot == null && m.p >= SHOWN).slice(0, 4);
  if (!rows.length) return "";
  return `<ul class="fw-list">${rows.map((m) => `<li class="${next?.index === m.index ? "fw-next" : ""}"><span>${esc(m.label)}</span><b>${pct(m.p)}</b></li>`).join("")}</ul>`;
}

// ------------------------------------------------------------------ orders and seats
function ordersHtml() {
  const { view, ctx, me } = ui, next = nextMove(), odds = oddsNow();
  const have = view.seats[me].goods;
  const one = (o, k) => {
    if (o == null) return `<div class="fw-order fw-gone">No more orders</div>`;
    const [name, needs, worth] = ctx.orders[o], can = find("fill", { slot: k }), p = odds.find((m) => m.slot === k)?.p || 0;
    const chips = needs.map((n, g) => Array.from({ length: n }, (_, i) => `<span class="${i < have[g] ? "fw-have" : ""}">${goodIcon(g, goodName(g, 1))}</span>`).join("")).join("");
    const inside = `<b class="fw-worth" title="${worth} renown">${worth}</b><span class="fw-client">${esc(name)}</span><span class="fw-needs">${chips}</span>${p >= SHOWN ? `<b class="fw-pct">${pct(p)}</b>` : ""}`;
    const cls = `fw-order${next?.slot === k ? " fw-next" : ""}`;
    return can ? `<button type="button" class="${cls} fw-able" data-act="${can.index}" aria-label="Fill the order of the ${esc(name)} for ${worth} renown">${inside}</button>` : `<div class="${cls}">${inside}</div>`;
  };
  return `<section class="fw-orders" aria-label="Orders from the mainland"><h4>Orders from the mainland</h4>${view.orders.map(one).join("")}</section>`;
}

function seatHtml(p) {
  const { view, ctx, me } = ui, q = view.seats[p], on = view.to_act.includes(p);
  const total = q.goods.reduce((a, b) => a + b, 0);
  const said = view.offer && view.yes[p] ? `<span class="fw-yes">Says yes</span>` : "";
  return `<section class="fw-seat fw-b${p}${on ? " fw-on" : ""}">
    <h3><span>${nameOf(p)}${ui.play && p === me && ctx.seats[p].name !== "You" ? " (you)" : ""}</span>${said}<b title="Renown, of the ${ctx.target} it takes to win">${q.renown}<small>/${ctx.target}</small></b></h3>
    <p class="fw-goods" aria-label="${many(total, "good")}">${q.goods.map((n, g) => `<span class="${n ? "" : "fw-none"}" title="${n} ${goodName(g, n)}">${goodIcon(g, goodName(g))}${n}</span>`).join("")}</p>
    <p class="fw-built"><span title="Houses">${seatIcon(p, "house")}${q.houses}</span><span title="Lighthouses">${seatIcon(p, "light")}${q.lights}</span><span title="Ferries">${seatIcon(p, "boat")}${q.ferries}</span><span title="Orders filled">${many(q.filled.length, "order")}</span>${q.range ? `<span title="Houses among all five goods: 2 renown">All five goods</span>` : ""}</p>
    ${q.news.length ? `<p class="fw-news">${named(q.news.join(". "))}.</p>` : ""}</section>`;
}

// ------------------------------------------------------------------ the desk: costs and trading
function deskHtml() {
  const { view, ctx, me, give, get } = ui, mine = view.seats[me];
  const costs = [["ferry", "Ferry", "boat"], ["house", "House", "house"], ["light", "Lighthouse", "light"]]
    .map(([k, name, icon]) => `<span class="fw-cost${ctx[k].every((n, g) => mine.goods[g] >= n) ? " fw-paid" : ""}">${seatIcon(me, icon)}${name}<span>${amounts(ctx[k])}</span></span>`).join("");
  if (!find("end")) return `<div class="fw-desk"><div class="fw-costs">${costs}</div></div>`;
  const choice = (what, sel) => `<div class="fw-choice" role="group" aria-label="${what === "give" ? "Give" : "Get"}"><em>${what === "give" ? "Give" : "Get"}</em>${ctx.goods.map((name, g) =>
    `<button type="button" data-${what}="${g}" aria-pressed="${sel === g}" title="${name}"${what === "give" && !mine.goods[g] ? " disabled" : ""}>${goodIcon(g, name)}${what === "give" ? mine.goods[g] : ""}</button>`).join("")}</div>`;
  const both = give != null && get != null && give !== get, swap = { give, get };
  const button = (m, label, why) => `<button type="button" ${m ? `data-act="${m.index}"` : "disabled"}${m ? "" : ` title="${why}"`}>${label}</button>`;
  const why = view.offers ? "You have too little, nobody else has enough, or you asked already" : "No more offers today";
  const deals = both ? `${[[1, 1], [2, 1], [1, 2]].map(([a, b]) => button(find("offer", { ...swap, gives: a, gets: b }), `Offer ${a} for ${b}`, why)).join("")}
    ${button(find("bank", swap), `Mainland ${mine.rates[give]} for 1`, "Once a day, and only with enough of it")}`
    : `<p>Pick what you give and what you get. ${view.offers ? `${many(view.offers, "offer")} to the others left today` : "No more offers today"}${ui.legal.some((m) => m.kind === "bank") ? ", and one swap with the mainland" : ""}.</p>`;
  return `<div class="fw-desk"><div class="fw-costs">${costs}</div><div class="fw-trade">${choice("give", give)}${choice("get", get)}<div class="fw-deals">${deals}</div></div></div>`;
}

// ------------------------------------------------------------------ drawing
function draw() {
  const { box, opts, me } = ui, order = [me, (me + 1) % 3, (me + 2) % 3];
  ui.wide = opts.demo ? true : (box.clientWidth || 1000) >= NARROW;
  const root = document.createElement("div");
  root.className = `game-fairweather fw${opts.demo ? " fw-demo" : ""}${ui.wide ? "" : " fw-tall"}`;
  root.innerHTML = `<div class="fw-map">${skyHtml()}${chartSvg()}</div>${opts.demo ? "" : deskHtml()}
    <div class="fw-side">${promptHtml()}${order.map(seatHtml).join("")}${ordersHtml()}</div>`;
  const old = box.querySelector(":scope > .game-fairweather");
  const scroll = [old?.scrollTop || 0, old?.querySelector(".fw-side")?.scrollTop || 0], focus = old?.contains(document.activeElement) ? document.activeElement.dataset : null;
  if (old) old.replaceWith(root); else box.replaceChildren(root);
  [root.scrollTop, root.querySelector(".fw-side").scrollTop] = scroll;
  if (focus) {
    const same = Object.entries(focus).map(([k, v]) => root.querySelector(`[data-${k}="${CSS.escape(v)}"]`)).find(Boolean);
    (same || root.querySelector(".fw-prompt button"))?.focus({ preventScroll: true });
  }
  root.addEventListener("click", click);
  root.addEventListener("keydown", (e) => {
    if ((e.key === "Enter" || e.key === " ") && e.target.closest("g[data-pick]")) { e.preventDefault(); click(e); }
    if (e.key === "Escape" && ui.pick) { ui.pick = null; draw(); }
  });
}

function click(e) {
  const b = e.target.closest("[data-act], [data-pick], [data-give], [data-get], [data-cancel]");
  if (!b || !ui.onAct || b.disabled) return;
  const d = b.dataset;
  if (d.act != null) { send(+d.act); return; }
  if (d.pick != null) {
    if (ui.pick?.index === +d.pick) { send(+d.pick); return; }
    ui.pick = ui.legal.find((m) => m.index === +d.pick);
  } else if (d.cancel != null) ui.pick = null;
  else for (const k of ["give", "get"]) if (d[k] != null) ui[k] = ui[k] === +d[k] ? null : +d[k];
  draw();
}

function send(index) {
  const go = ui.onAct;
  ui.onAct = null;                  // one move at a time; the next view brings it back
  ui.box.querySelector(".game-fairweather").classList.add("fw-sent");
  go(index);
}

// The chart turns when the box becomes narrow or wide.
const sizes = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(() => {
  if (ui.box?.isConnected && !ui.opts.demo && ui.box.querySelector(":scope > .game-fairweather") && ui.wide !== (ui.box.clientWidth >= NARROW)) draw();
});

function show(box, view, ctx, opts, more) {
  if (ui.box !== box) { sizes?.disconnect(); sizes?.observe(box); }
  const same = ui.box === box && ui.step === view.step && ui.ctx === ctx;
  Object.assign(ui, { box, view, ctx, opts, step: view.step, ...more });
  const have = view.seats[ui.me].goods;
  if (!same) ui.pick = null;
  if (!ui.play || !find("end") || (ui.give != null && !have[ui.give])) ui.give = ui.get = null;
  draw();
}

// opts: {seat, odds, final} from the replay viewer, {demo: {odds, reveal}} from the home page.
export function render(box, view, ctx, opts = {}) {
  show(box, view, ctx, opts, { play: false, me: opts.seat ?? 0, legal: [], onAct: null });
}

// seat null: a spectator.
export function renderPlay(box, view, ctx, opts = {}) {
  const watching = opts.seat == null;
  show(box, view, ctx, opts, { play: true, me: watching ? 0 : opts.seat, legal: opts.locked || watching ? [] : view.legal || [], onAct: opts.onAct });
}
