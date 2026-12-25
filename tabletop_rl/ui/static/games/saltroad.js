// Saltroad: the table for replays (render) and play (renderPlay). The views come from
// tabletop_rl/games/saltroad/plugin.py; ctx.cards says what every kind of card is. The
// pictures are in saltroad_art.js.
//
// A card in hand is played with a click and packed with the button under it. When a card asks
// for a choice, the cards to choose from are what can be clicked. Only moves in view.legal can
// be made.

import { ICON, picture } from "./saltroad_art.js";

const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const many = (n, what) => `${n} ${what}${n === 1 ? "" : "s"}`;
const pct = (p) => `${Math.round(100 * p)}%`;
const SHOWN = .005;                // odds below this aren't written on the cards
const ASKS = {                     // what a card asks: [the player to act, about anyone else]
  look: ["Take one of these. The others are discarded.", "is choosing one of the next cards"],
  stow: ["Choose a card to put on top of your deck.", "is putting a card back on the deck"],
  sweep: ["Choose a card to remove from the game.", "may remove cards from the game"],
  trade: ["Choose a Sand, Trinket or Idol to trade up.", "may trade a card up"],
  recover: ["Take a card back from your discard pile.", "is taking a card back"],
};
const CHOICE = { look: "Take", stow: "Put on deck", sweep: "Remove", trade: "Trade", recover: "Take back" };

const counted = (pile) => [...new Set(pile)].map((k) => [k, pile.filter((x) => x === k).length]);

// ------------------------------------------------------------------ cards
const hint = (c) => `${c.name}${c.cost ? ` (${c.cost} salt)` : ""}: ${c.text}`;
function mini(ctx, k, n = 1) {
  const c = ctx.cards[k];
  return `<span class="sr-mini" title="${esc(hint(c))}">${picture(k)}<span>${esc(c.name)}</span>${n > 1 ? `<b>${n}</b>` : ""}</span>`;
}
const minis = (ctx, pile) => counted(pile).map(([k, n]) => mini(ctx, k, n)).join("");

// Full size. act: the move that a click makes; odds: chance that the bot does it.
function card(ctx, k, { act = null, odds, next = false, off = false, foot = "", verb = "", extra = "", ref = "" } = {}) {
  const c = ctx.cards[k];
  const short = c.salt ? `${c.salt} salt` : c.prestige ? `${c.prestige} prestige` : "";
  const inside = `${picture(k)}<span class="sr-name">${esc(c.name)}</span>${short ? `<span class="sr-short">${short}</span>` : ""}<span class="sr-text">${esc(c.text)}</span>${odds >= SHOWN ? `<b class="sr-odds">${pct(odds)}</b>` : ""}${extra}`;
  const cls = `sr-card sr-t-${c.type}${act ? " sr-can" : ""}${next ? " sr-next" : ""}${off ? " sr-dim" : ""}`;
  const face = act ? `<button type="button" class="sr-face" data-act="${act.index}" aria-label="${esc(`${verb} ${hint(c)}`)}">${inside}</button>` : `<div class="sr-face">${inside}</div>`;
  return `<div class="${cls}"${ref}>${face}${foot}</div>`;
}

// ------------------------------------------------------------------ the market
function marketHtml(s) {
  const { ctx, view, legal } = s;
  const buying = legal.some((m) => m.kind === "buy") || (!s.play && view.phase === "market");
  const tile = (m) => {
    const act = legal.find((x) => x.kind === "buy" && x.card === m.card), base = ctx.cards[m.card].cost;
    const price = `<span class="sr-price${m.cost < base ? " sr-cheap" : ""}" title="Price in salt">${m.cost}</span><span class="sr-left">${m.left ? `${m.left} left` : "sold out"}</span>`;
    return card(ctx, m.card, { act, verb: "Buy", extra: price, off: !m.left || (buying && !act && s.play), odds: s.odds("buy", m.card), next: s.next("buy", m.card) });
  };
  const basic = view.market.filter((m) => ctx.cards[m.card].type !== "company"), company = view.market.filter((m) => ctx.cards[m.card].type === "company");
  company.sort((a, b) => ctx.cards[a.card].cost - ctx.cards[b.card].cost || a.card - b.card);
  return `<section class="sr-market" aria-label="The market"><div class="sr-basic">${basic.map(tile).join("")}</div><div class="sr-company">${company.map(tile).join("")}</div></section>`;
}

// ------------------------------------------------------------------ a seat's strip
function dayWords(ctx, d) {
  const part = (what, pile) => (pile.length ? `<span class="sr-did"><em>${what}</em>${minis(ctx, pile)}</span>` : "");
  return part("Played", d.played) + part("Bought", d.bought) + part("Got", d.got) + part("Removed", d.removed) + part("Lost", d.lost);
}
function seatHtml(s, p, { mine }) {
  const { ctx, view } = s, q = view.seats[p], acting = view.to_act.includes(p);
  const own = `<details class="sr-pile" data-pile="all${p}"><summary>${many(q.all.length, "card")}</summary><div class="sr-pop">${minis(ctx, q.all)}</div></details>`;
  const spent = `<details class="sr-pile" data-pile="discard${p}"><summary>${q.discard.length} discarded</summary><div class="sr-pop">${minis(ctx, q.discard) || "Nothing yet"}</div></details>`;
  const top = q.top.length ? `, ${esc(ctx.cards[q.top[0]].name)} on top` : "";
  return `<section class="sr-seat sr-p${p}${acting ? " sr-acting" : ""}" aria-label="${esc(ctx.seats[p].name)}">
    <h3><i></i>${esc(ctx.seats[p].name)}</h3><span class="sr-prestige" title="Prestige so far">${ICON.star}${q.prestige}</span>
    ${own}${spent}<span class="sr-stat">${q.deck} in deck${top}</span>${mine ? "" : `<span class="sr-stat">${q.hand_size} in hand</span>`}
    ${q.shaded ? `<span class="sr-stat sr-warn">1 daylight less next day</span>` : ""}
    ${mine ? "" : `<span class="sr-stat">Saddlebag: ${q.bag.length ? minis(ctx, q.bag) : "empty"}</span><div class="sr-day">${dayWords(ctx, q.day)}</div>`}
  </section>`;
}

// ------------------------------------------------------------------ the middle: whose day, and what now
function nowHtml(s) {
  const { ctx, view, legal } = s, done = legal.find((m) => m.kind === "done");
  if (view.over) {
    const w = view.leader;
    return `<div class="sr-now"><p class="sr-ask">${ctx.seats[w].name === "You" ? "You win" : `${esc(ctx.seats[w].name)} wins`} with ${view.seats[w].prestige} prestige to ${view.seats[1 - w].prestige}.</p></div>`;
  }
  const p = view.to_act[0], who = esc(ctx.seats[p].name), mine = legal.length > 0, road = view.phase === "road", ask = ASKS[view.phase];
  let words, label = "";
  if (!mine) {
    words = view.phase === "market" ? `${who} is at the market.` : road ? `${who} is on the road.` : `${who} ${ask[1]}.`;
    if (s.play && !s.spectator) words = `Waiting. ${words}`;
  } else if (road) {
    const can = legal.some((m) => m.kind === "play");
    words = can ? "Your day: play company, then go to the market." : view.light ? "No company to play." : "Your daylight is used up.";
    if (view.room) words += ` You may pack ${view.room > 1 ? `${view.room} cards` : "a card"} for tomorrow.`;
    label = `Go to the market with ${view.salt + view.goods} salt`;
  } else if (view.phase === "market") {
    [words, label] = ["Buy what you can pay for.", "End the day"];
  } else {
    words = ask[0];
    label = view.phase === "sweep" ? "Remove no more" : "Trade nothing";
  }
  const doneOdds = s.odds("done"), doneName = { road: "Go to the market", market: "End the day", sweep: "Remove no more", trade: "Trade nothing" }[view.phase];
  const button = done ? `<button type="button" class="sr-go" data-act="${done.index}">${label}</button>`
    : !s.play && doneName && (doneOdds >= SHOWN || s.next("done")) ? `<span class="sr-go sr-still${s.next("done") ? " sr-next" : ""}">${doneName}${doneOdds >= SHOWN ? ` <b>${pct(doneOdds)}</b>` : ""}</span>` : "";
  const light = Array.from({ length: Math.max(2, view.light) }, (_, i) => ICON.sun(i >= view.light)).join("");
  const played = view.seats[p].played;
  const from = view.phase === "look" ? view.look : view.phase === "recover" ? view.seats[p].discard : [];
  const choices = from.length ? `<div class="sr-choices">${counted(from).map(([k, n]) => card(ctx, k, { act: legal.find((m) => m.kind === "choose" && m.card === k), verb: CHOICE[view.phase],
    odds: s.odds("choose", k), next: s.next("choose", k), extra: n > 1 ? `<span class="sr-left">${n} of them</span>` : "" })).join("")}</div>` : "";
  return `<div class="sr-now${mine ? " sr-yours" : ""}">
    <p class="sr-date"><b>Day ${view.day}</b> of ${ctx.days}</p>
    <span class="sr-light" role="img" aria-label="${view.light} daylight left" title="Daylight: one for each company card you play">${light}</span>
    <span class="sr-salt" title="Salt earned today${view.goods ? ", and the goods in hand" : ""}">${ICON.salt}<b>${view.salt}</b>${view.goods ? `<small>+${view.goods} in hand</small>` : ""}</span>
    <p class="sr-ask" aria-live="polite">${words}</p>${button}
    ${played.length ? `<div class="sr-day"><span class="sr-did"><em>Played today</em>${minis(ctx, played)}</span></div>` : ""}</div>${choices}`;
}

// ------------------------------------------------------------------ the hand and the saddlebag
function handHtml(s, p) {
  const { ctx, view, legal } = s, q = view.seats[p], acting = view.to_act[0] === p;
  const inHand = ["stow", "sweep", "trade"].includes(view.phase);
  const list = q.hand ? counted(q.hand) : [];
  const cards = list.flatMap(([k, n]) => Array.from({ length: n }, (_, i) => {
    const act = acting && legal.find((m) => m.card === k && (m.kind === "play" || (m.kind === "choose" && inHand)));
    const pack = acting && legal.find((m) => m.kind === "pack" && m.card === k);
    const first = i === 0 && acting, kind = inHand ? "choose" : "play";
    const packOdds = first ? s.odds("pack", k) : 0, packNext = first && s.next("pack", k);
    const foot = pack ? `<button type="button" class="sr-pack" data-act="${pack.index}" aria-label="Pack ${esc(ctx.cards[k].name)} for tomorrow">Pack</button>`
      : packOdds >= SHOWN || packNext ? `<span class="sr-pack${packNext ? " sr-next" : ""}">Pack${packOdds >= SHOWN ? ` ${pct(packOdds)}` : ""}</span>` : "";
    return card(ctx, k, { act, foot, verb: inHand ? CHOICE[view.phase] : "Play", odds: first ? s.odds(kind, k) : 0, next: first && s.next(kind, k), off: s.play && acting && legal.length > 0 && !act && inHand });
  }));
  const unseen = q.hand ? "" : `<p class="sr-empty">${many(q.hand_size, "card")} in hand</p>`;
  const bag = q.bag.map((k) => card(ctx, k)).join("") || `<p class="sr-empty">Empty${acting && view.room ? ". A card you pack is in your hand again tomorrow." : ""}</p>`;
  return `<div class="sr-hold"><section class="sr-bag" aria-label="Saddlebag"><h4>Saddlebag</h4><div class="sr-cards">${bag}</div></section>
    <section class="sr-hand" aria-label="Hand"><h4>Hand</h4><div class="sr-cards">${cards.join("") || unseen || `<p class="sr-empty">No cards in hand</p>`}</div></section></div>`;
}

// ------------------------------------------------------------------ drawing
function draw(box, s) {
  const { view } = s, me = s.me, demo = s.opts.demo;
  const root = document.createElement("div");
  root.className = `game-saltroad sr${demo ? " sr-demo" : ""}${view.phase === "market" ? " sr-buying" : ""}`;
  root.innerHTML = `<div class="sr-table">${seatHtml(s, 1 - me, { mine: false })}${marketHtml(s)}${nowHtml(s)}${handHtml(s, me)}${seatHtml(s, me, { mine: true })}</div>`;
  const old = box.querySelector(":scope > .game-saltroad");
  const scroll = old?.scrollTop || 0, open = [...(old?.querySelectorAll("details[open]") || [])].map((d) => d.dataset.pile);
  const hadFocus = old?.contains(document.activeElement);
  if (old) old.replaceWith(root); else box.replaceChildren(root);
  open.forEach((x) => root.querySelector(`[data-pile="${x}"]`)?.setAttribute("open", ""));
  root.scrollTop = scroll;
  if (hadFocus) root.querySelector("[data-act]")?.focus({ preventScroll: true });
  root.addEventListener("click", (e) => {
    const pile = e.target.closest(".sr-pile");
    root.querySelectorAll(".sr-pile[open]").forEach((d) => { if (d !== pile) d.open = false; });
    const b = e.target.closest("[data-act]");
    if (!b || !s.onAct) return;
    const go = s.onAct;
    s.onAct = null;                  // one move at a time; the next view brings it back
    root.classList.add("sr-sent");
    go(+b.dataset.act);
  });
  root.addEventListener("keydown", (e) => {
    const open = root.querySelector(".sr-pile[open]");
    if (e.key === "Escape" && open) { open.open = false; open.firstElementChild.focus(); e.stopPropagation(); }
  });
}

function table(view, ctx, opts, more) {
  const [, next] = more.play || (opts.demo && !opts.demo.reveal) ? [] : Object.entries(view.next || {})[0] || [];
  const moves = (opts.demo?.odds || opts.odds || []).find((r) => r.seat === view.to_act[0])?.moves || [];
  const is = (m, kind, card) => m?.kind === kind && (card === undefined || m.card === card);
  return { view, ctx, opts, ...more, next: (kind, card) => is(next, kind, card), odds: (kind, card) => moves.find((m) => is(m, kind, card))?.p || 0 };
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
