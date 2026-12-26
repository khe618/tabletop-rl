// Dominion: the table for replays (render) and play (renderPlay). The views come from
// tabletop_rl/games/dominion/plugin.py; ctx.cards says what every kind of card is. The
// pictures are in dominion_art.js.
//
// Whatever can be done now has a gold edge and is done with a click: play or choose a card of
// the hand, buy or gain one from the supply, or choose among cards that were turned up. The
// button in the middle ends the phase or chooses nothing. Only moves in view.legal can be made.
//
// What happened between two tables is shown by dominion_motion.js, the others' turns one step at
// a time (film.js).

import { ICON, picture } from "./dominion_art.js";
import { motion, SOUNDS } from "./dominion_motion.js";
import { makeFilm } from "./film.js";
import { clear, places } from "./motion.js";
import { sound } from "./sound.js";

export { SOUNDS };

const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const many = (n, what) => `${n} ${what}${n === 1 ? "" : "s"}`;
const pct = (p) => `${Math.round(100 * p)}%`;
const SHOWN = .005;                // odds below this aren't written on the cards
// Where a phase's cards are to be found, if not in the hand.
const FROM = { gain: "supply", minegain: "supply", artisangain: "supply", harbinger: "discard", vassal: "look", bandit: "look", library: "look", sentrytrash: "look", sentrydiscard: "look", sentryorder: "look" };
const ASKS = {                     // what a card asks of you
  cellar: () => "Discard as many cards as you like. You will draw that many.",
  chapel: (v) => `Trash up to ${v.left} ${v.left < 4 ? "more" : v.left === 1 ? "card" : "cards"} from your hand.`,
  react: (v, ctx) => `${ctx.cards[v.attack].name}! Show your Moat to stay out of it?`,
  harbinger: () => "You can put a card from your discard pile on top of your deck.",
  vassal: () => "You turned up an action. Play it?",
  gain: (v) => `Gain a card that costs ${v.limit} or less.`,
  bureaucrat: () => "Bureaucrat! Put a victory card from your hand on your deck.",
  militia: (v) => `Militia! Discard ${many(v.left, "card")}.`,
  moneylender: () => "Trash a Copper for 3 coins?",
  poacher: (v) => `Discard ${many(v.left, "card")}, for the empty piles.`,
  remodel: () => "Trash a card, to gain one that costs up to 2 more.",
  throne: () => "Choose an action to play twice.",
  bandit: () => "Bandit! Choose which treasure to lose.",
  library: () => "You drew an action. Keep it, or set it aside?",
  mine: () => "Trash a treasure, to gain one that costs up to 3 more.",
  minegain: (v) => `Gain a treasure that costs ${v.limit} or less into your hand.`,
  sentrytrash: () => "Trash any of these.",
  sentrydiscard: () => "Discard any of these.",
  sentryorder: () => "Which one goes on top of your deck?",
  artisangain: () => "Gain a card that costs 5 or less into your hand.",
  artisanput: () => "Put a card from your hand on your deck.",
};

const counted = (pile) => [...new Set(pile)].map((k) => [k, pile.filter((x) => x === k).length]);

// A player's name, with the seat if somebody else has the same.
const nameOf = (ctx, p) => { const { name, label } = ctx.seats[p]; return ctx.seats.some((x, q) => q !== p && x.name === name) ? `${name} (${label})` : name; };

// ------------------------------------------------------------------ cards
const kind = (c) => (c.attack ? "attack" : c.type);
const hint = (c) => `${c.name} (costs ${c.cost}): ${c.text}`;
function mini(ctx, k, n = 1) {
  const c = ctx.cards[k];
  return `<span class="do-mini do-t-${kind(c)}" title="${esc(hint(c))}">${picture(k)}<span>${esc(c.name)}</span>${n > 1 ? `<b>${n}</b>` : ""}</span>`;
}
const minis = (ctx, pile) => counted(pile).map(([k, n]) => mini(ctx, k, n)).join("");

// Full size. act: the move that a click makes; odds: chance that the bot does it.
function card(ctx, k, { act = null, odds = 0, next = false, off = false, extra = "", at = "" } = {}) {
  const c = ctx.cards[k];
  const inside = `${picture(k)}<span class="do-name">${esc(c.name)}</span><span class="do-text">${esc(c.text)}</span><span class="do-price" title="Cost">${c.cost}</span>${odds >= SHOWN ? `<b class="do-odds">${pct(odds)}</b>` : ""}${extra}`;
  const face = act ? `<button type="button" class="do-face" data-act="${act.index}" aria-label="${esc(`${act.label}. ${c.text}`)}">${inside}</button>` : `<div class="do-face">${inside}</div>`;
  return `<div class="do-card do-t-${kind(c)}${act ? " do-can" : ""}${next ? " do-next" : ""}${off ? " do-dim" : ""}"${at && ` data-at="${at}"`}>${face}</div>`;
}

// ------------------------------------------------------------------ the supply
function supplyHtml(s) {
  const { ctx, view, legal } = s, choosing = FROM[view.phase] === "supply";
  const what = choosing ? "choose" : "buy";
  const picking = s.play && (choosing || view.phase === "buy") && legal.length > 0;
  const tile = (m) => {
    const act = legal.find((x) => x.card === m.card && x.kind === what);
    const live = choosing || view.phase === "buy";
    return card(ctx, m.card, { act, at: `supply-${m.card}`, off: !m.left || (picking && !act), odds: live ? s.odds(what, m.card) : 0, next: live && s.next(what, m.card), extra: `<span class="do-left${m.left ? "" : " do-out"}" title="Cards left">${m.left}</span>` });
  };
  const basic = view.supply.filter((m) => m.card < ctx.basic), kingdom = view.supply.filter((m) => m.card >= ctx.basic);
  kingdom.sort((a, b) => ctx.cards[a.card].cost - ctx.cards[b.card].cost || a.card - b.card);
  return `<section class="do-supply" aria-label="The supply"><div class="do-basic">${basic.map(tile).join("")}</div><div class="do-kingdom">${kingdom.map(tile).join("")}</div></section>`;
}

// ------------------------------------------------------------------ a player's strip
function seatHtml(s, p, { mine }) {
  const { ctx, view } = s, q = view.seats[p], acting = view.to_act.includes(p);
  const pile = (key, name, cards, more = "") => `<details class="do-pile" data-at="${key}-${p}" data-pile="${key}${p}"><summary>${name}</summary><div class="do-pop">${minis(ctx, cards) || (more ? "" : "Nothing yet")}${more}</div></details>`;
  const discards = q.discard.length + q.unseen;
  const top = q.top.length && q.top[0] != null ? `, ${esc(ctx.cards[q.top[0]].name)} on top` : "";
  const part = (what, cards) => (cards.length ? `<span class="do-did"><em>${what}</em>${minis(ctx, cards)}</span>` : "");
  const did = part("Played", q.did.played) + part("Bought", q.did.bought) + part("Gained", q.did.gained) + part("Trashed", q.did.trashed);
  return `<section data-at="seat-${p}" class="do-seat do-p${p}${acting ? " do-acting" : ""}" aria-label="${esc(nameOf(ctx, p))}">
    <h3><i></i>${esc(nameOf(ctx, p))}</h3><span class="do-points" data-at="points-${p}" title="Points so far">${ICON.shield}${q.points}</span>
    ${pile("all", `${many(q.all.length, "card")} in all`, q.all)}<span class="do-stat" data-at="deck-${p}">${q.deck} in deck${top}</span>
    ${pile("discard", `${discards} discarded`, q.discard, q.unseen ? `<span>${many(q.unseen, "card")} nobody else saw</span>` : "")}
    ${mine ? "" : `<span class="do-stat">${q.hand_size} in hand</span>`}
    ${mine ? pile("trash", `Trash: ${view.trash.length}`, view.trash) : `<div class="do-day">${did}</div>`}
  </section>`;
}

// ------------------------------------------------------------------ the middle: whose turn, and what now
const told = ({ ctx, view }) => view.events.map((e) => esc(e.replace(/^P([1-4])\b/, (_, p) => nameOf(ctx, p - 1)))).join(". ") + ".";
function onTable({ ctx, view }) {
  const { played, aside } = view.seats[view.turn];
  if (!played.length && !aside.length) return "";
  return `<div class="do-day"><span class="do-did" data-at="table"><em>On the table</em>${minis(ctx, played)}</span>${aside.length ? `<span class="do-did"><em>Set aside</em>${minis(ctx, aside)}</span>` : ""}</div>`;
}
function nowHtml(s) {
  const { ctx, view, legal } = s, done = legal.find((m) => m.kind === "done");
  if (view.over) {
    const won = view.winners, best = view.seats[won[0]], rest = view.seats.filter((_, p) => !won.includes(p)).map((q) => q.points);
    const names = won.map((p) => esc(nameOf(ctx, p))), next = Math.max(...rest), all = won.length === view.seats.length;
    const words = won.length > 1 ? `${all && won.length === 2 ? "A draw" : `${names.slice(0, -1).join(", ")} and ${names.at(-1)} share the win`}, with ${many(best.points, "point")} each.`
      : `${names[0] === "You" ? "You win" : `${names[0]} wins`} with ${many(best.points, "point")} to ${next}${rest.length > 1 ? " for the next best" : ""}${best.points === next ? ", after fewer turns" : ""}.`;
    return `<div class="do-now"><p class="do-ask">${words}</p></div>`;
  }
  if (s.told) return `<div class="do-now do-told"><p class="do-date">Turn <b>${view.round}</b></p><p class="do-ask" aria-live="polite">${told(s)}</p><button type="button" class="do-go" data-skip>Skip ahead</button>${onTable(s)}</div>`;
  const p = view.to_act[0], who = esc(nameOf(ctx, p)), mine = legal.length > 0;   // a replay talks to "You" as the game did
  let words;
  if (!mine && !(who === "You" && !s.play)) words = `${s.play && !s.spectator ? "Waiting. " : ""}${who} ${s.doing()}.`;
  else if (view.phase === "action") words = "Your turn: play an action, or go on to buy.";
  else if (view.phase === "buy") words = view.buys > 1 ? `Buy up to ${view.buys} cards.` : "Buy a card.";
  else words = ASKS[view.phase](view, ctx);
  const odds = s.odds("done"), next = s.next("done");
  const button = done ? `<button type="button" class="do-go" data-act="${done.index}">${view.phase === "action" ? `Buy with ${many(view.coins + view.treasure, "coin")}` : esc(done.label)}</button>`
    : !s.play && (odds >= SHOWN || next) ? `<span class="do-go do-still${next ? " do-next" : ""}">${esc(s.label("done"))}${odds >= SHOWN ? ` <b>${pct(odds)}</b>` : ""}</span>` : "";
  const from = view.phase === "harbinger" ? view.seats[p].discard : view.look;
  const choices = ["look", "discard"].includes(FROM[view.phase]) && from.length ? `<div class="do-choices">${counted(from).map(([k, n]) => card(ctx, k, { act: legal.find((m) => m.kind === "choose" && m.card === k),
    odds: s.odds("choose", k), next: s.next("choose", k), extra: n > 1 ? `<span class="do-left">${n}</span>` : "" })).join("")}</div>` : "";
  return `<div class="do-now${mine ? " do-yours" : ""}">
    <p class="do-date">Turn <b>${view.round}</b></p>
    <span class="do-have" title="Actions, buys and coins of the player whose turn it is"><span><b>${view.actions}</b> ${view.actions === 1 ? "action" : "actions"}</span><span><b>${view.buys}</b> ${view.buys === 1 ? "buy" : "buys"}</span><span>${ICON.coin}<b>${view.coins}</b>${view.treasure ? `<small>+${view.treasure} in hand</small>` : ""}</span></span>
    <p class="do-ask" aria-live="polite">${words}</p>${button}
    ${onTable(s)}</div>${choices}`;
}

// ------------------------------------------------------------------ the hand
function handHtml(s, p) {
  const { ctx, view, legal } = s, q = view.seats[p], acting = view.to_act[0] === p;
  const what = view.phase === "action" ? "play" : view.phase === "buy" || FROM[view.phase] ? null : "choose";
  const cards = (q.hand ? counted(q.hand) : []).flatMap(([k, n]) => Array.from({ length: n }, (_, i) => {
    const act = acting && what && legal.find((m) => m.card === k && m.kind === what), first = i === 0 && acting && what;
    return card(ctx, k, { act, at: `hand-${k}-${i}`, odds: first ? s.odds(what, k) : 0, next: first && s.next(what, k), off: s.play && acting && legal.length > 0 && what === "choose" && !act });
  }));
  const none = q.hand ? "No cards in hand" : `${many(q.hand_size, "card")} in hand`;
  return `<section class="do-hand" data-at="hand" aria-label="Hand"><div class="do-cards">${cards.join("") || `<p class="do-empty">${none}</p>`}</div></section>`;
}

// ------------------------------------------------------------------ drawing
function draw(box, s) {
  const { view } = s, me = s.me, demo = s.opts.demo;
  const others = view.seats.slice(1).map((_, i) => (me + 1 + i) % view.seats.length);      // in turn order
  const root = document.createElement("div");
  root.className = `game-dominion do${demo ? " do-demo" : ""}${view.phase === "buy" || FROM[view.phase] === "supply" ? " do-buying" : ""}`;
  root.innerHTML = `<div class="do-table"><div class="do-others do-of${others.length}">${others.map((p) => seatHtml(s, p, { mine: false })).join("")}</div>${supplyHtml(s)}${nowHtml(s)}${handHtml(s, me)}${seatHtml(s, me, { mine: true })}</div>`;
  const old = box.querySelector(":scope > .game-dominion");
  const scroll = old?.scrollTop || 0, open = [...(old?.querySelectorAll("details[open]") || [])].map((d) => d.dataset.pile);
  const hadFocus = old?.contains(document.activeElement);
  if (old) old.replaceWith(root); else box.replaceChildren(root);
  open.forEach((x) => root.querySelector(`[data-pile="${x}"]`)?.setAttribute("open", ""));
  root.scrollTop = scroll;
  if (hadFocus) root.querySelector("[data-act]")?.focus({ preventScroll: true });
  root.addEventListener("click", (e) => {
    const pile = e.target.closest(".do-pile");
    root.querySelectorAll(".do-pile[open]").forEach((d) => { if (d !== pile) d.open = false; });
    if (e.target.closest("[data-skip]")) { reel.skip(); return; }
    const b = e.target.closest("[data-act]");
    if (!b || !s.onAct) return;
    const go = s.onAct;
    s.onAct = null;                  // one move at a time; the next view brings it back
    root.classList.add("do-sent");
    go(+b.dataset.act);
  });
  root.addEventListener("keydown", (e) => {
    const open = root.querySelector(".do-pile[open]");
    if (e.key === "Escape" && open) { open.open = false; open.firstElementChild.focus(); e.stopPropagation(); }
  });
}

function table(view, ctx, opts, more) {
  const [, next] = more.play || (opts.demo && !opts.demo.reveal) ? [] : Object.entries(view.next || {})[0] || [];
  const moves = (opts.demo?.odds || opts.odds || []).find((r) => r.seat === view.to_act[0])?.moves || [];
  const is = (m, kind, card) => m?.kind === kind && (card === undefined || m.card === card);
  const label = (kind) => [next, ...moves].find((m) => is(m, kind))?.label || "";
  const doing = () => view.title.split(/ · P\d /)[1] || "decides";
  return { view, ctx, opts, ...more, label, doing, next: (kind, card) => is(next, kind, card), odds: (kind, card) => moves.find((m) => is(m, kind, card))?.p || 0 };
}

const tableOf = (box) => box.querySelector(":scope > .game-dominion");
let shown = null;      // {box, view, ctx}: the last table of a replay

// opts: {seat, odds, final} from the replay viewer, {demo: {odds, reveal}} from the home page.
export function render(box, view, ctx, opts = {}) {
  reel.stop();
  const me = opts.demo ? 0 : opts.seat ?? 0;
  const from = !opts.demo && shown?.box === box && shown.ctx === ctx && view.step === shown.view.step + 1 && tableOf(box) ? shown.view : null;
  const was = from && places(tableOf(box));
  clear(box);
  draw(box, table(view, ctx, opts, { play: false, spectator: true, me, legal: [], onAct: null }));
  shown = { box, view, ctx };
  if (from) motion(from, view, was, tableOf(box), { ctx, me, held: (k) => card(ctx, k), quick: true });
}

let waited = false;
const own = (view, opts) => opts.seat != null && view.happened[0]?.[1] === opts.seat;
const reel = makeFilm({
  cls: "game-dominion",
  news: (view) => view.events.length > 0,
  read: (view, opts) => (own(view, opts) ? 0 : Math.min(2600, 700 + 11 * view.events.join(" ").length)),
  draw(box, view, ctx, opts, from, told) {
    const spectator = opts.seat == null, me = opts.seat ?? 0, was = from && places(tableOf(box));
    const legal = opts.locked || spectator ? [] : view.legal || [];
    draw(box, table(view, ctx, opts, { play: true, told, spectator, me, legal, onAct: opts.onAct }));
    if (waited && !told && legal.length) sound("turn");
    waited = told;
    return from ? motion(from, view, was, tableOf(box), { ctx, me, spectator, held: (k) => card(ctx, k) }) : 0;
  },
});
export const whenIdle = () => reel.idle();

// seat null: a spectator.
export function renderPlay(box, view, ctx, opts = {}) {
  shown = null;
  reel.play(box, view, ctx, opts);
}
