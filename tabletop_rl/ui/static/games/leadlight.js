// Leadlight: the table for replays (render) and play (renderPlay). The views come from
// tabletop_rl/games/leadlight/plugin.py; ctx is its static data (pieces, bells, seats).
// Everything is drawn here as SVG, no image files.
//
// Buying: choose a pane, move it over your window (pointer or arrow keys), turn it with R and
// mirror it with F, click to set it down, and place it. The game takes that as two moves,
// buying and placing, so the second is sent when the table comes back from the first. Only
// moves in view.legal are ever sent.

const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const many = (n, what) => `${n} ${what}${n === 1 ? "" : "s"}`;
const cap = (s) => s[0].toUpperCase() + s.slice(1);
const range = (n) => [...Array(n).keys()];
const N = 9, C = 40;               // cells of a side, units of a cell in the drawings

// ------------------------------------------------------------------ glass
// Light and dark of every color, and which pane has which: like shapes differ.
const COLORS = [["#e2415a", "#8f1029"], ["#4b86e8", "#143a94"], ["#36b277", "#0b5a37"], ["#ffbf3d", "#c97606"], ["#a366d6", "#4f2187"],
  ["#3fb9c4", "#0b5f70"], ["#f08bab", "#b83767"], ["#fbe58a", "#d3a51f"], ["#a5dbf5", "#4a96c4"], ["#bcd65a", "#66821a"]];
const HUE = [3, 1, 6, 5, 7, 0, 9, 2, 4, 8, 0, 5, 3, 1, 9, 0, 6, 2, 8, 4, 1, 7, 2, 3, 5, 0, 1, 4, 9, 8, 2, 6, 3];

const DEFS = `<svg class="ll-defs" aria-hidden="true"><defs>
  ${COLORS.map(([a, b], i) => `<radialGradient id="ll-c${i}" gradientUnits="userSpaceOnUse" cx="150" cy="90" r="330"><stop offset="0" stop-color="${a}"/><stop offset="1" stop-color="${b}"/></radialGradient>
  <linearGradient id="ll-s${i}" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="${a}"/><stop offset="1" stop-color="${b}"/></linearGradient>`).join("")}
  <pattern id="ll-ripple" width="97" height="61" patternUnits="userSpaceOnUse" patternTransform="rotate(-24)"><path d="M0 9Q24 2 48 9T97 9M0 27Q30 36 55 26T97 27M0 45Q18 39 44 46T97 45" fill="none" stroke="#fff" stroke-width="2.200" stroke-opacity=".16"/><path d="M0 17Q26 24 52 16T97 17M0 54Q30 48 60 55T97 54" fill="none" stroke="#000" stroke-width="2" stroke-opacity=".08"/></pattern>
</defs></svg>`;

const ray = (n, r1, r2) => range(n).map((i) => { const a = i * 2 * Math.PI / n; return `M${(r1 * Math.cos(a)).toFixed(1)} ${(r1 * Math.sin(a)).toFixed(1)}L${(r2 * Math.cos(a)).toFixed(1)} ${(r2 * Math.sin(a)).toFixed(1)}`; }).join("");
const sun = (x, y, r = 8) => `<g transform="translate(${x} ${y}) scale(${r / 8})"><path d="${ray(8, 7, 11)}" stroke="#15191d" stroke-width="4.500" stroke-linecap="round"/><circle r="6" fill="#ffe14d" stroke="#15191d" stroke-width="1.500"/><path d="${ray(8, 7, 11)}" stroke="#ffe14d" stroke-width="2.200" stroke-linecap="round"/></g>`;
const ICON = {
  coin: `<svg class="ll-i" viewBox="0 0 20 20" aria-hidden="true"><circle cx="10" cy="10" r="8.500" fill="#e0a21c" stroke="#6e4a00" stroke-width="1.500"/><circle cx="10" cy="10" r="4.600" fill="none" stroke="#6e4a00" stroke-width="1.300"/></svg>`,
  hour: `<svg class="ll-i" viewBox="0 0 20 20" aria-hidden="true"><path d="M4 2H16M4 18H16M5.500 2C5.500 8 9 8 9 10S5.500 12 5.500 18M14.500 2C14.500 8 11 8 11 10S14.500 12 14.500 18" fill="none" stroke="#1c242b" stroke-width="1.800" stroke-linecap="round"/><path d="M7 17C7 14 9 13.500 10 12.500 11 13.500 13 14 13 17Z" fill="#1c242b"/></svg>`,
  sun: `<svg class="ll-i" viewBox="-12 -12 24 24" aria-hidden="true">${sun(0, 0)}</svg>`,
  open: `<svg class="ll-i" viewBox="0 0 20 20" aria-hidden="true"><rect x="2.500" y="2.500" width="15" height="15" fill="none" stroke="#1c242b" stroke-width="1.800" stroke-dasharray="3.500 2.500"/></svg>`,
};
const bell = (x, y, gone) => `<g class="${gone ? "ll-gone" : ""}" transform="translate(${x} ${y})"><path d="M-6 4C-4 2-4.500-7 0-7S4 2 6 4Z" fill="#e0a21c" stroke="#5c3d00" stroke-width="1.200" stroke-linejoin="round"/><circle cy="6" r="1.900" fill="#5c3d00"/></g>`;
const gem = (x, y, r = 8, gone = false) => `<g class="${gone ? "ll-gone" : ""}" transform="translate(${x} ${y}) scale(${r / 8})"><path d="M0-8 7-2.500 4.500 7H-4.500L-7-2.500Z" fill="#f4fbff" stroke="#15191d" stroke-width="1.300" stroke-linejoin="round"/><path d="M0-8-3-1 0 7 3-1ZM-7-2.500-3-1H3L7-2.500" fill="#bfe4f5" fill-opacity=".8" stroke="#15191d" stroke-width=".7" stroke-linejoin="round"/></g>`;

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

// One piece of glass. `small`: by itself, so its gradient is its own.
function glass(ctx, piece, cells, { cls = "", small = false } = {}) {
  if (piece === ctx.jewel) {
    const [[r, c]] = cells, x = c * C, y = r * C;
    return `<g class="${cls}"><path class="ll-sheet" d="M${x} ${y}h${C}v${C}h${-C}Z" fill="#eaf7fd"/><path class="ll-sheet" d="M${x} ${y}l20 9 20-9-9 20 9 20-20-9-20 9 9-20Z" fill="#9ed4ee"/><path class="ll-sheet" d="M${x + 20} ${y + 9}l11 11-11 11-11-11Z" fill="#fff"/><path class="ll-lead" d="${edges(cells)}"/></g>`;
  }
  const g = ctx.pieces[piece], d = area(cells), hue = HUE[piece];
  const sorted = [...cells].sort((a, b) => a[0] - b[0] || a[1] - b[1]);
  const suns = range(g.suns).map((i) => { const [r, c] = sorted[Math.floor((i + .5) * sorted.length / g.suns)]; return sun((c + .5) * C, (r + .5) * C); }).join("");
  return `<g class="${cls}"><path class="ll-sheet" d="${d}" fill="url(#ll-${small ? "s" : "c"}${hue})"/><path class="ll-sheet" d="${d}" fill="url(#ll-ripple)"/><path class="ll-lead" d="${edges(cells)}"/>${suns}</g>`;
}
const shapeCells = (shape) => shape.flatMap((row, r) => [...row].flatMap((x, c) => (x === "#" ? [[r, c]] : [])));
const spread = (cells) => [Math.max(...cells.map((x) => x[0])) + 1, Math.max(...cells.map((x) => x[1])) + 1];
const flat = (cells) => {                       // lying down, for the rack
  const [h, w] = spread(cells);
  return h > w ? cells.map(([r, c]) => [c, h - 1 - r]) : cells;
};
function loose(ctx, piece, size) {
  const cells = flat(shapeCells(ctx.pieces[piece].shape)), [h, w] = spread(cells);
  return `<svg class="ll-glass" viewBox="-4 -4 ${w * C + 8} ${h * C + 8}" width="${Math.round(w * size + size / 5)}" height="${Math.round(h * size + size / 5)}" aria-hidden="true">${glass(ctx, piece, cells, { small: true })}</svg>`;
}

// ------------------------------------------------------------------ state
const ui = { box: null, ctx: null, view: null, me: 0, play: false, spectator: false, onAct: null, legal: [], step: null, opts: {},
  pick: null,       // {slot, piece, cells (from 0, 0), r, c, set}: the pane being tried out; slot null: it is at hand
  queued: null };   // cells to place once the pane is bought

const seatColor = (p) => `var(--p${p})`;
const filledOf = (view, p) => new Set(view.players[p].glass.flatMap((g) => g[1]));

// ------------------------------------------------------------------ the day
const mix = (a, b, t) => `rgb(${[0, 1, 2].map((i) => Math.round(a[i] + (b[i] - a[i]) * t)).join(" ")})`;
const SKY = [[0, [240, 178, 150]], [.07, [248, 217, 180]], [.15, [188, 220, 238]], [.45, [128, 187, 230]], [.62, [196, 219, 226]], [.72, [246, 203, 134]], [.82, [226, 140, 112]], [.92, [128, 92, 154]], [1, [36, 45, 94]]];
function sky(t) {
  const i = Math.max(1, SKY.findIndex(([at]) => at >= t)), [a, x] = SKY[i - 1], [b, y] = SKY[i];
  return mix(x, y, (t - a) / (b - a));
}

// The hours as a strip (two rows of them where it's narrow), bells and jewels between them.
function dayHtml(view, to) {
  const { ctx } = ui, narrow = ui.box.clientWidth <= (ui.opts.demo ? 560 : 760), per = narrow ? 27 : ctx.end + 1, W = narrow ? 13 : 22, R = narrow ? 8 : 10, H = 74;
  const rows = Math.ceil((ctx.end + 1) / per), at = (h) => [8 + (h % per) * W + W / 2, Math.floor(h / per) * H + 44];
  const cells = range(ctx.end + 1).map((h) => {
    const [x, y] = at(h);
    return `<rect x="${x - W / 2}" y="${y - 13}" width="${W - 1.5}" height="26" rx="3" fill="${sky(h / ctx.end)}"/>${h % 10 === 0 || h === ctx.end ? `<text x="${x}" y="${y + 27}">${h}</text>` : ""}`;
  }).join("");
  const last = Math.min(...view.players.map((q) => q.hour));
  const signs = ctx.bells.map((h) => { const [x, y] = at(h); return bell(x, y - 23, h <= last); }).join("")
    + ctx.jewels.map((h) => { const [x, y] = at(h); return view.jewels.includes(h) ? gem(x, y - 23, 8) : ""; }).join("");
  const same = view.players[0].hour === view.players[1].hour;
  const men = view.players.map((q, p) => {
    const [x, y] = at(q.hour), dy = same ? (p === (view.to_act[0] ?? view.first) ? -7 : 8) : 0;
    return { p, html: `<g><circle cx="${x}" cy="${y + dy}" r="${R}" fill="${seatColor(p)}" stroke="#fff" stroke-width="2"/><text class="ll-who" x="${x}" y="${y + dy + 5}">${p + 1}</text></g>` };
  }).sort((a, b) => (a.p === view.to_act[0]) - (b.p === view.to_act[0])).map((m) => m.html).join("");
  const goal = to == null ? "" : (([x, y]) => `<circle class="ll-to" cx="${x}" cy="${y}" r="${R}"/>`)(at(to));
  const label = `The day: ${view.players.map((q, p) => `${ui.ctx.seats[p].name} at hour ${q.hour}`).join(", ")} of ${ctx.end}`;
  return `<svg class="ll-day" viewBox="0 0 ${16 + per * W} ${rows * H + 2}" role="img" aria-label="${esc(label)}">${cells}${signs}${goal}${men}</svg>`;
}

// ------------------------------------------------------------------ the rack
const price = (g) => `<span title="Cost">${ICON.coin}${g.cost}</span><span title="Hours it takes">${ICON.hour}${g.time}</span>`;
function rackHtml(view, next, odds) {
  const { ctx, legal, pick } = ui;
  const reach = view.rack.slice(0, 3).map((k, i) => {
    const g = ctx.pieces[k], can = legal.some((m) => m.kind === "buy" && m.slot === i), sel = pick?.slot === i || ui.queued?.slot === i;
    const p = odds?.find((m) => m.kind === "buy" && m.slot === i)?.p;
    const cls = `ll-offer${sel ? " ll-sel" : ""}${next?.kind === "buy" && next.slot === i ? " ll-next" : ""}${ui.play && legal.length && !can ? " ll-cant" : ""}`;
    const label = `${cap(g.name)}: ${many(g.cost, "coin")}, ${many(g.time, "hour")}, ${many(g.suns, "sun")}, ${many(g.size, "cell")}`;
    const inside = `${p >= .005 ? `<b class="ll-odds">${Math.round(100 * p)}%</b>` : ""}${loose(ctx, k, 17)}<span class="ll-price">${price(g)}</span>`;
    return can ? `<button type="button" class="${cls}" data-slot="${i}" aria-pressed="${sel}" aria-label="${esc(label)}" title="${esc(label)}">${inside}</button>`
      : `<div class="${cls}" role="img" aria-label="${esc(label)}" title="${esc(label)}">${inside}</div>`;
  }).join("");
  const later = view.rack.slice(3).map((k) => { const g = ctx.pieces[k]; return `<span title="${esc(`${cap(g.name)}: ${many(g.cost, "coin")}, ${many(g.time, "hour")}, ${many(g.suns, "sun")}`)}">${loose(ctx, k, 9)}<b class="ll-price">${g.cost} · ${g.time}h</b></span>`; }).join("");
  return `<section class="ll-rack" aria-label="The rack"><div class="ll-reach">${reach || "The rack is empty."}</div>${later ? `<div class="ll-later" tabindex="0" role="group" aria-label="Panes after these, in order">${later}</div>` : ""}</section>`;
}

// ------------------------------------------------------------------ trying a pane out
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
// What a pick leads to: the hour, the coins, who is next.
function outcome(view) {
  const { ctx, me, pick } = ui, q = view.players[me], other = view.players[1 - me], g = ctx.pieces[pick.piece];
  const to = Math.min(ctx.end, q.hour + g.time);
  const bells = ctx.bells.filter((b) => b > q.hour && b <= to).length;
  const out = [];
  if (bells) out.push(`${bells > 1 ? many(bells, "bell") : "the bell"} pays ${many(bells * (q.suns + g.suns), "coin")}`);
  if (view.jewels[0] <= to) out.push("you get the jewel");
  if (pick.piece !== ctx.jewel && to <= other.hour) out.push("you move again");
  return { to, words: out.join(", ") };
}

// ------------------------------------------------------------------ the windows
function windowHtml(view, p, { mine, next, odds }) {
  const { ctx } = ui, q = view.players[p], seat = ctx.seats[p], acting = view.to_act.includes(p);
  const day = sky(q.hour / ctx.end), pick = mine ? ui.pick : null, S = N * C;
  const lines = range(N - 1).map((i) => `M${(i + 1) * C} 0V${S}M0 ${(i + 1) * C}H${S}`).join("");
  const rc = (cells) => cells.map((c) => [Math.floor(c / N), c % N]);
  const panes = q.glass.map(([k, cells]) => glass(ctx, k, rc(cells))).join("");
  const fresh = pick || next?.kind === "place" ? "" : q.glass.slice(q.glass.length - q.fresh).map((g) => `<path class="ll-new" d="${edges(rc(g[1]))}"/>`).join("");
  // where the bot might put the piece: the more likely, the lighter
  let heat = "";
  if (odds?.some((m) => m.kind === "place") && next?.kind !== "place") {
    const by = new Map();
    odds.filter((m) => m.kind === "place").forEach((m) => m.cells.forEach((c) => by.set(c, (by.get(c) || 0) + m.p)));
    heat = [...by].map(([c, x]) => `<rect class="ll-heat" x="${(c % N) * C}" y="${Math.floor(c / N) * C}" width="${C}" height="${C}" fill-opacity="${(.75 * Math.min(1, x)).toFixed(2)}"/>`).join("");
  }
  let ghost = "";
  if (pick) ghost = glass(ctx, pick.piece, pickCells(), { cls: `ll-ghost${fits(pickCells()) ? "" : " ll-bad"}` });
  else if (mine && ui.queued) ghost = glass(ctx, ui.queued.piece, rc(ui.queued.cells), { cls: "ll-ghost" });
  else if (next?.kind === "place") ghost = glass(ctx, next.piece, rc(next.cells), { cls: "ll-ghost" });
  const has = (icon, n, what) => `<span class="ll-has" title="${what}">${icon}<span aria-label="${n} ${what}">${n}</span></span>`;
  const label = `${mine && ui.play ? "Your window" : `Window of ${seat.name}`}: ${N * N - q.open} of ${N * N} cells filled`;
  const about = q.recent.length ? cap(q.recent.join(", ")) : "";
  return `<section class="ll-window${acting ? " ll-acting" : ""}" style="--c:${seatColor(p)}" aria-label="${esc(label)}">
    <header><h3><i class="ll-dot"></i><span>${esc(seat.name)}</span></h3>${has(ICON.coin, q.coins, "coins")}${has(ICON.sun, q.suns, "suns: coins at every bell")}${has(ICON.open, q.open, `open cells, each costs ${ctx.open_cost}`)}</header>
    <svg class="ll-pane${pick ? " ll-placing" : ""}" viewBox="0 0 ${S} ${S}" ${pick ? `tabindex="0" role="application" aria-label="Your window. Arrow keys move the ${esc(ctx.pieces[pick.piece].name)}, R turns it, F mirrors it, Enter places it."` : `role="img" aria-label="${esc(label)}"`}>
      <rect width="${S}" height="${S}" fill="${day}"/><path class="ll-grid" d="${lines}"/>${panes}${heat}${fresh}${ghost}</svg>
    <p class="ll-note"><span title="${esc(about)}">${esc(about)}</span><b>${view.square === p ? `${ctx.square[0]} by ${ctx.square[0]}: +${ctx.square[1]} · ` : ""}${q.score < 0 ? `−${-q.score}` : q.score} points ${view.over ? "" : "now"}</b></p>
  </section>`;
}

// ------------------------------------------------------------------ the prompt
function promptHtml(view, next, odds) {
  const { ctx, legal, pick, me } = ui;
  if (view.over) return `${esc(ctx.seats[view.players[0].score === view.players[1].score ? view.first : +(view.players[1].score > view.players[0].score)].name)} wins.`;
  const waits = (p) => Math.min(ctx.end, view.players[1 - p].hour + 1) - view.players[p].hour;
  if (ui.queued) return `Placing the ${esc(ctx.pieces[ui.queued.piece].name)}.`;
  if (!legal.length) {
    const p = view.to_act[0], who = esc(ctx.seats[p].name);
    if (ui.play) return `Waiting for ${who}.`;
    if (view.hand != null) return `${who} places the ${esc(ctx.pieces[view.hand].name)}.`;
    const chance = odds?.find((m) => m.kind === "wait")?.p;
    const n = waits(p);
    return `${who} can buy one of the first three panes, or <span class="ll-wait${next?.kind === "wait" ? " ll-next" : ""}">wait ${many(n, "hour")} for ${many(n, "coin")}${chance >= .005 ? ` (${Math.round(100 * chance)}%)` : ""}</span>`;
  }
  if (pick) {
    const g = ctx.pieces[pick.piece], ok = fits(pickCells()), { words } = outcome(view);
    const text = pick.piece === ctx.jewel ? "A jewel! Fill any one cell" : `${cap(esc(g.name))}${words ? `: ${words}` : ""}`;
    return `<span class="ll-yours">${text}</span>${pick.piece === ctx.jewel ? "" : `<button type="button" data-turn title="Turn (R)">Turn</button><button type="button" data-flip title="Mirror (F)">Mirror</button>`}
      <button type="button" class="ll-main" data-place ${ok ? "" : "disabled"}>${!ok ? "Doesn’t fit here" : pick.slot == null ? "Place it" : g.cost ? `Buy for ${many(g.cost, "coin")}` : "Take it for free"}</button>${pick.slot == null ? "" : `<button type="button" data-cancel>Cancel</button>`}`;
  }
  const n = waits(me), some = legal.some((m) => m.kind === "buy");
  return `<span class="ll-yours">${some ? "Your turn: choose a pane, or" : "You can’t buy any of the first three panes now."}</span><button type="button" class="${some ? "" : "ll-main"}" data-wait>Wait ${many(n, "hour")}: +${many(n, "coin")}</button>`;
}

function draw() {
  const { box, view, opts, spectator } = ui, demo = opts.demo;
  // in a replay, the move about to be made and the bot's odds
  const [actor, next] = ui.play || (demo && !demo.reveal) ? [] : Object.entries(view.next || {})[0] || [];
  const odds = (demo?.odds || opts.odds || []).find((r) => r.seat === view.to_act[0])?.moves;
  let to = null;
  if (ui.pick && ui.pick.piece !== ui.ctx.jewel) to = outcome(view).to;
  else if (next?.kind === "wait") to = Math.min(ui.ctx.end, view.players[1 - actor].hour + 1);
  const root = document.createElement("div");
  root.className = `game-leadlight ll${demo ? " ll-demo" : ""}`;
  root.innerHTML = `${DEFS}<div class="ll-table">${dayHtml(view, to)}${rackHtml(view, next, odds)}
    <div class="ll-prompt" aria-live="polite">${promptHtml(view, next, odds)}</div>
    <div class="ll-windows">${[ui.me, 1 - ui.me].map((p, i) => windowHtml(view, p, { mine: i === 0 && !spectator, next: p === +actor ? next : null, odds: p === view.to_act[0] ? odds : null })).join("")}</div></div>`;
  const old = box.querySelector(":scope > .game-leadlight");
  const scroll = old?.scrollTop || 0, along = old?.querySelector(".ll-later")?.scrollLeft || 0;
  const focus = old?.contains(document.activeElement) && ["turn", "flip", "place", "slot"].find((k) => k in document.activeElement.dataset);
  const onWindow = document.activeElement?.classList?.contains("ll-placing");
  if (old) old.replaceWith(root); else box.replaceChildren(root);
  root.scrollTop = scroll;
  const later = root.querySelector(".ll-later");
  if (later) later.scrollLeft = along;
  if (onWindow) root.querySelector(".ll-placing")?.focus({ preventScroll: true });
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
// The pane's middle under the pointer.
function moveTo(e) {
  const svg = ui.box.querySelector(".ll-placing"), b = svg.getBoundingClientRect(), [h, w] = spread(ui.pick.cells);
  const r = Math.round((e.clientY - b.top) / b.height * N - h / 2), c = Math.round((e.clientX - b.left) / b.width * N - w / 2);
  const was = `${ui.pick.r},${ui.pick.c}`;
  inBounds(Object.assign(ui.pick, { r, c }));
  return was !== `${ui.pick.r},${ui.pick.c}`;
}
function hover(e) {
  if (!ui.pick || ui.pick.set || e.pointerType !== "mouse" || !e.target.closest(".ll-placing")) return;
  if (moveTo(e)) draw();
}
function click(e) {
  const el = e.target.closest("[data-slot], [data-wait], [data-turn], [data-flip], [data-place], [data-cancel], .ll-placing");
  if (!el) return;
  const d = el.dataset;
  if (el.matches(".ll-placing")) {
    const was = ui.pick.set, moved = moveTo(e);
    if (was && !moved && fits(pickCells())) return place();
    ui.pick.set = fits(pickCells());
    draw();
  } else if ("wait" in d) act(0);
  else if ("turn" in d) reshape(turnCells);
  else if ("flip" in d) reshape(flipCells);
  else if ("place" in d) place();
  else if ("cancel" in d) cancel();
  else {
    const slot = +d.slot;
    if (ui.pick?.slot === slot) return cancel();
    ui.pick = start(slot, ui.view.rack[slot]);
    draw();
    const win = ui.box.querySelector(".ll-placing");
    if (e.detail === 0) win?.focus({ preventScroll: true });
    win?.scrollIntoView({ block: "nearest" });
  }
}
function cancel() {
  const slot = ui.pick?.slot;
  if (slot == null) return;             // a pane at hand has to be placed
  ui.pick = null;
  draw();
  ui.box.querySelector(`[data-slot="${slot}"]`)?.focus({ preventScroll: true });
}
function keys(e) {
  if (!ui.pick || e.ctrlKey || e.metaKey || e.altKey) return;
  const step = { ArrowUp: [-1, 0], ArrowDown: [1, 0], ArrowLeft: [0, -1], ArrowRight: [0, 1] }[e.key];
  const onWindow = e.target.closest(".ll-placing");
  if (step && !e.target.closest(".ll-later")) {
    inBounds(Object.assign(ui.pick, { r: ui.pick.r + step[0], c: ui.pick.c + step[1], set: true }));
    draw();
  } else if (e.key === "r" || e.key === "R") reshape(turnCells);
  else if (e.key === "f" || e.key === "F") reshape(flipCells);
  else if (e.key === "Enter" && onWindow) place();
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
window.addEventListener("resize", () => {      // the strip of hours has another shape when narrow
  const now = ui.box?.isConnected && ui.box.clientWidth > 760;
  if (ui.view && ui.box?.isConnected && ui.box.querySelector(":scope > .game-leadlight") && now !== wide) { wide = now; draw(); }
});

// ------------------------------------------------------------------ entry points
function show(box, view, ctx, state) {
  if (ui.ctx !== ctx || ui.step !== view.step || ui.play !== state.play || ui.me !== state.me || !state.legal.length) ui.pick = null;
  if (ui.ctx !== ctx || !state.play || !state.legal.length || view.hand == null) ui.queued = null;
  Object.assign(ui, { box, view, ctx, step: view.step }, state);
  wide = box.clientWidth > 760;
  if (view.hand != null && ui.legal.length) {
    // the second half of buying, or a jewel or pane to be placed now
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

// opts: {seat, odds, final} from the replay viewer, {demo: {odds, reveal}} from the home page.
export function render(box, view, ctx, opts = {}) {
  show(box, view, ctx, { play: false, spectator: true, me: opts.demo ? 0 : opts.seat ?? 0, legal: [], onAct: null, opts });
}

// seat null: a spectator.
export function renderPlay(box, view, ctx, opts = {}) {
  const spectator = opts.seat == null;
  show(box, view, ctx, { play: true, spectator, me: spectator ? 0 : opts.seat, legal: opts.locked || spectator ? [] : view.legal || [], onAct: opts.onAct, opts });
}
