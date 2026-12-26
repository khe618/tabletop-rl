// Carcassonne: the table for replays (render) and play (renderPlay). The views come from
// tabletop_rl/games/carcassonne/plugin.py; ctx.kinds says what is on each kind of tile.
// Everything is drawn here as SVG from that description, no image files.
//
// Laying a tile: click a marked place, turn the tile (click again, the button or R) and
// confirm. Placing a meeple: click a spot on the new tile. Only moves in view.legal can be made.
//
// What happened between two tables is shown by carcassonne_motion.js, the others' turns one step at a
// time (film.js). Its flights go between the things that have a data-at name.

import { motion, SOUNDS } from "./carcassonne_motion.js";
import { makeTable, tellHtml } from "./film.js";

export { SOUNDS };

const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const cap = (s) => s[0].toUpperCase() + s.slice(1);
const many = (n, what) => `${n} ${what}${n === 1 ? "" : "s"}`;
const f1 = (v) => +v.toFixed(1);
const S = 100;                      // a tile's side
const MEEPLES = 7;
const COLORS = ["#d9483b", "#2f6fc0", "#f2c230", "#7a4bb0", "#16171c"];
const EDGES = ["#7c1f17", "#16396a", "#7d5c00", "#3f2263", "#c3cbd1"];

// ------------------------------------------------------------------ the drawing of a tile
// Sides 0 to 3 are north, east, south, west; corner s is where side s begins, clockwise.
const CORNER = [[0, 0], [100, 0], [100, 100], [0, 100]];
const MID = [[50, 0], [100, 50], [50, 100], [0, 50]];
const curve = (a, q, b, t) => [0, 1].map((i) => (1 - t) ** 2 * a[i] + 2 * t * (1 - t) * q[i] + t * t * b[i]);

// The outline of a city that takes up these sides, as points; the inner edge bulges.
function cityShape(sides) {
  if (sides.length === 4) return [...CORNER];
  const has = (s) => sides.includes((s + 4) % 4), out = [];
  for (let s = 0; s < 4; s++) {
    if (has(s)) { out.push(CORNER[s]); continue; }
    if (!has(s - 1)) continue;                    // the bulge began earlier
    let n = 1;
    while (!has(s + n)) n++;
    const a = CORNER[s], b = CORNER[(s + n) % 4];
    const mid = [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2];
    const pull = { 1: .62, 2: .3, 3: 1.26 }[n];   // how far it reaches towards (or past) the middle
    const q = n === 2 ? [50 + (CORNER[(s + 1) % 4][0] - 50) * -pull, 50 + (CORNER[(s + 1) % 4][1] - 50) * -pull]
      : [mid[0] + (50 - mid[0]) * pull, mid[1] + (50 - mid[1]) * pull];
    for (let t = 0; t < 1; t += .1) out.push(curve(a, q, b, t));
  }
  return out;
}
// Its wall: only where the city ends inside the tile, not where it goes on next door.
function wall(ps) {
  const edge = (p, q) => [0, 1].some((i) => p[i] === q[i] && (p[i] === 0 || p[i] === 100));
  let s = "";
  ps.forEach((p, i) => { const q = ps[(i + 1) % ps.length]; if (!edge(p, q)) s += `M${p.map(f1).join(" ")}L${q.map(f1).join(" ")}`; });
  return s;
}
const poly = (ps) => `M${ps.map((p) => p.map(f1).join(" ")).join("L")}Z`;
const inside = ([x, y], ps) => {
  let on = false;
  for (let i = 0, j = ps.length - 1; i < ps.length; j = i++) {
    const [a, b] = ps[i], [c, d] = ps[j];
    if (b > y !== d > y && x < ((c - a) * (y - b)) / (d - b) + a) on = !on;
  }
  return on;
};
const dist = (p, q) => Math.hypot(p[0] - q[0], p[1] - q[1]);

// A road as points: through the tile, round a corner, or from its side to where it ends.
function roadLine(sides, end) {
  const a = MID[sides[0]], b = sides.length > 1 ? MID[sides[1]] : end;
  const straight = sides.length < 2 || (sides[0] + 2) % 4 === sides[1];
  return Array.from({ length: 13 }, (_, i) => (straight ? curve(a, [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2], b, i / 12) : curve(a, [50, 50], b, i / 12)));
}

// Everything about a kind of tile: its picture, a spot for a figure on each part, and shapes to light up.
function design(kind, k) {
  const { parts } = kind, monastery = parts.some((p) => p.kind === "monastery");
  const roads = parts.filter((p) => p.kind === "road"), meet = roads.length > 1;
  const shapes = parts.map((p) => (p.kind === "city" ? cityShape(p.sides) : p.kind === "road" ? roadLine(p.sides, monastery ? [50, 72] : [50, 50]) : null));
  const cities = shapes.filter((_, i) => parts[i].kind === "city");
  const paths = shapes.filter((_, i) => parts[i].kind === "road");
  let seed = 77 + k * 131;
  const rnd = () => ((seed = (seed * 48271) % 2147483647) / 2147483647);

  // which part every point of a fine grid belongs to; fields spread from the half sides
  const G = 34, step = S / G, at = (i) => [(i % G + .5) * step, (Math.floor(i / G) + .5) * step];
  const owner = new Int8Array(G * G).fill(-1);
  for (let i = 0; i < G * G; i++) {
    const p = at(i);
    const t = shapes.findIndex((s, n) => parts[n].kind === "city" && inside(p, s));
    if (t >= 0) owner[i] = t;
    else if (paths.some((line) => line.some((q) => dist(p, q) < 6)) || (meet && dist(p, [50, 50]) < 11)) owner[i] = -2;
    else if (monastery && dist(p, [50, 47]) < 23) owner[i] = parts.findIndex((q) => q.kind === "monastery");
  }
  const HALF = [[25, 0], [75, 0], [100, 25], [100, 75], [75, 100], [25, 100], [0, 75], [0, 25]];
  parts.forEach((p, n) => p.halves.forEach((h) => {
    const [x, y] = HALF[h].map((v) => Math.min(G - 1, Math.floor(v / step)));
    const todo = [y * G + x];
    while (todo.length) {
      const i = todo.pop();
      if (owner[i] !== -1) continue;
      owner[i] = n;
      if (i % G) todo.push(i - 1);
      if (i % G < G - 1) todo.push(i + 1);
      if (i >= G) todo.push(i - G);
      if (i < G * (G - 1)) todo.push(i + G);
    }
  }));
  // the roomiest point of each part, where a figure stands
  const spots = parts.map((p, n) => {
    if (p.kind === "monastery") return [50, 47];
    if (p.kind === "road") { const l = shapes[n]; return l[p.sides.length > 1 ? 6 : monastery ? 4 : 5]; }
    let best = [50, 50], room = -1;
    for (let i = 0; i < G * G; i++) {
      if (owner[i] !== n) continue;
      const a = at(i);
      let r = Math.min(a[0], a[1], S - a[0], S - a[1]) + 4;
      for (let j = 0; j < G * G; j++) if (owner[j] !== n) r = Math.min(r, dist(a, at(j)));
      r -= dist(a, [50, 50]) * .02;
      if (r > room) { room = r; best = a; }
    }
    return best;
  });

  // ---- the picture, one for each quarter turn: houses, pennants and monasteries stay upright
  const stand = [];
  const up = (x, y, svg) => stand.push([x, y, svg]);
  const field = (x, y) => { const i = Math.floor(y / step) * G + Math.floor(x / step); return parts[owner[i]]?.kind; };
  let s = `<rect width="100" height="100" fill="${["#c3cf86", "#bccb82", "#c9d28c"][k % 3]}"/>`;
  // ploughed strips and tufts
  for (let n = 0; n < 9; n++) {
    const x = 8 + rnd() * 84, y = 8 + rnd() * 84;
    if (![[0, 0], [9, 0], [-9, 0], [0, 7], [0, -7]].every(([a, b]) => field(Math.min(99, Math.max(0, x + a)), Math.min(99, Math.max(0, y + b))) === "field")) continue;
    s += n % 3 ? `<path d="M${f1(x - 5)} ${f1(y)}q2.5-5 5 0q2.5-5 5 0" fill="none" stroke="#7f9150" stroke-width="1.6" stroke-linecap="round"/>`
      : `<path d="M${f1(x - 8)} ${f1(y - 3)}h16M${f1(x - 8)} ${f1(y)}h16M${f1(x - 8)} ${f1(y + 3)}h16" stroke="#e0c667" stroke-width="1.8" stroke-dasharray="3 1.5"/>`;
  }
  paths.forEach((l) => {
    const d = `M${l.map((p) => p.map(f1).join(" ")).join("L")}`;
    s += `<path d="${d}" fill="none" stroke="#8d7a5c" stroke-width="11"/><path d="${d}" fill="none" stroke="#f3e7cb" stroke-width="7.5"/>`;
  });
  if (meet) s += `<circle cx="50" cy="50" r="10" fill="#5f7f4a" stroke="#3f5a33" stroke-width="1.5"/><circle cx="46" cy="48" r="4" fill="#7d9c5c"/><circle cx="54" cy="52" r="4.5" fill="#7d9c5c"/>`;
  shapes.forEach((shape, n) => {
    if (parts[n].kind !== "city") return;
    s += `<path d="${poly(shape)}" fill="#d8b9a0"/><path d="${wall(shape)}" stroke="#5a5249" stroke-width="6.5" stroke-linecap="round"/><path d="${wall(shape)}" stroke="#cfc6b4" stroke-width="4" stroke-dasharray="4.5 1.2"/>`;
    // gabled houses, back to front, clear of the edge and of the figure's spot
    const roofs = ["#b5533c", "#8c5a7a", "#c97b3d", "#4f7385"], placed = [];
    for (let y = 9; y < 97; y += 8) {
      for (let x = 8; x < 97; x += 7) {
        const p = [x + rnd() * 3 - 1.5, y + rnd() * 3 - 1.5];
        const clear = [[-6, 0], [6, 0], [0, -9], [-6, 6], [6, 6]].every(([a, b]) => p[0] + a > 1 && p[0] + a < 99 && p[1] + b > 1 && p[1] + b < 99 && inside([p[0] + a, p[1] + b], shape));
        if (!clear || dist(p, spots[n]) < 13 || placed.some((q) => dist(p, q) < 14)) continue;
        placed.push(p);
        const [a, b] = p.map(f1), c = roofs[Math.floor(rnd() * 4)];
        up(a, b, `<path d="M${f1(a - 4.5)} ${b}h9v6h-9z" fill="#fbf1dc" stroke="#5b4636" stroke-width=".8"/><path d="M${f1(a - 6)} ${b}L${a} ${f1(b - 7)}L${f1(a + 6)} ${b}z" fill="${c}" stroke="#5b4636" stroke-width=".8" stroke-linejoin="round"/><path d="M${f1(a - 1)} ${f1(b + 2.5)}h2v3.5h-2z" fill="#5b4636"/>`);
      }
    }
    if (parts[n].pennant) {            // a shield
      const c = shape.length === 4 ? [50, 24] : [0, 1].map((i) => spots[n][i] + (CORNER[parts[n].sides[0]][i] - spots[n][i]) * .32);
      const [x, y] = c.map(f1);
      up(x, y, `<g transform="translate(${x} ${y})" stroke-linejoin="round"><path d="M-8-9H8V0Q8 8 0 11Q-8 8-8 0z" fill="#2f6f9f"/><path d="M0-9H8V0H0zM-8 0H0V11Q-8 8-8 0z" fill="#fbf3dc"/><path d="M-8-9H8V0Q8 8 0 11Q-8 8-8 0z" fill="none" stroke="#3a2c20" stroke-width="1.6"/></g>`);
    }
  });
  if (monastery) up(50, 50, MONASTERY);
  s += `<rect x=".6" y=".6" width="98.8" height="98.8" rx="3" fill="none" stroke="#6b7345" stroke-opacity=".55" stroke-width="1.2"/>`;
  const svg = [0, 90, 180, 270].map((r) => s + (r ? stand.map(([x, y, g]) => `<g transform="rotate(${-r} ${x} ${y})">${g}</g>`) : stand.map((g) => g[2])).join(""));
  return { svg, spots, shapes };
}
const MONASTERY = `<g stroke="#5b4636" stroke-width="1.4" stroke-linejoin="round"><ellipse cx="50" cy="66" rx="25" ry="7" fill="#8ea35c" stroke="none"/><path d="M42 46h28v20H42z" fill="#f6ead0"/><path d="M39 47l6-11h22l6 11z" fill="#a8523f"/>
  <path d="M29 40h14v26H29z" fill="#fdf4e1"/><path d="M27 41l9-14 9 14z" fill="#8c3f35"/><path d="M36 27v-9M32.5 21.5h7" fill="none" stroke-width="2"/><path d="M33 66v-8q3-5 6 0v8z" fill="#5b4636"/><path d="M34 51v-4q2-3 4 0v4zM48 59v-6q2.5-4 5 0v6zM59 59v-6q2.5-4 5 0v6z" fill="#7fa3b5"/></g>`;

let drawn = { kinds: null, list: [] };
const designs = (ctx) => (drawn.kinds === ctx.kinds ? drawn.list : (drawn = { kinds: ctx.kinds, list: ctx.kinds.map(design) }).list);
const turned = ([x, y], turn) => { for (let i = 0; i < turn; i++) [x, y] = [100 - y, x]; return [x, y]; };

// A figure: a hooded skittle, 26 wide and 34 high, standing on (0, 0).
const FIGURE = "M-11 0Q-13-3-10-7L-5-19Q-8-22-7-26Q-5-32 1-34Q0-31 5-29Q8-26 6-21L5-19L10-7Q13-3 11 0Q0 4-11 0Z";
const figure = (p, cls = "") => `<path class="cc-fig ${cls}" d="${FIGURE}" fill="${COLORS[p]}" stroke="${EDGES[p]}" stroke-width="2" stroke-linejoin="round"/><circle cx="0" cy="-24" r="3.6" fill="#fbe6cf" stroke="${EDGES[p]}"/>`;
const icon = (p, cls = "") => `<svg class="cc-icon ${cls}" viewBox="-15 -36 30 40" aria-hidden="true">${figure(p)}</svg>`;

const ui = { box: null, ctx: null, view: null, me: null, play: false, onAct: null, told: false, legal: [], step: null, opts: {}, pick: null, lit: null, zoom: null, drag: null };

// ------------------------------------------------------------------ the map
const tileSvg = (d, x, y, turn, at = "") => `<g${at && ` data-at="${at}"`} transform="translate(${x * S} ${y * S})"><g data-pop><use href="#cc-k${d}-${turn}" transform="rotate(${turn * 90} 50 50)"/></g></g>`;
const pct = (p) => (p >= .995 ? "100" : p < .01 ? "<1" : String(Math.round(100 * p)));

// The map and the ring of places around it, so that it holds still from turn to turn.
function bounds(view) {
  const xs = view.tiles.map((t) => t[0]), ys = view.tiles.map((t) => t[1]);
  const [a, b, c, d] = [Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys)];
  return { x: (a - 1.05) * S, y: (b - 1.05) * S, w: (c - a + 3.1) * S, h: (d - b + 3.1) * S };
}

function mapSvg() {
  const { view, ctx, legal, pick, opts } = ui, ds = designs(ctx);
  const lays = legal.filter((m) => m.kind === "lay"), settles = legal.filter((m) => m.kind === "settle" && m.part != null);
  const demo = opts.demo;
  const next = ui.play || (demo && !demo.reveal) ? null : Object.values(view.next || {})[0];
  const last = view.tiles.length - 1, [lx, ly, lk, lt] = view.tiles[last];
  const spot = (tile, part) => { const [x, y, k, t] = view.tiles[tile], [a, b] = turned(ds[k].spots[part], t); return [x * S + a, y * S + b]; };
  // the bot's odds by place, added up over the ways to turn the tile
  const odds = new Map();
  if (!ui.play) for (const m of (opts.odds || demo?.odds || []).flatMap((r) => r.moves)) {
    const key = m.kind === "lay" ? `${m.x},${m.y}` : `p${m.part}`;
    odds.set(key, { ...m, p: (odds.get(key)?.p || 0) + m.p });
  }
  const shown = [...odds.values()].filter((m) => m.p >= .03);
  const cells = new Map(lays.map((m) => [`${m.x},${m.y}`, m]));

  let s = view.tiles.map(([x, y, k, t], i) => tileSvg(k, x, y, t, `tile-${i}`)).join("");
  if (last > 0 && view.phase !== "over") s += `<rect class="cc-last" x="${lx * S + 1.5}" y="${ly * S + 1.5}" width="97" height="97" rx="4"/>`;
  if (ui.lit != null && view.held[ui.lit]) {
    const h = view.held[ui.lit];
    for (const [i, g] of h.parts) {
      const [x, y, k, t] = view.tiles[i], shape = ds[k].shapes[g];
      const at = `transform="translate(${x * S} ${y * S}) rotate(${t * 90} 50 50)"`;
      if (h.kind === "city") s += `<path class="cc-lit" d="${poly(shape)}" ${at}/>`;
      else if (h.kind === "road") s += `<path class="cc-lit cc-line" d="M${shape.map((p) => p.map(f1).join(" ")).join("L")}" ${at}/>`;
      else { const [a, b] = spot(i, g); s += `<circle class="cc-lit" cx="${f1(a)}" cy="${f1(b)}" r="${h.kind === "monastery" ? 26 : 11}"/>`; }
    }
  }
  for (const [key, m] of cells) {
    if (pick && pick.x === m.x && pick.y === m.y) continue;
    s += `<g class="cc-place" data-place="${key}" role="button" tabindex="0" aria-label="Lay the tile at ${m.x} east, ${m.y} south"><rect x="${m.x * S + 5}" y="${m.y * S + 5}" width="90" height="90" rx="8"/><path d="M${m.x * S + 50} ${m.y * S + 36}v28M${m.x * S + 36} ${m.y * S + 50}h28"/></g>`;
  }
  if (pick) s += `<g class="cc-ghost" data-place="${pick.x},${pick.y}" role="button" tabindex="0" aria-label="Turn the tile">${tileSvg(view.now, pick.x, pick.y, pick.turn)}<rect x="${pick.x * S}" y="${pick.y * S}" width="100" height="100" rx="4"/></g>`;
  if (next?.kind === "lay") s += `<g class="cc-ghost">${tileSvg(view.now, next.x, next.y, next.turn)}<rect x="${next.x * S}" y="${next.y * S}" width="100" height="100" rx="4"/></g>`;
  const owner = new Map();
  view.held.forEach((h, i) => h.parts.forEach(([a, b]) => owner.set(`${a},${b}`, i)));
  s += view.meeples.map(([p, i, g], m) => {
    const [x, y] = spot(i, g), n = owner.get(`${i},${g}`), h = view.held[n];
    const lies = h.kind === "field";           // meeples in a field lie down, as they stay to the end
    const label = `${ctx.seats[p].name}: ${h.kind}, ${h.kind === "field" ? "" : `${many(h.tiles, "tile")}, `}${many(h.worth, "point")} if the game ended now`;
    return `<g class="cc-meeples" data-held="${n}" data-at="meeple-${m}" transform="translate(${f1(x)} ${f1(y)})"><title>${esc(label)}</title><g data-pop><g transform="${lies ? "rotate(-90) translate(0 17)" : "translate(0 16)"}">${figure(p)}</g></g></g>`;
  }).join("");
  s += settles.map((m) => settleSpot(m, spot(last, m.part))).join("");
  if (next?.kind === "settle" && next.part != null) {
    const [x, y] = spot(last, next.part);
    s += `<g class="cc-spot cc-chosen" transform="translate(${f1(x)} ${f1(y)})"><circle r="17"/><g transform="translate(0 12) scale(.75)">${figure(view.turn)}</g></g>`;
  }
  for (const m of shown) {
    if (m.kind === "settle" && m.part == null) continue;
    const [x, y] = m.kind === "lay" ? [m.x * S + 50, m.y * S + (next?.x === m.x && next?.y === m.y ? 12 : 50)] : spot(last, m.part).map((v, i) => v + (i ? -20 : 0));
    s += `<g class="cc-odds" transform="translate(${f1(x)} ${f1(y)})"><rect x="-23" y="-13" width="46" height="26" rx="13"/><text y="7">${pct(m.p)}%</text></g>`;
  }
  const b = ui.zoom || bounds(view);
  return `<svg class="cc-map" viewBox="${[b.x, b.y, b.w, b.h].map(f1).join(" ")}" role="group" aria-label="The land so far, ${many(view.tiles.length, "tile")}"><defs>${[...new Set(s.match(/(?<=#cc-k)\d+-\d/g))].map((id) => { const [k, r] = id.split("-"); return `<g id="cc-k${id}">${ds[k].svg[r]}</g>`; }).join("")}</defs>${s}</svg>`;
}
function settleSpot(m, [x, y]) {
  const word = `Place a meeple ${partWord(ui.ctx, ui.view.tiles.at(-1)[2], m.part)}`;
  return `<g class="cc-spot" data-act="${m.index}" role="button" tabindex="0" transform="translate(${f1(x)} ${f1(y)})" aria-label="${word}"><title>${word}</title><circle r="13"/><g transform="translate(0 9) scale(.58)">${figure(ui.me)}</g></g>`;
}
const partWord = (ctx, k, g) => ({ city: "in the city", road: "on the road", monastery: "at the monastery", field: "in the field" })[ctx.kinds[k].parts[g].kind];

// ------------------------------------------------------------------ the panel
const small = (k, turn = 0, over = "") => `<svg class="cc-tile${over ? " cc-big" : ""}" viewBox="0 0 100 100"${over ? "" : ` aria-hidden="true"`}><g transform="rotate(${turn * 90} 50 50)">${designs(ui.ctx)[k].svg[turn]}</g>${over}</svg>`;

function promptHtml() {
  const { view, ctx, legal, pick } = ui;
  // while the others' turns are shown, the next tile waits here
  if (ui.told) return `${view.now != null ? small(view.now) : ""}<div class="cc-told">${tellHtml(view, ctx)}</div>`;
  if (view.phase === "over") return `<p>The game is over.</p>`;
  const who = esc(ctx.seats[view.turn].name);
  if (!legal.length) {
    const what = view.phase === "lay" ? "lays this tile" : "may place a meeple on the new tile";
    return `${view.now != null ? small(view.now) : small(view.tiles.at(-1)[2], view.tiles.at(-1)[3])}<p>${ui.play && view.to_act.length ? `Waiting for ${who}, who ${what}.` : `${who} ${what}.`}</p>`;
  }
  if (view.phase === "lay") {
    const ways = pick ? legal.filter((m) => m.x === pick.x && m.y === pick.y) : [];
    return `${small(view.now, pick?.turn || 0)}<div><p>${pick ? (ways.length > 1 ? "Turn it if you like, then lay it." : "It fits here one way only.") : "Your turn. Pick a marked place for this tile."}</p>
      <p class="cc-go">${pick ? `<button type="button" class="cc-main" data-act="${pick.index}">Lay it here</button>${ways.length > 1 ? `<button type="button" data-turn>Turn</button>` : ""}<button type="button" data-cancel>Cancel</button>` : ""}</p></div>`;
  }
  const t = view.tiles.at(-1);
  const spots = legal.filter((m) => m.part != null).map((m) => settleSpot(m, turned(designs(ctx)[t[2]].spots[m.part], t[3]))).join("");
  return `${small(t[2], t[3], spots)}<div><p>Place a meeple on the new tile? Pick a spot, or:</p><p class="cc-go"><button type="button" class="cc-main" data-act="${legal.find((m) => m.part == null).index}">No meeple</button></p></div>`;
}

function seatHtml(p) {
  const { view, ctx, me } = ui, q = view.players[p], on = view.to_act.includes(p);
  return `<section class="cc-seat${on ? " cc-on" : ""}" style="--p:${COLORS[p]}">
    <h3><span>${esc(ctx.seats[p].name)}${ui.play && p === me && ctx.seats[p].name !== "You" ? " (you)" : ""}</span><b>${q.score}</b></h3>
    <p class="cc-hand" data-at="hand-${p}" data-n="${q.supply}" aria-label="${many(q.supply, "meeple")} in hand">${Array.from({ length: MEEPLES }, (_, i) => icon(p, i < q.supply ? "" : "cc-out")).join("")}</p>
    <p class="cc-by">${["cities", "roads", "monasteries", "fields"].map((k) => `<span>${cap(k)} <b>${q.by[k]}</b></span>`).join("")}</p>
    <p class="cc-recent">${q.recent.length ? esc(cap(q.recent.join(", "))) : ""}</p></section>`;
}

function leftHtml() {
  const { view, ctx } = ui;
  const kinds = view.left_by_kind.map((n, k) => (n ? `<span title="${many(n, "tile")} like this left">${small(k)}<b>${n}</b></span>` : "")).join("");
  return `<details class="cc-left"${ui.open ? " open" : ""}><summary>${many(view.left, "tile")} left to draw${view.aside.length ? `, ${view.aside.length} set aside` : ""}</summary><div>${kinds}</div></details>`;
}

function draw() {
  const { box, view, opts } = ui;
  const root = document.createElement("div");
  root.className = `game-carcassonne cc cc-n${view.players.length}${opts.demo ? " cc-demo" : ""}`;
  root.innerHTML = `<div class="cc-land" data-at="land">${mapSvg()}${opts.demo ? "" : `<div class="cc-zoom"><button type="button" data-zoom="0.75" aria-label="Closer">+</button><button type="button" data-zoom="1.34" aria-label="Further away">−</button><button type="button" data-zoom="0" ${ui.zoom ? "" : "disabled"}>Whole map</button></div>`}</div>
    <div class="cc-side"><div data-at="now" class="cc-prompt${ui.legal.length ? " cc-yours" : ""}" aria-live="polite">${promptHtml()}</div>${view.players.map((_, p) => seatHtml(p)).join("")}${leftHtml()}</div>`;
  const old = box.querySelector(":scope > .game-carcassonne"), scroll = old?.querySelector(".cc-side")?.scrollTop || 0;
  if (old) old.replaceWith(root); else box.replaceChildren(root);
  root.querySelector(".cc-side").scrollTop = scroll;
  root.addEventListener("click", click);
  root.addEventListener("keydown", keys);
  root.querySelector(".cc-left").addEventListener("toggle", (e) => { ui.open = e.target.open; });
  const land = root.querySelector(".cc-land");
  land.addEventListener("pointerover", (e) => light(e.target.closest("[data-held]")));
  if (opts.demo) return;
  land.addEventListener("wheel", (e) => { e.preventDefault(); zoomBy(e.deltaY < 0 ? .85 : 1.18, e); }, { passive: false });
  land.addEventListener("pointerdown", grab);
}

function light(el) {
  const n = el ? +el.dataset.held : null;
  if (n === ui.lit || ui.drag) return;
  ui.lit = n;
  draw();
}

// ------------------------------------------------------------------ moving about the map
const svgOf = () => ui.box.querySelector(".cc-map");
function frame() { const b = svgOf().viewBox.baseVal; return { x: b.x, y: b.y, w: b.width, h: b.height }; }
function look(b) {
  ui.zoom = b;
  svgOf().setAttribute("viewBox", [b.x, b.y, b.w, b.h].map(f1).join(" "));
  ui.box.querySelector('[data-zoom="0"]').disabled = false;
}
function zoomBy(by, e) {
  const b = frame(), svg = svgOf();
  if ((by < 1 && b.w < 260) || (by > 1 && b.w > 9000)) return;
  let c = { x: b.x + b.w / 2, y: b.y + b.h / 2 };
  if (e) c = new DOMPoint(e.clientX, e.clientY).matrixTransform(svg.getScreenCTM().inverse());
  look({ x: c.x - (c.x - b.x) * by, y: c.y - (c.y - b.y) * by, w: b.w * by, h: b.h * by });
}
const fingers = new Map();
function grab(e) {
  if (e.button || e.target.closest(".cc-zoom")) return;
  fingers.set(e.pointerId, [e.clientX, e.clientY]);
  if (fingers.size > 1) { ui.drag = { pinch: true, moved: true }; return; }
  const from = [e.clientX, e.clientY], start = frame(), scale = svgOf().getScreenCTM().a;
  ui.drag = { moved: false };
  const move = (m) => {
    if (!fingers.has(m.pointerId)) return;
    if (fingers.size === 2) {
      const gap = () => { const [a, b] = [...fingers.values()]; return Math.hypot(a[0] - b[0], a[1] - b[1]); };
      const was = gap();
      fingers.set(m.pointerId, [m.clientX, m.clientY]);
      const [a, b] = [...fingers.values()];
      zoomBy(was / Math.max(1, gap()), { clientX: (a[0] + b[0]) / 2, clientY: (a[1] + b[1]) / 2 });
      return;
    }
    fingers.set(m.pointerId, [m.clientX, m.clientY]);
    if (ui.drag?.pinch) return;
    const dx = m.clientX - from[0], dy = m.clientY - from[1];
    if (!ui.drag.moved && Math.hypot(dx, dy) < 6) return;
    ui.drag.moved = true;
    look({ ...start, x: start.x - dx / scale, y: start.y - dy / scale });
  };
  const up = (m) => {
    fingers.delete(m.pointerId);
    if (fingers.size) return;
    window.removeEventListener("pointermove", move);
    window.removeEventListener("pointerup", up);
    window.removeEventListener("pointercancel", up);
    const moved = ui.drag?.moved;
    ui.drag = null;
    ui.dragged = moved;                    // the click that ends a drag isn't a click
    setTimeout(() => { ui.dragged = false; }, 0);
  };
  window.addEventListener("pointermove", move);
  window.addEventListener("pointerup", up);
  window.addEventListener("pointercancel", up);
}

// ------------------------------------------------------------------ choosing
function pickAt(key) {
  const ways = ui.legal.filter((m) => m.kind === "lay" && `${m.x},${m.y}` === key);
  if (!ways.length) return;
  const i = ui.pick ? ways.findIndex((m) => m.index === ui.pick.index) : -1;
  ui.pick = ways[(i + 1) % ways.length];
  draw();
  ui.box.querySelector(".cc-ghost")?.focus({ preventScroll: true });
}
function act(index) {
  const go = ui.onAct;
  ui.onAct = null;                         // one move at a time; the next view brings it back
  go?.(index);
}
function click(e) {
  if (ui.dragged) return;
  const el = e.target.closest("[data-act], [data-place], [data-turn], [data-cancel], [data-zoom], [data-held]");
  if (!el) return;
  const d = el.dataset;
  if (d.act != null) act(+d.act);
  else if (d.place != null) pickAt(d.place);
  else if (d.turn != null) pickAt(`${ui.pick.x},${ui.pick.y}`);
  else if (d.cancel != null) { ui.pick = null; draw(); }
  else if (d.held != null) light(el);
  else if (d.zoom === "0") { ui.zoom = null; draw(); }
  else zoomBy(+d.zoom);
}
function keys(e) {
  const el = e.target.closest?.("[data-place], .cc-spot");
  if ((e.key === "Enter" || e.key === " ") && el) {
    e.preventDefault();
    if (el.dataset.act != null) act(+el.dataset.act);
    else if (e.key === "Enter" && el.classList.contains("cc-ghost")) act(ui.pick.index);
    else pickAt(el.dataset.place);
  } else if (e.key.toLowerCase() === "r" && ui.pick) pickAt(`${ui.pick.x},${ui.pick.y}`);
  else if (e.key === "Escape" && ui.pick) { ui.pick = null; draw(); }
}

function show(box, view, ctx, state) {
  if (ui.ctx !== ctx) Object.assign(ui, { zoom: null, open: false });
  if (ui.ctx !== ctx || ui.step !== view.step || ui.play !== state.play || ui.me !== state.me || !state.legal.length) Object.assign(ui, { pick: null, lit: null });
  Object.assign(ui, { box, view, ctx, step: view.step }, state);
  draw();
}

const { render, renderPlay, whenIdle } = makeTable({
  cls: "game-carcassonne",
  show(box, view, ctx, state) {
    if (state.opts.demo) ui.zoom = null;
    show(box, view, ctx, { ...state, me: state.opts.seat ?? null });
  },
  motion: (a, b, was, root, o) => motion(a, b, was, root, { ...o, art: { tile: small, meeple: icon } }),
  own: (e, seat) => e.seat === seat,
  news: (view) => view.happened.length > 0,
  winners(view) {
    const best = Math.max(...view.players.map((q) => q.score));
    return view.phase === "over" ? view.players.flatMap((q, p) => (q.score === best ? [p] : [])) : null;
  },
});
export { render, renderPlay, whenIdle };
