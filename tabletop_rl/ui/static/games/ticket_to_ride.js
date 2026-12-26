// Ticket to Ride: the table for replays (render) and play (renderPlay). The views come
// from tabletop_rl/games/ticket_to_ride/plugin.py; ctx is its static data (map, colors,
// tickets, seats). Everything is drawn here as SVG, no image files; the pictures on the
// cards are in ticket_to_ride_art.js.
//
// A move is a click on the thing itself: a card, a pile, or a route (then on what to
// pay with). Only moves in view.legal can be clicked. Cities on the seat's open
// tickets are lit. Colors are told by color alone, as on the published board, until color
// blind mode is switched on: then every card and every space of a route has its shape too.
//
// What happened between two tables is shown by ticket_to_ride_motion.js, the others' turns one step
// at a time (film.js). Its flights go between the things that have a data-at name.

import { makeTable, tellHtml } from "./film.js";
import { backArt, trainArt } from "./ticket_to_ride_art.js";
import { motion, SOUNDS } from "./ticket_to_ride_motion.js";

export { SOUNDS };

const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const cap = (s) => s[0].toUpperCase() + s.slice(1);
const many = (n, what) => `${n} ${what}${n === 1 ? "" : "s"}`;
const LOCO = 8;

// Color blind mode: a shape for every color (24 x 24, drawn in currentColor).
const ICONS = [
  `<path d="M12 3 22 20H2z"/>`,                                                                          // red: triangle
  `<path d="m12 2 10 10-10 10L2 12z"/>`,                                                                 // orange: diamond
  `<path d="m12 1.5 3.1 6.9 7.4.8-5.5 5 1.5 7.4L12 17.8l-6.5 3.8L7 14.2l-5.5-5 7.4-.8z"/>`,               // yellow: star
  `<path d="M9 2h6v7h7v6h-7v7H9v-7H2V9h7z"/>`,                                                            // green: cross
  `<path d="M12 1.5q8 9 8 13.500a8 8 0 0 1-16 0q0-4.500 8-13.500z"/>`,                                    // blue: drop
  `<path d="M12 21.500 3.200 12.500a5.600 5.600 0 0 1 8.800-7 5.600 5.600 0 0 1 8.800 7z"/>`,             // pink: heart
  `<path fill-rule="evenodd" d="M12 2a10 10 0 1 0 0 20 10 10 0 0 0 0-20zm0 5a5 5 0 1 1 0 10 5 5 0 0 1 0-10z"/>`,   // white: ring
  `<path d="M3 3h18v18H3z"/>`,                                                                            // black: square
  `<path fill-rule="evenodd" d="M5 3h3v5h4V6h9v2h-1v8h1v2h-1.200a3 3 0 0 1-5.600 0h-1.400a3 3 0 0 1-5.600 0H3v-2l1-8h1zm10 6v4h3V9z"/>`,   // locomotive
];
const icon = (c) => `<svg class="ttr-i" viewBox="0 0 24 24" aria-hidden="true">${ICONS[c]}</svg>`;

// The choice is kept in this browser, under a name other games can use too.
const BLIND = "colorblind.on";
let blind = false;
try { blind = localStorage.getItem(BLIND) === "1"; } catch { /* no storage: off */ }
function setBlind(on) {
  blind = on;
  try { if (on) localStorage.setItem(BLIND, "1"); else localStorage.removeItem(BLIND); } catch { /* for this page only */ }
}

const ui = { box: null, ctx: null, view: null, me: 0, play: false, spectator: false, onAct: null, told: false, legal: [], picked: null, allPays: false, keep: new Set(), step: null, opts: {}, big: false };

// ------------------------------------------------------------------ the map
// Our own drawing of the country: the coasts, the Great Lakes, some mountains.
const COAST = [[34, -80], [44, 20], [46, 70], [38, 128], [18, 190], [8, 270], [6, 350], [18, 410], [62, 470], [92, 520], [128, 570], [150, 640], [190, 760],
  [560, 760], [560, 660], [572, 612], [618, 594], [668, 578], [712, 590], [748, 572], [800, 556], [842, 572], [868, 612], [902, 648], [932, 628], [922, 560], [908, 500],
  [928, 440], [952, 396], [946, 350], [966, 300], [952, 240], [990, 170], [1012, 128], [1040, 60], [1070, -80]];
const LAKES = ["M596 158q34-40 92-32 8 10-12 12-38 2-52 22-20 12-28-2z", "M716 178q22-14 24 8-2 34-14 56-16 12-20-8 0-34 10-56z",
  "M744 146q26-10 40 18 4 18-10 22-14 0-20-18-12-10-10-22z", "M764 224q26-22 56-26 4 6-10 14-24 14-42 18z", "M822 168q22-12 46-10 0 8-18 14-20 4-28-4z"];
function smooth(pts) {
  const at = (i) => pts[(i + pts.length) % pts.length];
  return `M${at(0)}` + pts.map((_, i) => {
    const [a, b, c, d] = [at(i - 1), at(i), at(i + 1), at(i + 2)];
    const k = (i0, i1, o, s) => [0, 1].map((j) => (o[j] + s * (i1[j] - i0[j]) / 6).toFixed(1));
    return `C${k(a, c, b, 1)} ${k(b, d, c, -1)} ${c}`;
  }).join("") + "Z";
}
const LAND = smooth(COAST);
const HILLS = [[285, 120], [305, 128], [282, 245], [302, 252], [322, 262], [330, 380], [312, 372], [160, 250], [150, 330], [420, 235], [820, 330], [802, 342], [300, 440], [120, 150]];

// A route runs along a shallow curve, the two tracks of a double route side by side.
function curve(ctx, i) {
  const t = ctx.routes[i], a = ctx.cities[t.a], b = ctx.cities[t.b];
  const long = Math.hypot(b.x - a.x, b.y - a.y), nx = -(b.y - a.y) / long, ny = (b.x - a.x) / long;
  const side = t.twin < 0 ? 0 : i < t.twin ? -7.5 : 7.5, mid = side + 2 * t.bend;
  const p = [[a.x + side * nx, a.y + side * ny], [(a.x + b.x) / 2 + mid * nx, (a.y + b.y) / 2 + mid * ny], [b.x + side * nx, b.y + side * ny]];
  const at = (u) => [0, 1].map((k) => (1 - u) ** 2 * p[0][k] + 2 * u * (1 - u) * p[1][k] + u * u * p[2][k]);
  const along = (u) => [0, 1].map((k) => 2 * (1 - u) * (p[1][k] - p[0][k]) + 2 * u * (p[2][k] - p[1][k]));
  const steps = 24;
  let len = 0;
  for (let k = 0; k < steps; k++) { const [q, r] = [at(k / steps), at((k + 1) / steps)]; len += Math.hypot(r[0] - q[0], r[1] - q[1]); }
  return { at, along, len };
}

function routeSvg(ctx, view, i, { open, next }) {
  const t = ctx.routes[i], a = ctx.cities[t.a], b = ctx.cities[t.b], owner = view.owner[i];
  const { at, along, len } = curve(ctx, i), pad = 12, gap = 3.5, h = t.twin < 0 ? 12 : 10.5;
  const room = len - 2 * pad, w = (room - gap * (t.length - 1)) / t.length;
  const f = (x) => x.toFixed(1);
  const slots = Array.from({ length: t.length }, (_, k) => {
    const u = (pad + k * (w + gap) + w / 2) / len, [x, y] = at(u), [dx, dy] = along(u), turn = Math.atan2(dy, dx) * 180 / Math.PI;
    const mark = blind && owner < 0 && t.color != null ? `<g transform="rotate(${f(-turn)}) scale(.34) translate(-12 -12)" class="ttr-slot-i">${ICONS[t.color]}</g>` : "";
    return `<g data-car transform="translate(${f(x)} ${f(y)}) rotate(${f(turn)})"><rect data-pop class="ttr-slot" x="${f(-w / 2)}" y="${-h / 2}" width="${f(w)}" height="${h}" rx="2.5"/>${mark}</g>`;
  }).join("");
  const line = "M" + Array.from({ length: 13 }, (_, k) => at((pad - 2 + (room + 4) * k / 12) / len).map(f)).join("L");
  const closed = owner < 0 && t.twin >= 0 && view.players.length < 4 && view.owner[t.twin] >= 0;
  const cls = ["ttr-route", owner >= 0 ? `ttr-s${owner}` : t.color == null ? "ttr-any" : `ttr-c${t.color}`, owner >= 0 ? "ttr-owned" : "", closed ? "ttr-closed" : "",
    open ? "ttr-can" : "", ui.picked === i ? "ttr-picked" : "", next ? "ttr-next" : "", view.fresh.includes(i) ? "ttr-fresh" : ""].join(" ");
  const what = `${a.name} to ${b.name}, ${t.length} ${t.color == null ? "of any one colour" : ctx.cards[t.color]}, ${many(t.points, "point")}`
    + (owner >= 0 ? `, claimed by ${ctx.seats[owner].name}` : closed ? ", closed: the other track is taken" : "");
  return `<g class="${cls}" data-route="${i}"${open ? ` role="button" tabindex="0" aria-label="Claim ${esc(what)}"` : ""}>
    <title>${esc(what)}</title><path class="ttr-hit" style="stroke-width:${t.twin < 0 ? 34 : 15}" d="${line}"/>
    <path class="ttr-edge" style="stroke-width:${h + 7}" d="${line}"/><path class="ttr-bed" style="stroke-width:${h + 4}" d="${line}"/>${slots}</g>`;
}

function mapSvg(ctx, view, me, canBuild, next) {
  const lit = new Set();
  for (const c of [...(me?.tickets || []).filter((c) => c.left !== 0 && c.left !== null), ...(me?.offer || [])]) {
    lit.add(ctx.tickets[c.id].a); lit.add(ctx.tickets[c.id].b);
  }
  const cities = ctx.cities.map((t, i) => `<g class="ttr-city${lit.has(i) ? " ttr-lit" : ""}" data-city="${i}" transform="translate(${t.x} ${t.y})">
    <circle class="ttr-glow" r="19"/><circle class="ttr-dot" r="7.5"/><text y="24">${esc(t.name)}</text></g>`).join("");
  return `<svg viewBox="-26 10 1050 640" role="group" aria-label="Map of the United States and southern Canada">
    <path class="ttr-shoal" d="${LAND}"/><path class="ttr-land" d="${LAND}"/>${LAKES.map((d) => `<path class="ttr-lake" d="${d}"/>`).join("")}
    ${HILLS.map(([x, y]) => `<path class="ttr-hill" d="M${x - 13} ${y}q13-22 26 0"/>`).join("")}
    ${ctx.routes.map((_, i) => routeSvg(ctx, view, i, { open: canBuild.has(i), next: next.has(i) })).join("")}
    ${cities}</svg>`;
}

// ------------------------------------------------------------------ cards and seats
const nameOf = (ctx, c) => (c === LOCO ? "Loco" : cap(ctx.cards[c]));
const shape = (ctx, c, named = true) => (blind ? `<span class="ttr-shape">${icon(c)}${named ? `<span>${esc(nameOf(ctx, c))}</span>` : ""}</span>` : "");
function card(ctx, c, { n = null, act = null, cls = "", at = "" } = {}) {
  const tag = act == null ? "div" : "button", what = `${n == null ? "" : `${n} `}${ctx.cards[c]}`;
  return `<${tag} class="ttr-card ttr-c${c}${n > 1 ? " ttr-stack" : ""} ${cls}"${at ? ` data-at="${at}"` : ""} title="${esc(cap(what))}" ${act == null ? `role="img" aria-label="${esc(what)}"` : `type="button" data-act="${act}" aria-label="Take ${esc(what)}"`}>${trainArt(c)}${shape(ctx, c)}${n == null ? "" : `<b>${n}</b>`}</${tag}>`;
}
const mini = (ctx, c) => `<span class="ttr-mini ttr-c${c}">${trainArt(c)}${shape(ctx, c, false)}</span>`;

function ticketHtml(ctx, c, { pick = null, on = false } = {}) {
  const k = ctx.tickets[c.id];
  const state = c.left === 0 ? "Done" : c.left == null ? "Out of reach" : `${many(c.left, "train")} to go`;
  const a = ctx.cities[k.a], b = ctx.cities[k.b];
  const inner = `<svg viewBox="-10 0 1070 720" aria-hidden="true"><path class="tk-land" d="${LAND}"/><path class="tk-way" d="M${a.x} ${a.y}L${b.x} ${b.y}"/><circle class="tk-end" cx="${a.x}" cy="${a.y}" r="58"/><circle class="tk-end" cx="${b.x}" cy="${b.y}" r="58"/></svg>
    <span><span class="ttr-ct">${esc(a.name)}<i>to</i>${esc(b.name)}</span><span class="ttr-cs">${state}</span></span><b title="${many(k.points, "point")}">${k.points}</b>`;
  const cls = `ttr-ticket${c.left === 0 ? " ttr-done" : c.left == null ? " ttr-lost" : ""}${on ? " ttr-on" : ""}`;
  return pick == null ? `<li class="${cls}" tabindex="0" data-ends="${k.a},${k.b}">${inner}</li>`
    : `<li><button type="button" class="${cls}" aria-pressed="${on}" data-keep="${pick}" data-ends="${k.a},${k.b}">${inner}</button></li>`;
}

function seatHtml(ctx, view, p, meSeat) {
  const pl = view.players[p], acting = view.to_act.includes(p);
  const tag = ui.play ? "div" : "button", recent = pl.recent.length ? cap(pl.recent.join(", then ")) : "";
  return `<${tag} class="ttr-seat ttr-s${p}${acting ? " ttr-acting" : ""}${p === meSeat ? " ttr-me" : ""}" data-at="seat-${p}"${ui.play ? "" : ` type="button" data-seat="${p}" title="Look from this seat"`}>
    <span class="ttr-name">${esc(ctx.seats[p].name)}</span><span class="ttr-pts" data-at="points-${p}"><b>${pl.total ?? pl.points}</b> ${pl.total != null ? "in all" : "points"}</span>
    <span class="ttr-bar" title="${many(pl.trains, "train")} left"><i style="width:${(100 * pl.trains / ctx.trains).toFixed(1)}%"></i></span>
    <span class="ttr-facts">${many(pl.trains, "train")}, ${many(pl.cards, "card")}, ${many(pl.ticket_count, "ticket")}, <span class="ttr-longest">longest </span>path ${pl.path}</span>
    <span class="ttr-recent" title="${esc(recent)}">${esc(recent)}</span>
  </${tag}>`;
}

// ------------------------------------------------------------------ what to do now
// Every way to pay for a route. The two tracks of a double route are one choice, as they lie too
// close together to tell apart with a finger; what they are paid with says which one it is.
function paysFor(ctx, legal, route) {
  const seen = new Set();
  return legal.filter((m) => m.kind === "build" && (m.route === route || m.route === ctx.routes[route].twin))
    .sort((a, b) => (a.route !== route) - (b.route !== route) || a.locos - b.locos || a.color - b.color)
    .filter((m) => { const k = `${m.color} ${m.locos}`; return !seen.has(k) && seen.add(k); });
}

function promptHtml(ctx, view, legal, me) {
  const names = view.to_act.map((p) => ctx.seats[p].name);
  const last = view.last_turns ? `<em>Last call: ${many(view.last_turns, "turn")} left in the game.</em> ` : "";
  if (ui.told) return tellHtml(view, ctx, "ttr-quiet");
  if (view.phase === "over") return "The game is over.";
  if (!legal.length) {
    const who = (ui.opts.waiting || view.to_act).filter((p) => p !== ui.opts.seat).map((p) => ctx.seats[p].name);
    return `${last}${ui.play ? `Waiting for ${esc((who.length ? who : names).join(" and "))}.` : esc(view.title.split(" · ").pop())}`;
  }
  if (ui.picked != null) {
    const t = ctx.routes[ui.picked];
    const pays = paysFor(ctx, legal, ui.picked), short = pays.filter((m) => m.locos === Math.min(...pays.filter((x) => x.color === m.color).map((x) => x.locos)));
    return `<span>Claim ${esc(ctx.cities[t.a].name)} to ${esc(ctx.cities[t.b].name)} for ${many(t.points, "point")}. Pay with</span>
      ${(ui.allPays ? pays : short).map((m) => {
        const what = [m.real ? `${m.real} ${ctx.cards[m.color]}` : "", m.locos ? many(m.locos, "locomotive") : ""].filter(Boolean).join(" and ");
        return `<button type="button" class="ttr-pay" data-act="${m.index}" aria-label="Pay ${esc(what)}" title="${esc(cap(what))}">${[m.real ? `${m.real} ${mini(ctx, m.color)}` : "", m.locos ? `${m.locos} ${mini(ctx, LOCO)}` : ""].filter(Boolean).join(" + ")}</button>`;
      }).join("")}
      ${!ui.allPays && short.length < pays.length ? `<button type="button" class="ttr-quiet" data-more>Use more locomotives</button>` : ""}
      <button type="button" class="ttr-quiet" data-cancel>Cancel</button>`;
  }
  if (view.phase === "setup" || view.phase === "choose") {
    const mask = [...ui.keep].reduce((a, i) => a | 1 << i, 0);
    const move = legal.find((m) => m.mask === mask), least = view.phase === "setup" ? 2 : 1;
    return `${last}<span>Choose at least ${least === 2 ? "two tickets" : "one ticket"} to keep. Joining the two cities earns the points; failing costs as many.</span>
      <button type="button" class="ttr-go" ${move ? `data-act="${move.index}"` : "disabled"}>Keep ${ui.keep.size ? many(ui.keep.size, "ticket") : "tickets"}</button>`;
  }
  if (view.phase === "second") return `${last}Take your second card.`;
  if (legal[0].kind === "pass") return `${last}<span>There is nothing you can do this turn.</span> <button type="button" class="ttr-go" data-act="${legal[0].index}">Pass</button>`;
  const builds = new Set(legal.filter((m) => m.kind === "build").map((m) => m.route)).size;
  return `${last}Your turn: take two cards, draw destination tickets${builds ? `, or claim ${builds === 1 ? "the outlined route" : `one of the ${builds} outlined routes`}` : ""}.`;
}

function draw() {
  const { box, ctx, view, opts } = ui;
  const meSeat = ui.spectator ? null : ui.me;
  const me = meSeat == null ? null : view.players[meSeat];
  const legal = ui.legal;
  const by = (kind) => legal.find((m) => m.kind === kind);
  const canBuild = new Set(legal.filter((m) => m.kind === "build").map((m) => m.route));
  const demo = opts.demo, nexts = !ui.play && (!demo || demo.reveal) ? Object.entries(view.next || {}).filter(([p]) => !demo || +p === meSeat).map(([, m]) => m) : [];
  const nextRoutes = new Set(nexts.filter((m) => m.kind === "build").map((m) => m.route));
  const nextKeep = view.next?.[meSeat]?.kind === "keep" && nexts.length ? view.next[meSeat].mask : 0;
  const nextIs = (kind, c) => nexts.some((m) => m.kind === kind && (c == null || m.card === c));
  const choosing = me?.offer?.length > 0;

  let marked = false;         // of equal cards only the first is marked as the one taken
  const market = view.market.map((c, i) => {
    const m = legal.find((x) => x.kind === "open" && x.card === c);
    const next = !marked && nextIs("open", c);
    marked ||= next;
    const cls = next ? "ttr-next" : "";
    return card(ctx, c, { cls, act: m?.index, at: `market-${i}` });
  }).join("");
  const pile = (kind, label, n) => {
    const m = by(kind), tag = m ? "button" : "div";
    return `<${tag} class="ttr-pile ttr-p-${kind}${nextIs(kind) ? " ttr-next" : ""}" data-at="${kind}"${m ? ` type="button" data-act="${m.index}"` : ""}>${backArt(kind)}<span>${label}<b>${n}</b></span></${tag}>`;
  };
  const hand = me?.hand ? me.hand.map((n, c) => (n ? card(ctx, c, { n, at: `hand-${c}` }) : "")).join("") || `<p class="ttr-none">No cards</p>` : "";
  const tickets = me?.tickets?.length ? `<ul>${me.tickets.map((c) => ticketHtml(ctx, c)).join("")}</ul>` : `<p class="ttr-none">None yet</p>`;
  // a choice already made stays marked while the others choose, and new tickets are chosen beside the ones held
  const offer = choosing ? `<section class="ttr-offer" data-at="offer" aria-label="Tickets to choose from"><h3>Tickets on offer</h3><ul>${me.offer.map((c, i) =>
    ticketHtml(ctx, c, { pick: legal.length ? i : null, on: ui.play ? ui.keep.has(i) : !!(nextKeep >> i & 1) })).join("")}</ul>
    ${me.tickets?.length ? `<h3>${ui.play ? "Your tickets" : "Tickets"}</h3>${tickets.replace("<ul>", `<ul class="ttr-held">`)}` : ""}</section>` : "";

  const root = document.createElement("div");
  root.className = `game-ticket_to_ride ttr${ui.spectator ? " ttr-watching" : ""}${demo ? " ttr-demo" : ""}`;
  root.innerHTML = `<div class="ttr-grid">
    <div class="ttr-map${ui.big && !demo ? " ttr-big" : ""}" data-at="map"><div class="ttr-pan">${mapSvg(ctx, view, me, canBuild, nextRoutes)}</div>${demo ? "" : `<button type="button" class="ttr-size" data-size>${ui.big ? "Whole map" : "Bigger map"}</button>`}</div>
    <div class="ttr-prompt${legal.length ? " ttr-yours" : ""}${ui.told ? " told ttr-told" : ""}" aria-live="polite">${promptHtml(ctx, view, legal, me)}</div>
    <div class="ttr-seats${view.players.length > 3 ? " ttr-many" : ""}">${view.players.map((_, p) => seatHtml(ctx, view, p, meSeat)).join("")}</div>
    <section class="ttr-table" aria-label="Cards on the table"><h3>On the table</h3><div class="ttr-row">${market}${pile("deck", "Deck", view.deck)}${pile("tickets", "Tickets", view.ticket_deck)}
      ${demo ? "" : `<button type="button" class="ttr-blind" role="switch" aria-checked="${blind}" data-blind><i></i>Color blind mode</button>`}</div></section>
    ${me ? `<section class="ttr-hand" data-at="hand"><h3>${ui.play ? "Your cards" : `Cards: ${esc(ctx.seats[meSeat].name)}`}</h3><div class="ttr-row">${hand}</div></section>
    ${offer || `<section class="ttr-tickets"><h3>${ui.play ? "Your tickets" : "Tickets"}</h3>${tickets}</section>`}` : ""}
  </div>`;
  const old = box.querySelector(":scope > .game-ticket_to_ride");
  const scroll = old?.scrollTop || 0, pan = old?.querySelector(".ttr-pan"), at = pan && [pan.scrollLeft, pan.scrollTop];
  if (old) old.replaceWith(root); else box.replaceChildren(root);
  root.scrollTop = scroll;
  if (at) root.querySelector(".ttr-pan").scrollTo(...at);
  root.addEventListener("click", click);
  root.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && ui.picked != null) { ui.picked = null; draw(); }
    const route = e.target.closest?.("[data-route][role=button]");
    if (route && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); pick(+route.dataset.route); }
  });
  for (const [on, off] of [["pointerover", "pointerout"], ["focusin", "focusout"]]) {
    root.addEventListener(on, (e) => point(root, e.target.closest?.("[data-ends]")));
    root.addEventListener(off, () => point(root, null));
  }
}

// A ticket under the pointer shows its two cities.
function point(root, el) {
  const ends = el ? el.dataset.ends.split(",") : [];
  root.querySelectorAll("[data-city]").forEach((t) => t.classList.toggle("ttr-point", ends.includes(t.dataset.city)));
}

// The claimable route nearest to a click on the map: the routes' own click areas overlap near the
// cities, and on a phone they are only a few pixels wide.
function nearest(e) {
  const svg = e.target.closest(".ttr-map svg"), can = new Set(ui.legal.filter((m) => m.kind === "build").map((m) => m.route));
  if (!svg || !can.size) return null;
  const box = svg.getBoundingClientRect(), [vx, vy, vw, vh] = svg.getAttribute("viewBox").split(" ").map(Number);
  const scale = Math.min(box.width / vw, box.height / vh);
  if (!scale) return null;
  const x = (e.clientX - box.left - (box.width - vw * scale) / 2) / scale + vx, y = (e.clientY - box.top - (box.height - vh * scale) / 2) / scale + vy;
  let best = null, least = Math.max(17, 16 / scale);            // within 16 px on the screen
  for (const i of can) {
    const { at, len } = curve(ui.ctx, i);
    for (let k = 0; k <= 24; k++) {
      const [a, b] = at((12 + (len - 24) * k / 24) / len), d = Math.hypot(a - x, b - y);
      if (d < least) { least = d; best = i; }
    }
  }
  return best;
}

function pick(route) {
  ui.allPays = false;
  ui.picked = route;
  draw();
  ui.box.querySelector(".ttr-prompt [data-act]")?.focus();
}

function click(e) {
  const near = nearest(e);
  if (near != null) { pick(near); return; }
  const el = e.target.closest("[data-act], [data-keep], [data-more], [data-cancel], [data-blind], [data-size], [data-seat], [data-route][role=button]");
  if (!el) return;
  if (el.dataset.act != null) {
    const act = ui.onAct;
    ui.onAct = null;                    // one move at a time; the next view brings it back
    act?.(+el.dataset.act);
  } else if (el.dataset.keep != null) {
    const i = +el.dataset.keep;
    if (!ui.keep.delete(i)) ui.keep.add(i);
    draw();
    ui.box.querySelector(`[data-keep="${i}"]`)?.focus();
  } else if (el.dataset.more != null) {
    ui.allPays = true;
    draw();
    ui.box.querySelector(".ttr-prompt [data-act]")?.focus();
  } else if (el.dataset.cancel != null) { ui.picked = null; draw(); }
  else if (el.dataset.blind != null) {
    setBlind(!blind);
    draw();
    ui.box.querySelector("[data-blind]")?.focus();
  } else if (el.dataset.size != null) {
    ui.big = !ui.big;
    draw();
    const pan = ui.box.querySelector(".ttr-pan");
    pan.scrollTo((pan.scrollWidth - pan.clientWidth) / 2, (pan.scrollHeight - pan.clientHeight) / 2);
    ui.box.querySelector("[data-size]").focus();
  } else if (el.dataset.seat != null) { ui.me = +el.dataset.seat; draw(); }
  else pick(+el.dataset.route);
}

function show(box, view, ctx, state) {
  if (ui.ctx !== ctx || ui.step !== view.step || ui.play !== state.play || state.me !== ui.me) { ui.picked = null; ui.keep = new Set(); }
  Object.assign(ui, { box, view, ctx, step: view.step }, state);
  draw();
}

const { render, renderPlay, whenIdle } = makeTable({
  cls: "game-ticket_to_ride", show,
  motion: (a, b, was, root, o) => motion(a, b, was, root, { ...o, art: {
    loco: LOCO, card: (c) => card(o.ctx, c), back: (kind) => `<div class="ttr-pile ttr-p-${kind}">${backArt(kind)}</div>` } }),
  // the most points, then the most tickets done, then the longest path
  winners(view) {
    if (view.phase !== "over") return null;
    const worth = view.players.map((q) => 1e4 * q.total + 100 * q.tickets.filter((c) => c.left === 0).length + q.path), best = Math.max(...worth);
    return worth.flatMap((w, p) => (w === best ? [p] : []));
  },
  home: (ctx) => (ui.ctx === ctx ? ui.me : 0),
});
export { render, renderPlay, whenIdle };
