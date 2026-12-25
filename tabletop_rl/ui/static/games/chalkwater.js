// Chalkwater: the table for replays (render) and play (renderPlay). The views come from
// tabletop_rl/games/chalkwater/plugin.py; ctx says what every card, cell, order, honour and
// contest is. The pictures are in chalkwater_art.js.
//
// A card in hand is played with a click, one in play is used with its button, and a tile goes
// where the map is lit. Only moves in view.legal can be made. Selling is a mode of the hand
// ("cw-selling"), so that the cards aren't cluttered with buttons.

import { GOOD, SIGN, TAG, ground, picture, tile as hexTile } from "./chalkwater_art.js";

const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const many = (n, what) => `${n} ${what}${n === 1 ? "" : "s"}`;
const pct = (p) => `${Math.round(100 * p)}%`;
const minus = (n) => String(n).replace("-", "−");
const plus = (n) => (n < 0 ? minus(n) : `+${n}`);
const SHOWN = .005;                // odds below this aren't written on the table
const TILES = ["pool", "grove", "village"], OWNER = ["#c14f26", "#14798a", "#6d4192", "#966600", "#1c3035"];
const ALONE_YEARS = 14;
const GAUGE = [
  { name: "Warmth", now: (n) => `${minus(2 * n - 20)}°`, full: "18°", marks: { 3: [5, "1 heat more every year"], 5: [5, "1 heat more every year"], 15: ["pool", "place a pool"] } },
  { name: "Cover", now: (n) => `${n}%`, full: "14%", marks: { 8: ["warm", "a step of warmth"] } },
  { name: "Pools", now: (n) => `${n}`, full: "9", marks: {} },
];

const oddsTag = (p, next) => (p >= SHOWN ? `<b class="cw-odds">${pct(p)}</b>` : next ? `<b class="cw-odds">played</b>` : "");
const hint = (c) => `${c.name}${c.need ? ` (needs ${c.need})` : ""}: ${c.text}`;
const seated = (ctx, f) => ctx.seats.map((_, p) => f(p)).join("");
const paid = ([coins, stone, iron]) => [[coins, 0], [stone, 1], [iron, 2]].filter(([n]) => n).map(([n, i]) => `${n}${GOOD[i]}`).join(" ") || "nothing";

// A move's button, or what the replay says about it. what: a move's kind and number.
function choice(s, m, inside, label, cls = "") {
  const act = s.legal.find((x) => x.kind === m.kind && x.n === m.n), odds = s.odds(m.kind, null, m.n), next = s.next(m.kind, null, m.n);
  const tag = oddsTag(odds, next);
  return act ? `<button type="button" class="${cls} cw-go" data-act="${act.index}" aria-label="${esc(label)}">${inside}</button>`
    : `<div class="${cls}${next ? " cw-next" : ""}">${inside}${tag}</div>`;
}

// ------------------------------------------------------------------ cards
function card(s, p, k) {
  const { ctx, view, legal } = s, c = ctx.cards[k], q = view.seats[p], acting = view.to_act[0] === p, founder = c.founder;
  const [cost, met, pay] = q.costs[k] || [c.cost, true, null];
  const looking = q.look.includes(k), kind = looking ? "take" : "play";
  const act = acting && legal.find((m) => m.kind === kind && m.card === k), sell = acting && legal.find((m) => m.kind === "sell" && m.card === k);
  const next = acting && s.next(kind, k), odds = acting ? s.odds(kind, k) : 0;
  const verb = founder ? "Choose" : looking ? "Buy" : "Play";
  const inside = `${picture(k)}${founder ? "" : `<span class="cw-price${cost < c.cost ? " cw-cheap" : ""}">${GOOD[0]}${cost}</span>`}<span class="cw-tags">${c.tags.map((t) => TAG[t]).join("")}</span>
    <span class="cw-name">${esc(c.name)}</span>${c.need ? `<span class="cw-need${met ? "" : " cw-unmet"}">Needs ${esc(c.need)}</span>` : ""}<span class="cw-text">${esc(c.text)}${c.job ? " <i>A job: played once.</i>" : ""}</span>
    ${act && !looking && pay && (pay[1] || pay[2]) ? `<span class="cw-pay">Pay ${paid(pay)}</span>` : ""}${oddsTag(odds, next)}`;
  const face = act ? `<button type="button" class="cw-face" data-act="${act.index}" aria-label="${esc(`${verb} ${hint(c)}`)}">${inside}</button>` : `<div class="cw-face">${inside}</div>`;
  const sellOdds = acting ? s.odds("sell", k) : 0, sellNext = acting && s.next("sell", k);
  const foot = sell ? `<button type="button" class="cw-sell" data-act="${sell.index}" aria-label="Sell ${esc(c.name)} for 1 coin">Sell for 1${GOOD[0]}</button>`
    : sellOdds >= SHOWN || sellNext ? `<span class="cw-sell cw-told${sellNext ? " cw-next" : ""}">Sell ${sellOdds >= SHOWN ? pct(sellOdds) : ""}</span>` : "";
  const off = acting && legal.length > 0 && !act && !(sell && view.phase === "sale");
  return `<div class="cw-card cw-k${c.job ? "j" : c.tags[0] ?? "n"}${act ? " cw-can" : ""}${next ? " cw-next" : ""}${off ? " cw-dim" : ""}">${face}${foot}</div>`;
}

// A card in play: its picture and name, how many markers, and its button.
function built(s, p, k) {
  const { ctx, view } = s, c = ctx.cards[k], q = view.seats[p], n = q.markers[k], used = q.used.includes(k), acting = p === view.to_act[0];
  const act = acting && s.legal.find((m) => m.kind === "use" && m.card === k), feed = acting && view.phase === "feed" && s.legal.find((m) => m.kind === "take" && m.card === k);
  const odds = acting ? s.odds("use", k) + (view.phase === "feed" ? s.odds("take", k) : 0) : 0, next = acting && (s.next("use", k) || (view.phase === "feed" && s.next("take", k)));
  const does = c.ability ? c.text.match(/Once a year: (.*?)\./)[1].replace(", then", ",") : "";
  const use = feed ? `<button type="button" class="cw-use" data-act="${feed.index}">add the markers here</button>` : !c.ability ? ""
    : act ? `<button type="button" class="cw-use" data-act="${act.index}" aria-label="Use ${esc(hint(c))}">${esc(does)}</button>`
      : `<span class="cw-use${used ? " cw-used" : ""}${next ? " cw-next" : ""}">${esc(does)}</span>`;
  return `<div class="cw-tile${c.founder ? " cw-founder" : ""}" tabindex="0" aria-label="${esc(hint(c))}">${picture(k)}<span class="cw-tname">${esc(c.name)}</span>${n ? `<b class="cw-mark" title="${esc(`${n} ${c.marker[n === 1 ? 0 : 1]}`)}">${n}</b>` : ""}${use}${oddsTag(odds, next)}
    <div class="cw-pop">${c.tags.map((t) => TAG[t]).join("")}<b>${esc(c.name)}</b><p>${esc(c.text)}</p></div></div>`;
}

// ------------------------------------------------------------------ the valley
function mapHtml(s) {
  const { ctx, view } = s, placing = TILES.indexOf(view.phase);
  const cells = ctx.cells.map((c, i) => {
    const x = (Math.abs(c.row - 4) + 2 * c.at) * 50 + 50, y = c.row * 86.600 + 58, on = view.tiles[i];
    const act = s.legal.find((m) => m.kind === "place" && m.n === i), odds = s.odds("place", null, i), next = s.next("place", null, i);
    const brings = c.bonus.map((n, g) => (n ? many(n, ["stone", "iron", "seedling", "card"][g]) : "")).filter(Boolean).join(", ");
    const at = `${"ABCDEFGHI"[c.row]}${c.at + 1}`, says = on ? `${at}: ${TILES[on[0]]}${on[0] ? `, ${ctx.seats[on[1]]?.name ?? "nobody’s"}` : ""}` : `${at}: ${c.hollow ? "a hollow, only for pools" : "free"}${brings ? `, brings ${brings}` : ""}`;
    const light = act || next ? `<path class="cw-light" d="M0-51 44-25.500V25.500L0 51-44 25.500V-25.500Z"/>` : "";
    const tag = odds >= SHOWN || next ? `<g class="cw-hexodds"><rect x="-30" y="-19" width="60" height="38" rx="19"/><text y="10">${odds >= SHOWN ? pct(odds) : "here"}</text></g>` : "";
    return `<g transform="translate(${x} ${y})" class="cw-hex${act ? " cw-can" : ""}${next ? " cw-next" : ""}" ${act ? `data-act="${act.index}" tabindex="0" role="button" aria-label="${esc(`Place a ${TILES[placing]} at ${says}`)}"` : ""}><title>${esc(says)}</title>${on ? hexTile(on[0], OWNER[on[1]]) : ground(c.hollow, c.bonus)}${light}${tag}</g>`;
  });
  const gauge = (g, i) => {
    const n = view.gauges[i], top = ctx.tops[i];
    const sign = (m) => (m === "pool" ? `<i class="cw-pooldot"></i>` : m === "warm" ? GOOD[5] : m != null ? `+${GOOD[m]}` : "");
    const steps = Array.from({ length: top }, (_, j) => { const m = g.marks[j + 1]; return `<li class="${j < n ? "cw-on" : ""}"${m ? ` title="At this step: ${m[1]}"` : ""}>${m ? sign(m[0]) : ""}</li>`; }).join("");
    return `<div class="cw-gauge cw-t${i}"><h3>${g.name}</h3><ol aria-label="${g.name}: ${n} of ${top} steps">${steps}</ol><p><b>${g.now(n)}</b> of ${g.full}</p></div>`;
  };
  return `<section class="cw-valley" aria-label="The valley"><div class="cw-gauges">${GAUGE.map(gauge).join("")}</div><svg class="cw-map" viewBox="0 0 900 809">${cells.join("")}</svg></section>`;
}

// ------------------------------------------------------------------ what coins, seedlings and heat can do
function ordersHtml(s) {
  const { ctx } = s;
  const order = (o, i) => `<li>${choice(s, { kind: "order", n: i }, `<b>${esc(o.name)}</b><span>${esc(o.text)}</span><em>${o.price}${GOOD[0]}</em>`, `${o.name} for ${o.price} coins: ${o.text}`, "cw-row")}</li>`;
  const turn = [["plant", 3, "Plant a grove", "place a grove"], ["warm", 5, "Warm the valley", "a step of warmth"]]
    .map(([kind, g, name, text]) => `<li>${choice(s, { kind, n: 0 }, `<b>${name}</b><span>${text}</span><em>8${GOOD[g]}</em>`, `${name} for 8 ${ctx.goods[g]}: ${text}`, "cw-row")}</li>`).join("");
  return `<section class="cw-office cw-orders"><div><h3>Standing orders</h3><ul>${ctx.orders.map(order).join("")}</ul></div><div><h3>From your stores</h3><ul>${turn}</ul></div></section>`;
}

function goalsHtml(s) {
  const { ctx, view } = s;
  if (ctx.seats.length < 2) return "";       // there is nobody to compete with
  const owner = (p) => `<i class="cw-flag" style="background:${OWNER[p]}"></i>`;
  const each = (f) => seated(ctx, (p) => `<span class="cw-val cw-v${p}" title="${esc(ctx.seats[p].name)}">${f(p)}</span>`);
  const honour = (h, i) => {
    const by = view.honours[i];
    return `<li>${choice(s, { kind: "honour", n: i }, `<b>${esc(h.name)}</b><span>${esc(h.text)}</span>${by != null ? `<em>${owner(by)}5${SIGN.star}</em>` : `<em>${each((p) => Math.min(view.seats[p].reached[i], h.needs))}</em>`}`, `Claim the honour of ${h.name} for 8 coins`, `cw-row${by != null ? " cw-taken" : ""}`)}</li>`;
  };
  const contest = (c, i) => {
    const by = view.contests[i];
    return `<li>${choice(s, { kind: "contest", n: i }, `<b>${esc(c.name)}</b><span>${esc(c.text)}</span><em>${each((p) => minus(view.seats[p].contests[i]))}</em>`, `Open the contest for ${c.name} for ${view.contest_price} coins: ${c.text}`, `cw-row${by != null ? " cw-taken" : ""}`)}</li>`;
  };
  const second = ctx.seats.length > 2 ? ", second place 2" : "";
  const honoursLeft = 3 - view.honours.filter((x) => x != null).length;
  return `<section class="cw-office cw-goals"><div><h3>Honours <small>${honoursLeft ? `8 coins, 5 points, ${honoursLeft} left` : "all three claimed"}</small></h3><ul>${ctx.honours.map(honour).join("")}</ul></div>
    <div><h3>Contests <small>${view.contest_price ? `open one for ${view.contest_price} coins; the most wins 5 points at the end${second}` : "all three open"}</small></h3><ul>${ctx.contests.map(contest).join("")}</ul></div></section>`;
}

// ------------------------------------------------------------------ the players
function goodsHtml(ctx, q) {
  return `<span class="cw-goods">${q.goods.map((n, i) => {
    const more = i ? q.yields[i] : q.standing + q.yields[0];
    const worth = i === 1 || i === 2 ? `each worth ${q.worth[i - 1]} coins for ${i === 1 ? "Works" : "Rail"} cards, ` : "";
    const why = i ? `${worth}${minus(more)} more every year` : `${more} more every year: ${q.standing} for standing, ${plus(q.yields[0])} besides`;
    return `<span title="${n} ${ctx.goods[i]}, and ${why}">${GOOD[i]}<b>${n}</b><small>${plus(more)}</small></span>`;
  }).join("")}</span>`;
}

function seatHtml(s, p) {
  const { ctx, view } = s, q = view.seats[p], acting = view.to_act[0] === p;
  const tags = q.tags.map((n, t) => (n ? `<span title="${many(n, `${ctx.tags[t]} tag`)}">${TAG[t]}${n}</span>` : "")).join("");
  const state = view.over ? "" : q.passed ? `<span class="cw-state">Passed</span>` : view.first === p && ctx.seats.length > 1 ? `<span class="cw-state cw-pale">Starts this year</span>` : "";
  return `<section class="cw-seat cw-p${p}${p === s.me ? " cw-me" : ""}${acting ? " cw-acting" : ""}" aria-label="${esc(ctx.seats[p].name)}">
    <div class="cw-who"><h3><i class="cw-flag" style="background:${OWNER[p]}"></i>${esc(ctx.seats[p].name)}</h3><span class="cw-points" title="Points so far">${SIGN.star}${q.points}</span><span class="cw-points" title="Standing">${SIGN.flag}${q.standing}</span><span class="cw-points" title="Cards in hand">${SIGN.card}${q.hand_size}</span>${state}</div>
    ${goodsHtml(ctx, q)}<span class="cw-count">${tags || `<small>No tags yet</small>`}</span></section>`;
}

function builtHtml(s, p) {
  const { ctx, view } = s, q = view.seats[p], c = ctx.cards;
  // founders first, then what can be used
  const list = [...q.built].sort((a, b) => c[b].founder - c[a].founder || c[b].ability - c[a].ability || a - b);
  const jobs = q.done.length ? `<p class="cw-jobs" title="${esc(q.done.map((k) => c[k].name).join(", "))}">${many(q.done.length, "job")} done: ${esc(q.done.map((k) => c[k].name).join(", "))}</p>` : "";
  const name = ctx.seats[p].name;
  return `<section class="cw-play cw-p${p}"><h3><i class="cw-flag" style="background:${OWNER[p]}"></i>${name === "You" ? "Your cards" : `${esc(name)}: cards`} in play</h3><div class="cw-built">${list.map((k) => built(s, p, k)).join("") || `<p class="cw-empty">None yet</p>`}</div>${jobs}</section>`;
}

// ------------------------------------------------------------------ what now
function payText({ ctx, view }) {
  if (!view.pay) return "";
  const [k, coins, stone, iron, of] = view.pay;
  const sum = paid([coins, stone, iron]);
  return `Pay for ${esc(ctx.cards[k].name)}: ${sum}. How much ${ctx.goods[of]} do you want to use?`;
}

function nowHtml(s) {
  const { ctx, view, legal } = s;
  if (view.over) {
    const w = view.leader, name = ctx.seats[w].name;
    if (view.seats.length < 2) {
      const alive = view.gauges.every((n, i) => n === ctx.tops[i]);
      return `<div class="cw-now"><p class="cw-ask">${alive ? `The valley is alive again, and it brings ${view.seats[w].points} points.` : `The valley wasn’t ready after ${ALONE_YEARS} years. ${view.seats[w].points} points.`}</p></div>`;
    }
    const rest = view.seats.filter((_, p) => p !== w).map((q) => q.points).sort((a, b) => b - a);
    return `<div class="cw-now"><p class="cw-ask">${name === "You" ? "You win" : `${esc(name)} wins`}, ${view.seats[w].points} points to ${rest.join(", ")}.</p></div>`;
  }
  const p = view.to_act[0], others = view.seats.filter((_, x) => x !== p), who = esc(ctx.seats[p].name), mine = legal.length > 0, q = view.seats[p];
  const ask = {
    founder: "Choose who you are. You see your first ten cards below the two.", research: `Buy any of these cards, for 3 coins each. You have ${q.goods[0]}.`, sale: "Sell as many cards as you like. It counts as one action.",
    pay: payText(s), feed: "Choose the card that gets the markers.", target: view.target ? `Who loses up to ${view.target[1]} ${ctx.goods[view.target[0]]}?` : "", last: "The valley is alive. Turn the seedlings you have left into groves.",
    work: view.acted ? "One more action, or end your turn." : others.length && others.every((x) => x.passed) ? `${others.length > 1 ? "The others have" : "The other player has"} passed. Go on until you pass too.` : "Your turn: one or two actions, or pass for the year.",
  }[view.phase] || `Place the ${view.phase} where the map is lit.`;
  const doing = { founder: "is choosing a founder", research: "is buying cards", sale: "is selling cards", target: "is choosing who loses goods", last: "is planting the last groves", feed: "is adding markers", pay: "is paying for a card", work: "is to move" }[view.phase] || `is placing a ${view.phase}`;
  const words = mine ? ask : `${s.play && !s.spectator ? "Waiting. " : ""}${who} ${doing}.`;
  const label = { research: "Done buying", sale: "Done selling", last: "Finish", pay: "Pay" }[view.phase] || (view.acted ? "End turn" : "Pass for the year");
  const done = legal.find((m) => m.kind === "done"), odds = s.odds("done"), next = s.next("done");
  const doneHtml = done ? `<button type="button" class="cw-pass" data-act="${done.index}">${label}</button>`
    : !s.play && (odds >= SHOWN || next) ? `<span class="cw-pass${next ? " cw-next" : ""}">${label}${oddsTag(odds, next)}</span>` : "";
  const change = ["less", "more"].map((kind) => {
    const m = legal.find((x) => x.kind === kind), p1 = s.odds(kind), n1 = s.next(kind), text = `One ${kind}${view.pay ? GOOD[view.pay[4]] : ""}`;
    return m ? `<button type="button" class="cw-toggle" data-act="${m.index}" aria-label="Use one ${kind} ${ctx.goods[view.pay[4]]}">${text}</button>`
      : !s.play && (p1 >= SHOWN || n1) ? `<span class="cw-pass${n1 ? " cw-next" : ""}">${text}${oddsTag(p1, n1)}</span>` : "";
  }).join("");
  const targets = view.phase !== "target" ? "" : others.map((q, i) => {
    const x = (p + 1 + i) % view.seats.length, m = legal.find((a) => a.kind === "target" && a.n === i), p1 = s.odds("target", null, i), n1 = s.next("target", null, i);
    const text = `<i class="cw-flag" style="background:${OWNER[x]}"></i>${esc(ctx.seats[x].name)} (${view.seats[x].goods[view.target[0]]})`;
    return m ? `<button type="button" class="cw-toggle" data-act="${m.index}">${text}</button>`
      : !s.play && (p1 >= SHOWN || n1) ? `<span class="cw-pass${n1 ? " cw-next" : ""}">${text}${oddsTag(p1, n1)}</span>` : "";
  }).join("");
  const sell = view.phase === "work" && legal.some((m) => m.kind === "sell") ? `<button type="button" class="cw-toggle" aria-pressed="false">Sell cards</button>` : "";
  const full = view.gauges.every((n, i) => n === ctx.tops[i]);
  return `<div class="cw-now${mine ? " cw-yours" : ""}"><p class="cw-date"><b>Year ${view.year}</b>${others.length ? (full ? " the last" : "") : ` of ${ALONE_YEARS}`}</p><p class="cw-ask" aria-live="polite">${words}</p>${sell}${targets}${change}${doneHtml}</div>`;
}

function handHtml(s, p) {
  const { ctx, view } = s, q = view.seats[p], c = ctx.cards;
  const founders = q.look.filter((k) => c[k].founder), look = q.look.filter((k) => !c[k].founder);
  const row = (list) => `<div class="cw-cards">${list.map((k) => card(s, p, k)).join("")}</div>`;
  const now = view.phase === "founder" ? founders : look;
  const looking = !now.length ? "" : `<section class="cw-look"><h3>${view.phase === "founder" ? "Your founder" : "Cards to buy"}</h3>${row(now)}</section>`;
  const later = view.phase === "founder" && look.length ? `<section class="cw-hand"><h3>Your first ten cards <small>you can buy these next</small></h3>${row(look)}</section>` : "";
  if (later) return looking + later;
  const hand = !q.hand ? `<p class="cw-empty">${many(q.hand_size, "card")} in hand</p>` : q.hand.length ? row([...q.hand].sort((a, b) => !q.costs[a]?.[1] - !q.costs[b]?.[1] || q.costs[a]?.[0] - q.costs[b]?.[0])) : `<p class="cw-empty">No cards in hand</p>`;
  return `${looking}<section class="cw-hand"><h3>${s.play ? "Your hand" : `${esc(ctx.seats[p].name)}: hand`}</h3>${hand}</section>`;
}

// ------------------------------------------------------------------ drawing
function draw(box, s) {
  const { view, me } = s, mine = s.legal.length > 0;
  const old = box.querySelector(":scope > .game-chalkwater");
  const root = document.createElement("div"), n = view.seats.length, rest = view.seats.map((_, i) => (me + i) % n).slice(1);
  const placing = TILES.includes(view.phase);
  const selling = mine && view.phase === "work" && old?.classList.contains("cw-selling");
  root.className = `game-chalkwater cw cw-n${n}${n > 2 ? " cw-many" : ""}${s.opts.demo ? " cw-demo" : ""}${mine && placing ? " cw-placing" : ""}${view.phase === "sale" || selling ? " cw-selling" : ""}`;
  root.innerHTML = `<div class="cw-table"><div class="cw-seats">${seated(s.ctx, (p) => seatHtml(s, p))}</div>${nowHtml(s)}<div class="cw-side">${mapHtml(s)}${ordersHtml(s)}</div><div class="cw-side"><div class="cw-own">${handHtml(s, me)}</div>${goalsHtml(s)}</div><div class="cw-plays">${builtHtml(s, me)}${rest.map((p) => builtHtml(s, p)).join("")}</div></div>`;
  const scroll = old?.scrollTop || 0, hadFocus = old?.contains(document.activeElement);
  if (old) old.replaceWith(root); else box.replaceChildren(root);
  root.scrollTop = scroll;
  root.querySelector(".cw-toggle:not([data-act])")?.setAttribute("aria-pressed", String(Boolean(selling)));
  if (hadFocus) root.querySelector("[data-act]")?.focus({ preventScroll: true });
  const go = (b) => {
    if (!b || !s.onAct) return;
    const act = s.onAct;
    s.onAct = null;                  // one move at a time; the next view brings it back
    root.classList.add("cw-sent");
    act(+b.dataset.act);
  };
  root.addEventListener("click", (e) => {
    const t = e.target.closest(".cw-toggle:not([data-act])");
    if (t) t.setAttribute("aria-pressed", String(root.classList.toggle("cw-selling")));
    else go(e.target.closest("[data-act]"));
  });
  root.addEventListener("keydown", (e) => {
    const cell = e.target.closest(".cw-hex[data-act]");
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

// opts: {seat, odds, final} from the replay viewer, {demo: {odds, reveal}} from the home page.
// Without a seat, the hand shown is that of the player to move.
export function render(box, view, ctx, opts = {}) {
  draw(box, table(view, ctx, opts, { play: false, spectator: true, me: opts.seat ?? view.to_act[0] ?? view.leader, legal: [], onAct: null }));
}

// seat null: a spectator.
export function renderPlay(box, view, ctx, opts = {}) {
  const spectator = opts.seat == null;
  draw(box, table(view, ctx, opts, { play: true, spectator, me: spectator ? 0 : opts.seat, legal: opts.locked || spectator ? [] : view.legal || [], onAct: opts.onAct }));
}
