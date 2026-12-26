// Wingspan's table, for replays and play mode (contract: tabletop_rl/ui/plugins.py;
// what a view holds: tabletop_rl/games/wingspan/replay_plugin.py).
//
//   render(container, view, ctx, {seat, final})          a replay step
//   render(container, view, ctx, {demo: {odds, reveal}}) the same on the home page: only the mats
//                                                        and the question, with the bot's odds
//   renderPlay(container, view, ctx, {seat, onAct, onUndo, locked, history, steps})
//   whenIdle()                                           what happened has been shown
//
// Wide: your mat with the opponents' above it, the question and your hand below,
// and goals, birdfeeder, tray and bonus cards beside it. Narrow: one of four tabs
// at a time over the question, opening on the tab where the answer is.
//
// The current question (view.ask) lists its answers by name. An answer that is a
// thing on the table (a place, a die, a card) is chosen by clicking the thing;
// the rest are buttons beside the question. Setup and "which bird, where" are asked
// as one and sent together (onAct's `then`).
//
// All drawings are our own: a painting of each bird, or a plain silhouette by kind
// of bird, as wide as its wingspan says, for one that has none.

import { esc } from "../common.js";
import { clear, motion, places } from "./wingspan_motion.js";
import { sound } from "./sound.js";

export const SOUNDS = ["card", "tuck", "place", "egg", "eggOff", "food", "spend", "dice", "power", "row", "turn", "round", "won", "lost",
  // a bird comes into play: a call by its kind (`shapeOf`)
  "songbird", "hummingbird", "woodpecker", "owl", "raptor", "duck", "wader", "seabird", "swallow", "gamebird"];

const HABITATS = ["forest", "grassland", "wetland"];
const FOODS = ["invertebrate", "seed", "fish", "fruit", "rodent"];
const EGG_COST = [0, 1, 1, 2, 2];
const ROW_ACTION = { forest: "gain_food", grassland: "lay_eggs", wetland: "draw_cards" };
const NARROW = 760, LOW = 450;

const ui = {
  container: null, view: null, ctx: null, prev: null,
  mode: "replay",
  seat: 0,          // whose place at the table this is
  big: null,        // the seat whose mat is the large one (null: your own)
  tab: "mat",       // narrow layout
  look: null,       // the opponent on its second tab
  asked: "",        // the question on screen, to tell a new one from a redraw
  picked: null,     // the bird about to be played
  setup: null,      // {birds, foods, bonus}: chosen so far
  sent: false,
  onAct: null, onUndo: null, locked: true, history: [],
  told: null,       // the step being shown, while others' moves are (see "the film")
  demo: null,       // {odds, reveal}, on the home page
};

// ------------------------------------------------------------------ drawings
const SHAPES = {
  songbird: `<path d="M3 27 17 20C22 11 32 7 41 9c4-5 13-4 14 3l6 2-6 2c0 10-9 16-20 15-8 0-14-3-18-6L5 31z"/><path d="M33 30v7M39 30v7" class="leg"/>`,
  duck: `<path d="M4 22c6-1 10-4 22-3 9 1 13-1 13-6-1-9 12-11 14-2l8 3-8 3c-1 4 0 7-4 11-6 7-31 8-39 1-3-2-5-4-6-7z"/>`,
  wader: `<path d="M7 21c7-8 19-10 27-6 5-2 1-8 5-12 3-3 8-2 10 1l13 2-13 2c-6 0-2 7-7 13-7 7-20 7-35 0z"/><path d="M26 24v14M32 23v15" class="leg"/>`,
  raptor: `<path d="M32 12c4-6 17-8 30-1-8 1-11 5-18 6-4 0-6 3-7 6l4 10-9-4-9 4 4-10c-1-3-3-6-7-6-7-1-10-5-18-6 13-7 26-5 30 1z"/>`,
  owl: `<path fill-rule="evenodd" d="M19 4l8 4h10l8-4c5 12 4 26-7 33H26C15 30 14 16 19 4zm7 8a4 4 0 100 8 4 4 0 000-8zm12 0a4 4 0 100 8 4 4 0 000-8zm-6 7l-3 4h6z"/>`,
  hummingbird: `<path d="M2 13l19 2c2-5 9-5 11 0C37 5 46 1 58 2c-4 9-11 15-19 18 0 7 6 11 12 17-11-1-20-7-23-16l-7-3z"/>`,
  woodpecker: `<path d="M46 1h8v38h-8z" class="trunk"/><path d="M22 39l6-13c-5-8-3-16 3-19-1-4 4-5 6-2l9 4-8 2c4 7 2 16-5 19z"/>`,
  seabird: `<path d="M2 11c11-7 21-3 29 6 7-9 19-13 31-8-10 2-18 7-24 13l8 5-12-1c-5 0-8-2-9-5C18 14 11 11 2 11z"/>`,
  swallow: `<path d="M3 5c12 2 22 6 29 11 8-5 18-9 30-9-10 4-19 10-25 16l5 15-9-10-11 9 6-14C20 14 11 9 3 5z"/>`,
  gamebird: `<path d="M5 17c6-6 20-7 31-2 1-6 5-9 9-8l3-6c2 4 1 6 0 9l7 3-6 2c0 10-8 17-20 17C16 32 8 26 5 17z"/><path d="M26 31v7M32 31v7" class="leg"/>`,
};
const KIND = [
  ["owl", /\bOwl$/], ["hummingbird", /Hummingbird$/], ["woodpecker", /Woodpecker|Flicker|Sapsucker|Nuthatch/],
  ["raptor", /Hawk$|Eagle|Vulture|Condor|Kite|Harrier|Osprey|Falcon|Kestrel/],
  ["swallow", /Swallow|Swift|Martin|Nighthawk/], ["seabird", /Gull|Tern|Skimmer|Pelican|Puffin|Kingfisher/],
  ["duck", /Duck|Merganser|Mallard|Goose|Brant|Swan|Loon|Grebe|Canvasback|Goldeneye|Shoveler|Coot|Gallinule|Cormorant|Anhinga/],
  ["wader", /Heron|Egret|Crane|Stork|Ibis|Spoonbill|Bittern|Stilt|Avocet|Willet|Sandpiper|Snipe|Woodcock|Oystercatcher|Rail$|Killdeer/],
  ["gamebird", /Quail|Turkey|Chicken|Bobwhite|Roadrunner/],
];
const shapeOf = (name) => (/Nighthawk/.test(name) ? "swallow" : (KIND.find(([, re]) => re.test(name)) || ["songbird"])[0]);

const GLYPHS = {
  invertebrate: `<path d="M5 15c0-8 6-8 7-3s6 4 7-3" class="ln"/>`,
  seed: `<path d="M12 4c5 5 5 11 0 16-5-5-5-11 0-16z"/><path d="M12 9v8" class="cut"/>`,
  fish: `<path d="M4 12c4-6 10-6 13-1l4-3v8l-4-3c-3 5-9 5-13-1z"/>`,
  fruit: `<circle cx="9" cy="15" r="4"/><circle cx="16" cy="14" r="4"/><path d="M9 11c0-4 3-6 6-6l1 5" class="ln thin"/>`,
  rodent: `<path d="M5 16c0-6 6-8 10-6 0-4 5-3 4 1l2 3c-2 3-5 3-8 3H7c-1 0-2 0-2-1z"/><path d="M6 16c-3 0-3-4-2-6" class="ln thin"/>`,
};
const NESTS = {
  // eggs on a flat shelf up a post
  platform: `<path class="in" d="M8.300 1.500c2 0 3.200 2.800 3.200 5.200a3.200 3.200 0 01-6.400 0c0-2.400 1.200-5.200 3.200-5.200zM15.700 1.500c2 0 3.200 2.800 3.200 5.200a3.200 3.200 0 01-6.400 0c0-2.400 1.200-5.200 3.200-5.200z"/><path d="M1 9h22v4H1zM10 13h4v10h-4z"/><path class="ln thin" d="M4 13l7 7M20 13l-7 7"/>`,
  // a round cup with eggs in it
  bowl: `<path class="in" d="M8.300 5.500c2 0 3.200 2.800 3.200 5H5c0-2.200 1.300-5 3.300-5zM15.700 5.500c2 0 3.300 2.800 3.300 5h-6.500c0-2.200 1.200-5 3.200-5z"/><path d="M1 10.500h22C23 17.500 18.500 22 12 22S1 17.500 1 10.500z"/>`,
  // a hole in a trunk
  cavity: `<path fill-rule="evenodd" d="M5 1h14c-1 3-1 5-1 8 0 5 .500 9 2.500 14h-17C5.500 18 6 14 6 9c0-3 0-5-1-8zm7 5.500a4 5 0 100 10 4 5 0 000-10z"/>`,
  // eggs on bare earth between grass
  ground: `<path d="M1 17.500c4-3 18-3 22 0V22H1z"/><path class="in" d="M9 9c2 0 3.300 3 3.300 5.200a3.300 3.300 0 01-6.600 0C5.700 12 7 9 9 9zM16 9c2 0 3.300 3 3.300 5.200a3.300 3.300 0 01-6.600 0C12.700 12 14 9 16 9z"/><path class="ln thin" d="M3 17c0-5-.500-8-2-11M4 17c0-4 .500-7 2-10M21.500 17c0-4 0-7 1.500-10"/>`,
  star: `<path d="M12 1l3.200 7.300 7.900.800-5.900 5.300 1.700 7.800L12 18.200l-6.900 4 1.700-7.800L.900 9.100l7.900-.800z"/>`,
  none: `<path class="ln" d="M7 12h10"/>`,
};
const EGG = "M8 1c3 0 6 6 6 10a6 6 0 01-12 0C2 7 5 1 8 1z";

const bird = (id) => ui.ctx.birds[id];
const foodIcon = (f, cls = "") => (f === "wild"
  ? `<svg class="fd wild ${cls}" viewBox="0 0 24 24" role="img" aria-label="any food">${FOODS.map((_, i) => {
    const at = (k) => { const t = (k / 5) * 2 * Math.PI - Math.PI / 2; return `${(12 + 12 * Math.cos(t)).toFixed(2)} ${(12 + 12 * Math.sin(t)).toFixed(2)}`; };
    return `<path class="f-${FOODS[i]}" d="M12 12L${at(i)}A12 12 0 0 1 ${at(i + 1)}z"/>`;
  }).join("")}</svg>`
  : `<svg class="fd f-${f} ${cls}" viewBox="0 0 24 24" role="img" aria-label="${f}"><circle cx="12" cy="12" r="12"/><g class="gl">${GLYPHS[f]}</g></svg>`);
const nestWords = (n) => (n === "none" ? "No nest" : `${n[0].toUpperCase()}${n.slice(1)} nest`);
const nestIcon = (n) => `<svg class="nest n-${n}" data-nest="${n}" viewBox="0 0 24 24" role="img" aria-label="${nestWords(n)}">${NESTS[n]}</svg>`;
const eggs = (n, room = n) => `<span class="eggs" role="img" aria-label="${n}${room > n ? ` of ${room}` : ""} eggs">${Array.from({ length: room }, (_, i) =>
  `<svg viewBox="0 0 16 18" class="${i < n ? "yes" : ""}"><path d="${EGG}"/></svg>`).join("")}</span>`;

// As wide as the wingspan says: 8 cm for a hummingbird, near 3 m for a condor, on
// a log scale (a true one would leave most birds a dot).
function picture(b) {
  if (b.art) return `<span class="art"><img src="${b.art}" alt="" draggable="false" decoding="async"></span>`;
  const w = b.wingspan || 60;
  const share = 0.34 + 0.66 * Math.min(1, Math.max(0, Math.log(w / 8) / Math.log(290 / 8)));
  return `<span class="sil" style="--w:${share.toFixed(3)}"><svg viewBox="0 0 64 40" aria-hidden="true">${SHAPES[shapeOf(b.name)]}</svg></span>`;
}

function costHtml(food) {
  if (food.any) return `<span class="cost" aria-label="one of">${food.any.map((f) => foodIcon(f)).join("<i>/</i>")}</span>`;
  const all = Object.entries(food.all).flatMap(([f, n]) => Array(n).fill(f));
  return `<span class="cost">${all.length ? all.map((f) => foodIcon(f)).join("") : "free"}</span>`;
}
const homes = (b) => `<span class="homes">${HABITATS.map((h) => `<i class="h-${h}${b.habitats.includes(h) ? " yes" : ""}"></i>`).join("")}</span>`;
const homesWords = (b) => b.habitats.join(", ");
const powerHtml = (b) => (b.power ? `<span class="pw p-${b.power.color}"><b>${b.power.when}</b> ${esc(b.power.text)}</span>` : `<span class="pw p-none">No power</span>`);

// ------------------------------------------------------------------ the question
const ask = () => ui.view.ask;
const mine = () => !ui.locked && !ui.sent && !!ask();
const option = (name) => ask()?.options.find((o) => o[1] === name);
const kept = () => !!ui.demo && !ui.demo.reveal;      // the bot is still choosing
const chosen = (name) => { const o = option(name); return !!o && !kept() && ask().chosen === o[0]; };
// On the home page: how often the bot in front gives this answer, on the thing itself.
function oddsHtml(name) {
  const o = ui.demo && asksMe() && option(name);
  const p = o && ui.demo.odds?.find((r) => r.seat === ui.seat)?.moves.find((m) => m.action === o[0])?.p;
  return p >= 0.005 ? `<i class="od">${p > 0.995 ? ">99" : Math.round(100 * p)}%</i>` : "";
}
// Attributes of a thing on the table that may be an answer.
function target(name) {
  if (!option(name)) return "";
  if (mine()) return ` data-act="${esc(name)}" role="button" tabindex="0"`;
  return chosen(name) ? " data-chosen" : "";
}
const isTurn = (a) => !!a && (a.kind === "turn" || a.kind === "play_another");
// The seat whose question this is sits at the table; in a replay another may be asked.
const asksMe = () => !!ask() && ask().seat === ui.seat;

function send(names) {
  const ids = names.map((n) => (typeof n === "number" ? n : option(n)?.[0] ?? ui.indexOf[n]));
  if (!ui.onAct || ids.some((i) => i === undefined)) return;
  ui.sent = true;
  ui.picked = null;
  const act = ui.onAct;
  draw();
  act(ids[0], ids.slice(1));
}

// ------------------------------------------------------------------ cards
// One bird on a mat.
function placeHtml(seat, h, col, x, owner) {
  const key = `${h}:${col}`;
  const now = seat === ui.seat && asksMe() ? target(`place:${key}`) : "";
  const src = ask()?.source;
  const from = src && src.place === key && src.owner === seat ? " source" : "";
  if (!x) {
    const n = ui.view.players[seat].board[h].length;
    const open = ui.picked && seat === ui.seat && col === n && ask()?.plays?.[ui.picked]?.includes(h);
    if (open) {
      const cost = eggWords(EGG_COST[col]);
      return `<div class="pl empty here" data-play="${h}" role="button" tabindex="0"><b>Play here</b><small>${cost ? `costs ${cost}` : "no egg to pay"}</small></div>`;
    }
    return `<div class="pl empty${col === n ? " next" : ""}">${givesHtml(h, col)}</div>`;
  }
  const b = bird(x.bird);
  const was = before(seat, x.bird);
  const fresh = was === null ? " fresh" : was && (was.eggs !== x.eggs || was.cached !== x.cached || was.tucked !== x.tucked) ? " changed" : "";
  const extra = [x.cached && `<span class="ex" title="Cached food">${foodIcon("wild")}${x.cached}</span>`, x.tucked && `<span class="ex tk" title="Tucked cards"><i></i>${x.tucked}</span>`].filter(Boolean).join("");
  return `<div class="pl bird${from}${fresh}" data-bird="${x.bird}" data-key="${owner}-${key}"${now || ` tabindex="0"`}>
    <span class="nm"><b class="pts">${b.points}</b><span>${esc(b.name)}</span></span>
    <span class="pic">${picture(b)}</span>
    <span class="stat">${nestIcon(b.nest)}${eggs(x.eggs, b.eggs)}${extra}</span>
    ${b.power ? `<span class="pw p-${b.power.color}">${esc(b.power.text)}</span>` : `<span class="pw p-none"></span>`}${seat === ui.seat ? oddsHtml(`place:${key}`) : ""}
  </div>`;
}
// The bird as the last view had it: undefined without one, null if it wasn't there.
function before(seat, id) {
  if (!ui.prev || ui.prev.setup) return undefined;
  for (const h of HABITATS) for (const x of ui.prev.players[seat].board[h]) if (x.bird === id) return x;
  return null;
}

// A whole card: in the hand, laid out to choose from, in a tip.
function cardHtml(id, { attrs = "", cls = "", note = "" } = {}) {
  const b = bird(id);
  return `<div class="bcard ${cls}" data-bird="${id}"${attrs}>
    <span class="cd-top">${costHtml(b.food)}${homes(b)}</span>
    <span class="nm"><b class="pts">${b.points}</b><span>${esc(b.name)}</span></span>
    <span class="pic">${picture(b)}<small>${b.wingspan ? `${b.wingspan} cm` : ""}</small></span>
    <span class="stat">${nestIcon(b.nest)}${eggs(0, b.eggs)}${b.symbols.map((s) => `<em>${s}</em>`).join("")}</span>
    ${powerHtml(b)}${note ? `<span class="why">${esc(note)}</span>` : ""}
  </div>`;
}

function rowCard(id, attrs, slot) {
  if (!id) return `<div class="rc none">Taken: refilled when the turn ends</div>`;
  const b = bird(id);
  return `<div class="rc" data-tray="${slot}" data-bird="${id}"${attrs || ` tabindex="0"`}>
    <span class="nm"><b class="pts">${b.points}</b><span>${esc(b.name)}</span></span>
    <span class="cd-top">${costHtml(b.food)}${homes(b)}</span>
    <span class="pic">${picture(b)}</span><span class="stat">${nestIcon(b.nest)}${eggs(0, b.eggs)}</span>
    ${b.power ? `<span class="pw p-${b.power.color}">${esc(b.power.text)}</span>` : `<span class="pw p-none">No power</span>`}</div>`;
}

// ------------------------------------------------------------------ parts
const who = (p) => ui.ctx.names[p] || `Player ${p + 1}`;
const seats = () => ui.view.players.length;
const few = () => seats() < 3;
// The others, in turn order from the seat's left.
const others = (p) => ui.view.players.slice(1).map((_, k) => (p + 1 + k) % seats());
// With more than two players the texts say P1, P2...
const named = (text) => (few() ? text : text.replace(/\bP([1-9])\b/g, (_, p) => (isYou(p - 1) ? "You" : who(p - 1))).replace(/^You goes/, "You go"));
const isYou = (p) => ui.mode === "play" && ui.onAct && p === ui.seat;

function foodHtml(food, act = false) {
  if (!food) return "";
  return `<span class="foods">${FOODS.map((f) => {
    const a = act ? target(`food:${f}`) : "";
    return `<span class="fc${food[f] ? "" : " zero"}" data-fc="${f}"${a}>${foodIcon(f)}<b>${food[f]}</b></span>`;
  }).join("")}</span>`;
}

function headHtml(p) {
  const v = ui.view, x = v.players[p];
  const turn = v.active === p ? `<span class="turn">${isYou(p) ? "your turn" : "their turn"}</span>` : "";
  return `<span class="hd-n">${esc(who(p))}</span><b class="hd-s">${x.score.total}</b><small>points${x.score.bonus_cards === null && !v.setup ? " before bonus cards" : ""}</small>
    ${turn}<span class="hd-t">${v.over || v.setup ? "" : `${x.turns_left} of ${v.turns} turns left`}</span>`;
}

// What a habitat's action gives with this many birds in it.
function gives(h, n) {
  const k = 1 + Math.floor(n / 2), extra = n % 2;
  if (h === "forest") return { what: "Gain food", n: k, unit: k > 1 ? "dice" : "die", more: extra && "+1 for a card" };
  if (h === "grassland") return { what: "Lay eggs", n: k + 1, unit: "eggs", more: extra && "+1 for a food" };
  return { what: "Draw cards", n: k, unit: k > 1 ? "cards" : "card", more: extra && "+1 for an egg" };
}

const eggWords = (n) => (n ? `${n} egg${n > 1 ? "s" : ""}` : "");

// The same in pictures, printed on the space a bird would cover, as on the real
// mat: the first open space of a row is what its action gives now.
const THING = {
  forest: () => `<svg class="th" viewBox="0 0 20 20"><rect x="1" y="1" width="18" height="18" rx="4.5"/>${FOODS.slice(0, 4).map((f, i) => `<circle class="f-${f}" cx="${i % 2 ? 13.7 : 6.3}" cy="${i > 1 ? 13.7 : 6.3}" r="2.9"/>`).join("")}</svg>`,
  grassland: () => `<svg class="th egg" viewBox="0 0 16 18"><path d="${EGG}"/></svg>`,
  wetland: () => `<svg class="th" viewBox="0 0 15 20"><rect x="1" y="1" width="13" height="18" rx="2.5"/><path class="mk" d="M4 13c0-5 3-7 7-7 0 5-3 7-7 7zm0 0l-.5 2.5"/></svg>`,
};
const PAYS = { forest: () => THING.wetland(), grassland: () => foodIcon("wild"), wetland: () => THING.grassland() };
const PAID = { forest: "a card for 1 more die", grassland: "a food for 1 more egg", wetland: "an egg for 1 more card" };
function givesHtml(h, n) {
  const g = gives(h, n);
  const words = `${n} bird${n === 1 ? "" : "s"} here: ${g.what.toLowerCase()}, ${g.n} ${g.unit}${g.more ? `; you may trade ${PAID[h]}` : ""}`;
  return `<span class="gv" role="img" aria-label="${words}" title="${words}"><span>${THING[h]().repeat(g.n)}</span>${g.more
    ? `<span class="tr">${PAYS[h]()}<svg class="to" viewBox="0 0 14 10"><path d="M1 5h11M8 1l4 4-4 4"/></svg>${THING[h]()}</span>` : ""}</span>`;
}

function matHtml(p) {
  const x = ui.view.players[p];
  const costs = `<div class="tolls"><span>Egg cost to play</span>${EGG_COST.map((n) => `<span>${eggWords(n) || "no eggs"}</span>`).join("")}</div>`;
  return `<div class="mat">${costs}${HABITATS.map((h) => {
    const row = x.board[h], g = gives(h, row.length);
    const act = p === ui.seat && asksMe() && !ui.picked ? target(ROW_ACTION[h]) : "";
    return `<div class="row h-${h}" data-row="${h}"><div class="ra"${act}><b>${g.what}</b><span><strong>${g.n}</strong> ${g.unit}</span>${g.more ? `<small>${g.more}</small>` : ""}${p === ui.seat ? oddsHtml(ROW_ACTION[h]) : ""}</div>
      ${[0, 1, 2, 3, 4].map((c) => placeHtml(p, h, c, row[c], p)).join("")}</div>`;
  }).join("")}</div>`;
}

function stripHtml(p) {
  const v = ui.view, x = v.players[p];
  const head = few() ? headHtml(p)
    : `<span class="hd-n${v.active === p ? " on" : ""}">${esc(who(p))}</span><b class="hd-s">${x.score.total}</b>`;
  return `<section class="opp" data-seat="${p}" aria-label="${esc(who(p))}"><div class="hd">${head}${foodHtml(x.food)}
      ${x.hand_n === null ? "" : `<span class="hn">${x.hand_n} card${x.hand_n === 1 ? "" : "s"}${few() ? " in hand" : ""}</span>`}
      ${ui.demo ? "" : `<button class="lk" data-big="${p}">${p === ui.seat ? "Swap back" : "Enlarge"}</button>`}</div>
    <div class="minis">${HABITATS.map((h) => `<div class="mr h-${h}" data-row="${h}">${[0, 1, 2, 3, 4].map((c) => {
      const y = x.board[h][c];
      if (!y) return `<span class="mn none"></span>`;
      const b = bird(y.bird), was = before(p, y.bird);
      const src = ask()?.source;
      const mark = src && src.owner === p && src.place === `${h}:${c}` ? " source" : was === null ? " fresh" : was && (was.eggs !== y.eggs || was.cached !== y.cached || was.tucked !== y.tucked) ? " changed" : "";
      return `<span class="mn${mark}" data-bird="${y.bird}" data-key="${p}-${h}:${c}" tabindex="0" aria-label="${esc(b.name)}">${picture(b)}<span class="mi"><b>${b.points}</b>${y.eggs ? `<i class="e">${y.eggs}</i>` : ""}${y.cached ? `<i class="ca">${y.cached}</i>` : ""}${y.tucked ? `<i class="t">${y.tucked}</i>` : ""}</span></span>`;
    }).join("")}</div>`).join("")}</div></section>`;
}

const FACE = { invertebrate_or_seed: ["invertebrate", "seed"] };
function feederHtml() {
  const dice = Object.entries(ui.view.dice).flatMap(([f, n]) => Array(n).fill(f));
  const out = 5 - dice.length;
  const die = (f) => {
    if (!FACE[f]) return `<span class="die" data-die="${f}"${target(`die:${f}`)} aria-label="${f}">${foodIcon(f)}</span>`;
    return `<span class="die two" data-die="${f}">${FACE[f].map((t) => `<span${target(`die:${f}:${t}`)} aria-label="${t}">${foodIcon(t)}</span>`).join("")}</span>`;
  };
  return `<section class="sec feeder"><h3>Birdfeeder</h3><div class="dice">${dice.map(die).join("")}${`<span class="die gone"></span>`.repeat(out)}</div></section>`;
}

function goalsHtml() {
  const v = ui.view, pts = ui.ctx.goal_points;
  const a = ui.seat, b = 1 - ui.seat;
  // more than two: every player's count (then points) in a row under the goal
  const all = (g) => `<span class="gall">${[a, ...others(a)].map((p) => `<span><b>${(g.over ? g.points : g.counts)[p]}</b><i>${esc(isYou(p) ? "You" : who(p))}</i></span>`).join("")}</span>`;
  const worth = (r) => `${pts[r].first} for most, ${pts[r].second} for second${!few() && pts[r].third ? `, ${pts[r].third} for third` : ""}`;
  return `<section class="sec goals"><h3>Round goals</h3><ol>${v.goals.map((g, r) => {
    const now = !v.over && g.round === v.round && !v.setup;
    const tally = g.over ? `<span class="gp"><b>${g.points[a]}</b> to ${g.points[b]} points</span>` : `<span class="gp"><b>${g.counts[a]}</b> to ${g.counts[b]}</span>`;
    return `<li class="${g.over ? "over" : now ? "now" : ""}"><span class="gt">${esc(ui.ctx.goals[g.id].text)}</span>${few() ? tally : ""}<small>${g.over ? (few() ? "scored" : "points scored") : worth(r)}</small>${few() ? "" : all(g)}</li>`;
  }).join("")}</ol></section>`;
}

function trayHtml() {
  const v = ui.view;
  return `<section class="sec tray"><h3>Bird tray</h3>${v.tray.map((id, i) => rowCard(id, target(`tray:${i}`), i)).join("")}
    <div class="deck"${target("deck")}><i></i><b>Deck</b> ${v.deck} cards</div></section>`;
}

function bonusHtml(p) {
  const cards = ui.view.players[p].bonus;
  if (!cards?.length) return "";
  return `<section class="sec bonus"><h3>${isYou(p) ? "Your bonus cards" : "Bonus cards"}</h3>${cards.map((c) => {
    const d = ui.ctx.bonus[c.id];
    return `<div class="bn"><b>${esc(d.name)}</b><span class="bp">${c.points} points</span><small>${bonusWords(d)}. ${c.n} so far</small></div>`;
  }).join("")}</section>`;
}
function bonusWords(d) {
  const what = d.counts.startsWith("(") ? "Cards left in your hand" : `Birds with ${d.counts}`;
  return esc(`${what}: ${d.scoring.replace(/(\d+)\+: (\d+)/g, "$2 points for $1 or more").replace("; ", ", ")}`);
}

function newsHtml() {
  const lines = (ui.mode === "play" ? ui.history : ui.view.events || []).slice(-8).reverse();
  return lines.length ? `<section class="sec news"><h3>${ui.mode === "play" ? "Latest" : "This step"}</h3><ul>${lines.map((e) => `<li>${esc(named(e))}</li>`).join("")}</ul></section>` : "";
}

function handHtml(p) {
  const x = ui.view.players[p], a = asksMe() ? ask() : null;
  if (a?.cards || (a && ["keep_bonus", "setup_bonus"].includes(a.kind))) return choicesHtml(a);
  const cards = x.hand;
  if (!cards) return `<div class="hand-n">${x.hand_n ?? 0} cards in hand</div>`;
  if (!cards.length) return `<div class="hand-n">No cards in hand</div>`;
  return `<div class="cards">${cards.map((id) => {
    if (isTurn(a)) {
      const why = a.blocked?.[id];
      const can = mine() && a.plays[id];
      return cardHtml(id, { cls: `${can ? "can" : ""}${why ? " no" : ""}${ui.picked === id ? " picked" : ""}`, note: why,
        attrs: can ? ` data-pick="${id}" role="button" tabindex="0" aria-pressed="${ui.picked === id}"` : `${chosen(`bird:${id}`) ? " data-chosen" : ""} tabindex="0"` });
    }
    return cardHtml(id, { attrs: target(`bird:${id}`) || ` tabindex="0"` });
  }).join("")}</div>`;
}
// Cards to choose from that aren't in the hand.
function choicesHtml(a) {
  if (a.cards) return `<div class="cards">${a.cards.map((id) => cardHtml(id, { attrs: target(`bird:${id}`) || ` tabindex="0"` })).join("")}</div>`;
  return `<div class="cards">${a.options.map(([, n]) => bonusCard(n.slice(6), target(n))).join("")}</div>`;
}
const bonusCard = (id, attrs, cls = "") => { const d = ui.ctx.bonus[id]; return `<div class="bcard bonus-card ${cls}"${attrs}><span class="nm"><span>${esc(d.name)}</span></span><p>${bonusWords(d)}</p></div>`; };

// The answers with no thing on the table to click (`dup`: there is one, but not
// on this tab of the narrow layout).
function buttonsHtml(a) {
  if (ui.picked && a.plays?.[ui.picked]) {
    const n = (h) => EGG_COST[ui.view.players[ui.seat].board[h].length];
    return a.plays[ui.picked].map((h) => `<button class="go h-${h}" data-play="${h}">Play in the ${h}${n(h) ? `, for ${n(h)} egg${n(h) > 1 ? "s" : ""}` : ""}</button>`).join("")
      + `<button data-unpick>Not this bird</button>`;
  }
  return a.options.filter(([, n]) => !/^(place|tray|bird|bonus):/.test(n)).map(([, n, label]) => {
    const [what, x, y] = n.split(":");
    const row = Object.values(ROW_ACTION).includes(n);
    const icon = what === "food" ? foodIcon(x) : what === "die" ? foodIcon(y || x) : "";
    const dup = row || what === "die" || n === "deck";
    let text = named(label);
    if (row) { const h = HABITATS[Object.values(ROW_ACTION).indexOf(n)], g = gives(h, ui.view.players[a.seat].board[h].length); text = `${g.what}: ${g.n}`; }
    const cls = `${dup ? "dup" : ""}${["done", "no", "reroll"].includes(n) ? "" : " go"}${row ? ` h-${HABITATS[Object.values(ROW_ACTION).indexOf(n)]}` : ""}`;
    return `<button class="${cls}"${mine() ? ` data-act="${esc(n)}"` : " disabled"}${chosen(n) ? " data-chosen" : ""}>${icon}${esc(text)}</button>`;
  }).join("");
}

function askHtml() {
  const v = ui.view, a = ask();
  if (ui.told) return toldHtml(ui.told);
  const again = isTurn(a) && mine() && film.last ? `<button data-again>Show the last turn again</button>` : "";
  const undo = ui.onUndo && !ui.sent ? `<button class="undo" data-undo>Undo</button>` : "";
  if (v.over) {
    const all = v.players.map((p) => p.score.total);
    return `<div class="qbox"><p class="q">The game is over: ${few() ? all.join(" to ") : all.map((n, p) => `${esc(who(p))} ${n}`).join(", ")}</p></div>`;
  }
  if (!a || (ui.mode === "play" && ui.locked) || ui.sent) return `<div class="qbox idle"><p class="q">${ui.sent ? "…" : ui.mode === "play" ? `Waiting for ${ui.onAct && few() || v.active === null ? theOthers() : esc(who(v.active))}` : ""}</p>${undo}</div>`;
  const name = a.seat === ui.seat && ui.mode === "play" ? "" : `<span class="asked">${esc(who(a.seat))}</span> `;
  const q = ui.picked ? `Play ${bird(ui.picked).name}?` : ui.demo ? a.text.replace(/^Your turn: (.)/, (_, c) => c.toUpperCase()) : a.text;
  const pick = !ui.picked && a.options.some(([, n]) => /^(place|tray|bird|bonus):/.test(n));
  const back = ui.big !== null && mine() && tabFor(a) === "mat" ? `<button class="go back" data-big="${ui.seat}">Show your mat</button>` : "";
  const taken = ui.mode === "replay" && !kept() && a.chosen !== undefined ? named(a.options.find((o) => o[0] === a.chosen)?.[2] || "") : "";
  return `<div class="qbox"><div class="qs"><p class="q">${name}${esc(q)}</p>
      ${a.source ? `<p class="src p-${bird(a.source.bird).power?.color}"><b>${esc(bird(a.source.bird).name)}</b> ${esc(a.source.text)}</p>` : ""}
      ${taken ? `<p class="taken">Chose: ${esc(taken)}</p>` : pick && mine() ? `<p class="how">${HOW[a.kind] || "Choose one of the marked ones"}</p>` : ""}</div>
    <div class="bt">${taken || ui.demo ? "" : back + buttonsHtml(a)}${again}${undo}</div></div>`;
}
// While others' moves are shown: this one in words, and the bird whose power it is.
function toldHtml(v) {
  const c = v.cause, line = tell(v);
  return `<div class="qbox told" role="status"><div class="qs"><p class="q">${esc(line)}</p>
      ${c?.bird ? `<p class="src p-${bird(c.bird).power?.color}"><b>${esc(bird(c.bird).name)}</b> ${esc(bird(c.bird).power?.text || "")}</p>` : ""}</div>
    <div class="bt"><button data-skip>Skip</button></div></div>`;
}
const CHOSE = { gain_food: ["forest", "gain food"], lay_eggs: ["grassland", "lay eggs"], draw_cards: ["wetland", "draw cards"] };
function tell(v) {
  const c = v.cause, row = c?.kind === "turn" && CHOSE[c.answer];
  const did = row ? [`${isYou(c.seat) ? "You use" : ui.onAct && few() ? "Your opponent uses" : `P${c.seat + 1} uses`} the ${row[0]} to ${row[1]}`] : [];
  return [...did, ...(v.events || [])].map(named).join(". ");
}
const theOthers = () => (few() ? "the other player" : "the other players");
const HOW = {
  turn: "Choose a card in your hand to play it, or a habitat to use it", play_another: "Choose a card in your hand",
  draw: "Choose a card in the tray, or the deck", tuck: "Choose the card", card_for_die: "Choose the card", discard_card: "Choose the card",
};

// ------------------------------------------------------------------ setup
function setupHtml() {
  const v = ui.view, a = ui.mode === "replay" ? v.asks?.[ui.seat] || (asksMe() ? ask() : null) : ask();
  const x = v.players[ui.seat];
  const editing = mine() && a?.kind === "setup_birds" && !x.hand.length;
  if (!x.dealt) return `<div class="setup"><p class="q">The players are choosing their first birds</p></div>`;
  const all = [...x.hand, ...x.dealt].sort();
  // sent, and waiting for the other player: the server hasn't used the choice yet
  const local = editing || (ui.mode === "play" && !!ui.setup?.bonus && !x.hand.length);
  const kept = local ? ui.setup.birds : new Set(x.hand);
  const lost = local ? ui.setup.foods : new Set(FOODS.filter((f) => !x.food[f]));
  const bonus = local ? ui.setup.bonus : x.bonus[0]?.id;
  const due = kept.size - (kept.size === 5 ? 5 : lost.size);
  const say = kept.size === 0 ? "Keep any number of birds. Each one costs you one of your five foods."
    : kept.size === 5 ? "All five birds cost all five foods."
      : due > 0 ? `${kept.size} bird${kept.size > 1 ? "s" : ""} kept: give up ${due} ${lost.size ? "more " : ""}food${due > 1 ? "s" : ""}.`
        : due < 0 ? `That is ${-due} food${due < -1 ? "s" : ""} too many: take ${due < -1 ? "some" : "one"} back.` : bonus ? "Ready." : "Now choose a bonus card.";
  const ready = editing && due === 0 && bonus;
  const b = (attrs, on) => (editing ? ` ${attrs} role="button" tabindex="0" aria-pressed="${on}"` : ` tabindex="0"`);
  const bonuses = [...x.bonus.map((c) => c.id), ...x.dealt_bonus].sort();
  return `<div class="setup"><h2>${isYou(ui.seat) ? "Your opening cards" : `${esc(who(ui.seat))}: opening cards`}</h2>
    <div class="cards">${all.map((id) => cardHtml(id, { cls: kept.has(id) ? "kept" : editing || (ui.mode === "play" && !local) ? "" : "passed", attrs: b(`data-keep="${id}"`, kept.has(id)) })).join("")}</div>
    <div class="su-row"><div><h3>Your food</h3><div class="su-foods">${FOODS.map((f) => {
      const off = kept.size === 5 || lost.has(f);
      return `<span class="fc lg${off ? " given" : ""}"${b(`data-food="${f}"`, !off)} aria-label="${f}${off ? ", given up" : ""}">${foodIcon(f)}<small>${off ? "give up" : f}</small></span>`;
    }).join("")}</div></div>
    <div><h3>Keep one bonus card</h3><div class="su-bonus">${bonuses.map((id) => bonusCard(id, b(`data-bonus="${id}"`, bonus === id), bonus === id ? "kept" : "")).join("")}</div></div></div>
    <div class="su-go"><p class="q">${ui.sent || !editing ? (ui.mode === "play" ? `Waiting for ${theOthers()}` : esc(a ? `${a.text}: ${a.options.find((o) => o[0] === a.chosen)?.[2] || ""}` : "Ready")) : esc(say)}</p>
      ${editing ? `<button class="go" data-ready${ready ? "" : " disabled"}>Start the game</button>` : ""}</div></div>`;
}
function sendSetup() {
  const { birds, foods, bonus } = ui.setup, n = birds.size;
  send([...[...birds].map((b) => `bird:${b}`), ...(n < 5 ? ["done"] : []), ...(n && n < 5 ? [...foods].map((f) => `food:${f}`) : []), `bonus:${bonus}`]);
}

// ------------------------------------------------------------------ the table
const TABS = [["mat", "Your birds"], ["opp", "Theirs"], ["table", "Tray and food"], ["hand", "Hand"]];
// Where the answer to a question is, on the narrow layout.
function tabFor(a) {
  if (!a) return null;
  const n = a.options.map((o) => o[1].split(":")[0]);
  if (a.kind === "turn") return "mat";
  if (a.cards || n.includes("bird") || n.includes("bonus")) return "hand";
  if (n.includes("tray") || n.includes("deck") || n.includes("die")) return "table";
  return n.includes("place") ? "mat" : null;
}

// A phone on its side is wide too, but has no height for all of the table at once.
const isWide = (c) => c.clientWidth >= NARROW && (ui.demo || !c.clientHeight || c.clientHeight >= LOW);

function tableHtml() {
  const v = ui.view;
  const me = ui.seat, big = ui.big ?? me, small = [me, ...others(me)].filter((q) => q !== big);
  const look = others(me).includes(ui.look) ? ui.look : others(me)[0];
  const wide = isWide(ui.container);
  const p = wide ? big : ui.tab === "opp" ? look : me;
  // after looking around on another tab: the way back to the answer
  const there = mine() && asksMe() ? tabFor(ask()) : null;
  const tabs = `<nav class="tabs">${TABS.map(([id, label]) => `<button data-tab="${id}" aria-current="${ui.tab === id}"${id === there && id !== ui.tab ? ` class="there" aria-description="Your answer is here"` : ""}>${ui.mode === "play" && ui.onAct && (few() || id !== "opp") ? label : { mat: esc(who(me)), opp: few() ? esc(who(look)) : "Others" }[id] || label}${id === "hand" && v.players[me].hand ? ` ${v.players[me].hand.length}` : ""}</button>`).join("")}</nav>`;
  const mat = `<section class="own" data-seat="${p}"><div class="hd">${headHtml(p)}${p === me && !ui.demo ? "" : foodHtml(v.players[p].food)}</div>${matHtml(p)}</section>`;
  if (ui.demo && wide) return `<div class="wide"><div class="left">${stripHtml(small[0])}${mat}${askHtml()}</div></div>`;
  const side = `<aside class="side">${goalsHtml()}${feederHtml()}${trayHtml()}${bonusHtml(me)}${newsHtml()}</aside>`;
  const hand = `<section class="hand" data-seat="${me}"><div class="hand-l"><h3>${isYou(me) ? "Your food" : "Food"}</h3>${foodHtml(v.players[me].food, asksMe())}</div>${handHtml(me)}</section>`;
  if (wide) return `<div class="wide"><div class="left">${few() ? stripHtml(small[0]) : `<div class="opps">${small.map(stripHtml).join("")}</div>`}${mat}${askHtml()}${hand}</div>${side}</div>`;
  const score = `<div class="slim${few() ? "" : " many"}">${[me, ...others(me)].map((q) => `<span class="${v.active === q ? "yes" : ""}">${esc(who(q))} <b>${v.players[q].score.total}</b></span>`).join("")}${!few() ? "" : `<small>${v.over ? "" : `Round ${v.round}, ${v.players[me].turns_left} turns left`}</small>`}</div>`;
  if (ui.demo) return `<div class="narrow">${score}<div class="body">${mat}</div>${askHtml()}</div>`;
  const pick = few() ? "" : `<div class="looks">${others(me).map((q) => `<button data-look="${q}" aria-pressed="${q === look}">${esc(who(q))}</button>`).join("")}</div>`;
  const body = { mat, opp: pick + mat, table: side, hand }[ui.tab];
  return `<div class="narrow">${score}<div class="body">${body}</div>${askHtml()}${tabs}</div>`;
}

function draw() {
  const c = ui.container;
  let root = c.querySelector(":scope > .ws");
  if (!root) {
    c.innerHTML = "";
    root = document.createElement("div");
    root.className = "ws game-wingspan";
    c.appendChild(root);
    wire(root);
    ui.watch?.disconnect();
    let was = isWide(c);
    ui.watch = new ResizeObserver(() => {
      if (!root.isConnected) return;
      const now = isWide(c);
      if (now !== was) { was = now; draw(); }
    });
    ui.watch.observe(c);
  }
  hideTip();
  const keep = [".side", ".body", ".cards", ".left"].map((s) => [s, root.querySelector(s)]).filter(([, e]) => e).map(([s, e]) => [s, e.scrollTop, e.scrollLeft]);
  const f = root.contains(document.activeElement) ? document.activeElement : null;
  const again = f && ["data-act", "data-pick", "data-keep", "data-food", "data-bonus", "data-tab", "data-look", "data-play"].filter((k) => f.hasAttribute(k)).map((k) => `[${k}="${CSS.escape(f.getAttribute(k))}"]`)[0];
  root.classList.toggle("sent", ui.sent);
  root.classList.toggle("ws-demo", !!ui.demo);
  root.innerHTML = ui.view.setup ? setupHtml() : tableHtml();
  for (const [s, y, x] of keep) { const e = root.querySelector(s); if (e) { e.scrollTop = y; e.scrollLeft = x; } }
  if (again) root.querySelector(again)?.focus({ preventScroll: true });
}

// ------------------------------------------------------------------ input
function wire(root) {
  root.addEventListener("click", (e) => onClick(e, root));
  root.addEventListener("keydown", (e) => {
    if ((e.key === "Enter" || e.key === " ") && e.target.getAttribute?.("role") === "button") { e.preventDefault(); e.target.click(); }
    if (e.key === "Escape") { hideTip(); if (ui.told) { endFilm(); return; } if (ui.picked) { ui.picked = null; draw(); } }
  });
  if (matchMedia("(hover: hover)").matches) {
    // only where the mouse goes, not what the table puts under one that is still
    let at = "";
    const spot = (e) => `${e.clientX},${e.clientY}`;
    for (const k of ["mousemove", "click"]) root.addEventListener(k, (e) => { at = spot(e); });
    root.addEventListener("mouseover", (e) => { if (spot(e) === at) return; const n = e.target.closest("[data-nest]"); if (n) { showNest(n); return; } const b = e.target.closest("[data-bird]"); if (b && (!b.matches(".bcard") || cut(b))) showTip(b); else hideTip(); });
    root.addEventListener("mouseleave", hideTip);
  }
  root.addEventListener("focusin", (e) => { if (e.target.matches("[data-bird]:not(.bcard):focus-visible")) showTip(e.target); });
  root.addEventListener("focusout", hideTip);
}
function onClick(e, root) {
  // without a mouse, a tap on a nest says what it is
  const nest = matchMedia("(hover: none)").matches && e.target.closest("[data-nest]");
  if (nest) { showNest(nest); return; }
  hideTip();
  const el = e.target.closest("[data-act],[data-pick],[data-play],[data-unpick],[data-undo],[data-big],[data-tab],[data-look],[data-keep],[data-food],[data-bonus],[data-ready],[data-skip],[data-again],[data-bird]");
  if (!el || !root.contains(el)) return;
  const d = el.dataset;
  if (d.tab) { ui.tab = d.tab; draw(); return; }
  if (d.look) { ui.look = Number(d.look); draw(); return; }
  if (d.big !== undefined) { ui.big = Number(d.big) === ui.seat ? null : Number(d.big); draw(); return; }
  if (d.skip !== undefined) { endFilm(); return; }
  if (d.again !== undefined) { if (mine() && film.last) showAgain(); return; }
  if (d.undo !== undefined) { const f = ui.onUndo; if (f && !ui.sent) { ui.sent = true; draw(); f(); } return; }
  if (mine()) {
    if (d.act) { send([d.act]); return; }
    if (d.pick) { ui.picked = ui.picked === d.pick ? null : d.pick; if (ui.picked) ui.big = null; draw(); return; }
    if (d.unpick !== undefined) { ui.picked = null; draw(); return; }
    if (d.play) { const b = ui.picked, many = ask().plays[b].length > 1; send(many ? [`bird:${b}`, `habitat:${d.play}`] : [`bird:${b}`]); return; }
    if (d.ready !== undefined) { sendSetup(); return; }
    const s = ui.setup;
    const flip = (set, k) => { if (!set.delete(k)) set.add(k); };
    if (d.keep) { flip(s.birds, d.keep); draw(); return; }
    if (d.food) { flip(s.foods, d.food); draw(); return; }
    if (d.bonus) { s.bonus = d.bonus; draw(); return; }
  }
  if (d.bird && !el.matches(".bcard")) showTip(el);
}

let tip = null;
// A card in the hand gets a tip only when its text doesn't fit.
const cut = (card) => { const p = card.querySelector(".pw"); return !!p && !card.closest(".ws-tip") && p.scrollHeight > p.clientHeight + 2; };
function hideTip() { tip?.remove(); tip = null; }
function showTip(el) {
  hideTip();
  const b = bird(el.dataset.bird);
  tip = document.createElement("div");
  tip.className = "ws-tip game-wingspan";
  tip.innerHTML = cardHtml(el.dataset.bird, { note: `Lives in: ${homesWords(b)}. ${nestWords(b.nest)}${b.nest === "star" ? ", counts as any" : ""}, up to ${b.eggs} egg${b.eggs === 1 ? "" : "s"}.` });
  putTip(el);
}
function showNest(el) {
  hideTip();
  const n = el.dataset.nest;
  tip = document.createElement("div");
  tip.className = "ws-tip nest-tip game-wingspan";
  tip.innerHTML = `<b>${nestWords(n)}</b>${n === "star" ? " Counts as every nest type" : ""}`;
  putTip(el, true);
}
// Beside `el`, or (`above`) above it.
function putTip(el, above = false) {
  document.body.appendChild(tip);
  const r = el.getBoundingClientRect(), t = tip.getBoundingClientRect(), gap = 8;
  let x = above ? innerWidth : r.right + gap;
  if (x + t.width > innerWidth - gap) x = above ? r.left + r.width / 2 - t.width / 2 : r.left - t.width - gap;
  if (x < gap) x = Math.min(Math.max(gap, r.left + r.width / 2 - t.width / 2), innerWidth - t.width - gap);
  const over = x < r.right && x + t.width > r.left;
  let y = over ? (r.top - t.height - gap > gap ? r.top - t.height - gap : r.bottom + gap) : r.top + r.height / 2 - t.height / 2;
  y = Math.max(gap, Math.min(y, innerHeight - t.height - gap));
  tip.style.left = `${x}px`;
  tip.style.top = `${y}px`;
}

// ------------------------------------------------------------------ entry points
function show(container, view, ctx, quiet = false) {
  const same = ui.ctx === ctx && ui.container === container;
  ui.prev = same && ui.view && ui.view.step < view.step ? ui.view : null;
  if (!same) { ui.big = null; ui.look = null; ui.tab = "mat"; ui.picked = null; ui.setup = null; ui.asked = ""; }
  Object.assign(ui, { container, view, ctx, sent: false });
  if (ui.mode === "play" && ui.locked && view.ask && !view.setup) ui.sent = true;     // answered, and drawn again meanwhile
  const a = view.ask, key = a ? `${view.step}/${a.seat}/${a.kind}` : "";
  if (key !== ui.asked) {
    ui.asked = key;
    ui.picked = null;
    if (a && a.seat === ui.seat) {
      ui.tab = tabFor(a) || ui.tab;
      if (a.options.some((o) => o[1].startsWith("place:"))) ui.big = null;
    }
  }
  ui.setup ??= { birds: new Set(), foods: new Set(), bonus: null };
  // every answer's number, for those sent before they are asked
  ui.indexOf = ctx.answers;
  // a step on: show how the table got from the last one to this
  const from = ui.prev && quiet !== true && (ui.mode === "play" || view.step === ui.prev.step + 1) ? ui.prev : null;
  const root = container.querySelector(":scope > .ws");
  const was = from && root ? places(root) : null;
  if (root) clear(root);
  draw();
  const took = was ? motion(from, view, was, { root, art: ART, seat: ui.mode === "play" && !ui.onAct ? null : ui.seat, call: (id) => shapeOf(bird(id).name), show: (p) => !!ui.told && !isYou(p) }) : 0;
  ui.moving = performance.now() + took;
  return took;
}
const ART = {
  food: (f) => foodIcon(f), card: (id) => cardHtml(id), pic: (id) => picture(bird(id)), back: `<i></i>`,
  egg: `<svg viewBox="0 0 16 18"><path d="${EGG}"/></svg>`,
};

// ------------------------------------------------------------------ the film
// The server answers a move with everything up to the player's next question, so a
// bot's whole turn arrives at once. renderPlay gets the views in between (`steps`)
// and shows them one at a time, each with its words, before the table is the
// player's again. The player's own moves don't hold anything up.
const film = {
  frames: [],         // still to come
  goal: null,         // what renderPlay was last given: the table when it is over
  timer: 0, over: null, ended: null,
  last: null,         // {base, frames}: the last one, to show again
};
const LONGEST = 24;   // frames: after a long absence only the latest

// Resolves once everything that happened has been shown.
export function whenIdle() {
  if (film.goal) return film.over;
  const left = (ui.moving || 0) - performance.now();
  return left > 0 ? new Promise((r) => { setTimeout(r, left); }) : Promise.resolve();
}
const says = (v) => !v.setup && !!tell(v);
const roundOver = (a, v) => v.over || (!v.setup && v.goals.some((g, i) => g.over && !a.goals[i].over));

function startFilm(base, frames, goal) {
  if (!film.goal) film.over = new Promise((r) => { film.ended = r; });
  film.goal = goal;
  // again from the first move that wasn't the player's own
  const k = Math.max(0, frames.findIndex((v) => v.cause && !isSeat(goal.opts, v.cause.seat)));
  film.last = { base: k ? frames[k - 1] : base, frames: frames.slice(k) };
  film.frames = [...frames];
  nextFrame();
}
function nextFrame() {
  clearTimeout(film.timer);
  if (!film.goal) return;
  // the page may show something else by now
  if (!ui.container.querySelector(":scope > .ws")) { stopFilm(); return; }
  const v = film.frames.shift();
  if (!v) { endFilm(); return; }
  const { opts, ctx } = film.goal, own = v.cause && isSeat(opts, v.cause.seat), before = ui.view;
  Object.assign(ui, { told: v, locked: true, onUndo: null, history: film.replaying ? ui.history : [...ui.history, ...(v.events || [])] });
  if (v.cause) ui.tab = !own ? "opp" : v.players[ui.seat].score.birds !== before.players[ui.seat].score.birds ? "mat" : ui.tab;
  if (v.cause && !own) ui.look = v.cause.seat;
  const took = show(ui.container, { ...v, ask: null }, ctx), words = tell(v).length;
  const read = roundOver(before, v) ? 3200 : own ? 0 : Math.min(3400, 800 + 14 * words) * (few() ? 1 : 0.7);     // more opponents, more to watch
  film.timer = setTimeout(nextFrame, Math.max(read, took + (own ? 0 : 300)));
}
const isSeat = (opts, p) => opts.seat != null && opts.seat === p;
function stopFilm() {
  clearTimeout(film.timer);
  const done = film.ended;
  Object.assign(film, { frames: [], goal: null, ended: null, replaying: false });
  ui.told = null;
  done?.();
}
// The table as it is now; the player may answer.
function endFilm() {
  const g = film.goal;
  stopFilm();
  if (!g) return;
  settle(g.view, g.ctx, g.opts);
  if (g.opts.onAct && !g.opts.locked && isTurn(g.view.ask)) sound("turn");
}
function showAgain() {
  const { base, frames } = film.last, goal = { view: ui.view, ctx: ui.ctx, opts: ui.opts };
  film.replaying = true;
  ui.told = base;
  show(ui.container, { ...base, ask: null }, ui.ctx, true);
  startFilm(base, frames, goal);
}

export function render(container, view, ctx, { seat = null, demo = null } = {}) {
  stopFilm();
  if (ui.ctx !== ctx || ui.mode !== "replay") ui.seat = 0;
  if (demo) ui.seat = 0;
  else if (seat != null) ui.seat = seat;
  Object.assign(ui, { mode: "replay", demo, onAct: null, onUndo: null, locked: true, history: [] });
  // all players choose at once in setup: show the one whose place this is
  const own = view.asks?.[ui.seat];
  show(container, own ? { ...view, ask: own } : view, ctx);
}

export function renderPlay(container, view, ctx, opts = {}) {
  const { seat = null, steps = [] } = opts;
  const here = ui.mode === "play" && ui.ctx === ctx && ui.container === container && ui.opts
    && (ui.opts.seat ?? null) === seat && !!container.querySelector(":scope > .ws");
  if (!here) { stopFilm(); film.last = null; }
  const goal = { view, ctx, opts };
  if (film.goal) {
    const seen = film.goal.view.step;
    if (view.step === seen) { film.goal = goal; return; }
    if (view.step > seen) {
      const more = [...steps.filter((v) => v.step > seen), view].filter(says);
      film.goal = goal;
      film.frames.push(...more);
      film.last.frames.push(...more);
      return;
    }
    stopFilm();       // a move was taken back
  }
  // where the player left off: on the table, or (the device was passed on) the first of the steps
  const base = here ? ui.view : steps[0];
  const news = base ? [...steps, view].filter((v) => v.step > base.step && says(v)).slice(-LONGEST) : [];
  if (!news.some((v) => (v.cause && !isSeat(opts, v.cause.seat)) || roundOver(base, v))) { settle(view, ctx, opts, container); return; }
  if (!here) settle({ ...base, ask: null }, ctx, { ...opts, locked: true, history: [] }, container);
  else ui.opts = opts;
  startFilm(base, news, goal);
}

function settle(view, ctx, opts, container = ui.container) {
  const { seat = null, onAct = null, onUndo = null, locked = false, history = [] } = opts;
  const place = seat ?? (ui.ctx === ctx && ui.mode === "play" ? ui.seat : 0);
  if (place !== ui.seat) ui.setup = null;
  Object.assign(ui, { mode: "play", demo: null, opts, seat: place, onAct: seat == null ? null : onAct, onUndo, locked: seat == null || locked, history });
  show(container, view, ctx);
}
