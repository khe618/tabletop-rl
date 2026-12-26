// Terraforming Mars: the table for replays (render) and play (renderPlay). The views come from
// tabletop_rl/games/terraforming_mars/plugin.py; ctx says what every card, cell, order, milestone and
// award is. The pictures are in terraforming_mars_art.js.
//
// A card in hand is played with a click, one in play is used with its button, and a tile goes
// where the map is lit. Only moves in view.legal can be made. Selling is a mode of the hand
// ("tm-selling"), so that the cards aren't cluttered with buttons.
//
// What happened between two tables is shown by terraforming_mars_motion.js, the others' turns one step
// at a time (film.js). Its flights go between the things that have a data-at name.

import { makeTable, tellHtml } from "./film.js";
import { EVENT, GOOD, SIGN, TAG, claimed, ground, picture, tile as hexTile } from "./terraforming_mars_art.js";
import { motion, SOUNDS } from "./terraforming_mars_motion.js";

export { SOUNDS };

const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const many = (n, what) => `${n} ${what}${n === 1 ? "" : "s"}`;
const pct = (p) => `${Math.round(100 * p)}%`;
const minus = (n) => String(n).replace("-", "−");
const plus = (n) => (n < 0 ? minus(n) : `+${n}`);
const SHOWN = .005;                // odds below this aren't written on the table
const TILES = ["ocean", "greenery", "city", "special"], OWNER = ["#b3261e", "#14798a", "#6d4192", "#8a6000", "#231c2b"];
const A_TILE = { ocean: "an ocean", greenery: "a greenery", city: "a city", special: "this card’s tile" };
const MOONS = ["Phobos", "Ganymede"];
const ALONE_GENERATIONS = 14;
const GAUGE = [
  { name: "Temperature", now: (n) => `${minus(2 * n - 30)} °C`, full: "8 °C", marks: { 3: [5, "1 heat production"], 5: [5, "1 heat production"], 15: ["ocean", "place an ocean"] } },
  { name: "Oxygen", now: (n) => `${n}%`, full: "14%", marks: { 8: ["warm", "raise the temperature a step"] } },
  { name: "Oceans", now: (n) => `${n}`, full: "9", marks: {} },
];
// What a card in play is chosen for.
const PICKED = { gift: "Add here", favorite: "Add here", prey: "Take from here", virus: "Hit this card", copy: "Copy this" };

const oddsTag = (p, next) => (p >= SHOWN ? `<b class="tm-odds">${pct(p)}</b>` : next ? `<b class="tm-odds">played</b>` : "");
const hint = (c) => `${c.name}${c.need ? ` (needs ${c.need})` : ""}: ${c.text}`;
const seated = (ctx, f) => ctx.seats.map((_, p) => f(p)).join("");
const paid = ([money, steel, titanium, heat]) => [[money, 0], [steel, 1], [titanium, 2], [heat, 5]].filter(([n]) => n).map(([n, i]) => `${n}${GOOD[i]}`).join(" ") || "nothing";

// A move's button, or what the replay says about it. what: a move's kind and number.
function choice(s, m, inside, label, cls = "") {
  const act = s.legal.find((x) => x.kind === m.kind && x.n === m.n), odds = s.odds(m.kind, null, m.n), next = s.next(m.kind, null, m.n);
  const tag = oddsTag(odds, next);
  return act ? `<button type="button" class="${cls} tm-go" data-act="${act.index}" aria-label="${esc(label)}">${inside}</button>`
    : `<div class="${cls}${next ? " tm-next" : ""}">${inside}${tag}</div>`;
}

// ------------------------------------------------------------------ cards
function card(s, p, k) {
  const { ctx, view, legal } = s, c = ctx.cards[k], q = view.seats[p], acting = view.to_act[0] === p, corporation = c.corporation;
  const [cost, met, pay] = q.costs[k] || [c.cost, true, null];
  const looking = q.look.includes(k), kind = looking ? "take" : "play";
  const act = acting && legal.find((m) => m.kind === kind && m.card === k), sell = acting && legal.find((m) => m.kind === "sell" && m.card === k);
  const next = acting && s.next(kind, k), odds = acting ? s.odds(kind, k) : 0;
  const verb = corporation ? "Choose" : looking ? (view.phase === "pick" ? "Keep" : "Buy") : "Play";
  const inside = `${picture(k)}${corporation ? "" : `<span class="tm-price${cost < c.cost ? " tm-cheap" : ""}">${GOOD[0]}${cost}</span>`}<span class="tm-tags">${c.event ? EVENT : ""}${c.tags.map((t) => TAG[t]).join("")}</span>
    <span class="tm-name">${esc(c.name)}</span>${c.need ? `<span class="tm-need${met ? "" : " tm-unmet"}">Needs ${esc(c.need)}</span>` : ""}<span class="tm-text">${esc(c.text)}</span>
    ${act && !looking && pay && (pay[1] || pay[2] || pay[3]) ? `<span class="tm-pay">Pay ${paid(pay)}</span>` : ""}${oddsTag(odds, next)}`;
  const face = act ? `<button type="button" class="tm-face" data-act="${act.index}" aria-label="${esc(`${verb} ${hint(c)}`)}">${inside}</button>` : `<div class="tm-face">${inside}</div>`;
  const sellOdds = acting ? s.odds("sell", k) : 0, sellNext = acting && s.next("sell", k);
  const swap = view.phase === "swap", part = swap ? "Exchange" : "Sell";
  const foot = sell ? `<button type="button" class="tm-sell" data-act="${sell.index}" aria-label="${part} ${esc(c.name)}${swap ? "" : " for 1 M€"}">${swap ? "Exchange" : `Sell for 1${GOOD[0]}`}</button>`
    : sellOdds >= SHOWN || sellNext ? `<span class="tm-sell tm-told${sellNext ? " tm-next" : ""}">${part} ${sellOdds >= SHOWN ? pct(sellOdds) : ""}</span>` : "";
  const off = acting && legal.length > 0 && !act && !(sell && (swap || view.phase === "sale"));
  return `<div data-at="hand-${k}" class="tm-card tm-k${c.event ? "e" : c.tags[0] ?? "n"}${act ? " tm-can" : ""}${next ? " tm-next" : ""}${off ? " tm-dim" : ""}">${face}${foot}</div>`;
}

// A card in play: its picture and name, what lies on it, and its button.
function built(s, p, k) {
  const { ctx, view } = s, c = ctx.cards[k], q = view.seats[p], n = q.markers[k], used = q.used.includes(k), acting = p === view.to_act[0], picking = PICKED[view.phase];
  const act = acting && s.legal.find((m) => m.kind === "use" && m.card === k), pick = picking && s.legal.find((m) => m.kind === "take" && m.card === k);
  const odds = (acting ? s.odds("use", k) : 0) + (picking ? s.odds("take", k) : 0), next = (acting && s.next("use", k)) || (picking && s.next("take", k));
  const does = c.abilities.map((x) => x.replace(", then", ":")).join("; or ");
  const use = pick ? `<button type="button" class="tm-use" data-act="${pick.index}" aria-label="${esc(`${picking}: ${c.name}`)}">${picking}</button>` : !does ? ""
    : act ? `<button type="button" class="tm-use" data-act="${act.index}" aria-label="Use ${esc(hint(c))}">${esc(does)}</button>`
      : `<span class="tm-use${used ? " tm-used" : ""}">${esc(does)}</span>`;
  return `<div data-at="card-${k}" class="tm-tile${c.corporation ? " tm-corporation" : ""}${next ? " tm-next" : ""}" tabindex="0" aria-label="${esc(hint(c))}">${picture(k)}<span class="tm-tname">${esc(c.name)}</span>${n ? `<b class="tm-mark" title="${esc(`${n} ${c.holds[n === 1 ? 0 : 1]}`)}">${n}</b>` : ""}${use}${oddsTag(odds, next)}
    <div class="tm-pop">${c.tags.map((t) => TAG[t]).join("")}<b>${esc(c.name)}</b><p>${esc(c.text)}</p></div></div>`;
}

// ------------------------------------------------------------------ Mars
function mapHtml(s) {
  const { ctx, view } = s, placing = A_TILE[view.phase] ? `Place ${A_TILE[view.phase]} at` : "Reserve";
  const cells = ctx.cells.map((c, i) => {
    const x = (Math.abs(c.row - 4) + 2 * c.at) * 50 + 50, y = c.row * 86.600 + 58, on = view.tiles[i];
    const act = s.legal.find((m) => m.kind === "place" && m.n === i), odds = s.odds("place", null, i), next = s.next("place", null, i);
    const brings = c.bonus.map((n, g) => (n ? many(n, ["steel", "titanium", "plant", "card"][g]) : "")).filter(Boolean).join(", ");
    const at = `${"ABCDEFGHI"[c.row]}${c.at + 1}`, says = on ? `${at}: ${on[0] === 3 ? "special tile" : TILES[on[0]]}${on[0] ? `, ${ctx.seats[on[1]]?.name ?? "nobody’s"}` : ""}` : `${at}: ${c.noctis ? "Noctis City" : c.reserved ? "reserved for an ocean" : c.volcano ? "volcano" : "free"}${view.claims[i] != null ? `, reserved by ${ctx.seats[view.claims[i]].name}` : ""}${brings ? `, brings ${brings}` : ""}`;
    const light = act || next ? `<path class="tm-light" d="M0-51 44-25.500V25.500L0 51-44 25.500V-25.500Z"/>` : "";
    const tag = odds >= SHOWN || next ? `<g class="tm-hexodds"><rect x="-30" y="-19" width="60" height="38" rx="19"/><text y="10">${odds >= SHOWN ? pct(odds) : "here"}</text></g>` : "";
    return `<g transform="translate(${x} ${y})" data-at="cell-${i}" class="tm-hex${act ? " tm-can" : ""}${next ? " tm-next" : ""}" ${act ? `data-act="${act.index}" tabindex="0" role="button" aria-label="${esc(`${placing} ${says}`)}"` : ""}><title>${esc(says)}</title>${on ? `<g data-pop>${hexTile(on[0], OWNER[on[1]])}</g>` : ground(c) + (view.claims[i] != null ? claimed(OWNER[view.claims[i]]) : "")}${light}${tag}</g>`;
  });
  const off = view.off.map((who, i) => (who == null ? "" : `<span><i class="tm-flag" style="background:${OWNER[who]}"></i>City on ${MOONS[i]}</span>`)).join("");
  const gauge = (g, i) => {
    const n = view.gauges[i], top = ctx.tops[i];
    const sign = (m) => (m === "ocean" ? `<i class="tm-oceandot"></i>` : m === "warm" ? GOOD[5] : m != null ? `+${GOOD[m]}` : "");
    const steps = Array.from({ length: top }, (_, j) => { const m = g.marks[j + 1]; return `<li class="${j < n ? "tm-on" : ""}"${m ? ` title="At this step: ${m[1]}"` : ""}>${m ? sign(m[0]) : ""}</li>`; }).join("");
    return `<div class="tm-gauge tm-t${i}" data-at="gauge-${i}"><h3>${g.name}</h3><ol aria-label="${g.name}: ${n} of ${top} steps">${steps}</ol><p><b>${g.now(n)}</b> of ${g.full}</p></div>`;
  };
  return `<section class="tm-mars" aria-label="Mars"><div class="tm-gauges">${GAUGE.map(gauge).join("")}</div><svg class="tm-map" viewBox="0 0 900 809">${cells.join("")}</svg>${off ? `<p class="tm-off">${off}</p>` : ""}</section>`;
}

// ------------------------------------------------------------------ what M€, plants and heat can do
function ordersHtml(s) {
  const { ctx } = s;
  const q = s.view.seats[s.view.over ? s.me : s.view.to_act[0]];
  const order = (o, i) => `<li>${choice(s, { kind: "order", n: i }, `<b>${esc(o.name)}</b><span>${esc(o.text)}</span><em>${q.prices[i]}${GOOD[0]}</em>`, `${o.name} for ${q.prices[i]} M€: ${o.text}`, "tm-row")}</li>`;
  const turn = [["plant", 3, q.planting, "Plant a greenery", "place a greenery"], ["warm", 5, 8, "Release heat", "raise the temperature a step"]]
    .map(([kind, g, n, name, text]) => `<li>${choice(s, { kind, n: 0 }, `<b>${name}</b><span>${text}</span><em>${n}${GOOD[g]}</em>`, `${name} for ${n} ${ctx.goods[g]}: ${text}`, "tm-row")}</li>`).join("");
  return `<section class="tm-office tm-orders"><div><h3>Standard projects</h3><ul>${ctx.orders.map(order).join("")}</ul></div><div><h3>With plants and heat</h3><ul>${turn}</ul></div></section>`;
}

function goalsHtml(s) {
  const { ctx, view } = s;
  if (ctx.seats.length < 2) return "";       // there is nobody to compete with
  const owner = (p) => `<i class="tm-flag" style="background:${OWNER[p]}"></i>`;
  const each = (f) => seated(ctx, (p) => `<span class="tm-val tm-v${p}" title="${esc(ctx.seats[p].name)}">${f(p)}</span>`);
  const milestone = (h, i) => {
    const by = view.milestones[i];
    return `<li>${choice(s, { kind: "milestone", n: i }, `<b>${esc(h.name)}</b><span>${esc(h.text)}</span>${by != null ? `<em>${owner(by)}5${SIGN.star}</em>` : `<em>${each((p) => Math.min(view.seats[p].reached[i], h.needs))}</em>`}`, `Claim the milestone ${h.name} for 8 M€`, `tm-row${by != null ? " tm-taken" : ""}`)}</li>`;
  };
  const award = (c, i) => {
    const by = view.awards[i];
    return `<li>${choice(s, { kind: "award", n: i }, `<b>${esc(c.name)}</b><span>${esc(c.text)}</span><em>${each((p) => minus(view.seats[p].awards[i]))}</em>`, `Fund the award ${c.name} for ${view.award_price} M€: ${c.text}`, `tm-row${by != null ? " tm-taken" : ""}`)}</li>`;
  };
  const second = ctx.seats.length > 2 ? ", second place 2" : "";
  const milestonesLeft = 3 - view.milestones.filter((x) => x != null).length;
  return `<section class="tm-office tm-goals"><div><h3>Milestones <small>${milestonesLeft ? `8 M€, 5 points, ${milestonesLeft} left` : "all three claimed"}</small></h3><ul>${ctx.milestones.map(milestone).join("")}</ul></div>
    <div><h3>Awards <small>${view.award_price ? `fund one for ${view.award_price} M€; the most wins 5 points at the end${second}` : "all three funded"}</small></h3><ul>${ctx.awards.map(award).join("")}</ul></div></section>`;
}

// ------------------------------------------------------------------ the players
function goodsHtml(ctx, q, p) {
  return `<span class="tm-goods">${q.goods.map((n, i) => {
    const more = i ? q.production[i] : q.rating + q.production[0];
    const worth = i === 1 || i === 2 ? `each worth ${q.worth[i - 1]} M€ for ${i === 1 ? "Building" : "Space"} cards, ` : "";
    const why = i ? `${worth}${minus(more)} made every generation` : `${more} made every generation: ${q.rating} for the terraform rating, ${plus(q.production[0])} production`;
    return `<span data-at="good-${p}-${i}" title="${n} ${ctx.goods[i]}, and ${why}">${GOOD[i]}<b>${n}</b><small>${plus(more)}</small></span>`;
  }).join("")}</span>`;
}

function seatHtml(s, p) {
  const { ctx, view } = s, q = view.seats[p], acting = view.to_act[0] === p;
  const tags = q.tags.map((n, t) => (n ? `<span title="${many(n, `${ctx.tags[t]} tag`)}">${TAG[t]}${n}</span>` : "")).join("");
  const state = view.over ? "" : q.passed ? `<span class="tm-state">Passed</span>` : view.first === p && ctx.seats.length > 1 ? `<span class="tm-state tm-pale">Starts this generation</span>` : "";
  return `<section data-at="seat-${p}" class="tm-seat tm-p${p}${p === s.me ? " tm-me" : ""}${acting ? " tm-acting" : ""}" aria-label="${esc(ctx.seats[p].name)}">
    <div class="tm-who"><h3><i class="tm-flag" style="background:${OWNER[p]}"></i>${esc(ctx.seats[p].name)}</h3><span class="tm-points" data-at="points-${p}" title="Points so far">${SIGN.star}${q.points}</span><span class="tm-points" title="Terraform rating">${SIGN.flag}${q.rating}</span><span class="tm-points" title="Cards in hand">${SIGN.card}${q.hand_size}</span>${state}</div>
    ${goodsHtml(ctx, q, p)}<span class="tm-count">${tags || `<small>No tags yet</small>`}</span></section>`;
}

function builtHtml(s, p) {
  const { ctx, view } = s, q = view.seats[p], c = ctx.cards;
  // corporations first, then what can be used
  const list = [...q.built].sort((a, b) => c[b].corporation - c[a].corporation || (c[b].abilities.length > 0) - (c[a].abilities.length > 0) || a - b);
  const events = q.done.length ? `<p class="tm-events" title="${esc(q.done.map((k) => c[k].name).join(", "))}">${many(q.done.length, "event")} played: ${esc(q.done.map((k) => c[k].name).join(", "))}</p>` : "";
  const name = ctx.seats[p].name;
  return `<section class="tm-play tm-p${p}" data-at="play-${p}"><h3><i class="tm-flag" style="background:${OWNER[p]}"></i>${name === "You" ? "Your cards" : `${esc(name)}: cards`} in play</h3><div class="tm-built">${list.map((k) => built(s, p, k)).join("") || `<p class="tm-empty">None yet</p>`}</div>${events}</section>`;
}

// ------------------------------------------------------------------ what now
function payText({ ctx, view }) {
  if (!view.pay) return "";
  const of = view.pay[4];
  return `Pay${view.by == null ? "" : ` for ${esc(ctx.cards[view.by].name)}`}: ${paid(view.pay)}. How much ${ctx.goods[of]} do you want to use?`;
}

function nowHtml(s) {
  const { ctx, view, legal } = s;
  if (s.told) return `<div class="tm-now told">${tellHtml(view, ctx, "tm-toggle")}</div>`;
  if (view.over) {
    const w = view.leader, name = ctx.seats[w].name;
    if (view.seats.length < 2) {
      const alive = view.gauges.every((n, i) => n === ctx.tops[i]);
      return `<div class="tm-now"><p class="tm-ask">${alive ? `Mars is terraformed, with ${view.seats[w].points} points.` : `Mars wasn’t ready after ${ALONE_GENERATIONS} generations. ${view.seats[w].points} points.`}</p></div>`;
    }
    const rest = view.seats.filter((_, p) => p !== w).map((q) => q.points).sort((a, b) => b - a);
    return `<div class="tm-now"><p class="tm-ask">${name === "You" ? "You win" : `${esc(name)} wins`}, ${view.seats[w].points} points to ${rest.join(", ")}.</p></div>`;
  }
  const p = view.to_act[0], others = view.seats.filter((_, x) => x !== p), who = esc(ctx.seats[p].name), mine = legal.length > 0, q = view.seats[p];
  const about = view.by == null ? "" : esc(ctx.cards[view.by].name), of = view.target ? ctx.goods[view.target[0]] : "", amount = view.target ? `${view.target[1]} ${of}` : "";
  const ask = {
    corporation: "Choose your corporation. You see your first ten cards below the two.", research: `Buy any of these cards, for 3 M€ each. You have ${q.goods[0]} M€.`, sale: "Sell as many cards as you like. It counts as one action.",
    pay: payText(s), last: "The last generation is over. Turn the plants you have left into greeneries.",
    which: `${about}: choose what to do.`, choice: `${about}: choose one.`, gift: `${about}: choose the card that gets the resources.`, favorite: `${about}: choose the card that gets a resource.`,
    prey: `${about}: choose the card to take from.`, cut: `${about}: whose ${of} production goes down ${view.target?.[1]}?`, hit: `${about}: who loses up to ${amount}?`, rob: `${about}: what goes?`,
    virus: `${about}: choose a player who loses up to 5 plants, or a card that loses up to 2 animals.`, inspect: `${about}: buy this card for 3 M€, or discard it.`, pick: `${about}: choose a card to keep.`,
    claim: `${about}: reserve a spot on the map.`, copy: `${about}: choose the card whose production you copy.`, insulate: `${about}: turn heat production into M€ production.`, sellpower: `${about}: sell energy for 1 M€ each. You have ${q.goods[4]}.`,
    flood: `${about}: who loses 4 M€?`, swap: `${about}: discard a card to draw a new one, or keep them all.`, enhance: "Choose one.", confer: `${about}: choose one.`,
    work: view.acted ? "One more action, or end your turn." : others.length && others.every((x) => x.passed) ? `${others.length > 1 ? "The others have" : "The other player has"} passed. Go on until you pass too.` : "Your turn: one or two actions, or pass for the generation.",
  }[view.phase] || `Place ${A_TILE[view.phase]} where the map is lit.`;
  const doing = { corporation: "is choosing a corporation", research: "is buying cards", sale: "is selling cards", last: "is planting the last greeneries", pay: "is choosing how to pay", work: "is to move" }[view.phase]
    || (A_TILE[view.phase] ? `is placing ${view.phase === "special" ? "a special tile" : A_TILE[view.phase]}` : `is deciding about ${about || "a card"}`);
  const words = mine ? ask : `${s.play && !s.spectator ? "Waiting. " : ""}${who} ${doing}.`;
  const label = { research: "Done buying", sale: "Done selling", last: "Finish", pay: "Pay", inspect: "Discard it", swap: "Keep them", insulate: "Done", sellpower: "Done", work: view.acted ? "End turn" : "Pass for the generation" }[view.phase] || "Nobody";
  const done = legal.find((m) => m.kind === "done"), odds = s.odds("done"), next = s.next("done");
  const doneHtml = done ? `<button type="button" class="tm-pass" data-act="${done.index}">${label}</button>`
    : !s.play && (odds >= SHOWN || next) ? `<span class="tm-pass${next ? " tm-next" : ""}">${label}${oddsTag(odds, next)}</span>` : "";
  const pick = (kind, i, text, name) => {
    const m = legal.find((x) => x.kind === kind && (i == null || x.n === i)), p1 = s.odds(kind, null, i), n1 = s.next(kind, null, i);
    return m ? `<button type="button" class="tm-toggle" data-act="${m.index}"${name ? ` aria-label="${esc(name)}"` : ""}>${text}</button>`
      : !s.play && (p1 >= SHOWN || n1) ? `<span class="tm-pass${n1 ? " tm-next" : ""}">${text}${oddsTag(p1, n1)}</span>` : "";
  };
  const good = view.pay ? view.pay[4] : view.phase === "insulate" ? 5 : 4;
  const change = [["less", "One less"], ["more", "One more"], ["all", "As much as possible"]].map(([kind, text]) => pick(kind, null, `${text}${GOOD[good]}`, `${text} ${ctx.goods[good]}`)).join("");
  const targets = view.seats.map((_, i) => {
    const x = (p + i) % view.seats.length, has = view.target ? ` (${minus(view.seats[x][view.phase === "cut" ? "production" : "goods"][view.target[0]])})` : "";
    return pick("target", i, `<i class="tm-flag" style="background:${OWNER[x]}"></i>${esc(ctx.seats[x].name)}${has}`);
  }).join("");
  const options = view.options.map((text, i) => pick("option", i, esc(text[0].toUpperCase() + text.slice(1)))).join("");
  const sell = view.phase === "work" && legal.some((m) => m.kind === "sell") ? `<button type="button" class="tm-toggle" aria-pressed="false">Sell cards</button>` : "";
  const full = view.gauges.every((n, i) => n === ctx.tops[i]);
  return `<div class="tm-now${mine ? " tm-yours" : ""}"><p class="tm-date"><b>Generation ${view.generation}</b>${others.length ? (full ? " the last" : "") : ` of ${ALONE_GENERATIONS}`}</p><p class="tm-ask" aria-live="polite">${words}</p>${sell}${options}${targets}${change}${doneHtml}</div>`;
}

function handHtml(s, p) {
  const { ctx, view } = s, q = view.seats[p], c = ctx.cards;
  const corporations = q.look.filter((k) => c[k].corporation), look = q.look.filter((k) => !c[k].corporation);
  const row = (list) => `<div class="tm-cards">${list.map((k) => card(s, p, k)).join("")}</div>`;
  const now = view.phase === "corporation" ? corporations : look;
  const looking = !now.length ? "" : `<section class="tm-look"><h3>${view.phase === "corporation" ? "Your corporation" : view.phase === "pick" ? "Cards to choose from" : "Cards to buy"}</h3>${row(now)}</section>`;
  const later = view.phase === "corporation" && look.length ? `<section class="tm-hand"><h3>Your first ten cards <small>you can buy these next</small></h3>${row(look)}</section>` : "";
  if (later) return looking + later;
  const hand = !q.hand ? `<p class="tm-empty">${many(q.hand_size, "card")} in hand</p>` : q.hand.length ? row([...q.hand].sort((a, b) => !q.costs[a]?.[1] - !q.costs[b]?.[1] || q.costs[a]?.[0] - q.costs[b]?.[0])) : `<p class="tm-empty">No cards in hand</p>`;
  return `${looking}<section class="tm-hand"><h3>${s.play ? "Your hand" : `${esc(ctx.seats[p].name)}: hand`}</h3>${hand}</section>`;
}

// ------------------------------------------------------------------ drawing
function draw(box, s) {
  const { view, me } = s, mine = s.legal.length > 0;
  const old = box.querySelector(":scope > .game-terraforming_mars");
  const root = document.createElement("div"), n = view.seats.length, rest = view.seats.map((_, i) => (me + i) % n).slice(1);
  const placing = Boolean(A_TILE[view.phase]) || view.phase === "claim";
  const selling = mine && view.phase === "work" && old?.classList.contains("tm-selling");
  root.className = `game-terraforming_mars tm tm-n${n}${n > 2 ? " tm-many" : ""}${s.opts.demo ? " tm-demo" : ""}${mine && placing ? " tm-placing" : ""}${["sale", "swap"].includes(view.phase) || selling ? " tm-selling" : ""}`;
  root.innerHTML = `<div class="tm-table"><div class="tm-seats">${seated(s.ctx, (p) => seatHtml(s, p))}</div>${nowHtml(s)}<div class="tm-side">${mapHtml(s)}${ordersHtml(s)}</div><div class="tm-side"><div class="tm-own">${handHtml(s, me)}</div>${goalsHtml(s)}</div><div class="tm-plays">${builtHtml(s, me)}${rest.map((p) => builtHtml(s, p)).join("")}</div></div>`;
  const scroll = old?.scrollTop || 0, hadFocus = old?.contains(document.activeElement);
  if (old) old.replaceWith(root); else box.replaceChildren(root);
  root.scrollTop = scroll;
  root.querySelector(".tm-toggle:not([data-act]):not([data-skip])")?.setAttribute("aria-pressed", String(Boolean(selling)));
  if (hadFocus) root.querySelector("[data-act]")?.focus({ preventScroll: true });
  const go = (b) => {
    if (!b || !s.onAct) return;
    const act = s.onAct;
    s.onAct = null;                  // one move at a time; the next view brings it back
    root.classList.add("tm-sent");
    act(+b.dataset.act);
  };
  root.addEventListener("click", (e) => {
    const t = e.target.closest(".tm-toggle:not([data-act]):not([data-skip])");
    if (t) t.setAttribute("aria-pressed", String(root.classList.toggle("tm-selling")));
    else go(e.target.closest("[data-act]"));
  });
  root.addEventListener("keydown", (e) => {
    const cell = e.target.closest(".tm-hex[data-act]");
    if (cell && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); go(cell); }
  });
}

function table(view, ctx, opts, more) {
  const next = more.play || (opts.demo && !opts.demo.reveal) ? null : Object.values(view.next || {})[0];
  const moves = (opts.demo?.odds || opts.odds || []).find((r) => r.seat === view.to_act[0])?.moves || [];
  const is = (m, kind, k, n) => m?.kind === kind && (k == null || m.card === k) && (n == null || m.n === n);
  return {
    view, ctx, opts, ...more,
    next: (kind, k, n) => is(next, kind, k, n),
    odds: (kind, k, n) => moves.find((m) => is(m, kind, k, n))?.p || 0,
  };
}

const { render, renderPlay, whenIdle } = makeTable({
  cls: "game-terraforming_mars",
  // Without a seat, the hand a replay shows is that of the player to move.
  show: (box, view, ctx, { opts, ...state }) => draw(box, table(view, ctx, opts, { ...state, spectator: state.spectator || !state.play, me: state.play ? state.me : opts.seat ?? view.to_act[0] ?? view.leader })),
  motion,
  winners: (view) => (view.over ? [view.leader] : null),
  own: (e, seat) => e[1] === seat,
});
export { render, renderPlay, whenIdle };
