// Azul: the table for replays (render) and play (renderPlay). The views come from
// tabletop_rl/games/azul/plugin.py; ctx is its static data (colors, floor costs, seats).
// Everything is drawn here as SVG, no image files.
//
// A move is two clicks: tiles of one color on a factory or in the center, then the line
// they go to (or the floor). Only moves in view.legal can be made.
//
// What happened between two tables is shown by azul_motion.js, the others' turns one step at a
// time (film.js). Its flights go between the things that have a data-at name.

import { motion, SOUNDS } from "./azul_motion.js";
import { makeTable, tellHtml } from "./film.js";

export { SOUNDS };

const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const many = (n, what) => `${n} ${what}${n === 1 ? "" : "s"}`;
const range = (n) => [...Array(n).keys()];
const FLOOR = 5, SIDE = 5;

// A pattern of its own for every color, so that none is told by its color alone (24 x 24).
const turn = (d, n, fill) => range(n).map((i) => `<path d="${d}" fill="${fill}" transform="rotate(${i * 360 / n} 12 12)"/>`).join("");
const ART = [
  // blue: four petals and corners
  turn("M12 12C8 9 8.500 5 12 2.500 15.500 5 16 9 12 12Z", 4, "#cfe2ff") + turn("M0 0H6A6 6 0 0 1 0 6Z", 4, "#8db7f2") + `<circle cx="12" cy="12" r="2" fill="#1c4a94"/>`,
  // yellow: a sun
  turn("M12 1.500 14 8H10Z", 8, "#fff0b8") + `<circle cx="12" cy="12" r="5" fill="#fff0b8"/><circle cx="12" cy="12" r="2.800" fill="#c47a00"/>`,
  // red: arches from every corner
  range(4).map((i) => `<g transform="rotate(${i * 90} 12 12)" fill="none" stroke="#ffd2c4"><circle r="9.500" stroke-width="1.800"/><circle r="5.500" stroke-width="2.200"/></g>`).join("") + `<path d="M12 9 15 12 12 15 9 12Z" fill="#ffd2c4"/>`,
  // black: a lattice
  `<path d="M12 0 24 12 12 24 0 12Z" fill="none" stroke="#b9c0cc" stroke-width="1.600"/><path d="M12 6 18 12 12 18 6 12Z" fill="#b9c0cc"/><path d="M12 9.500 14.500 12 12 14.500 9.500 12Z" fill="#2c3038"/>`,
  // white: a flake
  turn("M12 12 10.300 6 12 2 13.700 6Z", 6, "#1f8f8d") + `<g stroke="#1f8f8d" stroke-width="1.400" fill="none"><path d="M1.500 6V1.500H6M18 1.500H22.500V6M22.500 18V22.500H18M6 22.500H1.500V18"/></g>`,
];
const art = (c) => `<svg viewBox="0 0 24 24" aria-hidden="true">${ART[c]}</svg>`;
const named = (at) => (at ? ` data-at="${at}"` : "");
const tile = (c, cls = "", at = "") => `<i class="az-tile az-c${c} ${cls}"${named(at)}>${art(c)}</i>`;
const first = (at = "") => `<i class="az-tile az-first"${named(at)} title="Starts the next round"><b>1</b></i>`;

const ui = { box: null, ctx: null, view: null, me: 0, play: false, spectator: false, onAct: null, told: false, legal: [], pick: null, step: null, opts: {} };

const placeName = (s) => (s === 0 ? "the center" : `factory ${s}`);
const countAt = (view, s, c) => (s === 0 ? view.center : view.factories[s - 1])[c];
const targets = () => (ui.pick ? ui.legal.filter((m) => m.source === ui.pick.source && m.color === ui.pick.color) : []);

// Tiles of one color in one place: one button, or plain tiles if they can't be taken.
function group(view, s, c, next) {
  const n = countAt(view, s, c);
  if (!n) return "";
  const can = ui.legal.some((m) => m.source === s && m.color === c);
  const sel = ui.pick?.source === s && ui.pick.color === c, going = next?.source === s && next.color === c;
  const cls = `az-group${sel ? " az-sel" : ""}${going ? " az-next" : ""}`;
  const label = `${n} ${ui.ctx.colors[c]} from ${placeName(s)}`;
  const inside = range(n).map((i) => tile(c, "", i === n - 1 && `src-${s}-${c}`)).join("");
  return can ? `<button type="button" class="${cls}" data-pick="${s},${c}" aria-pressed="${sel}" aria-label="Take ${label}" title="Take ${label}">${inside}</button>`
    : `<span class="${cls}" role="img" aria-label="${label}">${inside}</span>`;
}

function factoryHtml(view, s, next) {
  const empty = !range(SIDE).some((c) => countAt(view, s, c));
  return `<div class="az-factory${empty ? " az-empty" : ""}" aria-label="Factory ${s}${empty ? ", empty" : ""}" role="group">
    <div class="az-plate" data-at="factory-${s}">${range(SIDE).map((c) => group(view, s, c, next)).join("")}</div><small>${s}</small></div>`;
}

const wallColor = (r, c) => (c + SIDE - r) % SIDE;

function boardHtml(view, p, { mine, next }) {
  const { ctx } = ui, q = view.players[p], seat = ctx.seats[p], acting = view.to_act.includes(p);
  const open = mine ? targets() : [];
  const from = mine && ui.pick ? ui.pick : next;           // the tiles on their way, picked or in a replay
  const n = from ? countAt(view, from.source, from.color) : 0;
  // tiles from the end of the last round are marked until the seat's next move
  const fresh = new Set((!q.recent && q.tally?.placed || []).map((x) => x.join()));
  const marker = ui.pick?.source === 0 && view.marker_here ? 1 : 0;
  const rows = range(SIDE).map((r) => {
    const [color, have] = q.lines[r], move = open.find((m) => m.line === r), to = next?.line === r;
    const adds = move || to ? Math.min(n, r + 1 - have) : 0, falls = move ? n - adds + marker : 0;
    const cells = range(r + 1).reverse().map((i) => {        // filled from the right
      const at = `line-${p}-${r}-${i}`;
      if (i < have) return tile(color, "", at);
      return i < have + adds ? tile(from.color, "az-ghost") : `<i class="az-slot" data-at="${at}"></i>`;
    }).join("");
    const label = move ? `Line ${r + 1}: ${have + adds} of ${r + 1} filled${falls ? `, ${falls} to the floor` : ""}` : `Line ${r + 1}, ${have} of ${r + 1}${have ? ` ${ctx.colors[color]}` : ""}`;
    const note = move && falls ? `<em class="az-falls">−${falls}</em>` : "";
    const line = move ? `<button type="button" class="az-line az-can" data-act="${move.index}" aria-label="${label}" title="${label}">${note}${cells}</button>`
      : `<div class="az-line${to ? " az-next" : ""}" role="img" aria-label="${label}">${cells}</div>`;
    const wall = q.wall[r].map((on, c) => {
      const k = wallColor(r, c);
      return on ? tile(k, fresh.has(`${r},${c}`) ? "az-fresh" : "", `wall-${p}-${r}-${c}`) : `<i class="az-tile az-want az-c${k}">${art(k)}</i>`;
    }).join("");
    const full = have === r + 1;
    return `<div class="az-row">${line}<span class="az-arrow${full ? " az-on" : ""}" aria-hidden="true"></span><div class="az-wall" role="img" aria-label="Wall row ${r + 1}: ${q.wall[r].map((on, c) => on && ctx.colors[wallColor(r, c)]).filter(Boolean).join(", ") || "empty"}">${wall}</div></div>`;
  }).join("");
  const down = open.find((m) => m.line === FLOOR);
  const cost = q.floor.reduce((a, _, i) => a + ctx.floor[i], 0);
  const floorCells = ctx.floor.map((x, i) => {
    const t = q.floor[i], at = `floor-${p}-${i}`;
    return `<span class="az-drop"><small>−${x}</small>${t == null ? `<i class="az-slot" data-at="${at}"></i>` : t === ctx.marker ? first(at) : tile(t, "", at)}</span>`;
  }).join("");
  const floorLabel = down ? `Put all ${n} on the floor` : `Floor line: ${many(q.floor.length, "tile")}, costs ${cost}`;
  const floor = down ? `<button type="button" class="az-floor az-can" data-act="${down.index}" aria-label="${floorLabel}" title="${floorLabel}">${floorCells}</button>`
    : `<div class="az-floor${next?.line === FLOOR ? " az-next" : ""}" role="img" aria-label="${floorLabel}" title="${floorLabel}">${floorCells}</div>`;
  const t = q.tally;
  const last = t ? `Last round: +${t.points}${t.floor ? ` and −${t.floor}` : ""}` : "";
  const head = `<span class="az-name">${esc(seat.name)}</span>${view.starts_next === p && !view.over ? `<span class="az-starts">starts next round</span>` : ""}<span class="az-score" data-at="score-${p}"><b>${q.score}</b> ${q.score === 1 ? "point" : "points"}</span>`;
  return `<section class="az-board${mine ? " az-mine" : ""}${acting ? " az-acting" : ""}" aria-label="${ui.play && mine ? "Your board" : `Board of ${esc(seat.name)}`}">
    <header>${head}</header>
    <div class="az-body">${rows}</div>
    ${floor}
    <p class="az-notes"><span>${esc(q.recent ? q.recent[0].toUpperCase() + q.recent.slice(1) : "")}</span><span class="az-last">${last}</span></p>
  </section>`;
}

function promptHtml(view) {
  const { ctx, legal, pick } = ui;
  // the end of a round is shown tile by tile; in words it would be a dozen sentences
  if (ui.told) return tellHtml({ events: view.happened.length > 1 ? [view.events[0], "The round is over: full lines move to the wall"] : view.events }, ctx, "az-quiet");
  if (view.over) return "The game is over.";
  if (!legal.length) {
    const who = view.to_act.map((p) => ctx.seats[p].name).join(" and ");
    return ui.play ? `Waiting for ${esc(who)}.` : `Round ${view.round}, ${esc(who)} to play.`;
  }
  if (!pick) return `Your turn: pick tiles from a factory or the center.${view.marker_here && view.center.some(Boolean) ? " The first to take from the center also gets the 1." : ""}`;
  const n = countAt(view, pick.source, pick.color);
  return `<span>${n} ${ctx.colors[pick.color]} from ${placeName(pick.source)}: pick a line or the floor.</span> <button type="button" class="az-quiet" data-cancel>Cancel</button>`;
}

function draw() {
  const { box, ctx, view, opts, spectator } = ui, demo = opts.demo;
  // the move about to be made, in a replay
  const upcoming = ui.play || (demo && !demo.reveal) ? [] : Object.entries(view.next || {});
  const actor = upcoming.length ? +upcoming[0][0] : null, next = upcoming[0]?.[1];
  const n = view.players.length, seats = range(n).map((i) => (ui.me + i) % n);
  const loose = view.center.some(Boolean);
  const root = document.createElement("div");
  root.className = `game-azul az${demo ? " az-demo" : ""}${n > 2 ? " az-many" : ""}`;
  const boards = seats.map((p, i) => boardHtml(view, p, { mine: i === 0 && !spectator, next: p === actor ? next : null }));
  root.innerHTML = `<div class="az-table">
    <section class="az-offer" data-at="offer" aria-label="Tiles to take">
      <div class="az-factories">${view.factories.map((_, i) => factoryHtml(view, i + 1, next)).join("")}</div>
      <div class="az-center" data-at="center" role="group" aria-label="Center">${view.marker_here ? first("first") : ""}${range(SIDE).map((c) => group(view, 0, c, next)).join("")}${loose || view.marker_here ? "" : `<span class="az-none">The center is empty</span>`}</div>
    </section>
    <div class="az-prompt${ui.legal.length ? " az-yours" : ""}${ui.told ? " told az-told" : ""}" aria-live="polite">${promptHtml(view)}</div>
    <div class="az-boards">${boards[0]}${n > 2 ? `<div class="az-others">${boards.slice(1).join("")}</div>` : boards[1]}</div>
  </div>`;
  const old = box.querySelector(":scope > .game-azul"), scroll = old?.scrollTop || 0;
  if (old) old.replaceWith(root); else box.replaceChildren(root);
  root.scrollTop = scroll;
  root.addEventListener("click", click);
  root.addEventListener("keydown", (e) => { if (e.key === "Escape" && ui.pick) unpick(); });
}

function unpick() {
  const at = ui.pick && `[data-pick="${ui.pick.source},${ui.pick.color}"]`;
  ui.pick = null;
  draw();
  if (at) ui.box.querySelector(at)?.focus({ preventScroll: true });
}

function click(e) {
  const el = e.target.closest("[data-pick], [data-act], [data-cancel]");
  if (!el) return;
  if (el.dataset.act != null) {
    const act = ui.onAct;
    ui.onAct = null;                    // one move at a time; the next view brings it back
    act?.(+el.dataset.act);
  } else if (el.dataset.pick != null) {
    const [source, color] = el.dataset.pick.split(",").map(Number);
    if (ui.pick?.source === source && ui.pick.color === color) return unpick();
    ui.pick = { source, color };
    draw();
    // a keyboard goes on to the lines; on a small screen they may be out of sight
    const to = ui.box.querySelector(".az-can");
    if (e.detail === 0) to?.focus({ preventScroll: true });
    ui.box.querySelector(".az-mine")?.scrollIntoView({ block: "nearest" });
  } else unpick();
}

function show(box, view, ctx, state) {
  if (ui.ctx !== ctx || ui.step !== view.step || ui.play !== state.play || !state.legal.length) ui.pick = null;
  Object.assign(ui, { box, view, ctx, step: view.step }, state);
  draw();
}

const { render, renderPlay, whenIdle } = makeTable({
  cls: "game-azul", show,
  motion: (a, b, was, root, o) => motion(a, b, was, root, { ...o, art: { tile, first } }),
  // the most points, then the most full rows
  winners(view) {
    const worth = view.players.map((q) => 10 * q.score + q.wall.filter((row) => row.every(Boolean)).length), best = Math.max(...worth);
    return view.over ? worth.flatMap((w, p) => (w === best ? [p] : [])) : null;
  },
});
export { render, renderPlay, whenIdle };
