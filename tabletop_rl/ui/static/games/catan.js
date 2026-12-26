// Catan: the table for replays (render) and play (renderPlay). The views come from
// tabletop_rl/games/catan/plugin.py; ctx has the places on the island, the costs and the cards. The
// drawings are in catan_art.js.
//
// What happened between two tables is shown by catan_motion.js, the others' turns one step at a
// time (film.js).
//
// Building: click a marked corner or side, then confirm (or click it again). Trading: click what
// you give and what you get, then the bank or the others. The engine takes an offer card by card,
// so the clicks on "Offer" go out as a row of moves (ui.queue). Only moves in view.legal can be made.

import { cardIcon, die, house, icon, INK, LAND, robber, scene, SEAT, seatIcon, thing, town } from "./catan_art.js";
import { motion, SOUNDS } from "./catan_motion.js";
import { makeFilm } from "./film.js";
import { clear, places } from "./motion.js";
import { sound } from "./sound.js";

export { SOUNDS };

const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const many = (n, what) => `${n} ${what}${n === 1 ? "" : "s"}`;
const pct = (p) => (p >= .995 ? "100%" : p < .01 ? "<1%" : `${Math.round(100 * p)}%`);
const f1 = (v) => +v.toFixed(1);
const sum = (a) => a.reduce((x, y) => x + y, 0);
const none = () => [0, 0, 0, 0, 0];
const [HALF, SIDE] = [57, 33];     // half the width of a hex, and half its side
const NARROW = 700;
const SHOWN = .03;                 // odds below this aren't drawn
const PIPS = (n) => 6 - Math.abs(7 - n);      // of the 36 ways two dice fall
const dots = (n) => Array.from({ length: PIPS(n) }, (_, i) => `<circle cx="${f1((i - (PIPS(n) - 1) / 2) * 7.4)}" cy="12" r="2.8"/>`).join("");

const ui = { box: null, view: null, ctx: null, opts: {}, play: false, me: null, legal: [], onAct: null, step: null, pick: null, give: none(), get: none(), queue: [], wide: true, told: false };

const at = (i) => [ui.ctx.nodes[i][0] * HALF, ui.ctx.nodes[i][1] * SIDE];
const center = ([q, r]) => [(2 * q + r) * HALF, 3 * r * SIDE];
const nameOf = (p) => esc(ui.ctx.seats[p].name);
const isYou = (p) => ui.ctx.seats[p].name === "You";
// with the seat's colour, as two bots can have the same name
const called = (p) => `<span class="ct-who">${seatIcon(p, "house")}${nameOf(p)}</span>`;
const named = (text) => esc(text).replace(/\bP([1-4])\b/g, (_, p) => (isYou(p - 1) ? "you" : nameOf(p - 1)));
const resName = (r) => ui.ctx.resources[r].toLowerCase();
const amounts = (cards) => cards.map((n, r) => (n ? `<span class="ct-n" title="${n} ${resName(r)}">${n}${icon(r, resName(r))}</span>` : "")).join("") || "nothing";
const find = (kind, more = {}) => ui.legal.find((m) => m.kind === kind && Object.entries(more).every(([k, v]) => m[k] === v));
const onMap = (m) => m.node != null || m.edge != null || m.hex != null;
const word = (m) => ({ house: "a settlement here", city: "a city here", road: "a road here", robber: "the robber here" }[m.kind]);
const costOf = (m) => ({ house: "settlement", city: "city", road: "road" }[m.kind]);

// the move that was made next, and the bot's odds; neither while playing
const nextMove = () => (ui.play || (ui.opts.demo && !ui.opts.demo.reveal) ? null : Object.values(ui.view.next || {})[0]);
const oddsRows = () => (ui.play ? [] : ui.opts.demo?.odds || ui.opts.odds || []);
const oddsNow = () => oddsRows().find((r) => r.seat === ui.view.actor)?.moves || [];

// ------------------------------------------------------------------ the map
function hexPath(h, grow = 1) {
  const [x, y] = center(ui.ctx.hexes[h]);
  return `M${ui.ctx.hex_nodes[h].map((i) => { const [a, b] = at(i); return `${f1(x + (a - x) * grow)} ${f1(y + (b - y) * grow)}`; }).join("L")}Z`;
}

function mapSvg() {
  const { view, ctx, pick } = ui, next = nextMove(), marks = ui.legal.filter(onMap);
  const choose = (m) => (m ? `data-pick="${m.index}" role="button" tabindex="0"` : "");
  const state = (m) => `${m ? " ct-can" : ""}${m && pick?.index === m.index ? " ct-chosen" : ""}`;
  const sumNow = view.phase === "main" ? view.dice[0] + view.dice[1] : 0;
  let land = "", roads = "", built = "", spots = "";
  ctx.hexes.forEach((c, h) => {
    const t = view.terrain[h], n = view.tokens[h], [x, y] = center(c), can = marks.find((m) => m.hex === h), here = view.robber === h;
    const about = `${t < 5 ? ctx.resources[t] : "Desert"}${n ? `, on a ${n}: ${PIPS(n)} of 36 rolls` : ""}${here ? ", with the robber" : ""}`;
    land += `<g class="ct-hex${state(can)}${next?.hex === h ? " ct-next" : ""}" data-at="hex-${h}" ${choose(can) || `role="img"`} aria-label="${can ? "Move the robber here: " : ""}${about}"><title>${about}</title>
      <path class="ct-land" d="${hexPath(h, .965)}" fill="${LAND[t]}"/><g transform="translate(${f1(x)} ${f1(y - 14)})">${scene(t)}</g>
      ${n ? `<g class="ct-token${n === 6 || n === 8 ? " ct-red" : ""}${n === sumNow && !here ? " ct-hit-now" : ""}" transform="translate(${f1(x)} ${f1(y + 25)})"><rect x="-22" y="-18" width="44" height="37" rx="8"/><text y="4">${n}</text>${dots(n)}</g>` : ""}
      ${here ? `<g data-at="robber" transform="translate(${f1(x + (n ? 38 : 0))} ${f1(y + (n ? 18 : 22))}) scale(1.150)"><g data-pop>${robber()}</g></g>` : ""}</g>`;
  });
  const coast = ctx.hexes.map((_, h) => `<path d="${hexPath(h, 1.150)}"/>`).join("");
  const docks = ctx.harbors.map((e, k) => {
    const [a, b] = ctx.edges[e], [p, q] = [at(a), at(b)], h = ctx.hex_nodes.findIndex((n) => n.includes(a) && n.includes(b)), c = center(ctx.hexes[h]);
    const mid = [(p[0] + q[0]) / 2, (p[1] + q[1]) / 2], out = [mid[0] + (mid[0] - c[0]) * .8, mid[1] + (mid[1] - c[1]) * .8], r = view.harbors[k];
    const tip = r === 5 ? "Harbor: three of the same for any one" : `Harbor: two ${resName(r)} for any one`;
    return `<g class="ct-dock"><title>${tip}</title><path d="M${p.map(f1).join(" ")}L${out.map(f1).join(" ")}L${q.map(f1).join(" ")}"/><g transform="translate(${out.map(f1).join(" ")})"><rect x="-27" y="-15" width="54" height="30" rx="15"/>${r === 5 ? `<text y="7">3 : 1</text>` : `<text x="-10" y="7">2</text>${thing(r, .75, 10, 0)}`}</g></g>`;
  }).join("");
  ctx.edges.forEach(([a, b], e) => {
    const [p, q] = [at(a), at(b)], cut = (u, v) => `${f1(u[0] + (v[0] - u[0]) * .2)} ${f1(u[1] + (v[1] - u[1]) * .2)}`, d = `M${cut(p, q)}L${cut(q, p)}`;
    const owner = view.roads[e], can = marks.find((m) => m.edge === e);
    if (owner != null) roads += `<g class="ct-road" data-at="edge-${e}" data-pop><title>${nameOf(owner)}’s road</title><path d="${d}" stroke="${INK}" stroke-width="16"/><path d="${d}" stroke="#fff" stroke-width="12"/><path d="${d}" stroke="${SEAT[owner]}" stroke-width="${owner === 2 ? 12 : 8}"/></g>`;
    if (can) roads += `<g class="ct-spot${state(can)}" ${choose(can)} aria-label="Build a road here"><path class="ct-hit" d="${d}"/><path class="ct-mark" d="${d}"/></g>`;
    if (next?.edge === e) roads += `<path class="ct-was" d="${d}"/>`;
  });
  ctx.nodes.forEach((_, i) => {
    const [x, y] = at(i), owner = view.houses[i], can = marks.find((m) => m.node === i);
    const put = `transform="translate(${f1(x)} ${f1(y)})"`;
    if (next?.node === i) built += `<circle class="ct-was" cx="${f1(x)}" cy="${f1(y)}" r="21"/>`;
    if (can) built += `<g class="ct-spot${state(can)}" ${put} ${choose(can)} aria-label="Build ${word(can)}"><circle class="ct-hit" r="22"/><circle class="ct-mark" r="${owner == null ? 11 : 24}"/></g>`;
    if (owner != null) built += `<g class="ct-piece" data-at="node-${i}" transform="translate(${f1(x)} ${f1(y + 10)})"><title>${nameOf(owner)}’s ${view.cities[i] ? "city" : "settlement"}</title><g data-pop>${(view.cities[i] ? town : house)(owner)}</g></g>`;
  });
  for (const m of oddsNow().filter((o) => onMap(o) && o.p >= SHOWN)) {
    const [x, y] = m.node != null ? at(m.node) : m.hex != null ? center(ctx.hexes[m.hex]) : ctx.edges[m.edge].map(at).reduce((a, b) => [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2]);
    spots += `<g class="ct-odds" transform="translate(${f1(x)} ${f1(y - (m.edge == null ? 26 : 0))})"><rect x="-25" y="-13" width="50" height="26" rx="13"/><text y="6.500">${pct(m.p)}</text></g>`;
  }
  return `<svg class="ct-map" viewBox="-362 -338 724 676" role="group" aria-label="The island"><g class="ct-coast">${coast}</g>${docks}${land}${roads}${built}${spots}</svg>`;
}

// ------------------------------------------------------------------ the bar above it
function barHtml() {
  const { view, ctx } = ui;
  const dice = view.dice[0] ? `${view.dice.map(die).join("")}<b>${sum(view.dice)}</b>` : `<em>No roll yet</em>`;
  return `<section class="ct-bar"><div class="ct-dice" data-at="dice" aria-label="Last roll">${dice}</div><div class="ct-bank"><em>Bank</em>${view.bank.map((n, r) => `<span data-at="bank-${r}" title="${n} ${resName(r)} left">${icon(r, resName(r))}${n}</span>`).join("")}<span data-at="deck" title="${many(view.deck, "development card")} left">${cardIcon()}${view.deck}</span></div></section>`;
}

// ------------------------------------------------------------------ what now
const told = (view) => view.events.map((e) => { const s = named(e).replace(/^you has /, "you have "); return `${s[0].toUpperCase()}${s.slice(1)}.`; }).join(" ");
function promptHtml() {
  const { view, ctx, pick, me } = ui, mine = ui.legal.length > 0, who = called(view.turn);
  const when = view.turns ? `<em>Round ${view.round}</em>` : `<em>Setup</em>`;
  const say = (words, more = "") => `<div class="ct-prompt${mine ? " ct-yours" : ""}${ui.told ? " ct-told" : ""}" aria-live="polite">${when}<p>${words}</p>${more}${oddsHtml()}</div>`;
  const act = (m, label, cls = "") => (m ? `<button type="button" class="${cls}" data-act="${m.index}">${label}</button>` : "");
  const row = (inside) => `<p class="ct-go">${inside}</p>`;
  if (ui.told) return say(told(view), row(`<button type="button" data-skip>Skip ahead</button>`));
  if (view.over) {
    const most = Math.max(...view.seats.map((q) => q.points));
    const best = view.seats[view.turn].points >= ctx.win ? [view.turn] : view.seats.flatMap((q, p) => (q.points === most ? [p] : []));
    const points = view.seats[best[0]].points;
    // several leaders when the turn limit ends the game
    return say(best.length > 1 ? `${best.map(called).join(" and ")} share the win with ${points} points.`
      : `${called(best[0])} ${isYou(best[0]) ? "win" : "wins"} with ${points} points.`);
  }
  const deal = `${amounts(view.give)} for ${amounts(view.get)}`, actor = called(view.actor);
  if (!mine) {
    return say({
      place: `${actor} is placing a settlement.`, lay: `${actor} is placing a road.`, roll: `${who} ${isYou(view.turn) ? "are" : "is"} about to roll.`, main: `${who} ${isYou(view.turn) ? "trade and build" : "is trading and building"}.`,
      discard: `${actor} has too many cards and is discarding.`, robber: `${who} is moving the robber.`, steal: `${who} is picking who to steal from.`,
      free: `${who} is placing free roads.`, plenty: `${who} is taking cards from the bank.`, monopoly: `${who} is naming a resource.`,
      offer: `${who} is putting an offer together.`, answer: `${who} offers ${deal}. ${actor} is thinking about it.`, pick: `${who} is picking who to swap with.`,
    }[view.phase]);
  }
  if (pick) {
    const cost = view.phase === "main" && costOf(pick);
    return say(`${pick.kind === "robber" ? "Move" : pick.kind === "city" ? "Turn the settlement into a city" : "Build"} ${pick.kind === "city" ? "" : word(pick)}${cost ? ` for ${amounts(ctx[cost])}` : ""}?`,
      row(`${act(pick, pick.kind === "robber" ? "Move" : "Build", "ct-main")}<button type="button" data-cancel>Cancel</button>`));
  }
  const res = (verb) => row(ui.legal.map((m) => act(m, `${icon(m.res)}${ctx.resources[m.res]}${verb === "discard" ? ` (${view.seats[me].hand[m.res]})` : ""}`)).join(""));
  const people = () => row(ui.legal.map((m) => act(m, `${called(m.seat)}${m.kind === "steal" ? ` (${many(view.seats[m.seat].cards, "card")})` : ""}`, "ct-main")).join(""));
  switch (view.phase) {
    case "place": return say(sum(view.seats[me].left) < 24 ? "Place your second settlement. It brings you a card from every hex around it." : "Place your first settlement, on any marked corner.");
    case "lay": return say("Place a road next to it.");
    case "free": return say(`Place ${view.more === 2 ? "two free roads, one at a time" : "another free road"}.`);
    case "roll": return say("Your turn.", row(act(find("roll"), "Roll the dice", "ct-main")));
    case "discard": return say(`A seven: you hold more than seven cards. Discard ${view.seats[me].discard} more.`, res("discard"));
    case "robber": return say("Move the robber to another hex. It stops that hex, and you steal a card from someone next to it.");
    case "steal": return say("Who do you steal from?", people());
    case "plenty": return say(`Take ${view.more === 2 ? "two cards, one at a time" : "another card"}, from the bank.`, res("plenty"));
    case "monopoly": return say("Name a resource. Everybody gives you all they have of it.", res("monopoly"));
    case "answer": return say(`${who} offers you <b class="ct-deal">${amounts(view.give)} for ${amounts(view.get)}</b>`, row(act(find("yes"), "Accept", "ct-main") + act(find("no"), "Refuse")));
    case "pick": return say("More than one said yes. Who do you swap with?", people());
    case "offer": return say(ui.queue.length ? "Making your offer." : `Your offer so far: ${deal}.`, ui.queue.length ? "" : row(act(find("propose"), "Offer it", "ct-main") + act(find("cancel"), "Drop it")));
    default: return say(`Your turn.${ui.legal.some(onMap) ? " Click a yellow mark to build." : " Nothing to build yet."}`, row(act(find("end"), "End the turn", ui.legal.some(onMap) ? "" : "ct-main")));
  }
}

// In a replay: the moves that aren't on the map.
function oddsHtml() {
  const next = nextMove(), rows = oddsNow().filter((m) => !onMap(m) && m.p >= SHOWN).slice(0, 5);
  if (!rows.length) return "";
  return `<ul class="ct-list">${rows.map((m) => `<li class="${next?.index === m.index ? "ct-next" : ""}"><span>${named(m.label)}</span><b>${pct(m.p)}</b></li>`).join("")}</ul>`;
}

// ------------------------------------------------------------------ the players
// What you can build, under your own cards: a drawing for every card it costs, faint while you lack it.
function buildHtml() {
  const { view, ctx, me } = ui, q = view.seats[me], buy = find("buy");
  if (!ui.play || ui.opts.seat == null || !q.hand || view.over) return "";
  const things = [["road", "Road", seatIcon(me, "road"), q.left[2]], ["settlement", "Settlement", seatIcon(me, "house"), q.left[0]],
    ["city", "City", seatIcon(me, "town"), q.left[1]], ["dev", "Card", cardIcon(), view.deck]];
  return `<div class="ct-build" role="group" aria-label="What you can build">${things.map(([k, name, pic, left]) => {
    const cost = ctx[k], paid = left > 0 && cost.every((n, r) => q.hand[r] >= n);
    const cards = cost.flatMap((n, r) => Array.from({ length: n }, (_, i) => `<span class="${i < q.hand[r] ? "" : "ct-lack"}">${icon(r)}</span>`));
    if (cards.length > 3) cards.splice(2, 0, "<i></i>");       // on to a second row
    const words = `${k === "dev" ? "Development card" : name}: ${cost.map((n, r) => (n ? `${n} ${resName(r)}` : "")).filter(Boolean).join(", ")}. ${left} left`;
    const inside = `<b>${pic}${name}</b><span class="ct-cost">${cards.join("")}</span>`, cls = paid ? "ct-paid" : "";
    return k === "dev" && buy ? `<button type="button" class="${cls}" data-act="${buy.index}" title="Buy one. ${words}" aria-label="Buy a ${words}">${inside}</button>`
      : `<div class="${cls}" role="img" title="${words}" aria-label="${words}">${inside}</div>`;
  }).join("")}</div>`;
}

function seatHtml(p) {
  const { view, ctx, me } = ui, q = view.seats[p], on = view.to_act.includes(p);
  const said = view.phase === "pick" || view.phase === "answer" ? (view.yes[p] ? `<span class="ct-yes">Says yes</span>` : "") : "";
  const hand = q.hand ? q.hand.map((n, r) => `<span class="${n ? "" : "ct-none"}" data-at="hand-${p}-${r}" title="${n} ${resName(r)}">${icon(r, resName(r))}${n}</span>`).join("")
    : `<span title="Resource cards in hand">${many(q.cards, "card")}</span>`;
  const devs = q.dev ? q.dev.map((n, k) => n + q.fresh[k]).map((n, k) => (n ? `${n > 1 ? `${n} ` : ""}${ctx.devs[k]}` : "")).filter(Boolean).join(", ") : "";
  const facts = [
    q.devs ? `<span title="Development cards in hand">${cardIcon()}${devs || q.devs}</span>` : "",
    q.played[0] ? `<span class="${view.army === p ? "ct-best" : ""}" title="Knights played${view.army === p ? ": the largest army, 2 points" : ""}">${many(q.played[0], "knight")}</span>` : "",
    `<span class="${view.longest === p ? "ct-best" : ""}" title="Longest road${view.longest === p ? " of all, 2 points" : ""}">Road ${q.road_len}</span>`,
  ].join("");
  const build = p === me ? buildHtml() : "";
  return `<section data-at="seat-${p}" class="ct-seat ct-b${p}${on ? " ct-on" : ""}${build ? " ct-mine" : ""}">
    <h3><span>${nameOf(p)}${ui.play && p === me && !isYou(p) && ui.opts.seat != null ? " (you)" : ""}</span>${said}<b data-at="points-${p}" title="Points, of the ${ctx.win} it takes to win">${q.points}<small>/${ctx.win}</small></b></h3>
    <p class="ct-hand${q.hand ? "" : " ct-shut"}" data-at="hand-${p}">${hand}</p>${build}<p class="ct-facts">${facts}</p>
    ${q.news.length ? `<p class="ct-news">${named(q.news.join(". "))}.</p>` : ""}</section>`;
}

// ------------------------------------------------------------------ the desk: cards and trading
const sameOffer = ([a, b]) => String(a) === String(ui.give) && String(b) === String(ui.get);
// the moves that make the offer, or why it can't be made
function offerMoves() {
  const { view, give, get, me } = ui, hand = view.seats[me].hand;
  if (!sum(give) || !sum(get)) return "Pick at least a card on each side";
  if (view.made.some(sameOffer)) return "You made that offer already this turn";
  if (get.some((n, r) => n > 19 - view.bank[r] - hand[r])) return "The others don’t have that many together";
  // one for one, two for one and one for two are a single move
  const [g, h] = [give, get].map((x) => (x.filter(Boolean).length === 1 ? x.findIndex(Boolean) : -1));
  const quick = g >= 0 && h >= 0 && find("quick", { give: g, get: h, gives: give[g], gets: get[h] });
  if (quick) return [quick];
  const row = (kind, cards) => cards.flatMap((n, res) => Array.from({ length: n }, () => ({ kind, res })));
  return [...row("give", give), ...row("get", get), { kind: "propose" }];
}

function deskHtml() {
  const { view, ctx, me, give, get } = ui, q = view.seats[me], hand = q.hand;
  if (!hand || !ui.play || ui.opts.seat == null || view.over) return "";
  const cards = q.dev.flatMap((n, k) => {
    const all = n + q.fresh[k], can = find("play", { dev: k });
    if (!all) return [];
    const why = k === 4 ? "A point, hidden until you win" : q.fresh[k] && !n ? "From your next turn on" : view.dev_played ? "One a turn" : "Not now";
    return [`<button type="button" ${can ? `data-act="${can.index}"` : "disabled"} title="${can ? `Play ${ctx.devs[k]}` : why}">${ctx.devs[k]}${all > 1 ? ` × ${all}` : ""}</button>`];
  }).join("");
  const top = cards ? `<div class="ct-cards"><em>Your cards</em>${cards}</div>` : "", open = !!find("end");
  // beside the island it stays, so that the island keeps its size from turn to turn
  if (!open && !ui.wide) return top && `<div class="ct-desk">${top}</div>`;
  const choice = (what, sel) => `<div class="ct-choice" role="group" aria-label="${what === "give" ? "You give" : "You get"}"><em>${what === "give" ? "You give" : "You get"}</em>${ctx.resources.map((name, r) => {
    const off = !open || (what === "give" ? !hand[r] || get[r] : give[r]);
    return `<button type="button" data-${what}="${r}" aria-pressed="${sel[r] > 0}" aria-label="${name}: ${sel[r]}" title="${name}"${off ? " disabled" : ""}>${icon(r)}${sel[r] || (what === "give" ? `<small>${hand[r]}</small>` : "")}</button>`;
  }).join("")}</div>`;
  const only = (x) => (x.filter(Boolean).length === 1 ? x.findIndex(Boolean) : -1), [g, h] = [only(give), only(get)];
  const bank = g >= 0 && h >= 0 ? find("bank", { give: g, get: h }) : null, offer = offerMoves(), ready = open && Array.isArray(offer);
  const some = sum(give) + sum(get) > 0;
  const buttons = `<button type="button" ${ready ? "data-offer" : "disabled"}${ready ? "" : ` title="${open ? offer : "On your turn, after the roll"}"`}>Offer to the others</button>
    <button type="button" ${bank ? `data-act="${bank.index}"` : "disabled"} title="${bank ? "" : "Pick one kind on each side, and have enough of it"}">Bank${g >= 0 ? `: ${q.rates[g]} for 1` : ""}</button>
    ${some ? `<button type="button" data-clear>Clear</button>` : `<span>${open ? "Click cards to add them" : "Trade on your turn"}</span>`}`;
  return `<div class="ct-desk">${top}<div class="ct-trade">${choice("give", give)}${choice("get", get)}<div class="ct-deals">${buttons}</div></div></div>`;
}

// ------------------------------------------------------------------ drawing
function draw() {
  const { box, opts, me, view } = ui, order = view.seats.map((_, k) => (me + k) % view.seats.length);
  ui.wide = opts.demo ? true : (box.clientWidth || 1000) >= NARROW;
  const root = document.createElement("div");
  root.className = `game-catan ct${opts.demo ? " ct-demo" : ""}${ui.wide ? "" : " ct-tall"}`;
  root.innerHTML = `<div class="ct-table" data-at="map">${barHtml()}${mapSvg()}</div>${opts.demo ? "" : deskHtml()}
    <div class="ct-side">${promptHtml()}${order.map(seatHtml).join("")}</div>`;
  const old = box.querySelector(":scope > .game-catan");
  const scroll = [old?.scrollTop || 0, old?.querySelector(".ct-side")?.scrollTop || 0], focus = old?.contains(document.activeElement) ? document.activeElement.dataset : null;
  if (old) old.replaceWith(root); else box.replaceChildren(root);
  [root.scrollTop, root.querySelector(".ct-side").scrollTop] = scroll;
  if (focus) {
    const same = Object.entries(focus).map(([k, v]) => root.querySelector(`[data-${k}="${CSS.escape(v)}"]`)).find(Boolean);
    (same || root.querySelector(".ct-prompt button"))?.focus({ preventScroll: true });
  }
  root.addEventListener("click", click);
  root.addEventListener("keydown", (e) => {
    if ((e.key === "Enter" || e.key === " ") && e.target.closest("g[data-pick]")) { e.preventDefault(); click(e); }
    if (e.key === "Escape" && ui.pick) { ui.pick = null; draw(); }
  });
}

function click(e) {
  const b = e.target.closest("[data-act], [data-pick], [data-give], [data-get], [data-cancel], [data-offer], [data-clear], [data-skip]");
  if (b?.dataset.skip != null) { reel.skip(); return; }
  if (!b || !ui.onAct || b.disabled) return;
  const d = b.dataset;
  if (d.act != null) { send(+d.act); return; }
  if (d.offer != null) {
    ui.queue = offerMoves();
    [ui.give, ui.get] = [none(), none()];
    sendNext();
    return;
  }
  if (d.pick != null) {
    if (ui.pick?.index === +d.pick) { send(+d.pick); return; }
    ui.pick = ui.legal.find((m) => m.index === +d.pick);
  } else if (d.cancel != null) ui.pick = null;
  else if (d.clear != null) [ui.give, ui.get] = [none(), none()];
  else {
    // one more, and round to none again
    const k = d.give != null ? "give" : "get", r = +d[k], most = k === "give" ? Math.min(ui.view.seats[ui.me].hand[r], ui.ctx.side) : 4;
    ui[k][r] = ui[k][r] >= most || sum(ui[k]) >= ui.ctx.side ? 0 : ui[k][r] + 1;
  }
  draw();
}

function send(index) {
  const go = ui.onAct;
  ui.onAct = null;                  // one move at a time; the next view brings it back
  ui.box.querySelector(".game-catan")?.classList.add("ct-sent");
  go(index);
}

// The next move of an offer; if it can't be made after all, the offer is dropped.
function sendNext() {
  const { kind, ...more } = ui.queue.shift(), m = find(kind, more) || find("cancel");
  if (!m || m.kind === "cancel") ui.queue = [];
  if (m) send(m.index);
}

// The layout changes when the box becomes narrow or wide.
const sizes = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(() => {
  if (ui.box?.isConnected && !ui.opts.demo && ui.box.querySelector(":scope > .game-catan") && ui.wide !== (ui.box.clientWidth >= NARROW)) draw();
});

function show(box, view, ctx, opts, more) {
  if (ui.box !== box) { sizes?.disconnect(); sizes?.observe(box); }
  const same = ui.box === box && ui.step === view.step && ui.ctx === ctx;
  Object.assign(ui, { box, view, ctx, opts, step: view.step, ...more });
  if (!same) ui.pick = null;
  const hand = view.seats[ui.me].hand;
  if (!ui.play || !find("end") || ui.give.some((n, r) => n > hand[r])) [ui.give, ui.get] = [none(), none()];
  if (!same && ui.queue.length && view.phase !== "offer") ui.queue = [];
  draw();
  if (!same && ui.queue.length && ui.legal.length && ui.onAct) sendNext();
}

// opts: {seat, odds, final} from the replay viewer, {demo: {odds, reveal}} from the home page.
export function render(box, view, ctx, opts = {}) {
  reel.stop();
  const from = !opts.demo && ui.box === box && ui.ctx === ctx && !ui.play && view.step === ui.step + 1 ? ui.view : null;
  const was = from && places(tableOf(box));
  clear(box);
  show(box, view, ctx, opts, { play: false, told: false, me: opts.seat ?? 0, legal: [], onAct: null });
  if (from) motion(from, view, was, tableOf(box), { ctx, seat: ui.me, quick: true });
}

const tableOf = (box) => box.querySelector(":scope > .game-catan");
const own = (view, opts) => opts.seat != null && view.happened[0]?.[1] === opts.seat;
const reel = makeFilm({
  cls: "game-catan",
  news: (view) => view.events.length > 0,
  read: (view, opts) => (own(view, opts) ? 0 : view.happened.every(([what]) => what === "no") ? 700 : Math.min(2600, 700 + 11 * view.events.join(" ").length)),
  draw(box, view, ctx, opts, from, told) {
    const watching = opts.seat == null, was = from && places(tableOf(box)), waited = ui.told;
    show(box, view, ctx, opts, { play: true, told, me: watching ? 0 : opts.seat, legal: opts.locked || watching ? [] : view.legal || [], onAct: opts.onAct });
    if (waited && !told && ui.legal.length) sound("turn");
    return from ? motion(from, view, was, tableOf(box), { ctx, seat: opts.seat ?? null }) : 0;
  },
});
export const whenIdle = () => reel.idle();

// seat null: a spectator.
export function renderPlay(box, view, ctx, opts = {}) {
  reel.play(box, view, ctx, opts);
}
