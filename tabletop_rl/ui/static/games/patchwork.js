// Patchwork: the table for replays (render) and play (renderPlay). The views come from
// tabletop_rl/games/patchwork/plugin.py; ctx is its static data (pieces, incomes, seats).
// Everything is drawn here as SVG, no image files.
//
// Buying: choose a patch, move it over your quilt (pointer or arrow keys), turn it with R and
// mirror it with F, click to set it down, and place it. The game takes that as two moves,
// buying and placing, so the second is sent when the table comes back from the first. Only
// moves in view.legal are ever sent.
//
// What happened between two tables is shown by patchwork_motion.js, the others' turns one step at a
// time (film.js). Its flights go between the things that have a data-at name.

import { makeTable, tellHtml } from "./film.js";
import { motion, SOUNDS } from "./patchwork_motion.js";

export { SOUNDS };

const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const many = (n, what) => `${n} ${what}${n === 1 ? "" : "s"}`;
const cap = (s) => s[0].toUpperCase() + s.slice(1);
const range = (n) => [...Array(n).keys()];
const N = 9, C = 40;               // cells of a side, units of a cell in the drawings

// ------------------------------------------------------------------ cloth
// Every patch has a fabric of its own: a color, a second color and a print.
const COLORS = [["#c4404c", "#f3aca3"], ["#34568f", "#a3bfe8"], ["#3b8659", "#b0dcb2"], ["#e0a531", "#fff0bd"], ["#7b4a8e", "#dab8e4"],
  ["#2a868d", "#a9e2dd"], ["#dc7f98", "#fde0e6"], ["#efdfae", "#c58b4a"], ["#8dbfdc", "#f4fbfe"], ["#8b993c", "#e3e9ab"]];
const HUE = [3, 1, 6, 5, 7, 0, 9, 2, 4, 8, 0, 5, 3, 1, 9, 0, 6, 2, 8, 4, 1, 7, 2, 3, 5, 0, 1, 4, 9, 8, 2, 6, 3];
const PRINTS = [
  (b) => `<circle cx="10" cy="10" r="3.500" fill="${b}"/><circle cx="30" cy="30" r="3.500" fill="${b}"/>`,                       // dots
  (b) => `<path d="M5 0V40M15 0V40M25 0V40M35 0V40" stroke="${b}" stroke-width="3" stroke-opacity=".8"/>`,                      // stripes
  (b) => `<path d="M10 0V40M30 0V40M0 10H40M0 30H40" stroke="${b}" stroke-width="10" stroke-opacity=".38"/>`,                   // gingham
  (b) => `<path d="M0 10 10 0 20 10 30 0 40 10M0 30 10 20 20 30 30 20 40 30" fill="none" stroke="${b}" stroke-width="3"/>`,      // zigzag
  (b) => [[10, 10], [30, 30]].map(([x, y]) => `<path d="M${x} ${y - 5.5}V${y + 5.5}M${x - 4.8} ${y - 2.7}l9.600 5.400M${x - 4.8} ${y + 2.7}l9.600-5.400" stroke="${b}" stroke-width="3.400" stroke-linecap="round"/>`).join(""),   // flowers
  (b) => `<path d="M20 0 40 20 20 40 0 20Z" fill="none" stroke="${b}" stroke-width="2.500"/><circle cx="20" cy="20" r="2.500" fill="${b}"/><circle r="2.500" fill="${b}"/><circle cx="40" r="2.500" fill="${b}"/><circle cy="40" r="2.500" fill="${b}"/><circle cx="40" cy="40" r="2.500" fill="${b}"/>`,   // diamonds
  (b) => `<path d="M0 20 20 0H40V20L20 40H0Z" fill="${b}" fill-opacity=".45"/>`,                                                  // slanting bands
];
const PRINT = [0, 1, 2, 3, 4, 5, 6, 0, 1, 2, 3, 4, 5, 6, 0, 1, 3, 2, 4, 5, 0, 6, 4, 1, 2, 6, 3, 0, 1, 5, 6, 4, 2];

const DEFS = `<svg class="pw-defs" aria-hidden="true"><defs>${HUE.map((h, i) => `<pattern id="pw-f${i}" width="40" height="40" patternUnits="userSpaceOnUse"><rect width="40" height="40" fill="${COLORS[h][0]}"/>${PRINTS[PRINT[i]](COLORS[h][1])}</pattern>`).join("")}</defs></svg>`;

const holes = (r) => [[-1, -1], [1, -1], [-1, 1], [1, 1]].map(([x, y]) => `<circle cx="${x * r}" cy="${y * r}" r="1.300" fill="#4a3524"/>`).join("");
const button = (x, y, r = 10, gone = false) => `<g class="${gone ? "pw-gone" : ""}" transform="translate(${x} ${y}) scale(${r / 10})"><circle r="10" fill="#fffaf0" stroke="#4a3524" stroke-width="1.600"/><circle r="6.800" fill="none" stroke="#b79b78" stroke-width="1.200"/>${holes(2.3)}</g>`;
const leather = (x, y, r = 8) => `<g transform="translate(${x} ${y}) scale(${r / 8})"><rect x="-8" y="-8" width="16" height="16" rx="2.500" fill="#8a5a35" stroke="#3f2713" stroke-width="1.300"/><rect x="-5" y="-5" width="10" height="10" rx="1" fill="none" stroke="#f0d9b5" stroke-width="1.300" stroke-dasharray="2.500 1.500"/></g>`;
const ICON = {
  button: `<svg class="pw-i" viewBox="-11 -11 22 22" aria-hidden="true">${button(0, 0)}</svg>`,
  time: `<svg class="pw-i" viewBox="0 0 20 20" aria-hidden="true"><path d="M4 2H16M4 18H16M5.500 2C5.500 8 9 8 9 10S5.500 12 5.500 18M14.500 2C14.500 8 11 8 11 10S14.500 12 14.500 18" fill="none" stroke="#2a2420" stroke-width="1.800" stroke-linecap="round"/><path d="M7 17C7 14 9 13.500 10 12.500 11 13.500 13 14 13 17Z" fill="#2a2420"/></svg>`,
  // a button sewn on cloth: what an income space pays
  income: `<svg class="pw-i" viewBox="-12 -12 24 24" aria-hidden="true"><rect x="-11" y="-11" width="22" height="22" rx="3" fill="#c4404c"/>${button(0, 0, 8)}</svg>`,
  open: `<svg class="pw-i" viewBox="0 0 20 20" aria-hidden="true"><rect x="2.500" y="2.500" width="15" height="15" fill="none" stroke="#2a2420" stroke-width="1.800" stroke-dasharray="3.500 2.500"/></svg>`,
};

// Cells as [row, column]; the outline of a piece as line segments, on a grid of C units.
const key = (r, c) => r * N + c;
function edges(cells) {
  const has = new Set(cells.map(([r, c]) => `${r},${c}`));
  return cells.map(([r, c]) => {
    const x = c * C, y = r * C;
    return (has.has(`${r - 1},${c}`) ? "" : `M${x} ${y}h${C}`) + (has.has(`${r + 1},${c}`) ? "" : `M${x} ${y + C}h${C}`)
      + (has.has(`${r},${c - 1}`) ? "" : `M${x} ${y}v${C}`) + (has.has(`${r},${c + 1}`) ? "" : `M${x + C} ${y}v${C}`);
  }).join("");
}
const area = (cells) => cells.map(([r, c]) => `M${c * C} ${r * C}h${C}v${C}h${-C}Z`).join("");

// The same outline a little further in, as a seam: longer at an inward corner, shorter at an outward one.
function seam(cells, d = 5) {
  const has = new Set(cells.map(([r, c]) => `${r},${c}`)), at = (r, c) => has.has(`${r},${c}`);
  const end = (beside, across) => (!beside ? d : across ? -d : 0);
  return cells.map(([r, c]) => {
    const x = c * C, y = r * C, X = x + C, Y = y + C, up = at(r - 1, c), down = at(r + 1, c), left = at(r, c - 1), right = at(r, c + 1);
    return (up ? "" : `M${x + end(left, at(r - 1, c - 1))} ${y + d}H${X - end(right, at(r - 1, c + 1))}`)
      + (down ? "" : `M${x + end(left, at(r + 1, c - 1))} ${Y - d}H${X - end(right, at(r + 1, c + 1))}`)
      + (left ? "" : `M${x + d} ${y + end(up, at(r - 1, c - 1))}V${Y - end(down, at(r + 1, c - 1))}`)
      + (right ? "" : `M${X - d} ${y + end(up, at(r - 1, c + 1))}V${Y - end(down, at(r + 1, c + 1))}`);
  }).join("");
}

// One piece of cloth, or a leather patch.
function cloth(ctx, piece, cells, cls = "") {
  const hide = piece === ctx.leather, g = ctx.pieces[piece];
  const sorted = [...cells].sort((a, b) => a[0] - b[0] || a[1] - b[1]);
  const buttons = range(hide ? 0 : g.income).map((i) => { const [r, c] = sorted[Math.floor((i + .5) * sorted.length / g.income)]; return button((c + .5) * C, (r + .5) * C, 11.5); }).join("");
  return `<g class="${cls}"><path class="pw-sheet" d="${area(cells)}" fill="${hide ? "#8a5a35" : `url(#pw-f${piece})`}"/><path class="pw-seam" d="${seam(cells)}"/><path class="pw-edge" d="${edges(cells)}"/>${buttons}</g>`;
}
const shapeCells = (shape) => shape.flatMap((row, r) => [...row].flatMap((x, c) => (x === "#" ? [[r, c]] : [])));
const spread = (cells) => [Math.max(...cells.map((x) => x[0])) + 1, Math.max(...cells.map((x) => x[1])) + 1];
const flat = (cells) => {                       // lying down, for the circle
  const [h, w] = spread(cells);
  return h > w ? cells.map(([r, c]) => [c, h - 1 - r]) : cells;
};
function loose(ctx, piece, size) {
  const cells = flat(shapeCells(ctx.pieces[piece].shape)), [h, w] = spread(cells);
  return `<svg class="pw-glass" viewBox="-4 -4 ${w * C + 8} ${h * C + 8}" width="${Math.round(w * size + size / 5)}" height="${Math.round(h * size + size / 5)}" aria-hidden="true">${cloth(ctx, piece, cells)}</svg>`;
}

// ------------------------------------------------------------------ state
const ui = { box: null, ctx: null, view: null, me: 0, play: false, spectator: false, onAct: null, told: false, legal: [], step: null, opts: {},
  pick: null,       // {slot, piece, cells (from 0, 0), r, c, set}: the patch being tried out; slot null: it is at hand
  queued: null };   // cells to place once the patch is bought

const seatColor = (p) => `var(--p${p})`;
const filledOf = (view, p) => new Set(view.players[p].sewn.flatMap((g) => g[1]));

// ------------------------------------------------------------------ the time board
const TRACK = ["#e9c9a4", "#bcd3c0", "#e8b9ae", "#c9d6e6", "#eadfae", "#d5c3dc"];
const LINEN = "#f4eddd";

// The spaces as a strip (two rows of them where it's narrow), with buttons where income is paid and the leather patches.
function trackHtml(view, to) {
  const { ctx } = ui, narrow = ui.box.clientWidth <= (ui.opts.demo ? 560 : 760), per = narrow ? 27 : ctx.end + 1, W = narrow ? 13 : 22, R = narrow ? 8 : 10, H = 74;
  const rows = Math.ceil((ctx.end + 1) / per), at = (h) => [8 + (h % per) * W + W / 2, Math.floor(h / per) * H + 44];
  const cells = range(ctx.end + 1).map((h) => {
    const [x, y] = at(h);
    return `<rect x="${x - W / 2}" y="${y - 13}" width="${W - 1.5}" height="26" rx="3" fill="${h === ctx.end ? "#d9826f" : TRACK[h % TRACK.length]}" stroke="#8c7a63" stroke-width=".8" stroke-dasharray="3 2"/>${h % 10 === 0 || h === ctx.end ? `<text x="${x}" y="${y + 27}">${h}</text>` : ""}`;
  }).join("");
  const last = Math.min(...view.players.map((q) => q.time));
  const signs = ctx.incomes.map((h) => { const [x, y] = at(h); return button(x, y - 23, 7.5, h <= last); }).join("")
    + ctx.leathers.map((h) => { const [x, y] = at(h); return view.leathers.includes(h) ? `<g data-at="leather-${h}">${leather(x, y - 23, 7)}</g>` : ""; }).join("");
  const same = view.players[0].time === view.players[1].time;
  const men = view.players.map((q, p) => {
    const [x, y] = at(q.time), dy = same ? (p === (view.to_act[0] ?? view.first) ? -7 : 8) : 0;
    return { p, html: `<g data-at="man-${p}" data-pop><circle cx="${x}" cy="${y + dy}" r="${R}" fill="${seatColor(p)}" stroke="#fff" stroke-width="2"/><text class="pw-who" x="${x}" y="${y + dy + 5}">${p + 1}</text></g>` };
  }).sort((a, b) => (a.p === view.to_act[0]) - (b.p === view.to_act[0])).map((m) => m.html).join("");
  const goal = to == null ? "" : (([x, y]) => `<circle class="pw-to" cx="${x}" cy="${y}" r="${R}"/>`)(at(to));
  const label = `Time board: ${view.players.map((q, p) => `${ui.ctx.seats[p].name} on space ${q.time}`).join(", ")} of ${ctx.end}`;
  return `<svg class="pw-track" viewBox="0 0 ${16 + per * W} ${rows * H + 2}" role="img" aria-label="${esc(label)}">${cells}${signs}${goal}${men}</svg>`;
}

// ------------------------------------------------------------------ the circle
const price = (g) => `<span title="Cost">${ICON.button}${g.cost}</span><span title="Time: spaces you move">${ICON.time}${g.time}</span>`;
function circleHtml(view, next, odds) {
  const { ctx, legal, pick } = ui;
  const reach = view.circle.slice(0, 3).map((k, i) => {
    const g = ctx.pieces[k], can = legal.some((m) => m.kind === "buy" && m.slot === i), sel = pick?.slot === i || ui.queued?.slot === i;
    const p = odds?.find((m) => m.kind === "buy" && m.slot === i)?.p;
    const cls = `pw-offer${sel ? " pw-sel" : ""}${next?.kind === "buy" && next.slot === i ? " pw-next" : ""}${ui.play && legal.length && !can ? " pw-cant" : ""}`;
    const label = `${cap(g.name)}: ${many(g.cost, "button")}, ${g.time} time, income ${g.income}, ${many(g.size, "square")}`;
    const inside = `${p >= .005 ? `<b class="pw-odds">${Math.round(100 * p)}%</b>` : ""}${loose(ctx, k, 17)}<span class="pw-price">${price(g)}</span>`;
    return can ? `<button type="button" class="${cls}" data-slot="${i}" data-at="slot-${i}" aria-pressed="${sel}" aria-label="${esc(label)}" title="${esc(label)}">${inside}</button>`
      : `<div class="${cls}" data-at="slot-${i}" role="img" aria-label="${esc(label)}" title="${esc(label)}">${inside}</div>`;
  }).join("");
  const later = view.circle.slice(3).map((k) => { const g = ctx.pieces[k]; return `<span title="${esc(`${cap(g.name)}: ${many(g.cost, "button")}, ${g.time} time, income ${g.income}`)}">${loose(ctx, k, 9)}<b class="pw-price"><span>${ICON.button}${g.cost}</span><span>${ICON.time}${g.time}</span></b></span>`; }).join("");
  return `<section class="pw-circle" aria-label="Patches to buy"><div class="pw-reach">${reach || "No patches are left."}</div>${later ? `<div class="pw-later" tabindex="0" role="group" aria-label="Patches after these, in order">${later}</div>` : ""}</section>`;
}

// ------------------------------------------------------------------ trying a patch out
const pickCells = (k = ui.pick) => k.cells.map(([r, c]) => [r + k.r, c + k.c]);
function fits(cells, filled = filledOf(ui.view, ui.me)) {
  return cells.every(([r, c]) => r >= 0 && c >= 0 && r < N && c < N && !filled.has(key(r, c)));
}
function norm(cells) {
  const r0 = Math.min(...cells.map((x) => x[0])), c0 = Math.min(...cells.map((x) => x[1]));
  return cells.map(([r, c]) => [r - r0, c - c0]);
}
const turnCells = (cells) => norm(cells.map(([r, c]) => [c, -r]));
const flipCells = (cells) => norm(cells.map(([r, c]) => [r, -c]));
function inBounds(k) {
  const [h, w] = spread(k.cells);
  k.r = Math.max(0, Math.min(N - h, k.r));
  k.c = Math.max(0, Math.min(N - w, k.c));
  return k;
}
// The first place where it fits, trying the turned and mirrored ones too.
function start(slot, piece) {
  const filled = filledOf(ui.view, ui.me);
  let cells = norm(flat(shapeCells(ui.ctx.pieces[piece].shape)));
  for (let i = 0; i < 8; i++) {
    const [h, w] = spread(cells);
    for (let r = 0; r <= N - h; r++) for (let c = 0; c <= N - w; c++) {
      const k = { slot, piece, cells, r, c, set: false };
      if (fits(pickCells(k), filled)) return k;
    }
    cells = i === 3 ? flipCells(cells) : turnCells(cells);
  }
  return null;
}
function reshape(how) {
  const k = ui.pick, [h, w] = spread(k.cells);
  const cells = how(k.cells), [h2, w2] = spread(cells);
  ui.pick = inBounds({ ...k, cells, r: k.r + Math.round((h - h2) / 2), c: k.c + Math.round((w - w2) / 2) });
  draw();
}
// What a pick leads to: the time, the buttons, who is next.
function outcome(view) {
  const { ctx, me, pick } = ui, q = view.players[me], other = view.players[1 - me], g = ctx.pieces[pick.piece];
  const to = Math.min(ctx.end, q.time + g.time);
  const incomes = ctx.incomes.filter((b) => b > q.time && b <= to).length;
  const out = [];
  if (incomes) out.push(`you get ${many(incomes * (q.income + g.income), "button")} of income`);
  if (view.leathers[0] <= to) out.push("you get the leather patch");
  if (pick.piece !== ctx.leather && to <= other.time) out.push("you move again");
  return { to, words: out.join(", ") };
}

// ------------------------------------------------------------------ the quilts
function quiltHtml(view, p, { mine, next, odds }) {
  const { ctx } = ui, q = view.players[p], seat = ctx.seats[p], acting = view.to_act.includes(p);
  const pick = mine ? ui.pick : null, S = N * C;
  const lines = range(N - 1).map((i) => `M${(i + 1) * C} 0V${S}M0 ${(i + 1) * C}H${S}`).join("");
  const rc = (cells) => cells.map((c) => [Math.floor(c / N), c % N]);
  const patches = q.sewn.map(([k, cells], i) => `<g data-at="patch-${p}-${i}" data-pop>${cloth(ctx, k, rc(cells))}</g>`).join("");
  const fresh = pick || next?.kind === "place" ? "" : q.sewn.slice(q.sewn.length - q.fresh).map((g) => `<path class="pw-new" d="${edges(rc(g[1]))}"/>`).join("");
  // where the bot might put the piece: the more likely, the lighter
  let heat = "";
  if (odds?.some((m) => m.kind === "place") && next?.kind !== "place") {
    const by = new Map();
    odds.filter((m) => m.kind === "place").forEach((m) => m.cells.forEach((c) => by.set(c, (by.get(c) || 0) + m.p)));
    heat = [...by].map(([c, x]) => `<rect class="pw-heat" x="${(c % N) * C}" y="${Math.floor(c / N) * C}" width="${C}" height="${C}" fipw-opacity="${(.75 * Math.min(1, x)).toFixed(2)}"/>`).join("");
  }
  let ghost = "";
  if (pick) ghost = cloth(ctx, pick.piece, pickCells(), `pw-ghost${fits(pickCells()) ? "" : " pw-bad"}`);
  else if (mine && ui.queued) ghost = cloth(ctx, ui.queued.piece, rc(ui.queued.cells), "pw-ghost");
  else if (next?.kind === "place") ghost = cloth(ctx, next.piece, rc(next.cells), "pw-ghost");
  const has = (icon, n, what, at = "") => `<span class="pw-has"${at && ` data-at="${at}"`} title="${what}">${icon}<span aria-label="${n} ${what}">${n}</span></span>`;
  const label = `${mine && ui.play ? "Your quilt" : `Quilt of ${seat.name}`}: ${N * N - q.open} of ${N * N} squares filled`;
  const about = q.recent.length ? cap(q.recent.join(", ")) : "";
  return `<section class="pw-quilt${acting ? " pw-acting" : ""}" style="--c:${seatColor(p)}" aria-label="${esc(label)}">
    <header><h3><i class="pw-dot"></i><span>${esc(seat.name)}</span></h3>${has(ICON.button, q.buttons, "buttons", `buttons-${p}`)}${has(ICON.income, q.income, "income: buttons at every income space")}${has(ICON.open, q.open, `empty squares, each costs ${ctx.open_cost}`)}</header>
    <svg class="pw-cloth${pick ? " pw-placing" : ""}" data-at="quilt-${p}" viewBox="0 0 ${S} ${S}" ${pick ? `tabindex="0" role="application" aria-label="Your quilt. Arrow keys move the ${esc(ctx.pieces[pick.piece].name)}, R turns it, F mirrors it, Enter places it."` : `role="img" aria-label="${esc(label)}"`}>
      <rect width="${S}" height="${S}" fill="${LINEN}"/><path class="pw-grid" d="${lines}"/>${patches}${heat}${fresh}${ghost}</svg>
    <p class="pw-note"><span title="${esc(about)}">${esc(about)}</span><b>${view.square === p ? `${ctx.square[0]} by ${ctx.square[0]}: +${ctx.square[1]} · ` : ""}${q.score < 0 ? `−${-q.score}` : q.score} points ${view.over ? "" : "now"}</b></p>
  </section>`;
}

// ------------------------------------------------------------------ the prompt
function promptHtml(view, next, odds) {
  const { ctx, legal, pick, me } = ui;
  if (ui.told) return tellHtml(view, ctx);
  if (view.over) return `${esc(ctx.seats[view.players[0].score === view.players[1].score ? view.first : +(view.players[1].score > view.players[0].score)].name)} wins.`;
  const advances = (p) => Math.min(ctx.end, view.players[1 - p].time + 1) - view.players[p].time;
  if (ui.queued) return `Placing the ${esc(ctx.pieces[ui.queued.piece].name)}.`;
  if (!legal.length) {
    const p = view.to_act[0], who = esc(ctx.seats[p].name);
    if (ui.play) return `Waiting for ${who}.`;
    if (view.hand != null) return `${who} places the ${esc(ctx.pieces[view.hand].name)}.`;
    const chance = odds?.find((m) => m.kind === "advance")?.p;
    const n = advances(p);
    return `${who} can buy one of the first three patches, or <span class="pw-advance${next?.kind === "advance" ? " pw-next" : ""}">advance ${many(n, "space")} for ${many(n, "button")}${chance >= .005 ? ` (${Math.round(100 * chance)}%)` : ""}</span>`;
  }
  if (pick) {
    const g = ctx.pieces[pick.piece], ok = fits(pickCells()), { words } = outcome(view);
    const text = pick.piece === ctx.leather ? "A leather patch! Fill any one square" : `${cap(esc(g.name))}${words ? `: ${words}` : ""}`;
    return `<span class="pw-yours">${text}</span>${pick.piece === ctx.leather ? "" : `<button type="button" data-turn title="Turn (R)">Turn</button><button type="button" data-flip title="Mirror (F)">Mirror</button>`}
      <button type="button" class="pw-main" data-place ${ok ? "" : "disabled"}>${!ok ? "Doesn’t fit here" : pick.slot == null ? "Place it" : g.cost ? `Buy for ${many(g.cost, "button")}` : "Take it for free"}</button>${pick.slot == null ? "" : `<button type="button" data-cancel>Cancel</button>`}`;
  }
  const n = advances(me), some = legal.some((m) => m.kind === "buy");
  return `<span class="pw-yours">${some ? "Your turn: choose a patch, or" : "You can’t buy any of the first three patches now."}</span><button type="button" class="${some ? "" : "pw-main"}" data-advance>Advance ${many(n, "space")}: +${many(n, "button")}</button>`;
}

function draw() {
  const { box, view, opts, spectator } = ui, demo = opts.demo;
  // in a replay, the move about to be made and the bot's odds
  const [actor, next] = ui.play || (demo && !demo.reveal) ? [] : Object.entries(view.next || {})[0] || [];
  const odds = (demo?.odds || opts.odds || []).find((r) => r.seat === view.to_act[0])?.moves;
  let to = null;
  if (ui.pick && ui.pick.piece !== ui.ctx.leather) to = outcome(view).to;
  else if (next?.kind === "advance") to = Math.min(ui.ctx.end, view.players[1 - actor].time + 1);
  const root = document.createElement("div");
  root.className = `game-patchwork pw${demo ? " pw-demo" : ""}`;
  root.innerHTML = `${DEFS}<div class="pw-table">${trackHtml(view, to)}${circleHtml(view, next, odds)}
    <div class="pw-prompt${ui.told ? " told pw-told" : ""}" data-at="prompt" aria-live="polite">${promptHtml(view, next, odds)}</div>
    <div class="pw-quilts">${[ui.me, 1 - ui.me].map((p, i) => quiltHtml(view, p, { mine: i === 0 && !spectator, next: p === +actor ? next : null, odds: p === view.to_act[0] ? odds : null })).join("")}</div></div>`;
  const old = box.querySelector(":scope > .game-patchwork");
  const scroll = old?.scrollTop || 0, along = old?.querySelector(".pw-later")?.scrollLeft || 0;
  const focus = old?.contains(document.activeElement) && ["turn", "flip", "place", "slot"].find((k) => k in document.activeElement.dataset);
  const onQuilt = document.activeElement?.classList?.contains("pw-placing");
  if (old) old.replaceWith(root); else box.replaceChildren(root);
  root.scrollTop = scroll;
  const later = root.querySelector(".pw-later");
  if (later) later.scrollLeft = along;
  if (onQuilt) root.querySelector(".pw-placing")?.focus({ preventScroll: true });
  else if (focus) root.querySelector(`[data-${focus}]`)?.focus({ preventScroll: true });
  root.addEventListener("click", click);
  root.addEventListener("pointermove", hover);
  root.addEventListener("keydown", keys);
}

// ------------------------------------------------------------------ input
function act(index) {
  const go = ui.onAct;
  ui.onAct = null;                    // one move at a time; the next view brings it back
  go?.(index);
}
const same = (a, b) => a.length === b.length && a.every((x) => b.includes(x));
function place() {
  const k = ui.pick;
  if (!k || !fits(pickCells())) return;
  const cells = pickCells().map(([r, c]) => key(r, c));
  ui.pick = null;
  if (k.slot == null) {
    const m = ui.legal.find((x) => x.kind === "place" && same(x.cells, cells));
    if (m) act(m.index);
    return;
  }
  const m = ui.legal.find((x) => x.kind === "buy" && x.slot === k.slot);
  ui.queued = { slot: k.slot, piece: k.piece, cells };
  ui.legal = [];
  draw();
  if (m) act(m.index);
}
// The patch's middle under the pointer.
function moveTo(e) {
  const svg = ui.box.querySelector(".pw-placing"), b = svg.getBoundingClientRect(), [h, w] = spread(ui.pick.cells);
  const r = Math.round((e.clientY - b.top) / b.height * N - h / 2), c = Math.round((e.clientX - b.left) / b.width * N - w / 2);
  const was = `${ui.pick.r},${ui.pick.c}`;
  inBounds(Object.assign(ui.pick, { r, c }));
  return was !== `${ui.pick.r},${ui.pick.c}`;
}
function hover(e) {
  if (!ui.pick || ui.pick.set || e.pointerType !== "mouse" || !e.target.closest(".pw-placing")) return;
  if (moveTo(e)) draw();
}
function click(e) {
  const el = e.target.closest("[data-slot], [data-advance], [data-turn], [data-flip], [data-place], [data-cancel], .pw-placing");
  if (!el) return;
  const d = el.dataset;
  if (el.matches(".pw-placing")) {
    const was = ui.pick.set, moved = moveTo(e);
    if (was && !moved && fits(pickCells())) return place();
    ui.pick.set = fits(pickCells());
    draw();
  } else if ("advance" in d) act(0);
  else if ("turn" in d) reshape(turnCells);
  else if ("flip" in d) reshape(flipCells);
  else if ("place" in d) place();
  else if ("cancel" in d) cancel();
  else {
    const slot = +d.slot;
    if (ui.pick?.slot === slot) return cancel();
    ui.pick = start(slot, ui.view.circle[slot]);
    draw();
    const win = ui.box.querySelector(".pw-placing");
    if (e.detail === 0) win?.focus({ preventScroll: true });
    win?.scrollIntoView({ block: "nearest" });
  }
}
function cancel() {
  const slot = ui.pick?.slot;
  if (slot == null) return;             // a patch at hand has to be placed
  ui.pick = null;
  draw();
  ui.box.querySelector(`[data-slot="${slot}"]`)?.focus({ preventScroll: true });
}
function keys(e) {
  if (!ui.pick || e.ctrlKey || e.metaKey || e.altKey) return;
  const step = { ArrowUp: [-1, 0], ArrowDown: [1, 0], ArrowLeft: [0, -1], ArrowRight: [0, 1] }[e.key];
  const onQuilt = e.target.closest(".pw-placing");
  if (step && !e.target.closest(".pw-later")) {
    inBounds(Object.assign(ui.pick, { r: ui.pick.r + step[0], c: ui.pick.c + step[1], set: true }));
    draw();
  } else if (e.key === "r" || e.key === "R") reshape(turnCells);
  else if (e.key === "f" || e.key === "F") reshape(flipCells);
  else if (e.key === "Enter" && onQuilt) place();
  else if (e.key === "Escape") cancel();
  else return;
  e.preventDefault();
  e.stopPropagation();
}
// R and F also work before anything in the table has the focus.
document.addEventListener("keydown", (e) => {
  if (ui.pick && ui.box?.isConnected && (e.target === document.body || e.target === null)) keys(e);
});
let wide = null;
window.addEventListener("resize", () => {      // the time board has another shape when narrow
  const now = ui.box?.isConnected && ui.box.clientWidth > 760;
  if (ui.view && ui.box?.isConnected && ui.box.querySelector(":scope > .game-patchwork") && now !== wide) { wide = now; draw(); }
});

// ------------------------------------------------------------------ entry points
function show(box, view, ctx, state) {
  if (ui.ctx !== ctx || ui.step !== view.step || ui.play !== state.play || ui.me !== state.me || !state.legal.length) ui.pick = null;
  if (ui.ctx !== ctx || !state.play || !state.legal.length || view.hand == null) ui.queued = null;
  Object.assign(ui, { box, view, ctx, step: view.step }, state);
  wide = box.clientWidth > 760;
  if (view.hand != null && ui.legal.length) {
    // the second half of buying, or a leather or patch to be placed now
    const q = ui.queued, m = q && q.piece === view.hand && ui.legal.find((x) => same(x.cells, q.cells));
    if (m) {
      ui.legal = [];
      draw();
      ui.queued = null;
      setTimeout(() => act(m.index), 0);
      return;
    }
    ui.queued = null;
    ui.pick ||= start(null, view.hand);
  }
  draw();
}

// A sewn patch by itself, as large as on the quilt.
function piece(ctx, k, cells, px) {
  const at = cells.map((c) => [Math.floor(c / N), c % N]), r = Math.min(...at.map((x) => x[0])), c = Math.min(...at.map((x) => x[1])), [h, w] = spread(at);
  return `<svg viewBox="${c * C} ${r * C} ${(w - c) * C} ${(h - r) * C}" width="${(w - c) * px}" height="${(h - r) * px}">${cloth(ctx, k, at)}</svg>`;
}

const { render, renderPlay, whenIdle } = makeTable({
  cls: "game-patchwork", show,
  motion: (a, b, was, root, o) => motion(a, b, was, root, { ...o, art: {
    button: ICON.button, leather: `<svg viewBox="-9 -9 18 18" width="30" height="30">${leather(0, 0)}</svg>`, man: (p) => `<i class="pw-man${p}">${p + 1}</i>`,
    patch: (k) => loose(o.ctx, k, 30), sewn: (k, cells, px) => piece(o.ctx, k, cells, px) } }),
  // the most points, then the first on the last space
  winners(view) {
    const [x, y] = view.players.map((q) => q.score);
    return view.over ? [x === y ? view.first : +(y > x)] : null;
  },
});
export { render, renderPlay, whenIdle };
